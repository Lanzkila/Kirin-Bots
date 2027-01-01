const Parser = require('rss-parser');
const { createHash } = require('node:crypto');
const {
  ActionRowBuilder, ButtonBuilder, ButtonStyle, MessageFlags, ContainerBuilder,
  SectionBuilder, TextDisplayBuilder, ThumbnailBuilder, SeparatorBuilder, ModalBuilder, escapeMarkdown
} = require('discord.js');
const db = require('../storage/advanced-store');
const errorLog = require('../core/error-log');
const notificationFeed = require('../storage/notification-feed');
const { parseTikTokProfileUrl, tiktokItems, tiktokLiveItem } = require('./tiktok');

const parser = new Parser();
const COLORS = { youtube: 0xFF0000, twitch: 0x9146FF, github: 0x8B949E, tiktok: 0x111111 };
const LABELS = { youtube: 'YouTube', twitch: 'Twitch', github: 'GitHub', tiktok: 'TikTok' };
const EVENTS = { youtube: 'Video baru', twitch: 'Live bermula', github: 'Release baru', tiktok: 'Video baru' };
const infoCache = new Map();
const INFO_TTL = 48 * 60 * 60_000;
const INFO_LIMIT = 256;
const CATCHUP_WINDOW_MS = 48 * 60 * 60_000;
function wait(ms) { return new Promise(resolve => setTimeout(resolve, ms)); }

function sources(guildId) {
  const g = db.guild(guildId);
  return g.social ||= [];
}

function clean(value = '') {
  return String(value || '').replace(/<[^>]+>/g, ' ').replace(/\s+/g, ' ').trim();
}

function parseLink(input) {
  let url;
  try { url = new URL(input.trim()); } catch { throw new Error('Masukkan link penuh yang bermula dengan https://'); }
  const host = url.hostname.toLowerCase().replace(/^www\./, '');
  const tiktokProfile = parseTikTokProfileUrl(url);
  if (tiktokProfile) return tiktokProfile;
  if (host === 'youtube.com' || host === 'm.youtube.com' || host === 'youtu.be') return { type: 'youtube', url: url.href };
  if (host === 'twitch.tv' || host.endsWith('.twitch.tv')) {
    const login = url.pathname.split('/').filter(Boolean)[0]?.toLowerCase();
    if (!login || ['directory','downloads','jobs','p'].includes(login)) throw new Error('Link profil Twitch tidak sah.');
    return { type: 'twitch', source: login, url: `https://www.twitch.tv/${login}` };
  }
  if (host === 'github.com') {
    const parts = url.pathname.split('/').filter(Boolean);
    if (parts.length < 2) throw new Error('Masukkan link repository GitHub, bukan link profil sahaja.');
    return { type: 'github', source: `${parts[0]}/${parts[1].replace(/\.git$/i,'')}`, url: `https://github.com/${parts[0]}/${parts[1].replace(/\.git$/i,'')}` };
  }
  throw new Error('Link itu bukan YouTube, Twitch, GitHub, atau TikTok.');
}

async function resolveYouTube(url) {
  const parsed = new URL(url);
  const direct = parsed.pathname.match(/^\/channel\/(UC[\w-]+)/)?.[1];
  if (direct) return direct;
  const response = await fetch(url, { headers: { 'user-agent': 'Mozilla/5.0' } });
  if (!response.ok) throw new Error('Channel YouTube tidak dapat dibuka.');
  const html = await response.text();
  const id = html.match(/"channelId":"(UC[\w-]+)"/)?.[1]
    || html.match(/<meta itemprop="channelId" content="(UC[\w-]+)"/)?.[1];
  if (!id) throw new Error('Channel ID YouTube tidak dapat dikesan daripada link itu.');
  return id;
}

async function youtubeItems(channelId) {
  const feed = await parser.parseURL(`https://www.youtube.com/feeds/videos.xml?channel_id=${encodeURIComponent(channelId)}`);
  if (!feed.items?.length) throw new Error('Feed YouTube kosong.');
  return feed.items.map(item => {
    const videoId = item.id?.split(':').pop() || item.link?.match(/[?&]v=([^&]+)/)?.[1];
    return {
      key: item.id || item.guid || item.link,
      title: item.title,
      author: item.author || feed.title,
      link: item.link,
      date: item.pubDate || item.isoDate,
      image: videoId ? `https://i.ytimg.com/vi/${videoId}/hqdefault.jpg` : null
    };
  });
}

async function githubItems(repo) {
  const feed = await parser.parseURL(`https://github.com/${repo}/releases.atom`);
  if (!feed.items?.length) throw new Error('Repository itu belum mempunyai release.');
  return feed.items.map(item => ({
    key: item.id || item.guid || item.link,
    title: item.title,
    author: repo,
    link: item.link,
    date: item.pubDate || item.isoDate,
    description: clean(item.contentSnippet || item.content).slice(0, 700)
  }));
}

let twitchToken = { value: null, until: 0 };
async function twitchLive(login) {
  if (!process.env.TWITCH_CLIENT_ID || !process.env.TWITCH_CLIENT_SECRET) throw new Error('Isi TWITCH_CLIENT_ID dan TWITCH_CLIENT_SECRET dalam .env dahulu.');
  if (!twitchToken.value || Date.now() >= twitchToken.until) {
    const url = new URL('https://id.twitch.tv/oauth2/token');
    url.search = new URLSearchParams({ client_id: process.env.TWITCH_CLIENT_ID, client_secret: process.env.TWITCH_CLIENT_SECRET, grant_type: 'client_credentials' });
    const response = await fetch(url, { method: 'POST' });
    const body = await response.json();
    if (!response.ok) throw new Error(body.message || 'Token Twitch gagal.');
    twitchToken = { value: body.access_token, until: Date.now() + (body.expires_in - 60) * 1000 };
  }
  const response = await fetch(`https://api.twitch.tv/helix/streams?user_login=${encodeURIComponent(login)}`, {
    headers: { 'Client-Id': process.env.TWITCH_CLIENT_ID, Authorization: `Bearer ${twitchToken.value}` }
  });
  if (!response.ok) throw new Error('Twitch API gagal.');
  const live = (await response.json()).data?.[0];
  if (!live) return null;
  return {
    key: live.id,
    title: live.title,
    author: live.user_name,
    link: `https://www.twitch.tv/${login}`,
    date: live.started_at,
    description: `${live.game_name || 'Streaming'} • ${live.viewer_count} penonton`,
    image: live.thumbnail_url?.replace('{width}', '1280').replace('{height}', '720') + `?t=${Date.now()}`
  };
}

async function getTikTokSnapshot(username) {
  const [videoResult, liveResult] = await Promise.allSettled([
    tiktokItems(username),
    tiktokLiveItem(username)
  ]);
  const videos = videoResult.status === 'fulfilled' ? videoResult.value : [];
  const live = liveResult.status === 'fulfilled' ? liveResult.value : null;
  const errors = [];
  if (videoResult.status === 'rejected') errors.push('Video: ' + String(videoResult.reason?.message || videoResult.reason));
  if (liveResult.status === 'rejected') errors.push('LIVE: ' + String(liveResult.reason?.message || liveResult.reason));
  if (videoResult.status === 'rejected' && liveResult.status === 'rejected') {
    throw new Error(errors.join(' | '));
  }
  return { videos, live, errors };
}

async function getItems(source) {
  if (source.type === 'youtube') return youtubeItems(source.source);
  if (source.type === 'tiktok') {
    const snapshot = await getTikTokSnapshot(source.source);
    return [...snapshot.videos, ...(snapshot.live ? [snapshot.live] : [])];
  }
  if (source.type === 'github') return githubItems(source.source);
  const live = await twitchLive(source.source);
  return live ? [live] : [];
}

function itemTime(item) {
  const value = Date.parse(item?.date);
  return Number.isFinite(value) ? value : null;
}

function unseenItems(source, items) {
  if (!items.length || !source.lastKey) return [];
  const cutoff = Date.now() - CATCHUP_WINDOW_MS;
  const position = items.findIndex(item => item.key === source.lastKey);
  const candidates = position >= 0
    ? items.slice(0, position)
    : items.filter(item => {
      const published = itemTime(item);
      return published !== null && (!source.lastSeenAt || published > source.lastSeenAt);
    });

  return candidates
    .filter(item => {
      const published = itemTime(item);
      return published !== null && published >= cutoff;
    })
    .reverse();
}

function crop(value, max) {
  const text = String(value || '');
  return text.length > max ? text.slice(0, max - 1).replace(/[\uD800-\uDBFF]$/, '').replace(/\\$/, '') + '…' : text;
}

function safe(value, max = 500) {
  return crop(escapeMarkdown(clean(value).replace(/@/g, '@\u200b')), max);
}

function webLink(value, type = null) {
  try {
    const url = new URL(String(value || ''));
    if (url.protocol !== 'https:' || url.username || url.password || url.href.length > 2048) return null;
    const host = url.hostname.toLowerCase().replace(/^www\./, '');
    if (type === 'youtube' && !['youtube.com', 'm.youtube.com', 'youtu.be'].includes(host)) return null;
    if (type === 'twitch' && host !== 'twitch.tv' && !host.endsWith('.twitch.tv')) return null;
    if (type === 'github' && host !== 'github.com') return null;
    if (type === 'tiktok' && !['tiktok.com', 'm.tiktok.com'].includes(host)) return null;
    return url.href.replaceAll('(', '%28').replaceAll(')', '%29');
  } catch { return null; }
}

function infoKey(type, link, date, variant = '') {
  const at = Math.floor((Number(date) || 0) / 1000);
  const identity = variant ? `${type}:${link}:${at}:${variant}` : `${type}:${link}:${at}`;
  return createHash('sha256').update(identity).digest('hex').slice(0, 20);
}

function tiktokMessage(source, item, test = false) {
  const kind = item.kind === 'live' ? 'live' : 'video';
  const liveStatus = kind === 'live' ? item.liveStatus : null;
  const link = webLink(item.link, 'tiktok');
  if (!link) throw new Error('Pautan notifikasi TikTok tidak sah.');

  const info = {
    type: 'tiktok',
    link,
    title: crop(clean(item.title) || (kind === 'live' ? 'Status LIVE TikTok' : 'Video baharu'), 250),
    author: crop(clean(item.author || source.source), 180),
    description: crop(clean(item.description), 1900),
    date: itemTime(item),
    recovered: false,
    kind,
    liveStatus
  };
  const liveEvent = kind === 'live' ? (item.liveEvent || 'status') : null;
  info.liveEvent = liveEvent;
  const variant = kind === 'live' ? `live:${liveStatus}:${liveEvent}` : 'video';
  const key = infoKey('tiktok', link, info.date, variant);
  infoCache.delete(key);
  infoCache.set(key, { info, at: Date.now() });
  while (infoCache.size > INFO_LIMIT) infoCache.delete(infoCache.keys().next().value);

  const container = new ContainerBuilder().setAccentColor(kind === 'live' ? 0xFE2C55 : COLORS.tiktok);
  const eventLabel = kind === 'video'
    ? 'VIDEO BAHARU'
    : liveStatus === 'live'
      ? (liveEvent === 'started' ? 'LIVE BERMULA' : 'SEDANG LIVE')
      : liveEvent === 'ended' ? 'LIVE TAMAT' : 'TIDAK LIVE';
  container.addTextDisplayComponents(new TextDisplayBuilder().setContent(
    `-# 🎵 TIKTOK • ${eventLabel}${test ? ' • UJIAN' : ''}`
  ));

  const heading = new TextDisplayBuilder().setContent(
    `### [${safe(info.title, 300)}](${link})\n${safe(info.author, 200)}`
  );
  const image = webLink(item.image);
  if (image) {
    container.addSectionComponents(new SectionBuilder().addTextDisplayComponents(heading)
      .setThumbnailAccessory(new ThumbnailBuilder().setURL(image).setDescription(crop(info.title, 100))));
  } else {
    container.addTextDisplayComponents(heading);
  }

  if (info.description) {
    container.addTextDisplayComponents(new TextDisplayBuilder().setContent(
      `**${kind === 'live' ? 'Status' : 'Caption'}**\n${safe(info.description, 700)}`
    ));
  }

  const dateLabel = kind === 'live' ? 'Mula LIVE' : 'Diterbitkan';
  const published = info.date === null ? 'Tarikh tidak tersedia' : `<t:${Math.floor(info.date / 1000)}:f>`;
  container.addTextDisplayComponents(new TextDisplayBuilder().setContent(`-# ${dateLabel}: ${published}`));
  container.addSeparatorComponents(new SeparatorBuilder());

  const profileUrl = webLink(source.url || `https://www.tiktok.com/@${encodeURIComponent(source.source)}`, 'tiktok');
  const primaryLabel = kind === 'live'
    ? liveStatus === 'live' ? 'Masuk LIVE' : 'Buka Profil'
    : 'Tonton Video';
  const row = new ActionRowBuilder().addComponents(
    new ButtonBuilder().setStyle(ButtonStyle.Link).setLabel(primaryLabel).setURL(link)
  );
  if (profileUrl && profileUrl !== link) {
    row.addComponents(new ButtonBuilder().setStyle(ButtonStyle.Link).setLabel('Profil Creator').setURL(profileUrl));
  }
  row.addComponents(new ButtonBuilder().setStyle(ButtonStyle.Secondary).setEmoji('ℹ️')
    .setCustomId(`social_info:open:tiktok:${key}`));
  container.addActionRowComponents(row);

  const roleId = /^\d{17,20}$/.test(String(source.roleId || '')) ? source.roleId : null;
  const components = roleId ? [new TextDisplayBuilder().setContent(`<@&${roleId}>`).toJSON()] : [];
  components.push(container.toJSON());
  return { flags: MessageFlags.IsComponentsV2, components, allowedMentions: { parse: [], roles: roleId ? [roleId] : [] } };
}

function message(source, item, test = false) {
  const type = source.type;
  if (type === 'tiktok') return tiktokMessage(source, item, test);
  if (!LABELS[type]) throw new Error('Platform sosial tidak disokong.');
  const link = webLink(item.link, type);
  if (!link) throw new Error('Pautan notifikasi sosial tidak sah.');
  const info = {
    type, link, title: crop(clean(item.title) || 'Kemas kini baru', 250),
    author: crop(clean(item.author || source.source), 180),
    description: crop(clean(item.description), 1900), date: itemTime(item), recovered: false
  };
  const key = infoKey(type, link, info.date);
  infoCache.delete(key); infoCache.set(key, { info, at: Date.now() });
  while (infoCache.size > INFO_LIMIT) infoCache.delete(infoCache.keys().next().value);
  const container = new ContainerBuilder().setAccentColor(COLORS[type]);
  const icons = { youtube: '▶️', twitch: '📺', github: '📦', tiktok: '🎵' };
  container.addTextDisplayComponents(new TextDisplayBuilder().setContent(`-# ${icons[type]} ${LABELS[type]} • ${EVENTS[type]}${test ? ' • UJIAN' : ''}`));
  const heading = new TextDisplayBuilder().setContent(`### [${safe(info.title, 300)}](${link})\n${safe(info.author, 200)}`);
  const image = type !== 'github' && webLink(item.image);
  if (image) container.addSectionComponents(new SectionBuilder().addTextDisplayComponents(heading)
    .setThumbnailAccessory(new ThumbnailBuilder().setURL(image).setDescription(crop(info.title, 100))));
  else container.addTextDisplayComponents(heading);
  if (info.description) container.addTextDisplayComponents(new TextDisplayBuilder().setContent(
    `**${type === 'twitch' ? 'Strim' : 'Ringkasan'}**\n${safe(info.description, type === 'twitch' ? 300 : 190)}`
  ));
  const published = info.date === null ? 'Tarikh tidak tersedia' : `<t:${Math.floor(info.date / 1000)}:f>`;
  container.addTextDisplayComponents(new TextDisplayBuilder().setContent(`-# ${type === 'twitch' ? 'Mula strim' : 'Diterbitkan'}: ${published}${type === 'twitch' ? '\n-# Penonton ialah snapshot ketika notifikasi dihantar.' : ''}`));
  container.addSeparatorComponents(new SeparatorBuilder());
  const label = type === 'youtube' ? 'Tonton Video' : type === 'twitch' ? 'Tonton Live' : type === 'tiktok' ? 'Buka TikTok' : 'Buka Release';
  container.addActionRowComponents(new ActionRowBuilder().addComponents(
    new ButtonBuilder().setStyle(ButtonStyle.Link).setLabel(label).setURL(link),
    new ButtonBuilder().setStyle(ButtonStyle.Secondary).setEmoji('ℹ️').setCustomId(`social_info:open:${type}:${key}`)
  ));
  const roleId = /^\d{17,20}$/.test(String(source.roleId || '')) ? source.roleId : null;
  const components = roleId ? [new TextDisplayBuilder().setContent(`<@&${roleId}>`).toJSON()] : [];
  components.push(container.toJSON());
  return { flags: MessageFlags.IsComponentsV2, components, allowedMentions: { parse: [], roles: roleId ? [roleId] : [] } };
}

function readCard(message) {
  const texts = [], buttons = [];
  function walk(value) {
    if (!value || typeof value !== 'object') return;
    if (typeof value.toJSON === 'function') value = value.toJSON();
    if (value.type === 10 && value.content) texts.push(value.content);
    if (value.type === 2) buttons.push(value);
    for (const child of value.components || []) walk(child);
  }
  for (const part of message?.components || []) walk(part);
  return { texts, buttons };
}

function restoreInfo(type, link, texts) {
  const unescape = value => String(value || '').replace(/\\([\\`*_{}\[\]()<>#+\-.!|~])/g, '$1').replace(/@\u200b/g, '@');
  const banner = texts.find(text => text.startsWith('-# 🎵 TIKTOK •')) || '';
  const kind = type === 'tiktok' && (banner.includes('LIVE') || banner.includes('SEDANG LIVE') || banner.includes('TIDAK LIVE')) ? 'live' : (type === 'tiktok' ? 'video' : null);
  const liveStatus = kind !== 'live' ? null : (banner.includes('LIVE BERMULA') || banner.includes('SEDANG LIVE')) ? 'live' : 'offline';
  const liveEvent = kind !== 'live' ? null : banner.includes('LIVE BERMULA') ? 'started' : banner.includes('LIVE TAMAT') ? 'ended' : 'status';
  const heading = texts.find(text => text.startsWith('### [')) || '';
  const title = /^### \[(.*)\]\(https?:\/\/[^\n]+\)\n([^\n]*)/.exec(heading);
  const timestamp = /<t:(\d{1,12}):f>/.exec(texts.join('\n'));
  const description = texts.find(text => /^(\*\*Ringkasan\*\*|\*\*Strim\*\*|\*\*Caption\*\*|\*\*Status\*\*)\n/.test(text)) || '';
  return {
    type, link, title: unescape(title?.[1]) || 'Kemas kini sosial', author: unescape(title?.[2]),
    description: unescape(description.replace(/^\*\*[^\n]+\*\*\n/, '')),
    date: timestamp ? Number(timestamp[1]) * 1000 : null, recovered: true, kind, liveStatus, liveEvent
  };
}

function socialModal(info, userId) {
  const authorLabel = info.type === 'github' ? 'Repository' : info.type === 'twitch' ? 'Streamer' : info.type === 'tiktok' ? 'Creator' : 'Channel';
  const published = info.date === null ? 'Tidak tersedia' : `<t:${Math.floor(info.date / 1000)}:f>`;
  const note = info.type === 'twitch' ? 'Jumlah penonton ialah snapshot. Buka Twitch untuk menyemak sama ada strim masih berlangsung.'
    : info.type === 'github' ? 'Nota perubahan penuh tersedia pada halaman release asal.'
      : info.type === 'tiktok' && info.kind === 'live'
        ? (info.liveStatus === 'live' ? 'Creator sedang bersiaran. Gunakan pautan untuk masuk ke LIVE TikTok.' : 'Siaran LIVE creator telah tamat. Buka profil untuk melihat video terkini.')
        : info.type === 'tiktok' ? 'Buka TikTok untuk menonton video asal.'
          : 'Buka YouTube untuk menonton video asal.';

  return new ModalBuilder().setCustomId(`social_info:close:${userId}`).setTitle(`${LABELS[info.type]} • More Info`)
    .addTextDisplayComponents(
      new TextDisplayBuilder().setContent(`### ${safe(info.title, 350)}\n**${authorLabel}** · ${safe(info.author, 220) || 'Tidak tersedia'}\n**${info.type === 'twitch' || (info.type === 'tiktok' && info.kind === 'live') ? 'Mula LIVE' : 'Diterbitkan'}** · ${published}`),
      new TextDisplayBuilder().setContent(`${info.description ? `**${info.type === 'twitch' ? 'Strim' : info.type === 'tiktok' ? (info.kind === 'live' ? 'Status LIVE' : 'Caption') : 'Ringkasan'}**\n${safe(info.description, 2000)}\n\n` : ''}${note}`),
      new TextDisplayBuilder().setContent(`**Pautan asal**\n[${LABELS[info.type]}](${info.link})`)
    );
}

async function component(i) {
  if (!String(i.customId || '').startsWith('social_info:')) return false;
  const reply = content => i.reply({ content, flags: MessageFlags.Ephemeral, allowedMentions: { parse: [] } });
  const close = /^social_info:close:(\d{17,20})$/.exec(i.customId);
  if (i.isModalSubmit() && close) {
    if (close[1] !== i.user.id) await reply('❌ Paparan ini bukan untuk kau.'); else await i.deferUpdate();
    return true;
  }
  const match = /^social_info:open:(youtube|twitch|github|tiktok):([a-f0-9]{20})$/.exec(i.customId);
  if (!i.isButton() || !match || !i.guildId || i.message?.author?.id !== i.client.user.id) {
    await reply('❌ Kad sosial ini tidak sah.'); return true;
  }
  const { texts, buttons } = readCard(i.message);
  const link = webLink(buttons.find(button => button.style === ButtonStyle.Link)?.url, match[1]);
  const restored = restoreInfo(match[1], link, texts);
  const variant = restored.type === 'tiktok'
    ? (restored.kind === 'live' ? `live:${restored.liveStatus}:${restored.liveEvent}` : 'video')
    : '';
  if (!buttons.some(button => button.custom_id === i.customId) || !link || infoKey(match[1], link, restored.date, variant) !== match[2]) {
    await reply('❌ Maklumat kad ini tidak dapat dibaca.'); return true;
  }
  const cached = infoCache.get(match[2]);
  const info = match[1] !== 'twitch' && cached && Date.now() - cached.at <= INFO_TTL ? cached.info : restored;
  if (!cached || Date.now() - cached.at > INFO_TTL) infoCache.delete(match[2]);
  // Metadata is already on the card: no network call or public edit before opening the popup.
  await i.showModal(socialModal(info, i.user.id));
  return true;
}

async function interaction(i) {
  const list = sources(i.guildId);
  const sub = i.options.getSubcommand();
  const reply = content => i.reply({ content, flags: MessageFlags.Ephemeral });
  if (sub === 'list') {
    const rows = list.map((x, n) => `${n + 1}. **${x.type.toUpperCase()}** — ${x.url} → <#${x.channelId}>${x.roleId ? ` • <@&${x.roleId}>` : ''}`);
    return reply(rows.join('\n').slice(0, 1900) || 'Tiada sumber sosial.');
  }
  const id = sub === 'remove' || sub === 'test' ? i.options.getInteger('id', true) - 1 : -1;
  if (sub === 'remove') {
    if (!list[id]) return reply('❌ ID tidak dijumpai.');
    list.splice(id, 1); db.write();
    return reply('✅ Sumber sosial dibuang.');
  }
  if (sub === 'test') {
    const source = list[id];
    if (!source) return reply('❌ ID tidak dijumpai.');
    await i.deferReply({ flags: MessageFlags.Ephemeral });
    const items = await getItems(source);
    if (!items.length) return i.editReply('ℹ️ Tiada item terkini daripada sumber ini untuk diuji.');
    const channel = i.guild.channels.cache.get(source.channelId);
    if (!channel?.isTextBased()) return i.editReply('❌ Channel tujuan tidak dijumpai.');
    const selected = source.type === 'tiktok'
      ? [items.find(item => item.kind === 'video'), items.find(item => item.kind === 'live')].filter(Boolean)
      : [items[0]];
    for (const item of selected) await channel.send(message(source, { ...item, liveEvent: 'status' }, true));
    return i.editReply(`✅ ${selected.length} panel ujian dihantar.`);
  }
  await i.deferReply({ flags: MessageFlags.Ephemeral });
  const parsed = parseLink(i.options.getString('link', true));
  if (parsed.type === 'youtube') {
    parsed.source = await resolveYouTube(parsed.url);
    parsed.url = `https://www.youtube.com/channel/${parsed.source}`;
  }
  const duplicate = list.some(x => x.type === parsed.type && x.source.toLowerCase() === parsed.source.toLowerCase());
  if (duplicate) return i.editReply('❌ Sumber itu sudah ditambah.');
  const source = { ...parsed, channelId: i.options.getChannel('channel', true).id, roleId: i.options.getRole('role')?.id || null, lastKey: null, lastSeenAt: null, lastCheckedAt: null, lastError: null };
  if (source.type === 'tiktok') {
    const snapshot = await getTikTokSnapshot(source.source);
    const latestVideo = snapshot.videos[0] || null;
    source.lastVideoKey = latestVideo?.key || null;
    source.lastVideoSeenAt = itemTime(latestVideo) || Date.now();
    source.lastKey = source.lastVideoKey;
    source.lastSeenAt = source.lastVideoSeenAt;
    source.lastLiveStatus = snapshot.live?.liveStatus || null;
    source.lastLiveKey = snapshot.live?.key || null;
    source.lastError = snapshot.errors.length ? snapshot.errors.join(' | ').slice(0, 300) : null;
  } else {
    const item = (await getItems(source))[0];
    source.lastKey = item?.key || null;
    source.lastSeenAt = item?.date && Number.isFinite(Date.parse(item.date)) ? Date.parse(item.date) : Date.now();
  }
  list.push(source); db.write();
  return i.editReply(`✅ **${source.type.toUpperCase()}** berjaya ditambah. Kandungan lama direkod tanpa dihantar.`);
}

async function pollTikTokSource(client, guildId, source) {
  const snapshot = await getTikTokSnapshot(source.source);
  const errors = [...snapshot.errors];
  const channel = client.guilds.cache.get(guildId)?.channels.cache.get(source.channelId);
  const canSend = channel?.isTextBased();

  // Migrate the old single video checkpoint without replaying the creator's existing videos.
  if (!source.lastVideoKey && source.lastKey) {
    source.lastVideoKey = source.lastKey;
    source.lastVideoSeenAt = source.lastSeenAt || null;
  }

  if (snapshot.videos.length) {
    const newestVideo = snapshot.videos[0];
    if (!source.lastVideoKey) {
      source.lastVideoKey = newestVideo.key;
      source.lastVideoSeenAt = itemTime(newestVideo) || Date.now();
    } else {
      const cursor = { lastKey: source.lastVideoKey, lastSeenAt: source.lastVideoSeenAt };
      const unseen = unseenItems(cursor, snapshot.videos);
      if (unseen.length && canSend) {
        for (const item of unseen) {
          const delivery = await channel.send(message(source, item));
          try {
            notificationFeed.record({
              platform: 'tiktok', title: item.title,
              body: item.description || item.author || '',
              source: item.author || source.source || source.url,
              url: item.link, imageUrl: item.image, publishedAt: itemTime(item),
              key: item.key, guildId, channelId: source.channelId,
              status: delivery?.queued ? 'queued' : 'sent'
            });
          } catch (feedError) {
            console.error('TikTok video notification history could not be saved:', feedError.message);
          }
          source.lastVideoKey = item.key;
          source.lastVideoSeenAt = itemTime(item) || Date.now();
          source.lastKey = source.lastVideoKey;
          source.lastSeenAt = source.lastVideoSeenAt;
          db.write();
          await wait(750);
        }
      }
      if ((!unseen.length || canSend) && source.lastVideoKey !== newestVideo.key) {
        source.lastVideoKey = newestVideo.key;
        source.lastVideoSeenAt = itemTime(newestVideo) || Date.now();
      }
    }
    source.lastKey = source.lastVideoKey;
    source.lastSeenAt = source.lastVideoSeenAt;
  }

  const live = snapshot.live;
  if (live) {
    if (source.lastLiveStatus === undefined || source.lastLiveStatus === null) {
      // Existing subscriptions start with a baseline; never emit a false "LIVE ended" alert.
      source.lastLiveStatus = live.liveStatus;
      source.lastLiveKey = live.key;
    } else {
      const statusChanged = source.lastLiveStatus !== live.liveStatus;
      const liveSessionChanged = live.liveStatus === 'live' && source.lastLiveStatus === 'live'
        && source.lastLiveKey && source.lastLiveKey !== live.key;
      if ((statusChanged || liveSessionChanged) && canSend) {
        const eventItem = {
          ...live,
          liveEvent: live.liveStatus === 'live' ? 'started' : 'ended',
          title: live.liveStatus === 'live' ? live.title : 'Siaran LIVE telah tamat'
        };
        const delivery = await channel.send(message(source, eventItem));
        try {
          notificationFeed.record({
            platform: 'tiktok', title: eventItem.title,
            body: eventItem.description || eventItem.author || '',
            source: eventItem.author || source.source || source.url,
            url: eventItem.link, imageUrl: eventItem.image, publishedAt: itemTime(eventItem),
            key: eventItem.key, guildId, channelId: source.channelId,
            status: delivery?.queued ? 'queued' : 'sent'
          });
        } catch (feedError) {
          console.error('TikTok LIVE notification history could not be saved:', feedError.message);
        }
        await wait(750);
      }
      if (!statusChanged && !liveSessionChanged || canSend) {
        source.lastLiveStatus = live.liveStatus;
        source.lastLiveKey = live.key;
      }
    }
  }

  source.lastCheckedAt = Date.now();
  source.lastError = errors.length ? errors.join(' | ').slice(0, 300) : null;
  db.write();
  if (errors.length) {
    errorLog.report(guildId, 'TikTok partial feed', new Error(source.lastError), source.source).catch(() => {});
  }
}

let polling = false;
async function poll(client) {
  if (polling) return;
  polling = true;
  try {
    for (const [guildId, g] of Object.entries(db.read().guilds)) {
      for (const source of g.social || []) {
        try {
          if (source.type === 'tiktok') {
            await pollTikTokSource(client, guildId, source);
            continue;
          }
          const items = await getItems(source);
          source.lastCheckedAt = Date.now();
          source.lastError = null;
          db.write();
          if (!items.length) {
            if (source.type === 'twitch') {
              source.lastKey = 'offline';
              source.lastSeenAt = Date.now();
              db.write();
            }
            continue;
          }

          const newest = items[0];
          const newestTime = itemTime(newest);
          let unseen = [];

          if (!source.lastKey) {
            // Sumber baru / data lama tanpa checkpoint: jadikan item semasa sebagai baseline,
            // jangan membanjiri channel dengan sejarah sebelum sumber ditambah.
            source.lastKey = newest.key;
            source.lastSeenAt = newestTime || Date.now();
            db.write();
            continue;
          }

          if (source.type === 'twitch') {
            const cutoff = Date.now() - CATCHUP_WINDOW_MS;
            const started = newestTime;
            if (source.lastKey !== newest.key && started !== null && started >= cutoff && (!source.lastSeenAt || started > source.lastSeenAt)) {
              unseen = [newest];
            }
          } else {
            unseen = unseenItems(source, items);
          }

          if (!unseen.length) {
            // Kalau item yang terlepas sudah lebih 48 jam, gerakkan checkpoint ke item terbaru
            // supaya ia tidak dicuba semula pada poll berikutnya.
            if (source.lastKey !== newest.key) {
              source.lastKey = newest.key;
              source.lastSeenAt = newestTime || Date.now();
              db.write();
            }
            continue;
          }

          const channel = client.guilds.cache.get(guildId)?.channels.cache.get(source.channelId);
          if (!channel?.isTextBased()) continue;

          for (const item of unseen) {
            const delivery = await channel.send(message(source, item));
            try {
              notificationFeed.record({
                platform: source.type, title: item.title,
                body: item.description || item.author || '',
                source: item.author || source.source || source.url,
                url: item.link, imageUrl: item.image, publishedAt: itemTime(item),
                key: item.key, guildId, channelId: source.channelId,
                status: delivery?.queued ? 'queued' : 'sent'
              });
            } catch (feedError) {
              console.error('Social notification history could not be saved:', feedError.message);
            }
            source.lastKey = item.key;
            source.lastSeenAt = itemTime(item) || Date.now();
            db.write();
            await wait(750);
          }
        } catch (error) {
          source.lastCheckedAt = Date.now();
          source.lastError = String(error.message || error).slice(0, 300);
          db.write();
          console.error(`Social ${source.type} ${source.source}:`, error.message);
          errorLog.report(guildId, `Social poll: ${source.type}`, error, source.source).catch(() => {});
        }
      }
    }
  } finally {
    polling = false;
  }
}

module.exports = { interaction, poll, parseLink, message, component };

