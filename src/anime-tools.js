const { EmbedBuilder, MessageFlags } = require('discord.js');
const store = require('./feature-store');

const API = 'https://graphql.anilist.co';
const BLUE = 0x4169E1;

async function gql(query, variables = {}) {
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), 15_000);
  try {
    const response = await fetch(API, {
      method: 'POST',
      signal: controller.signal,
      headers: { 'content-type': 'application/json', accept: 'application/json' },
      body: JSON.stringify({ query, variables })
    });
    const body = await response.json().catch(() => ({}));
    if (!response.ok || body.errors) throw new Error(body.errors?.[0]?.message || `AniList API gagal (${response.status}).`);
    return body.data;
  } catch (error) {
    if (error?.name === 'AbortError') throw new Error('AniList lambat memberi respons.');
    throw error;
  } finally {
    clearTimeout(timeout);
  }
}

function clean(value = '') {
  return String(value)
    .replace(/<br\s*\/?\s*>/gi, '\n')
    .replace(/<[^>]+>/g, '')
    .replace(/&amp;/g, '&')
    .replace(/&quot;/g, '"')
    .replace(/&#039;/g, "'")
    .replace(/\s+/g, ' ')
    .trim();
}

function title(media) {
  return media?.title?.english || media?.title?.romaji || media?.title?.native || 'Unknown';
}

function statusLabel(value) {
  return ({
    PLANNING: 'Plan to Watch', WATCHING: 'Watching', COMPLETED: 'Completed',
    PAUSED: 'Paused', DROPPED: 'Dropped'
  })[value] || value || 'Planning';
}

async function character(name) {
  const data = await gql(`
    query($search:String!){
      Character(search:$search){
        id siteUrl favourites
        name{full native}
        image{large}
        description(asHtml:false)
        media(perPage:6,sort:POPULARITY_DESC){nodes{id type siteUrl title{romaji english native}}}
      }
    }`, { search: name });
  const c = data.Character;
  if (!c) throw new Error('Character tidak dijumpai.');
  const works = (c.media?.nodes || []).map(m => `[${title(m)}](${m.siteUrl})`).join('\n') || 'Tiada data.';
  const embed = new EmbedBuilder()
    .setColor(BLUE)
    .setTitle(c.name?.full || c.name?.native || 'Character')
    .setURL(c.siteUrl)
    .setDescription(clean(c.description || 'Tiada deskripsi.').slice(0, 1200))
    .addFields(
      { name: 'Nama Jepun', value: c.name?.native || '—', inline: true },
      { name: 'Favourites', value: String(c.favourites || 0), inline: true },
      { name: 'Anime / Manga Popular', value: works.slice(0, 1024) }
    );
  if (c.image?.large) embed.setThumbnail(c.image.large);
  return { embeds: [embed] };
}

async function seiyuu(name) {
  const data = await gql(`
    query($search:String!){
      Staff(search:$search){
        id siteUrl favourites primaryOccupations
        name{full native}
        image{large}
        description(asHtml:false)
        characters(perPage:10,sort:FAVOURITES_DESC){nodes{id siteUrl name{full native}}}
        staffMedia(perPage:6,sort:POPULARITY_DESC){nodes{siteUrl title{romaji english native}}}
      }
    }`, { search: name });
  const s = data.Staff;
  if (!s) throw new Error('Seiyuu/staff tidak dijumpai.');
  const chars = (s.characters?.nodes || []).slice(0, 8).map(c => `[${c.name?.full || c.name?.native}](${c.siteUrl})`).join(' • ') || 'Tiada data.';
  const works = (s.staffMedia?.nodes || []).slice(0, 5).map(m => `[${title(m)}](${m.siteUrl})`).join('\n') || 'Tiada data.';
  const embed = new EmbedBuilder()
    .setColor(0xE91E63)
    .setTitle(s.name?.full || s.name?.native || 'Seiyuu')
    .setURL(s.siteUrl)
    .setDescription(clean(s.description || 'Tiada deskripsi.').slice(0, 1000))
    .addFields(
      { name: 'Nama Jepun', value: s.name?.native || '—', inline: true },
      { name: 'Favourites', value: String(s.favourites || 0), inline: true },
      { name: 'Kerjaya', value: (s.primaryOccupations || []).slice(0, 4).join(', ') || 'Staff / Voice Actor', inline: false },
      { name: 'Character Popular', value: chars.slice(0, 1024) },
      { name: 'Karya Popular', value: works.slice(0, 1024) }
    );
  if (s.image?.large) embed.setThumbnail(s.image.large);
  return { embeds: [embed] };
}

async function randomAnime({ genre = null, minScore = 60, status = null } = {}) {
  const variables = { genre: genre || null, score: Math.max(0, Math.min(100, Number(minScore || 0))), status: status || null };
  const data = await gql(`
    query($genre:String,$score:Int,$status:MediaStatus){
      Page(page:1,perPage:50){
        media(type:ANIME,genre:$genre,averageScore_greater:$score,status:$status,sort:POPULARITY_DESC){
          id siteUrl averageScore episodes format status genres season seasonYear
          title{romaji english native}
          coverImage{large}
          description(asHtml:false)
        }
      }
    }`, variables);
  const items = data.Page?.media || [];
  if (!items.length) throw new Error('Tiada anime yang sesuai dengan filter itu.');
  const pool = items.slice(0, Math.min(items.length, 40));
  const m = pool[Math.floor(Math.random() * pool.length)];
  const embed = new EmbedBuilder()
    .setColor(0xFEE75C)
    .setAuthor({ name: '🎲 Anime Random / Gacha' })
    .setTitle(title(m))
    .setURL(m.siteUrl)
    .setDescription(clean(m.description || 'Tiada deskripsi.').slice(0, 1100))
    .addFields(
      { name: 'Score', value: m.averageScore ? `${m.averageScore}/100` : 'N/A', inline: true },
      { name: 'Episode', value: String(m.episodes || 'N/A'), inline: true },
      { name: 'Status', value: String(m.status || 'N/A').replaceAll('_', ' '), inline: true },
      { name: 'Season', value: [m.season, m.seasonYear].filter(Boolean).join(' ') || 'N/A', inline: true },
      { name: 'Genre', value: (m.genres || []).slice(0, 6).join(', ') || 'N/A' }
    );
  if (m.coverImage?.large) embed.setThumbnail(m.coverImage.large);
  return { embeds: [embed] };
}

async function mediaById(id) {
  const data = await gql(`
    query($id:Int!){Media(id:$id,type:ANIME){id siteUrl status episodes averageScore title{romaji english native} coverImage{large} nextAiringEpisode{airingAt episode timeUntilAiring}}}
  `, { id: Number(id) });
  if (!data.Media) throw new Error('Anime ID itu tidak dijumpai.');
  return data.Media;
}

async function addWatch(userId, id, status = 'PLANNING') {
  const m = await mediaById(id);
  return store.addWatch(userId, {
    id: m.id,
    title: title(m),
    url: m.siteUrl,
    cover: m.coverImage?.large || null,
    status,
    mediaStatus: m.status,
    episodes: m.episodes || null
  });
}

function watchlistPayload(userId) {
  const list = store.watchlist(userId);
  const description = list.slice(0, 30).map((m, index) =>
    `**${index + 1}.** [${m.title}](${m.url}) • ${statusLabel(m.status)} • ID \`${m.id}\``
  ).join('\n') || 'Watchlist masih kosong.';
  return { embeds: [new EmbedBuilder().setColor(BLUE).setTitle('📺 Anime Watchlist').setDescription(description.slice(0, 4000)).setFooter({ text: `${list.length} anime disimpan` })] };
}

async function countdown(name) {
  const data = await gql(`
    query($search:String!){Media(search:$search,type:ANIME){id siteUrl status title{romaji english native} coverImage{large} nextAiringEpisode{airingAt episode timeUntilAiring}}}
  `, { search: name });
  const m = data.Media;
  if (!m) throw new Error('Anime tidak dijumpai.');
  const next = m.nextAiringEpisode;
  const embed = new EmbedBuilder().setColor(BLUE).setTitle(`⏳ ${title(m)}`).setURL(m.siteUrl);
  if (m.coverImage?.large) embed.setThumbnail(m.coverImage.large);
  if (!next) {
    embed.setDescription(`Tiada jadual episod seterusnya di AniList.\nStatus: **${String(m.status || 'Unknown').replaceAll('_', ' ')}**`);
  } else {
    embed.setDescription(`Episode **${next.episode}** akan airing <t:${next.airingAt}:R>.`)
      .addFields({ name: 'Waktu', value: `<t:${next.airingAt}:F>`, inline: false });
  }
  return { embeds: [embed] };
}

async function interaction(i) {
  const name = i.commandName;
  if (name === 'character') {
    await i.deferReply();
    await i.editReply(await character(i.options.getString('name', true)));
    return true;
  }
  if (name === 'seiyuu') {
    await i.deferReply();
    await i.editReply(await seiyuu(i.options.getString('name', true)));
    return true;
  }
  if (name === 'animerandom') {
    await i.deferReply();
    await i.editReply(await randomAnime({
      genre: i.options.getString('genre'),
      minScore: i.options.getInteger('min_score') ?? 60,
      status: i.options.getString('status')
    }));
    return true;
  }
  if (name === 'countdown') {
    await i.deferReply();
    await i.editReply(await countdown(i.options.getString('name', true)));
    return true;
  }
  if (name === 'watchlist') {
    const sub = i.options.getSubcommand();
    if (sub === 'add') {
      await i.deferReply({ flags: MessageFlags.Ephemeral });
      const item = await addWatch(i.user.id, i.options.getInteger('id', true), i.options.getString('status') || 'PLANNING');
      await i.editReply(`✅ **${item.title}** ditambah sebagai **${statusLabel(item.status)}**.`);
      return true;
    }
    if (sub === 'remove') {
      const ok = store.removeWatch(i.user.id, i.options.getInteger('id', true));
      await i.reply({ content: ok ? '✅ Anime dibuang dari watchlist.' : '❌ Anime itu tidak ada dalam watchlist.', flags: MessageFlags.Ephemeral });
      return true;
    }
    if (sub === 'status') {
      const item = store.updateWatch(i.user.id, i.options.getInteger('id', true), { status: i.options.getString('status', true) });
      await i.reply({ content: item ? `✅ **${item.title}** → **${statusLabel(item.status)}**.` : '❌ Anime itu tidak ada dalam watchlist.', flags: MessageFlags.Ephemeral });
      return true;
    }
    if (sub === 'list') {
      await i.reply({ ...watchlistPayload(i.user.id), flags: MessageFlags.Ephemeral });
      return true;
    }
  }
  return false;
}

module.exports = { interaction, character, seiyuu, randomAnime, countdown, watchlistPayload, mediaById };
