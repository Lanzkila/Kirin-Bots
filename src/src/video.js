const { spawn } = require('node:child_process');
const {
  EmbedBuilder,
  ActionRowBuilder,
  ButtonBuilder,
  ButtonStyle
} = require('discord.js');

const ytdlp = () => process.env.YTDLP_PATH || 'yt-dlp';

function validLink(value) {
  try {
    const url = new URL(String(value || '').trim());
    if (!['http:', 'https:'].includes(url.protocol)) return null;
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
    if (clean) return clean;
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
        const pageUrl = item.webpage_url || item.original_url || url;
        if (!item?.title) throw new Error('Maklumat video tidak dapat dikesan.');

        settled = true;
        resolve({
          title: item.title,
          url: pageUrl,
          source: sourceName(item, pageUrl),
          uploader: item.uploader || item.channel || item.creator || item.artist || 'Tidak diketahui',
          duration: Number(item.duration || 0),
          thumbnail: item.thumbnail || item.thumbnails?.at(-1)?.url || null,
          views: Number.isFinite(Number(item.view_count)) ? Number(item.view_count) : null,
          live: Boolean(item.is_live || item.live_status === 'is_live'),
          description: String(item.description || '').replace(/\s+/g, ' ').trim()
        });
      } catch (error) {
        fail(error);
      }
    });
  });
}

function message(info) {
  const details = [
    `**Sumber:** ${info.source}`,
    `**Uploader:** ${info.uploader}`,
    info.live ? '**Status:** 🔴 LIVE' : info.duration ? `**Durasi:** ${time(info.duration)}` : null,
    info.views != null ? `**Views:** ${compactNumber(info.views)}` : null
  ].filter(Boolean).join('\n');

  const embed = new EmbedBuilder()
    .setColor(0x5865F2)
    .setAuthor({ name: info.live ? '🔴 Kirin Video • LIVE' : '🎬 Kirin Video' })
    .setTitle(String(info.title).slice(0, 256))
    .setURL(info.url)
    .setDescription(details)
    .setFooter({ text: 'Preview bergantung pada sokongan embed daripada sumber asal' });

  if (info.thumbnail) embed.setImage(info.thumbnail);

  return {
    content: info.url,
    embeds: [embed],
    components: [
      new ActionRowBuilder().addComponents(
        new ButtonBuilder()
          .setStyle(ButtonStyle.Link)
          .setLabel(info.live ? 'Tonton LIVE' : 'Tonton Video')
          .setURL(info.url)
      )
    ]
  };
}

async function fromLink(link) {
  const info = await inspect(link);
  return { info, payload: message(info) };
}

module.exports = { inspect, message, fromLink };
