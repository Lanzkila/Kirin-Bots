const {
  ActionRowBuilder, ButtonBuilder, ButtonStyle, ContainerBuilder, MessageFlags,
  ModalBuilder, SectionBuilder, SeparatorBuilder, SeparatorSpacingSize,
  TextDisplayBuilder, ThumbnailBuilder
} = require('discord.js');

const PREFIX = 'anilist_feed:';
const INFO_FIELDS = `
  id idMal type isAdult countryOfOrigin episodes duration format status siteUrl
  title{romaji english native}
  coverImage{large color}
  description(asHtml:false) season seasonYear source genres
  studios(isMain:true){nodes{name}}
`;

function trim(value, max) {
  const text = String(value);
  if (text.length <= max) return text;
  return text.slice(0, max - 1).replace(/[\uD800-\uDBFF]$/, '').replace(/\\$/, '') + '…';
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
    .replace(/\r/g, '')
    .replace(/\n{3,}/g, '\n\n')
    .trim();
}

function safe(value, max = 180) {
  return trim(plain(value).replace(/@/g, '@\u200b').replace(/([\\`*_{}\[\]()<>#+\-.!|~])/g, '\\$1'), max);
}

function name(media) {
  return plain(media?.title?.english || media?.title?.romaji || media?.title?.native) || `AniList #${media?.id || '?'}`;
}

function finalEpisode(schedule) {
  return Number(schedule.media?.episodes) > 0 && Number(schedule.episode) >= Number(schedule.media.episodes);
}

function animeUrl(media) { return `https://anilist.co/anime/${Number(media.id)}/`; }
function text(content) { return new TextDisplayBuilder().setContent(content); }

function coverUrl(media) {
  try {
    const url = new URL(media.coverImage?.large);
    return url.protocol === 'https:' && !url.username && !url.password ? url.href : null;
  } catch { return null; }
}

function feedCard(schedule, test = false, context = {}) {
  const media = schedule.media;
  const final = finalEpisode(schedule);
  const personal = /^\d{17,20}$/.test(context.userId || '');
  const roleId = /^\d{17,20}$/.test(context.roleId || '') ? context.roleId : null;
  const allowedMentions = { parse: [], users: [], roles: [] };
  const components = [];
  if (personal) {
    components.push(text(`<@${context.userId}>`));
    allowedMentions.users.push(context.userId);
  } else if (roleId) {
    components.push(text(`<@&${roleId}>`));
    allowedMentions.roles.push(roleId);
  }

  const container = new ContainerBuilder().setAccentColor(final ? 0x57a477 : 0x4169e1);
  const event = final ? 'Episod akhir' : personal ? 'Reminder kau' : 'Episod baru';
  container.addTextDisplayComponents(text(`**AniList Feed** · ${event}${test ? ' · TEST' : ''}`));
  const romaji = media.title?.romaji && media.title.romaji !== name(media) ? `\n-# ${safe(media.title.romaji, 150)}` : '';
  const heading = text(`### ${safe(name(media), 160)}${romaji}`);
  const episode = String(Math.max(1, Number(schedule.episode) || 1)).padStart(2, '0');
  const total = Number(media.episodes) > 0 ? media.episodes : '?';
  const summary = final ? 'Episod akhir telah ditayangkan.' : personal ? 'Episod baharu untuk anime yang kau ikuti.' : 'Episod baharu telah ditayangkan.';
  const detail = text(`**Episod ${episode} / ${total}**\n${summary}`);
  const cover = coverUrl(media);
  if (cover) {
    container.addSectionComponents(new SectionBuilder().addTextDisplayComponents(heading, detail)
      .setThumbnailAccessory(new ThumbnailBuilder().setURL(cover).setDescription(trim(name(media), 160))));
  } else container.addTextDisplayComponents(heading, detail);

  const timestamp = Math.floor(Number(schedule.airingAt));
  container.addTextDisplayComponents(text(`-# Waktu tayangan\n${timestamp > 0 && Number.isSafeInteger(timestamp) ? `<t:${timestamp}:F>` : 'Belum diketahui'}`));
  container.addSeparatorComponents(new SeparatorBuilder().setDivider(true).setSpacing(SeparatorSpacingSize.Small));
  const buttons = [new ButtonBuilder().setStyle(ButtonStyle.Link).setLabel('AniList').setURL(animeUrl(media))];
  if (Number.isInteger(media.idMal) && media.idMal > 0) {
    buttons.push(new ButtonBuilder().setStyle(ButtonStyle.Link).setLabel('MAL').setURL(`https://myanimelist.net/anime/${media.idMal}`));
  }
  if (!final) {
    buttons.push(new ButtonBuilder().setStyle(ButtonStyle.Primary).setEmoji('🔔').setLabel('Ikuti').setCustomId(`${PREFIX}follow:${media.id}`));
  }
  buttons.push(new ButtonBuilder().setStyle(ButtonStyle.Secondary).setEmoji('ℹ️').setCustomId(`${PREFIX}info:${media.id}`));
  container.addActionRowComponents(new ActionRowBuilder().addComponents(buttons));
  container.addTextDisplayComponents(text(`-# Data daripada AniList · ${personal ? 'Reminder peribadi' : 'Notifikasi server'}`));
  components.push(container);
  return { flags: MessageFlags.IsComponentsV2, components, allowedMentions };
}

function label(value) {
  return value ? safe(String(value).replaceAll('_', ' ').toLowerCase().replace(/\b\w/g, letter => letter.toUpperCase()), 80) : 'Belum diketahui';
}

function infoModal(media, userId) {
  const status = { FINISHED: 'Tamat', RELEASING: 'Sedang ditayangkan', NOT_YET_RELEASED: 'Belum ditayangkan', CANCELLED: 'Dibatalkan', HIATUS: 'Ditangguhkan' };
  const seasons = { WINTER: 'Musim sejuk', SPRING: 'Musim bunga', SUMMER: 'Musim panas', FALL: 'Musim luruh' };
  const titles = `### ${safe(name(media), 160)}\n**Romaji** · ${safe(media.title?.romaji || '—', 160)}\n**Jepun** · ${safe(media.title?.native || '—', 160)}`;
  const studios = (media.studios?.nodes || []).map(studio => plain(studio.name)).filter(Boolean).join(', ');
  const genres = (media.genres || []).map(genre => plain(genre)).filter(Boolean).join(', ');
  const season = media.season && media.seasonYear ? `${seasons[media.season] || label(media.season)} ${media.seasonYear}` : 'Belum diketahui';
  const details = [
    `**Format** · ${label(media.format)} · **Status** · ${status[media.status] || label(media.status)}`,
    `**Episod** · ${media.episodes || 'Belum diketahui'} · **Durasi** · ${media.duration ? `${media.duration} min / episod` : 'Belum diketahui'}`,
    `**Musim** · ${season}`,
    `**Studio** · ${safe(studios || 'Belum diketahui', 180)}`,
    `**Sumber** · ${label(media.source)}`,
    `**Genre** · ${safe(genres || 'Belum diketahui', 220)}`
  ].join('\n');
  const synopsis = `**Sinopsis**\n${safe(media.description || 'Sinopsis belum tersedia di AniList.', 2100)}`;
  const source = `-# [Sumber: AniList](${animeUrl(media)}) · ID ${media.id}${media.idMal ? ` · MAL ${media.idMal}` : ''}\n-# Hanya kau boleh lihat popup ini.`;
  return new ModalBuilder().setCustomId(`${PREFIX}modal:${media.id}:${userId}`).setTitle('Maklumat anime')
    .addTextDisplayComponents(text(titles), text(details), text(synopsis), text(source));
}

function reminderPayload(media, userId, channelId, following) {
  const title = safe(name(media), 160);
  const content = following
    ? `🔔 **Reminder diaktifkan**\nKau akan diingatkan tentang episod baharu **${title}** di <#${channelId}>.`
    : `**Reminder dihentikan**\nKau tidak lagi menerima reminder peribadi untuk **${title}**.`;
  const button = new ButtonBuilder().setStyle(ButtonStyle.Secondary)
    .setLabel(following ? 'Berhenti ikut' : 'Ikuti semula')
    .setCustomId(`${PREFIX}${following ? 'unfollow' : 'follow'}:${media.id}:${userId}`);
  return { content, components: [new ActionRowBuilder().addComponents(button)], allowedMentions: { parse: [] } };
}

module.exports = { PREFIX, INFO_FIELDS, feedCard, infoModal, reminderPayload, name, safe, finalEpisode };
