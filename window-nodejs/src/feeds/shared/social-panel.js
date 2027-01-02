'use strict';
const{createHash}=require('node:crypto');
const{ActionRowBuilder,ButtonBuilder,ButtonStyle,MessageFlags,ContainerBuilder,SectionBuilder,TextDisplayBuilder,ThumbnailBuilder,SeparatorBuilder,ModalBuilder,escapeMarkdown}=require('discord.js');
const{buildTikTokPanel}=require('../tiktok/panel');
const COLORS={youtube:0xFF0000,twitch:0x9146FF,github:0x8B949E,tiktok:0x111111},LABELS={youtube:'YouTube',twitch:'Twitch',github:'GitHub',tiktok:'TikTok'},EVENTS={youtube:'Video baru',twitch:'Live bermula',github:'Release baru',tiktok:'Video baru'};
const infoCache=new Map(),INFO_TTL=48*60*60*1000,INFO_LIMIT=256,CATCHUP_WINDOW_MS=48*60*60*1000;
function clean(value=''){return String(value||'').replace(/<[^>]+>/g,' ').replace(/\s+/g,' ').trim();}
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
    if (url.protocol !== 'https:' || url.username || url.password || url.port || url.href.length > 2048) return null;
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
  // Offline cards use the creator profile URL for both the primary button and
  // card identity. This keeps Info-popup recovery hashes stable after cache expiry.
  const cardLink = kind === 'live' && liveStatus !== 'live' ? (source.url || item.link) : item.link;
  const link = webLink(cardLink, 'tiktok');
  if (!link) throw new Error('Pautan notifikasi TikTok tidak sah.');

  const info = {
    type: 'tiktok',
    link,
    title: crop(clean(item.title) || (kind === 'live' ? 'Status LIVE TikTok' : 'Video baharu'), 250),
    author: crop(clean(item.author || source.source), 180),
    handle: crop(String(source.source || '').replace(/^@/, ''), 28),
    description: crop(clean(item.description), 1900),
    profileDescription: crop(clean(item.profileDescription), 420),
    date: kind === 'live' && liveStatus !== 'live' ? null : itemTime(item),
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

  return buildTikTokPanel(source, item, info, key, test);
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
  const unescape = value => String(value || '').replace(/\\([\\\x60*_{}\[\]()<>#+\-.!|~])/g, '$1').replace(/@\u200b/g, '@');
  const banner = texts.find(text => text.startsWith('-# 🎵 TIKTOK •')) || '';
  const kind = type === 'tiktok' && (banner.includes('LIVE') || banner.includes('SEDANG LIVE') || banner.includes('TIDAK LIVE')) ? 'live' : (type === 'tiktok' ? 'video' : null);
  const liveStatus = kind !== 'live' ? null : (banner.includes('LIVE BERMULA') || banner.includes('SEDANG LIVE')) ? 'live' : 'offline';
  const liveEvent = kind !== 'live' ? null : banner.includes('LIVE BERMULA') ? 'started' : banner.includes('LIVE TAMAT') ? 'ended' : 'status';
  const heading = texts.find(text => text.startsWith('### [')) || '';
  const title = /^### \[(.*)\]\(https?:\/\/[^\n]+\)\n([^\n]*)/.exec(heading);
  const timestamp = /<t:(\d{1,12}):f>/.exec(texts.join('\n'));
  const description = texts.find(text => /^(\*\*Ringkasan\*\*|\*\*Strim\*\*|\*\*Caption\*\*|\*\*Status\*\*|\*\*Status LIVE\*\*)\n/.test(text)) || '';
  const profile = texts.find(text => text.startsWith('**Bio Creator**\n')) || '';
  const identityLine = title?.[2] || '';
  const identity = /^\*\*(.*?)\*\*\s+·\s+@([A-Za-z0-9._]{2,24})$/.exec(identityLine);
  return {
    type,
    link,
    title: unescape(title?.[1]) || 'Kemas kini sosial',
    author: unescape(identity?.[1] || identityLine),
    handle: identity?.[2] || null,
    description: unescape(description.replace(/^\*\*[^\n]+\*\*\n/, '')),
    profileDescription: unescape(profile.replace(/^\*\*Bio Creator\*\*\n/, '')),
    date: timestamp ? Number(timestamp[1]) * 1000 : null,
    recovered: true,
    kind,
    liveStatus,
    liveEvent
  };
}

function socialModal(info, userId) {
  const authorLabel = info.type === 'github' ? 'Repository' : info.type === 'twitch' ? 'Streamer' : info.type === 'tiktok' ? 'Creator' : 'Channel';
  const published = info.date === null ? 'Tidak tersedia' : '<t:' + Math.floor(info.date / 1000) + ':f>';
  const creator = info.type === 'tiktok' && info.handle
    ? safe(info.author, 220) + ' · @' + safe(info.handle, 28)
    : safe(info.author, 220) || 'Tidak tersedia';
  const isLiveRecord = info.type === 'twitch' || (info.type === 'tiktok' && info.kind === 'live');
  const dateLine = info.type === 'tiktok' && info.kind === 'live'
    ? (info.liveStatus === 'live'
      ? (info.date === null ? '**Mula LIVE** · Tidak disediakan oleh feed' : '**Mula LIVE** · ' + published)
      : '**Status** · Tidak sedang LIVE')
    : isLiveRecord ? '**Mula LIVE** · ' + published : '**Diterbitkan** · ' + published;
  const note = info.type === 'twitch' ? 'Jumlah penonton ialah snapshot. Buka Twitch untuk menyemak sama ada strim masih berlangsung.'
    : info.type === 'github' ? 'Nota perubahan penuh tersedia pada halaman release asal.'
      : info.type === 'tiktok' && info.kind === 'live'
        ? (info.liveStatus === 'live' ? 'Creator sedang bersiaran. Gunakan pautan untuk masuk ke LIVE TikTok.' : 'Siaran LIVE creator telah tamat. Buka profil untuk melihat video terkini.')
        : info.type === 'tiktok' ? 'Buka TikTok untuk menonton video asal.'
          : 'Buka YouTube untuk menonton video asal.';
  const detailLabel = info.type === 'twitch' ? 'Strim'
    : info.type === 'tiktok' ? (info.kind === 'live' ? 'Status LIVE' : 'Caption')
      : 'Ringkasan';
  const details = [
    info.description ? '**' + detailLabel + '**\n' + safe(info.description, 1600) : '',
    info.profileDescription ? '**Bio Creator**\n' + safe(info.profileDescription, 420) : '',
    note
  ].filter(Boolean).join('\n\n');

  return new ModalBuilder().setCustomId('social_info:close:' + userId).setTitle(LABELS[info.type] + ' • More Info')
    .addTextDisplayComponents(
      new TextDisplayBuilder().setContent('### ' + safe(info.title, 350) + '\n**' + authorLabel + '** · ' + creator + '\n' + dateLine),
      new TextDisplayBuilder().setContent(details),
      new TextDisplayBuilder().setContent('**Pautan asal**\n[' + LABELS[info.type] + '](' + info.link + ')')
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


function makeTikTokLiveEvent(live){const isLive=live.liveStatus==='live';return{...live,date:isLive?live.date:null,liveEvent:isLive?'started':'ended',title:isLive?live.title:'Siaran LIVE telah tamat'};}
module.exports={message,component,restoreInfo,makeTikTokLiveEvent,infoKey};
