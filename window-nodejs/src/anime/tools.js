const { EmbedBuilder, MessageFlags } = require('discord.js');
const store = require('../storage/feature-store');
const ui = require('./cards');

const BLUE = 0x4169e1;
const title = ui.title;
const PREFIX = 'anime_tools';
const CHARACTER_FIELDS = `
  id siteUrl favourites name{full native} image{large} description(asHtml:false)
  media(perPage:6,sort:POPULARITY_DESC){nodes{id type siteUrl title{romaji english native}}}
`;
const STAFF_FIELDS = `
  id siteUrl favourites primaryOccupations name{full native} image{large} description(asHtml:false)
  characters(perPage:10,sort:FAVOURITES_DESC){nodes{id siteUrl name{full native}}}
  staffMedia(perPage:6,sort:POPULARITY_DESC){nodes{id type siteUrl title{romaji english native}}}
`;

function statusLabel(value) {
  return ({ PLANNING: 'Plan to Watch', WATCHING: 'Watching', COMPLETED: 'Completed', PAUSED: 'Paused', DROPPED: 'Dropped' })[value] || value || 'Planning';
}

async function loadCharacter(variables, options = {}) {
  const data = await ui.gql(`query($search:String,$id:Int){Character(search:$search,id:$id){${CHARACTER_FIELDS}}}`, variables, options);
  if (!ui.id(data.Character?.id) || (variables.id && data.Character.id !== variables.id)) throw new Error('Watak tidak dijumpai.');
  return ui.remember(`tools:character:${data.Character.id}`, data.Character);
}

async function loadStaff(variables, options = {}) {
  const data = await ui.gql(`query($search:String,$id:Int){Staff(search:$search,id:$id){${STAFF_FIELDS}}}`, variables, options);
  if (!ui.id(data.Staff?.id) || (variables.id && data.Staff.id !== variables.id)) throw new Error('Seiyuu/staff tidak dijumpai.');
  return ui.remember(`tools:seiyuu:${data.Staff.id}`, data.Staff);
}

async function loadAnime(variables, options = {}) {
  const data = await ui.gql(`query($search:String,$id:Int){Media(search:$search,id:$id,type:ANIME){${ui.ANIME_FIELDS}}}`, variables, options);
  if (!ui.id(data.Media?.id) || (variables.id && data.Media.id !== variables.id)) throw new Error('Anime tidak dijumpai.');
  return ui.remember(`tools:anime:${data.Media.id}`, data.Media);
}

function workLinks(items, limit = 3) {
  return (items || []).slice(0, limit).map(media => {
    const url = ui.id(media.id) ? ui.entityUrl(media.type === 'MANGA' ? 'manga' : 'anime', media.id) : ui.https(media.siteUrl);
    const name = ui.safe(title(media), 85);
    return url ? `[${name}](${url})` : name;
  }).join('\n') || 'Tiada data karya.';
}

function characterLinks(items, limit = 8) {
  return (items || []).slice(0, limit).map(character => {
    const name = ui.safe(character.name?.full || character.name?.native || 'Watak', 70);
    const url = ui.entityUrl('character', character.id);
    return url ? `[${name}](${url})` : name;
  }).join('\n') || 'Tiada data watak.';
}

function buttons(kind, id, url) {
  return [ui.linkButton('AniList', url), ui.infoButton(`${PREFIX}:info:${kind}:${id}`)];
}

async function character(name) {
  const c = await loadCharacter({ search: name });
  const url = ui.entityUrl('character', c.id);
  return ui.card({
    author: 'Anime Tools · Watak', heading: c.name?.full || c.name?.native || 'Watak',
    url, image: c.image?.large, description: ui.safe(c.name?.native || 'Watak anime / manga', 160),
    fields: [
      { name: 'Kegemaran', value: ui.number(c.favourites), inline: true },
      { name: 'Karya popular', value: workLinks(c.media?.nodes), inline: false }
    ], buttons: buttons('character', c.id, url)
  });
}

async function seiyuu(name) {
  const s = await loadStaff({ search: name });
  const url = ui.entityUrl('staff', s.id);
  return ui.card({
    author: 'Anime Tools · Seiyuu / Staff', heading: s.name?.full || s.name?.native || 'Seiyuu',
    url, image: s.image?.large, color: 0xe91e63,
    description: ui.safe(s.name?.native || 'Seiyuu / Staff', 160),
    fields: [
      { name: 'Kerjaya', value: ui.safe((s.primaryOccupations || []).slice(0, 3).join(', ') || 'Staff / Voice Actor', 160), inline: true },
      { name: 'Kegemaran', value: ui.number(s.favourites), inline: true },
      { name: 'Watak popular', value: characterLinks(s.characters?.nodes, 3), inline: false }
    ], buttons: buttons('seiyuu', s.id, url)
  });
}

function animeDescription(media) {
  const romaji = media.title?.romaji && media.title.romaji !== title(media) ? `${ui.safe(media.title.romaji, 150)}\n` : '';
  return `${romaji}${ui.label(media.format)} · ${media.episodes || '?'} episod · ${ui.status(media.status)}\n${ui.season(media)}`;
}

async function randomAnime({ genre = null, minScore = 60, status = null } = {}) {
  const score = Number(minScore);
  const variables = { genre: genre || null, score: Number.isFinite(score) ? Math.round(Math.max(0, Math.min(100, score))) : 60, status: status || null };
  const data = await ui.gql(`
    query($genre:String,$score:Int,$status:MediaStatus){
      Page(page:1,perPage:50){
        media(type:ANIME,isAdult:false,genre:$genre,averageScore_greater:$score,status:$status,sort:POPULARITY_DESC){${ui.ANIME_FIELDS}}
      }
    }`, variables);
  const items = (data.Page?.media || []).filter(media => ui.id(media?.id) && !media.isAdult);
  if (!items.length) throw new Error('Tiada anime yang sesuai dengan filter itu.');
  const pool = items.slice(0, 40);
  const m = pool[Math.floor(Math.random() * pool.length)];
  ui.remember(`tools:anime:${m.id}`, m);
  const url = ui.animeUrl(m);
  return ui.card({
    author: 'Anime Tools · Anime Rawak', heading: title(m), url, image: m.coverImage?.large,
    color: 0xdea834, description: animeDescription(m),
    fields: [
      { name: 'Skor AniList', value: m.averageScore > 0 ? `${m.averageScore} / 100` : 'Belum tersedia', inline: true },
      { name: 'Genre', value: ui.safe((m.genres || []).slice(0, 5).join(', ') || 'Belum diketahui', 180), inline: false }
    ], buttons: buttons('anime', m.id, url)
  });
}

async function mediaById(value) {
  const id = ui.id(value);
  if (!id) throw new Error('ID anime tidak sah.');
  return loadAnime({ id });
}

async function countdown(name) {
  const m = await loadAnime({ search: name });
  const next = m.nextAiringEpisode;
  const timestamp = Math.floor(Number(next?.airingAt));
  const upcoming = ui.id(next?.episode) && Number.isSafeInteger(timestamp) && timestamp > Math.floor(Date.now() / 1000);
  const url = ui.animeUrl(m);
  return ui.card({
    author: 'Anime Tools · Countdown', heading: title(m), url, image: m.coverImage?.large,
    description: upcoming
      ? `${animeDescription(m)}\n\n**Episod ${next.episode}** dijadualkan <t:${timestamp}:R>.`
      : `${animeDescription(m)}\n\nTiada jadual episod seterusnya di AniList.`,
    fields: upcoming ? [{ name: 'Waktu tayangan', value: `<t:${timestamp}:F>`, inline: false }] : [],
    buttons: buttons('anime', m.id, url)
  });
}

function detailsModal({ kind, data }, userId) {
  if (kind === 'character') {
    const c = data;
    return ui.modal(PREFIX, userId, 'Maklumat watak', [
      `### ${ui.safe(c.name?.full || c.name?.native || 'Watak', 150)}\n**Nama Jepun** · ${ui.safe(c.name?.native || '—', 120)}`,
      `**Kegemaran** · ${ui.number(c.favourites)}`,
      `**Biografi**\n${ui.safe(c.description || 'Biografi belum tersedia.', 1600)}`,
      `**Anime / Manga popular**\n${workLinks(c.media?.nodes, 6)}`,
      ui.sourceLine('AniList', ui.entityUrl('character', c.id))
    ]);
  }
  if (kind === 'seiyuu') {
    const s = data;
    return ui.modal(PREFIX, userId, 'Maklumat seiyuu / staff', [
      `### ${ui.safe(s.name?.full || s.name?.native || 'Seiyuu', 150)}\n**Nama Jepun** · ${ui.safe(s.name?.native || '—', 120)}`,
      `**Kerjaya** · ${ui.safe((s.primaryOccupations || []).join(', ') || 'Belum diketahui', 160)}\n**Kegemaran** · ${ui.number(s.favourites)}`,
      `**Biografi**\n${ui.safe(s.description || 'Biografi belum tersedia.', 1200)}`,
      `**Watak popular**\n${characterLinks(s.characters?.nodes, 6)}\n\n**Karya popular**\n${workLinks(s.staffMedia?.nodes, 4)}`,
      ui.sourceLine('AniList', ui.entityUrl('staff', s.id))
    ]);
  }
  const m = data;
  const next = m.nextAiringEpisode;
  const timestamp = Math.floor(Number(next?.airingAt));
  const airing = ui.id(next?.episode) && Number.isSafeInteger(timestamp) && timestamp > Math.floor(Date.now() / 1000)
    ? `\n**Episod seterusnya** · ${next.episode}\n**Waktu tayangan** · <t:${timestamp}:F>` : '';
  return ui.modal(PREFIX, userId, 'Maklumat anime', [
    ui.animeTitles(m), ui.animeDetails(m),
    `**Skor AniList** · ${m.averageScore > 0 ? `${m.averageScore} / 100` : 'Belum tersedia'}\n**Pengguna senarai** · ${ui.number(m.popularity)}\n**Kegemaran** · ${ui.number(m.favourites)}${airing}`,
    `**Sinopsis**\n${ui.safe(m.description || 'Sinopsis belum tersedia.', 1500)}`,
    ui.sourceLine('AniList', ui.animeUrl(m))
  ]);
}

async function component(i) {
  return ui.infoInteraction(i, PREFIX, async (customId, signal) => {
    const match = /^anime_tools:info:(character|seiyuu|anime):(\d{1,10})$/.exec(customId);
    if (!match || !ui.id(match[2])) throw new Error('Invalid ID');
    const kind = match[1], id = Number(match[2]);
    let data = ui.recalled(`tools:${kind}:${id}`);
    if (!data) {
      const loader = kind === 'character' ? loadCharacter : kind === 'seiyuu' ? loadStaff : loadAnime;
      data = await loader({ id }, { signal });
    }
    return { kind, data };
  }, detailsModal);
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

module.exports = { interaction, component, character, seiyuu, randomAnime, countdown, watchlistPayload, mediaById };

