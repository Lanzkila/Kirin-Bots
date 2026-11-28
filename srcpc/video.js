const { spawn } = require('node:child_process');
const { createHash } = require('node:crypto');
const {
  EmbedBuilder,
  ActionRowBuilder,
  ButtonBuilder,
  ButtonStyle,
  MessageFlags,
  ModalBuilder,
  TextDisplayBuilder
} = require('discord.js');

const ytdlp = () => process.env.YTDLP_PATH || 'yt-dlp';
const INFO_PREFIX = 'kirin_video';
const INFO_TTL_MS = 6 * 60 * 60_000;
const INFO_CACHE_LIMIT = 256;
const infoCache = new Map();

function crop(value, limit) {
  const text = String(value ?? '');
  return text.length <= limit ? text : text.slice(0, limit - 1).replace(/[\uD800-\uDBFF]$/, '').replace(/\\$/, '') + '…';
}

function text(value) {
  return String(value ?? '').replace(/[\u0000-\u0008\u000b\u000c\u000e-\u001f]/g, '').replace(/\r/g, '').trim();
}

function safe(value, limit = 1000) {
  return crop(text(value).replace(/@/g, '@\u200b').replace(/([\\`*_{}\[\]()<>#+\-.!|~])/g, '\\$1'), limit);
}

function infoKey(url) {
  return createHash('sha256').update(url).digest('hex').slice(0, 20);
}

function remember(key, info) {
  infoCache.delete(key);
  infoCache.set(key, { info, at: Date.now() });
  while (infoCache.size > INFO_CACHE_LIMIT) infoCache.delete(infoCache.keys().next().value);
}

function recalled(key) {
  const item = infoCache.get(key);
  if (item && Date.now() - item.at < INFO_TTL_MS) return item.info;
  infoCache.delete(key);
  return null;
}

function validLink(value) {
  try {
    const url = new URL(String(value || '').trim());
    if (!['http:', 'https:'].includes(url.protocol) || url.username || url.password || url.href.length > 2048) return null;
    return url.href;
  } catch {
    return null;
  }
}

function time(seconds) {
  const sec = Math.max(0, Math.floor(Number(seconds) || 0));
  const hours = Math.floor(sec / 3600);
  const minutes = Math.floor((sec % 3600) / 60);
  const secs = String(sec % 60).padStart(2, '0');
  if (hours) return `${hours}:${String(minutes).padStart(2, '0')}:${secs}`;
  return `${minutes}:${secs}`;
}

function compactNumber(value) {
  const number = Number(value);
  if (!Number.isFinite(number) || number < 0) return null;
  return new Intl.NumberFormat('en', { notation: 'compact', maximumFractionDigits: 1 }).format(number);
}

function sourceName(info, pageUrl) {
  const extractor = String(info.extractor_key || info.extractor || '').trim();
  if (extractor) {
    const clean = extractor
      .replace(/Tab$/i, '')
      .replace(/IE$/i, '')
      .replace(/_/g, ' ')
      .trim();
    if (clean) return /^youtube$/i.test(clean) ? 'YouTube' : clean;
  }

  try {
    return new URL(pageUrl).hostname.replace(/^www\./, '');
  } catch {
    return 'Video';
  }
}

function inspect(link) {
  return new Promise((resolve, reject) => {
    const url = validLink(link);
    if (!url) {
      reject(new Error('Masukkan link video yang sah bermula dengan http:// atau https://.'));
      return;
    }

    let out = '';
    let err = '';
    let settled = false;

    const fail = error => {
      if (settled) return;
      settled = true;
      reject(error instanceof Error ? error : new Error(String(error)));
    };

    let proc;
    try {
      proc = spawn(
        ytdlp(),
        ['--js-runtimes', 'node', '--dump-single-json', '--skip-download', '--no-playlist', url],
        { windowsHide: true }
      );
    } catch (error) {
      fail(error);
      return;
    }

    proc.stdout?.on('data', data => { out += data; });
    proc.stderr?.on('data', data => { err += data; });
    proc.on('error', error => fail(new Error(`yt-dlp tidak dapat dijalankan: ${error.message}`)));
    proc.on('close', code => {
      if (settled) return;
      if (code) {
        const detail = err.trim().split('\n').filter(Boolean).at(-1);
        fail(new Error(detail || 'Link video itu tidak dapat dibaca oleh yt-dlp.'));
        return;
      }

      try {
        const json = JSON.parse(out);
        const item = json.entries?.[0] || json;
        const pageUrl = validLink(item.webpage_url || item.original_url) || url;
        if (!item?.title) throw new Error('Maklumat video tidak dapat dikesan.');

        settled = true;
        resolve({
          title: item.title,
          url: pageUrl,
          source: sourceName(item, pageUrl),
          uploader: item.uploader || item.channel || item.creator || item.artist || 'Tidak diketahui',
          duration: Number(item.duration || 0),
          thumbnail: item.thumbnail || item.thumbnails?.at(-1)?.url || null,
          views: item.view_count != null && Number.isFinite(Number(item.view_count)) && Number(item.view_count) >= 0 ? Number(item.view_count) : null,
          live: Boolean(item.is_live || item.live_status === 'is_live'),
          description: crop(text(item.description), 12_000)
        });
      } catch (error) {
        fail(error);
      }
    });
  });
}

function message(info) {
  const url = validLink(info.url);
  if (!url) throw new Error('Pautan sumber video tidak sah.');
  const data = {
    title: crop(text(info.title) || 'Video', 1000), url,
    source: crop(text(info.source) || 'Video', 100),
    uploader: crop(text(info.uploader) || 'Tidak diketahui', 200),
    duration: Number.isFinite(Number(info.duration)) && Number(info.duration) > 0 ? Number(info.duration) : null,
    views: info.views != null && Number.isFinite(Number(info.views)) && Number(info.views) >= 0 ? Number(info.views) : null,
    live: Boolean(info.live), description: crop(text(info.description), 12_000)
  };
  const key = infoKey(url);
  remember(key, data);
  const meta = [
    data.live ? '🔴 LIVE' : data.duration != null ? `⏱️ ${time(data.duration)}` : null,
    data.views != null ? `👁️ ${compactNumber(data.views)} tontonan` : null
  ].filter(Boolean).join(' · ');

  const embed = new EmbedBuilder()
    .setColor(0x9B7DE3)
    .setAuthor({ name: data.live ? '🔴 Kirin Video • LIVE' : '🎬 Kirin Video' })
    .setTitle(crop(data.title, 256))
    .setURL(url)
    .setDescription(`**${safe(data.uploader, 300)}**${meta ? `\n${meta}` : ''}`)
    .setFooter({ text: `${data.source} · Kirin Video` });

  const thumbnail = validLink(info.thumbnail);
  if (thumbnail) embed.setImage(thumbnail);
  const row = new ActionRowBuilder();
  if (url.length <= 512) row.addComponents(
    new ButtonBuilder().setStyle(ButtonStyle.Link).setLabel(data.live ? 'Tonton LIVE' : 'Tonton Video').setURL(url)
  );
  row.addComponents(new ButtonBuilder().setStyle(ButtonStyle.Secondary).setEmoji('ℹ️').setCustomId(`${INFO_PREFIX}:info:${key}`));

  return {
    embeds: [embed],
    components: [row],
    allowedMentions: { parse: [], repliedUser: false }
  };
}

function infoModal(info, userId) {
  const blocks = info.cardDescription != null ? [
    `### ${safe(info.title, 300)}\n**Maklumat pada kad**\n${crop(info.cardDescription, 1000)}`,
    'Penerangan penuh boleh dibaca melalui pautan sumber.'
  ] : [
    `### ${safe(info.title, 300)}\n**Sumber** · ${safe(info.source, 120)}\n**Uploader** · ${safe(info.uploader, 250)}\n**${info.live ? 'Status' : 'Durasi'}** · ${info.live ? '🔴 LIVE' : info.duration != null ? time(info.duration) : '—'}\n**Tontonan** · ${info.views != null ? info.views.toLocaleString('en-US') : '—'}`,
    `**Penerangan**\n${safe(info.description || 'Tiada penerangan disediakan oleh sumber.', 2400)}`
  ];
  const source = `**Pautan sumber**\n<${info.url}>`;
  const modal = new ModalBuilder().setCustomId(`${INFO_PREFIX}:modal:${userId}`).setTitle('Maklumat video');
  let remaining = 3900 - source.length;
  for (const [index, block] of blocks.entries()) {
    if (remaining <= 0) break;
    const content = crop(block, index === 0 ? Math.min(remaining, 1000) : remaining);
    modal.addTextDisplayComponents(new TextDisplayBuilder().setContent(content));
    remaining -= content.length;
  }
  modal.addTextDisplayComponents(new TextDisplayBuilder().setContent(source));
  return modal;
}

async function component(i) {
  const customId = String(i.customId || '');
  if (!customId.startsWith(`${INFO_PREFIX}:`)) return false;
  const reply = content => i.reply({ content, flags: MessageFlags.Ephemeral, allowedMentions: { parse: [] } });
  if (!i.inGuild()) { await reply('❌ Gunakan kad ini dalam server.'); return true; }
  if (i.isModalSubmit()) {
    if (customId !== `${INFO_PREFIX}:modal:${i.user.id}`) await reply('❌ Popup ini bukan untuk pengguna ini.');
    else await i.deferUpdate();
    return true;
  }
  const match = customId.match(/^kirin_video:info:([a-f0-9]{20})$/);
  if (!i.isButton() || !match || i.message?.author?.id !== i.client.user.id) {
    await reply('❌ Kawalan ini bukan daripada kad Kirin.'); return true;
  }
  const embed = i.message.embeds?.[0];
  const url = validLink(embed?.url);
  if (!url || infoKey(url) !== match[1]) { await reply('❌ Pautan kad ini tidak dapat dibaca.'); return true; }
  const info = recalled(match[1]) || { title: embed.title || 'Video', url, cardDescription: text(embed.description) };
  // Open immediately from saved metadata; inspecting the video again would miss Discord's response deadline.
  await i.showModal(infoModal(info, i.user.id));
  return true;
}

async function fromLink(link) {
  const info = await inspect(link);
  return { info, payload: message(info) };
}

module.exports = { inspect, message, fromLink, component };

