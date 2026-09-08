const {
  ActionRowBuilder,
  ButtonBuilder,
  ButtonStyle,
  EmbedBuilder,
  MessageFlags,
  PermissionFlagsBits
} = require('discord.js');
const db = require('./advanced-store');
const errorLog = require('./error-log');

const API = 'https://graphql.anilist.co';
const BLUE = 0x4169E1;
const SEASON_NAMES = {
  WINTER: 'Winter',
  SPRING: 'Spring',
  SUMMER: 'Summer',
  FALL: 'Fall'
};

const LIST_PAGE_SIZE = 10;
const PAGE_BUTTON_TIMEOUT = 5 * 60_000;
const CATCHUP_WINDOW_MS = 48 * 60 * 60_000;
const CATCHUP_WINDOW_SECONDS = CATCHUP_WINDOW_MS / 1000;

function pageRow(prefix, page, totalPages) {
  return new ActionRowBuilder().addComponents(
    new ButtonBuilder()
      .setCustomId(`${prefix}:prev`)
      .setStyle(ButtonStyle.Secondary)
      .setLabel('◀ Prev')
      .setDisabled(page <= 0),
    new ButtonBuilder()
      .setCustomId(`${prefix}:next`)
      .setStyle(ButtonStyle.Secondary)
      .setLabel('Next ▶')
      .setDisabled(page >= totalPages - 1)
  );
}

async function sendPaginated(i, totalPages, renderPage) {
  let page = 0;
  const prefix = `anilist_page:${i.id}`;

  const payload = () => ({
    embeds: [renderPage(page, totalPages)],
    components: totalPages > 1 ? [pageRow(prefix, page, totalPages)] : []
  });

  const message = await i.editReply(payload());
  if (totalPages <= 1 || !message?.createMessageComponentCollector) return message;

  const collector = message.createMessageComponentCollector({
    filter: button => button.customId === `${prefix}:prev` || button.customId === `${prefix}:next`,
    time: PAGE_BUTTON_TIMEOUT
  });

  collector.on('collect', async button => {
    if (button.user.id !== i.user.id) {
      await button.reply({
        content: '❌ Butang halaman ini hanya untuk pengguna yang menjalankan command.',
        flags: MessageFlags.Ephemeral
      }).catch(() => {});
      return;
    }

    if (button.customId.endsWith(':prev')) page = Math.max(0, page - 1);
    if (button.customId.endsWith(':next')) page = Math.min(totalPages - 1, page + 1);
    await button.update(payload()).catch(() => {});
  });

  collector.on('end', async () => {
    const row = pageRow(prefix, page, totalPages);
    for (const component of row.components) component.setDisabled(true);
    await i.editReply({ components: [row] }).catch(() => {});
  });

  return message;
}

function settings(guildId) {
  const g = db.guild(guildId);
  const s = g.anime ||= { channelId: null, roleId: null, subscriptions: [], sent: {} };
  s.subscriptions ||= [];
  s.sent ||= {};
  s.userSubscriptions ||= {};
  s.userSent ||= {};
  return s;
}

async function request(query, variables = {}) {
  const response = await fetch(API, {
    method: 'POST',
    headers: {
      'content-type': 'application/json',
      accept: 'application/json'
    },
    body: JSON.stringify({ query, variables })
  });

  const body = await response.json().catch(() => ({}));
  if (!response.ok || body.errors) {
    throw new Error(body.errors?.[0]?.message || `AniList API gagal (${response.status}).`);
  }
  return body.data;
}

function currentSeason(date = new Date()) {
  const month = date.getUTCMonth() + 1;
  if (month <= 3) return { season: 'WINTER', year: date.getUTCFullYear() };
  if (month <= 6) return { season: 'SPRING', year: date.getUTCFullYear() };
  if (month <= 9) return { season: 'SUMMER', year: date.getUTCFullYear() };
  return { season: 'FALL', year: date.getUTCFullYear() };
}

function selectedSeason(i) {
  const current = currentSeason();
  return {
    season: i.options.getString('season') || current.season,
    year: i.options.getInteger('year') || current.year
  };
}

function title(media) {
  const english = media?.title?.english;
  const romaji = media?.title?.romaji;
  return english && romaji && english !== romaji
    ? `${english} • ${romaji}`
    : english || romaji || `AniList #${media?.id || '?'}`;
}

function shortTitle(media, max = 76) {
  const value = title(media).replace(/\s+/g, ' ').trim();
  return value.length > max ? `${value.slice(0, max - 1)}…` : value;
}

function stripMarkup(value = '') {
  return String(value)
    .replace(/<br\s*\/?\s*>/gi, '\n')
    .replace(/<[^>]+>/g, '')
    .replace(/&amp;/g, '&')
    .replace(/&quot;/g, '"')
    .replace(/&#039;/g, "'")
    .replace(/\n{3,}/g, '\n\n')
    .trim();
}

function fuzzyDate(date) {
  if (!date?.year) return 'Belum diketahui';
  const y = String(date.year);
  const m = date.month ? String(date.month).padStart(2, '0') : '??';
  const d = date.day ? String(date.day).padStart(2, '0') : '??';
  return `${d}/${m}/${y}`;
}

function formatLabel(value) {
  if (!value) return 'Tidak diketahui';
  return String(value).replaceAll('_', ' ').toLowerCase().replace(/\b\w/g, x => x.toUpperCase());
}

function mediaLink(media, label = shortTitle(media)) {
  return media?.siteUrl ? `[${label}](${media.siteUrl})` : label;
}

async function findAnime(id) {
  const query = `
    query($id:Int!){
      Media(id:$id,type:ANIME){
        id idMal type isAdult countryOfOrigin episodes format status siteUrl
        title{romaji english}
        coverImage{large color}
      }
    }
  `;
  return (await request(query, { id })).Media;
}

async function seasonalAnime(season, year) {
  const query = `
    query($season:MediaSeason!,$year:Int!){
      Page(page:1,perPage:50){
        media(
          type:ANIME,
          season:$season,
          seasonYear:$year,
          countryOfOrigin:"JP",
          isAdult:false,
          sort:[POPULARITY_DESC,SCORE_DESC]
        ){
          id idMal format status episodes averageScore popularity siteUrl
          title{romaji english}
          coverImage{large color}
          nextAiringEpisode{airingAt episode}
        }
      }
    }
  `;
  return (await request(query, { season, year })).Page.media || [];
}

async function seasonSchedule(season, year) {
  const query = `
    query($season:MediaSeason!,$year:Int!){
      Page(page:1,perPage:50){
        media(
          type:ANIME,
          season:$season,
          seasonYear:$year,
          countryOfOrigin:"JP",
          isAdult:false,
          sort:[POPULARITY_DESC,SCORE_DESC]
        ){
          id siteUrl format status
          title{romaji english}
          startDate{year month day}
          nextAiringEpisode{airingAt episode}
          airingSchedule(page:1,perPage:1){nodes{airingAt episode}}
        }
      }
    }
  `;
  return (await request(query, { season, year })).Page.media || [];
}

async function findStudio(name) {
  const query = `
    query($name:String!){
      Studio(search:$name){
        id name isAnimationStudio siteUrl favourites
        media(page:1,perPage:25,sort:POPULARITY_DESC,isMain:true){
          nodes{
            id type isAdult format status season seasonYear siteUrl
            title{romaji english}
          }
        }
      }
    }
  `;
  return (await request(query, { name })).Studio;
}

async function findManga(name) {
  const query = `
    query($name:String!){
      Media(search:$name,type:MANGA,isAdult:false){
        id idMal type format status chapters volumes averageScore popularity siteUrl
        title{romaji english native}
        description(asHtml:false)
        genres
        startDate{year month day}
        endDate{year month day}
        coverImage{large color}
      }
    }
  `;
  return (await request(query, { name })).Media;
}

async function findStaff(name) {
  const query = `
    query($name:String!){
      Staff(search:$name){
        id siteUrl languageV2 primaryOccupations description
        name{full native}
        image{large}
        staffMedia(page:1,perPage:10,sort:POPULARITY_DESC){
          nodes{id type isAdult siteUrl title{romaji english}}
        }
      }
    }
  `;
  return (await request(query, { name })).Staff;
}

async function trending(type) {
  const query = `
    query($type:MediaType!){
      Page(page:1,perPage:15){
        media(type:$type,isAdult:false,sort:TRENDING_DESC){
          id type format status episodes chapters averageScore popularity trending siteUrl
          title{romaji english}
        }
      }
    }
  `;
  return (await request(query, { type })).Page.media || [];
}

async function recentSchedules() {
  const now = Math.floor(Date.now() / 1000);
  const from = now - CATCHUP_WINDOW_SECONDS;
  const to = now + 60;
  const query = `
    query($page:Int!,$from:Int!,$to:Int!){
      Page(page:$page,perPage:50){
        pageInfo{hasNextPage}
        airingSchedules(airingAt_greater:$from,airingAt_lesser:$to,sort:TIME){
          id airingAt episode
          media{
            id idMal isAdult countryOfOrigin episodes siteUrl
            title{romaji english}
            coverImage{large color}
          }
        }
      }
    }
  `;

  const schedules = [];
  for (let page = 1; page <= 5; page++) {
    const data = await request(query, { page, from, to });
    schedules.push(...(data.Page.airingSchedules || []));
    if (!data.Page.pageInfo?.hasNextPage) break;
  }

  return schedules.filter(schedule => (
    schedule.airingAt <= now + 30
    && schedule.airingAt >= now - CATCHUP_WINDOW_SECONDS
    && !schedule.media.isAdult
    && schedule.media.countryOfOrigin === 'JP'
  ));
}

function airingCard(schedule, test = false) {
  const media = schedule.media;
  const embed = new EmbedBuilder()
    .setColor(media.coverImage?.color || BLUE)
    .setAuthor({ name: test ? 'AniList Airing Notification • TEST' : 'AniList Airing Notification' })
    .setTitle(title(media).slice(0, 256))
    .setURL(media.siteUrl)
    .setDescription(`Episode **${schedule.episode}** sudah tersedia!`)
    .addFields(
      { name: 'Episod', value: String(schedule.episode), inline: true },
      { name: 'Jumlah Episod', value: media.episodes ? String(media.episodes) : 'Belum diketahui', inline: true },
      { name: 'Waktu Airing', value: `<t:${schedule.airingAt}:R>`, inline: true }
    )
    .setFooter({ text: 'Data provided by AniList' })
    .setTimestamp(schedule.airingAt * 1000);

  if (media.coverImage?.large) embed.setImage(media.coverImage.large);

  const buttons = [
    new ButtonBuilder().setStyle(ButtonStyle.Link).setLabel('AniList').setURL(media.siteUrl)
  ];
  if (media.idMal) {
    buttons.push(
      new ButtonBuilder()
        .setStyle(ButtonStyle.Link)
        .setLabel('MyAnimeList')
        .setURL(`https://myanimelist.net/anime/${media.idMal}`)
    );
  }

  return {
    embeds: [embed],
    components: [new ActionRowBuilder().addComponents(buttons)]
  };
}

function seasonalEmbed(items, season, year, page = 0, totalPages = 1) {
  const start = page * LIST_PAGE_SIZE;
  const visible = items.slice(start, start + LIST_PAGE_SIZE);
  const lines = visible.map((media, index) => {
    const score = media.averageScore ? `${media.averageScore}%` : '—';
    const next = media.nextAiringEpisode
      ? ` • Ep ${media.nextAiringEpisode.episode} <t:${media.nextAiringEpisode.airingAt}:R>`
      : '';
    return `**${start + index + 1}.** ${mediaLink(media)}\n${formatLabel(media.format)} • Score ${score}${next}`;
  });

  const embed = new EmbedBuilder()
    .setColor(visible[0]?.coverImage?.color || items[0]?.coverImage?.color || BLUE)
    .setTitle(`🌸 ${SEASON_NAMES[season]} ${year} • AniList Seasonal`)
    .setDescription(lines.join('\n\n').slice(0, 4096) || 'Tiada anime dijumpai untuk season ini.')
    .setFooter({ text: `Disusun mengikut populariti • Halaman ${page + 1}/${totalPages} • Data provided by AniList` });

  if (visible[0]?.coverImage?.large || items[0]?.coverImage?.large) {
    embed.setThumbnail(visible[0]?.coverImage?.large || items[0].coverImage.large);
  }
  return embed;
}

function scheduleEntries(items) {
  const entries = [];
  const withoutTime = [];

  for (const media of items) {
    const schedule = media.nextAiringEpisode || media.airingSchedule?.nodes?.[0];
    if (!schedule?.airingAt) {
      withoutTime.push({ media, schedule: null });
      continue;
    }
    entries.push({ media, schedule });
  }

  entries.sort((a, b) => a.schedule.airingAt - b.schedule.airingAt);
  return [...entries, ...withoutTime];
}

function scheduleEmbed(items, season, year, page = 0, totalPages = 1) {
  const entries = scheduleEntries(items);
  const start = page * LIST_PAGE_SIZE;
  const visible = entries.slice(start, start + LIST_PAGE_SIZE);

  const lines = visible.map(({ media, schedule }) => {
    if (!schedule?.airingAt) return `• ${mediaLink(media)} — jadual belum tersedia`;
    const day = new Intl.DateTimeFormat('ms-MY', {
      weekday: 'long',
      timeZone: 'Asia/Kuala_Lumpur'
    }).format(new Date(schedule.airingAt * 1000));
    return `**${day}** • <t:${schedule.airingAt}:t> • ${mediaLink(media)}${schedule.episode ? ` • Ep ${schedule.episode}` : ''}`;
  });

  return new EmbedBuilder()
    .setColor(BLUE)
    .setTitle(`📅 Jadual ${SEASON_NAMES[season]} ${year}`)
    .setDescription(
      `${lines.join('\n\n') || 'Tiada jadual dijumpai untuk season ini.'}\n\n` +
      '_Waktu `<t:...>` dipaparkan mengikut timezone Discord pengguna; nama hari menggunakan waktu Malaysia (UTC+8)._' 
    )
    .setFooter({ text: `Halaman ${page + 1}/${totalPages} • Jadual AniList • data masa hadapan mungkin berubah` });
}

function mangaEmbed(media) {
  const description = stripMarkup(media.description).slice(0, 1200) || 'Tiada sinopsis.';
  const embed = new EmbedBuilder()
    .setColor(media.coverImage?.color || BLUE)
    .setTitle(title(media).slice(0, 256))
    .setURL(media.siteUrl)
    .setDescription(description)
    .addFields(
      { name: 'Format', value: formatLabel(media.format), inline: true },
      { name: 'Status', value: formatLabel(media.status), inline: true },
      { name: 'Score', value: media.averageScore ? `${media.averageScore}%` : '—', inline: true },
      { name: 'Chapter', value: media.chapters ? String(media.chapters) : '—', inline: true },
      { name: 'Volume', value: media.volumes ? String(media.volumes) : '—', inline: true },
      { name: 'Tarikh', value: `${fuzzyDate(media.startDate)} → ${fuzzyDate(media.endDate)}`, inline: false }
    )
    .setFooter({ text: `AniList ID ${media.id}${media.idMal ? ` • MAL ID ${media.idMal}` : ''}` });

  if (media.genres?.length) embed.addFields({ name: 'Genre', value: media.genres.slice(0, 8).join(' • ') });
  if (media.coverImage?.large) embed.setThumbnail(media.coverImage.large);
  return embed;
}

function staffEmbed(staff) {
  const works = (staff.staffMedia?.nodes || [])
    .filter(media => !media.isAdult)
    .slice(0, 8)
    .map(media => `• ${mediaLink(media)}`)
    .join('\n');

  const embed = new EmbedBuilder()
    .setColor(BLUE)
    .setTitle(staff.name?.full || `Staff #${staff.id}`)
    .setURL(staff.siteUrl)
    .setDescription(stripMarkup(staff.description).slice(0, 1000) || 'Tiada biografi ringkas.')
    .addFields(
      { name: 'Nama Native', value: staff.name?.native || '—', inline: true },
      { name: 'Bahasa', value: staff.languageV2 || '—', inline: true },
      { name: 'Pekerjaan', value: staff.primaryOccupations?.slice(0, 5).join(', ') || '—', inline: false },
      { name: 'Karya Popular', value: works || 'Tiada data karya.' }
    )
    .setFooter({ text: `AniList Staff ID ${staff.id}` });

  if (staff.image?.large) embed.setThumbnail(staff.image.large);
  return embed;
}

function trendingEmbed(items, type, page = 0, totalPages = 1) {
  const start = page * LIST_PAGE_SIZE;
  const visible = items.slice(start, start + LIST_PAGE_SIZE);
  const lines = visible.map((media, index) => {
    const count = type === 'ANIME'
      ? (media.episodes ? `${media.episodes} ep` : formatLabel(media.format))
      : (media.chapters ? `${media.chapters} ch` : formatLabel(media.format));
    const score = media.averageScore ? ` • ${media.averageScore}%` : '';
    return `**${start + index + 1}.** ${mediaLink(media)}\n${count}${score} • Trending ${media.trending || 0}`;
  });

  return new EmbedBuilder()
    .setColor(BLUE)
    .setTitle(`🔥 AniList Trending • ${type === 'ANIME' ? 'Anime' : 'Manga'}`)
    .setDescription(lines.join('\n\n').slice(0, 4096) || 'Tiada data trending.')
    .setFooter({ text: `Halaman ${page + 1}/${totalPages} • Data provided by AniList` });
}

function studioEmbed(studio, works, page = 0, totalPages = 1) {
  const start = page * LIST_PAGE_SIZE;
  const visible = works.slice(start, start + LIST_PAGE_SIZE);
  const rows = visible.map(media => (
    `• ${mediaLink(media)}${media.season && media.seasonYear ? ` — ${SEASON_NAMES[media.season]} ${media.seasonYear}` : ''}`
  )).join('\n');

  return new EmbedBuilder()
    .setColor(BLUE)
    .setTitle(`🏢 ${studio.name}`)
    .setURL(studio.siteUrl)
    .setDescription(studio.isAnimationStudio ? 'Animation Studio' : 'Production Company')
    .addFields(
      { name: 'AniList Studio ID', value: String(studio.id), inline: true },
      { name: 'Favourites', value: String(studio.favourites || 0), inline: true },
      { name: 'Anime Popular', value: rows || 'Tiada anime dijumpai.' }
    )
    .setFooter({ text: `Halaman ${page + 1}/${totalPages} • Data provided by AniList` });
}

async function interaction(i) {
  const s = settings(i.guildId);
  const sub = i.options.getSubcommand();
  const reply = content => i.reply({ content, flags: MessageFlags.Ephemeral });
  const adminSubs = new Set(['setchannel','removechannel','setrole','removerole','add','remove','list','clear','test']);
  if (adminSubs.has(sub) && !i.memberPermissions?.has(PermissionFlagsBits.ManageGuild)) {
    return reply('❌ Subcommand ini memerlukan permission Manage Server.');
  }

  if (sub === 'setchannel') {
    s.channelId = i.options.getChannel('channel', true).id;
    db.write();
    return reply('✅ Channel notifikasi anime disimpan. Jika langganan kosong, semua anime Jepun bukan kandungan dewasa akan dihantar.');
  }

  if (sub === 'removechannel') {
    s.channelId = null;
    db.write();
    return reply('✅ Notifikasi anime dimatikan.');
  }

  if (sub === 'setrole') {
    s.roleId = i.options.getRole('role', true).id;
    db.write();
    return reply('✅ Role ping disimpan.');
  }

  if (sub === 'removerole') {
    s.roleId = null;
    db.write();
    return reply('✅ Role ping dibuang.');
  }

  if (sub === 'clear') {
    s.subscriptions = [];
    db.write();
    return reply('✅ Langganan dikosongkan. Bot kembali ke mod semua anime.');
  }

  if (sub === 'list') {
    const list = s.subscriptions
      .map((item, index) => `${index + 1}. **${item.title}** — AniList \`${item.id}\``)
      .join('\n');
    return reply(
      `**Channel:** ${s.channelId ? `<#${s.channelId}>` : 'belum ditetapkan'}\n`
      + `**Role:** ${s.roleId ? `<@&${s.roleId}>` : 'tiada'}\n`
      + `**Mod:** ${s.subscriptions.length ? 'anime terpilih' : 'semua anime'}\n\n`
      + (list || 'Tiada langganan khusus.')
    );
  }

  if (sub === 'test') {
    if (!s.channelId) return reply('❌ Tetapkan channel dahulu dengan `/anilist setchannel`.');
    const channel = i.guild.channels.cache.get(s.channelId);
    if (!channel?.isTextBased()) return reply('❌ Channel tersimpan tidak dijumpai. Tetapkan semula.');
    const media = s.subscriptions[0] ? await findAnime(s.subscriptions[0].id) : await findAnime(21);
    await channel.send({
      content: s.roleId ? `<@&${s.roleId}>` : undefined,
      ...airingCard({ airingAt: Math.floor(Date.now() / 1000), episode: 1, media }, true)
    });
    return reply('✅ Kad ujian dihantar.');
  }

  if (sub === 'mylist') {
    const list = s.userSubscriptions[i.user.id] || [];
    const text = list.map((item, index) => `${index + 1}. **${item.title}** — AniList \`${item.id}\` • <#${item.channelId}>`).join('\n');
    return reply(text ? `🌸 **Reminder anime kamu:**\n${text}` : 'Belum ada reminder anime per-user. Gunakan `/anilist follow`.');
  }

  if (sub === 'follow' || sub === 'unfollow') {
    const id = i.options.getInteger('id', true);
    const list = s.userSubscriptions[i.user.id] ||= [];
    if (sub === 'unfollow') {
      const before = list.length;
      s.userSubscriptions[i.user.id] = list.filter(item => item.id !== id);
      if (before === s.userSubscriptions[i.user.id].length) return reply('❌ Anime itu tiada dalam reminder kamu.');
      db.write();
      return reply('✅ Reminder anime per-user dibuang.');
    }

    await i.deferReply({ flags: MessageFlags.Ephemeral });
    const media = await findAnime(id);
    if (!media || media.type !== 'ANIME') return i.editReply('❌ ID itu bukan anime.');
    if (media.isAdult || media.countryOfOrigin !== 'JP') return i.editReply('❌ Reminder ini hanya menyokong anime Jepun bukan kandungan dewasa.');
    if (list.some(item => item.id === id)) return i.editReply('❌ Anime itu sudah ada dalam reminder kamu.');
    list.push({ id: media.id, title: title(media), channelId: i.channelId, addedAt: Date.now() });
    db.write();
    return i.editReply(`✅ Reminder per-user untuk **${title(media)}** disimpan di <#${i.channelId}>.`);
  }

  if (sub === 'seasonal') {
    await i.deferReply();
    const { season, year } = selectedSeason(i);
    const items = await seasonalAnime(season, year);
    const totalPages = Math.max(1, Math.ceil(items.length / LIST_PAGE_SIZE));
    return sendPaginated(i, totalPages, (page, pages) => seasonalEmbed(items, season, year, page, pages));
  }

  if (sub === 'schedule') {
    await i.deferReply();
    const { season, year } = selectedSeason(i);
    const items = await seasonSchedule(season, year);
    const entries = scheduleEntries(items);
    const totalPages = Math.max(1, Math.ceil(entries.length / LIST_PAGE_SIZE));
    return sendPaginated(i, totalPages, (page, pages) => scheduleEmbed(items, season, year, page, pages));
  }

  if (sub === 'studio') {
    await i.deferReply();
    const studio = await findStudio(i.options.getString('name', true));
    if (!studio) return i.editReply('❌ Studio tidak dijumpai.');

    const works = (studio.media?.nodes || [])
      .filter(media => media.type === 'ANIME' && !media.isAdult);
    const totalPages = Math.max(1, Math.ceil(works.length / LIST_PAGE_SIZE));
    return sendPaginated(i, totalPages, (page, pages) => studioEmbed(studio, works, page, pages));
  }

  if (sub === 'manga') {
    await i.deferReply();
    const media = await findManga(i.options.getString('name', true));
    if (!media) return i.editReply('❌ Manga tidak dijumpai.');
    return i.editReply({ embeds: [mangaEmbed(media)] });
  }

  if (sub === 'staff') {
    await i.deferReply();
    const staff = await findStaff(i.options.getString('name', true));
    if (!staff) return i.editReply('❌ Staff/seiyuu tidak dijumpai.');
    return i.editReply({ embeds: [staffEmbed(staff)] });
  }

  if (sub === 'trending') {
    await i.deferReply();
    const type = i.options.getString('type') || 'ANIME';
    const items = await trending(type);
    const totalPages = Math.max(1, Math.ceil(items.length / LIST_PAGE_SIZE));
    return sendPaginated(i, totalPages, (page, pages) => trendingEmbed(items, type, page, pages));
  }

  const id = i.options.getInteger('id', true);

  if (sub === 'remove') {
    const before = s.subscriptions.length;
    s.subscriptions = s.subscriptions.filter(item => item.id !== id);
    if (s.subscriptions.length === before) return reply('❌ ID itu tiada dalam langganan.');
    db.write();
    return reply('✅ Anime dibuang daripada langganan.');
  }

  if (sub !== 'add') return reply('❌ Subcommand AniList tidak dikenali.');

  await i.deferReply({ flags: MessageFlags.Ephemeral });
  const media = await findAnime(id);
  if (!media || media.type !== 'ANIME') return i.editReply('❌ ID itu bukan anime.');
  if (media.isAdult) return i.editReply('❌ Anime kandungan dewasa tidak disokong.');
  if (media.countryOfOrigin !== 'JP') return i.editReply('❌ Hanya anime dari Jepun disokong untuk notifikasi ini.');
  if (s.subscriptions.some(item => item.id === id)) return i.editReply('❌ Anime itu sudah dilanggan.');

  s.subscriptions.push({
    id: media.id,
    title: title(media),
    addedBy: i.user.id,
    addedAt: Date.now()
  });
  db.write();
  return i.editReply(`✅ **${title(media)}** ditambah ke langganan.`);
}

let polling = false;
async function poll(client) {
  if (polling) return;
  polling = true;

  try {
    const guilds = Object.entries(db.read().guilds).filter(([, guild]) => {
      const anime = guild.anime;
      if (!anime) return false;
      return Boolean(anime.channelId || Object.values(anime.userSubscriptions || {}).some(list => list?.length));
    });
    if (!guilds.length) return;

    const schedules = await recentSchedules();
    for (const [guildId] of guilds) {
      const s = settings(guildId);
      const guild = client.guilds.cache.get(guildId);
      const channel = s.channelId ? guild?.channels.cache.get(s.channelId) : null;

      if (channel?.isTextBased()) {
        const wanted = new Set(s.subscriptions.map(item => item.id));
        for (const schedule of schedules) {
          if (wanted.size && !wanted.has(schedule.media.id)) continue;
          if (s.sent[schedule.id]) continue;

          await channel.send({
            content: s.roleId ? `<@&${s.roleId}>` : undefined,
            ...airingCard(schedule)
          });

          s.sent[schedule.id] = Date.now();
          if (schedule.media.episodes && schedule.episode >= schedule.media.episodes) {
            s.subscriptions = s.subscriptions.filter(item => item.id !== schedule.media.id);
          }
          db.write();
        }
      }

      for (const [userId, list] of Object.entries(s.userSubscriptions || {})) {
        if (!Array.isArray(list) || !list.length) continue;
        const wanted = new Map(list.map(item => [item.id, item]));
        for (const schedule of schedules) {
          const sub = wanted.get(schedule.media.id);
          if (!sub) continue;
          const sentKey = `${userId}:${schedule.id}`;
          if (s.userSent[sentKey]) continue;
          const userChannel = guild?.channels.cache.get(sub.channelId);
          if (!userChannel?.isTextBased()) continue;

          await userChannel.send({ content: `<@${userId}>`, ...airingCard(schedule) });
          s.userSent[sentKey] = Date.now();
          if (schedule.media.episodes && schedule.episode >= schedule.media.episodes) {
            s.userSubscriptions[userId] = list.filter(item => item.id !== schedule.media.id);
          }
          db.write();
        }
      }

      const cutoff = Date.now() - 45 * 24 * 60 * 60_000;
      for (const [id, time] of Object.entries(s.sent)) {
        if (time < cutoff) delete s.sent[id];
      }
      for (const [id, time] of Object.entries(s.userSent)) {
        if (time < cutoff) delete s.userSent[id];
      }
      db.write();
    }
  } catch (error) {
    console.error('AniList notification:', error.message);
    for (const guildId of Object.keys(db.read().guilds)) errorLog.report(guildId, 'AniList notification poll', error).catch(() => {});
  } finally {
    polling = false;
  }
}

module.exports = {
  interaction,
  poll,
  card: airingCard,
  currentSeason,
  seasonalEmbed,
  scheduleEmbed
};
