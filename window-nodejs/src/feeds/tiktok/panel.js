'use strict';

const {
  ActionRowBuilder, ButtonBuilder, ButtonStyle, MessageFlags, ContainerBuilder,
  SectionBuilder, TextDisplayBuilder, ThumbnailBuilder, SeparatorBuilder,
  MediaGalleryBuilder, MediaGalleryItemBuilder, escapeMarkdown
} = require('discord.js');

function crop(value, max) {
  const text = String(value || '');
  return text.length > max
    ? text.slice(0, max - 1).replace(/[\uD800-\uDBFF]$/, '').replace(/\\$/, '') + '…'
    : text;
}

function clean(value = '') {
  return String(value || '').replace(/<[^>]+>/g, ' ').replace(/\s+/g, ' ').trim();
}

function safe(value, max = 500) {
  return crop(escapeMarkdown(clean(value).replace(/@/g, '@\u200b')), max);
}

function webLink(value) {
  try {
    const url = new URL(String(value || ''));
    if (url.protocol !== 'https:' || url.username || url.password || url.port || url.href.length > 2048) return null;
    const host = url.hostname.toLowerCase().replace(/^www\./, '');
    if (host !== 'tiktok.com' && host !== 'm.tiktok.com') return null;
    return url.href.replaceAll('(', '%28').replaceAll(')', '%29');
  } catch {
    return null;
  }
}

function safeImage(value) {
  try {
    const url = new URL(String(value || ''));
    const host = url.hostname.toLowerCase();
    const isTikTokCdn = host === 'tiktokcdn.com' || host.endsWith('.tiktokcdn.com');
    if (url.protocol !== 'https:' || url.username || url.password || url.port || url.href.length > 2048 || !isTikTokCdn) return null;
    return url.href;
  } catch {
    return null;
  }
}

function buildTikTokPanel(source, item, info, key, test = false) {
  const kind = info.kind === 'live' ? 'live' : 'video';
  const liveStatus = kind === 'live' ? info.liveStatus : null;
  const liveEvent = kind === 'live' ? info.liveEvent : null;
  const link = webLink(info.link || item.link);
  if (!link) throw new Error('Pautan panel TikTok tidak sah.');

  const container = new ContainerBuilder().setAccentColor(kind === 'live' ? 0xFE2C55 : 0x111111);
  const eventLabel = kind === 'video'
    ? 'VIDEO BAHARU'
    : liveStatus === 'live'
      ? (liveEvent === 'started' ? 'LIVE BERMULA' : 'SEDANG LIVE')
      : liveEvent === 'ended' ? 'LIVE TAMAT' : 'TIDAK LIVE';
  container.addTextDisplayComponents(new TextDisplayBuilder().setContent(
    '-# 🎵 TIKTOK • ' + eventLabel + (test ? ' • UJIAN' : '')
  ));

  const creatorName = safe(info.author, 180) || 'TikTok Creator';
  const handle = safe(info.handle || source.source, 28);
  const heading = new TextDisplayBuilder().setContent(
    '### [' + safe(info.title, 300) + '](' + link + ')\n**' + creatorName + '** · @' + handle
  );
  const avatar = safeImage(item.avatar || (kind === 'live' ? item.image : null));
  if (avatar) {
    container.addSectionComponents(new SectionBuilder().addTextDisplayComponents(heading)
      .setThumbnailAccessory(new ThumbnailBuilder().setURL(avatar).setDescription(crop(info.author || info.handle, 100))));
  } else {
    container.addTextDisplayComponents(heading);
  }

  if (kind === 'video') {
    const cover = safeImage(item.image);
    if (cover) {
      container.addMediaGalleryComponents(
        new MediaGalleryBuilder().addItems(
          new MediaGalleryItemBuilder().setURL(cover).setDescription(crop(info.title, 100))
        )
      );
    }
  }

  if (info.description) {
    container.addTextDisplayComponents(new TextDisplayBuilder().setContent(
      '**' + (kind === 'live' ? 'Status LIVE' : 'Caption') + '**\n' + safe(info.description, 700)
    ));
  }

  if (info.profileDescription) {
    container.addTextDisplayComponents(new TextDisplayBuilder().setContent(
      '**Bio Creator**\n' + safe(info.profileDescription, 420)
    ));
  }

  let timeLine;
  if (kind === 'live') {
    timeLine = liveStatus === 'live'
      ? (info.date === null
        ? '-# Mula LIVE: Masa mula tidak disediakan oleh feed.'
        : '-# Mula LIVE: <t:' + Math.floor(info.date / 1000) + ':f>')
      : '-# Status LIVE: Tidak sedang bersiaran.';
  } else {
    const published = info.date === null
      ? 'Tarikh tidak tersedia'
      : '<t:' + Math.floor(info.date / 1000) + ':f>';
    timeLine = '-# Diterbitkan: ' + published;
  }
  container.addTextDisplayComponents(new TextDisplayBuilder().setContent(timeLine));
  container.addSeparatorComponents(new SeparatorBuilder());

  const profileUrl = webLink(source.url || 'https://www.tiktok.com/@' + encodeURIComponent(source.source));
  const primaryLabel = kind === 'live'
    ? liveStatus === 'live' ? 'Masuk LIVE' : 'Buka Profil'
    : 'Tonton Video';
  const primaryUrl = kind === 'live' && liveStatus !== 'live'
    ? (profileUrl || link)
    : link;
  const row = new ActionRowBuilder().addComponents(
    new ButtonBuilder().setStyle(ButtonStyle.Link).setLabel(primaryLabel).setURL(primaryUrl)
  );
  if (profileUrl && profileUrl !== primaryUrl) {
    row.addComponents(new ButtonBuilder().setStyle(ButtonStyle.Link).setLabel('Profil Creator').setURL(profileUrl));
  }
  row.addComponents(new ButtonBuilder().setStyle(ButtonStyle.Secondary).setEmoji('ℹ️')
    .setCustomId('social_info:open:tiktok:' + key));
  container.addActionRowComponents(row);

  const roleId = /^\d{17,20}$/.test(String(source.roleId || '')) ? source.roleId : null;
  const components = roleId ? [new TextDisplayBuilder().setContent('<@&' + roleId + '>').toJSON()] : [];
  components.push(container.toJSON());
  return {
    flags: MessageFlags.IsComponentsV2,
    components,
    allowedMentions: { parse: [], roles: roleId ? [roleId] : [] }
  };
}

module.exports = { buildTikTokPanel };
