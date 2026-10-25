const {
  ActionRowBuilder, ButtonBuilder, ButtonStyle, EmbedBuilder, MessageFlags,
  ModalBuilder, TextDisplayBuilder
} = require('discord.js');

const ANIME_FIELDS = `
  id idMal type siteUrl isAdult format status episodes duration season seasonYear
  averageScore popularity favourites source genres
  title{romaji english native} coverImage{large}
  description(asHtml:false) studios(isMain:true){nodes{name}}
  nextAiringEpisode{airingAt episode timeUntilAiring}
`;
const cache = new Map();
const CACHE_LIMIT = 300;
const CACHE_TTL = 20 * 60_000;

function crop(value, max) {
  const text = String(value ?? '');
  return text.length <= max ? text : text.slice(0, max - 1).replace(/[\uD800-\uDBFF]$/, '').replace(/\\$/, '') + '…';
}

function plain(value = '') {
  return String(value ?? '')
    .replace(/&(#x[0-9a-f]+|#\d+|amp|quot|apos|lt|gt|nbsp|ndash|mdash|hellip);/gi, (entity, key) => {
      if (key.startsWith('#')) {
        const point = key[1].toLowerCase() === 'x' ? parseInt(key.slice(2), 16) : Number(key.slice(1));
        return point > 0 && point <= 0x10ffff && !(point >= 0xd800 && point <= 0xdfff) ? String.fromCodePoint(point) : '';
      }
      return { amp: '&', quot: '"', apos: "'", lt: '<', gt: '>', nbsp: ' ', ndash: '–', mdash: '—', hellip: '…' }[key.toLowerCase()] || entity;
    })
    .replace(/<(script|style)\b[^>]*>[\s\S]*?<\/\1>/gi, '')
    .replace(/<br\s*\/?\s*>|<\/p>/gi, '\n')
    .replace(/<[^>]*>/g, '')
    .replace(/\r/g, '').replace(/\n{3,}/g, '\n\n').trim();
}

function safe(value, max = 180) {
  return crop(plain(value).replace(/@/g, '@\u200b').replace(/([\\`*_{}\[\]()<>#+\-.!|~])/g, '\\$1'), max);
}

function id(value) { const n = Number(value); return Number.isInteger(n) && n > 0 && n <= 2147483647 ? n : null; }
function https(value) {
  try { const url = new URL(value); return url.protocol === 'https:' && !url.username && !url.password ? url.href : null; }
  catch { return null; }
}
function title(media) { return plain(media?.title?.english || media?.title?.romaji || media?.title?.native) || 'Anime'; }
function label(value) {
  const formats = { TV: 'TV', TV_SHORT: 'TV Short', OVA: 'OVA', ONA: 'ONA' };
  return formats[value] || (value ? safe(String(value).replaceAll('_', ' ').toLowerCase().replace(/\b\w/g, c => c.toUpperCase()), 80) : 'Belum diketahui');
}
function status(value) { return ({ FINISHED: 'Tamat', RELEASING: 'Sedang ditayangkan', NOT_YET_RELEASED: 'Belum ditayangkan', CANCELLED: 'Dibatalkan', HIATUS: 'Ditangguhkan' })[value] || label(value); }
function season(media) { return media?.season && media?.seasonYear ? `${label(media.season)} ${media.seasonYear}` : 'Belum diketahui'; }
function number(value) { return typeof value === 'number' && Number.isFinite(value) && value >= 0 ? value.toLocaleString('en-US') : '—'; }
function animeUrl(media) { return id(media?.id) ? `https://anilist.co/anime/${id(media.id)}/` : null; }
function entityUrl(kind, value) { return id(value) ? `https://anilist.co/${kind}/${id(value)}/` : null; }

function remember(key, data) {
  cache.delete(key); cache.set(key, { data, at: Date.now() });
  while (cache.size > CACHE_LIMIT) cache.delete(cache.keys().next().value);
  return data;
}
function recalled(key) {
  const entry = cache.get(key);
  if (entry && Date.now() - entry.at < CACHE_TTL) return entry.data;
  cache.delete(key); return null;
}

async function fetchJson(url, options = {}, timeout = 12000) {
  const signal = options.signal ? AbortSignal.any([options.signal, AbortSignal.timeout(timeout)]) : AbortSignal.timeout(timeout);
  const response = await fetch(url, { ...options, signal });
  const body = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(`Sumber data belum tersedia (${response.status}).`);
  return body;
}

async function gql(query, variables = {}, options = {}) {
  const body = await fetchJson('https://graphql.anilist.co', {
    method: 'POST', signal: options.signal,
    headers: { 'content-type': 'application/json', accept: 'application/json' },
    body: JSON.stringify({ query, variables })
  });
  if (body.errors?.length || !body.data) throw new Error('Maklumat AniList belum dapat dimuatkan.');
  return body.data;
}

function linkButton(label, url) { return new ButtonBuilder().setStyle(ButtonStyle.Link).setLabel(label).setURL(url); }
function infoButton(customId) { return new ButtonBuilder().setStyle(ButtonStyle.Secondary).setEmoji('ℹ️').setCustomId(customId); }

function card({ author, heading, url, image, description, fields = [], buttons = [], color = 0x4169e1, footer = 'Data daripada AniList' }) {
  const embed = new EmbedBuilder().setColor(color).setAuthor({ name: crop(plain(author), 100) })
    .setTitle(crop(plain(heading) || 'Anime Tools', 256)).setFooter({ text: crop(footer, 200) });
  if (https(url)) embed.setURL(url);
  if (https(image)) embed.setThumbnail(image);
  if (description) embed.setDescription(crop(description, 3500));
  if (fields.length) embed.addFields(fields);
  return { embeds: [embed], components: buttons.length ? [new ActionRowBuilder().addComponents(buttons)] : [], allowedMentions: { parse: [] } };
}

function modal(prefix, userId, heading, blocks) {
  const output = new ModalBuilder().setCustomId(`${prefix}:modal:${userId}`).setTitle(crop(heading, 45));
  let remaining = 3900;
  for (const block of blocks.slice(0, 5)) {
    if (remaining <= 0) break;
    const text = crop(block || 'Tiada data.', remaining);
    output.addTextDisplayComponents(new TextDisplayBuilder().setContent(text));
    remaining -= text.length;
  }
  return output;
}

function animeTitles(media) {
  return `### ${safe(title(media), 150)}\n**Romaji** · ${safe(media.title?.romaji || '—', 130)}\n**Jepun** · ${safe(media.title?.native || '—', 130)}`;
}
function animeDetails(media) {
  const studio = (media.studios?.nodes || []).map(item => plain(item.name)).filter(Boolean).join(', ');
  return [
    `**Format** · ${label(media.format)} · **Status** · ${status(media.status)}`,
    `**Episod** · ${media.episodes || 'Belum diketahui'} · **Durasi** · ${media.duration ? `${media.duration} min / episod` : 'Belum diketahui'}`,
    `**Musim** · ${season(media)}`, `**Studio** · ${safe(studio || 'Belum diketahui', 150)}`,
    `**Sumber** · ${label(media.source)}`, `**Genre** · ${safe((media.genres || []).join(', ') || 'Belum diketahui', 180)}`
  ].join('\n');
}
function sourceLine(label, url) { return `-# [${label}](${url})\n-# Hanya kau boleh lihat popup ini.`; }

async function infoInteraction(i, prefix, resolve, render) {
  if (!String(i.customId || '').startsWith(`${prefix}:`)) return false;
  const reply = content => i.reply({ content, flags: MessageFlags.Ephemeral, allowedMentions: { parse: [] } });
  if (!i.inGuild()) { await reply('❌ Gunakan kawalan ini dalam server.'); return true; }
  if (i.isModalSubmit()) {
    const owner = i.customId.slice(`${prefix}:modal:`.length);
    if (!i.customId.startsWith(`${prefix}:modal:`) || !/^\d{17,20}$/.test(owner) || owner !== i.user.id) {
      await reply('❌ Popup ini bukan untuk pengguna ini.'); return true;
    }
    // Submit only closes the read-only modal; no channel message is edited.
    await i.deferUpdate(); return true;
  }
  if (!i.isButton() || i.message?.author?.id !== i.client.user.id) {
    await reply('❌ Kawalan ini bukan daripada kad Kirin.'); return true;
  }
  try {
    const data = await resolve(i.customId, AbortSignal.timeout(1800));
    if (!data) throw new Error('Missing data');
    await i.showModal(render(data, i.user.id));
  } catch {
    if (!i.replied && !i.deferred) await reply('❌ Maklumat belum dapat dimuatkan. Cuba tekan ℹ️ semula sebentar lagi.');
  }
  return true;
}

module.exports = {
  ANIME_FIELDS, crop, plain, safe, id, https, title, label, status, season, number,
  animeUrl, entityUrl, remember, recalled, fetchJson, gql,
  linkButton, infoButton, card, modal, animeTitles, animeDetails, sourceLine, infoInteraction
};
