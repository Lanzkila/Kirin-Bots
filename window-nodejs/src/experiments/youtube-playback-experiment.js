'use strict';

const { spawn } = require('node:child_process');
const path = require('node:path');
require('dotenv').config({ path: path.resolve(__dirname, '../../.env') });

const EMBED_TIMEOUT_MS = 8000;
const EXTRACT_TIMEOUT_MS = 25000;
const MAX_OUTPUT_BYTES = 12 * 1024 * 1024;
const YOUTUBE_HOSTS = new Set([
  'youtube.com', 'www.youtube.com', 'm.youtube.com',
  'music.youtube.com', 'youtu.be',
  'youtube-nocookie.com', 'www.youtube-nocookie.com'
]);
const VIDEO_ID = /^[A-Za-z0-9_-]{11}$/;

function parseYouTubeUrl(input) {
  let url;
  try {
    url = new URL(String(input || '').trim());
  } catch {
    throw new Error('Masukkan URL YouTube yang sah.');
  }

  const host = url.hostname.toLowerCase();
  if (!['http:', 'https:'].includes(url.protocol) ||
      !YOUTUBE_HOSTS.has(host) || url.username || url.password) {
    throw new Error('Eksperimen ini hanya menerima pautan YouTube.');
  }

  const parts = url.pathname.split('/').filter(Boolean);
  let id = null;
  if (host === 'youtu.be') id = parts[0] || null;
  else if (url.pathname === '/watch') id = url.searchParams.get('v');
  else if (['live', 'shorts', 'embed', 'v'].includes(parts[0])) id = parts[1] || null;

  if (!VIDEO_ID.test(String(id || ''))) {
    throw new Error('ID video YouTube tidak sah atau tidak dapat dikenal pasti.');
  }
  return { videoId: id, canonicalUrl: 'https://www.youtube.com/watch?v=' + id };
}

async function checkEmbeddability(video, options = {}) {
  const fetchImpl = options.fetchImpl || globalThis.fetch;
  if (typeof fetchImpl !== 'function') {
    return { status: 'PRECHECK_UNAVAILABLE', reason: 'Node.js fetch tidak tersedia.' };
  }

  const endpoint = new URL('https://www.youtube.com/oembed');
  endpoint.searchParams.set('url', video.canonicalUrl);
  endpoint.searchParams.set('format', 'json');

  let response;
  try {
    response = await fetchImpl(endpoint, {
      headers: { accept: 'application/json' },
      signal: AbortSignal.timeout(options.timeoutMs || EMBED_TIMEOUT_MS)
    });
  } catch (error) {
    return {
      status: 'PRECHECK_UNAVAILABLE',
      reason: 'Semakan oEmbed gagal: ' + String(error && error.message || error).slice(0, 220)
    };
  }

  if (response.status === 401) {
    return {
      status: 'EMBEDDING_RESTRICTED',
      reason: 'YouTube oEmbed menolak video (HTTP 401). Embedding mungkin dimatikan atau akses video memerlukan kebenaran tambahan.'
    };
  }
  if (response.status === 403) {
    return { status: 'ACCESS_RESTRICTED', reason: 'YouTube menolak semakan oEmbed (HTTP 403).' };
  }
  if (response.status === 404) {
    return { status: 'VIDEO_UNAVAILABLE', reason: 'Video tidak ditemui atau tidak tersedia melalui oEmbed.' };
  }
  if (response.status === 429 || response.status >= 500) {
    return { status: 'PRECHECK_UNAVAILABLE', reason: 'YouTube oEmbed sementara tidak tersedia (HTTP ' + response.status + ').' };
  }
  if (!response.ok) {
    return { status: 'PRECHECK_FAILED', reason: 'Semakan oEmbed gagal (HTTP ' + response.status + ').' };
  }

  let data;
  try {
    data = await response.json();
  } catch {
    return { status: 'PRECHECK_FAILED', reason: 'Respons oEmbed bukan JSON yang sah.' };
  }
  if (!data || typeof data.title !== 'string' || !data.title.trim()) {
    return { status: 'PRECHECK_FAILED', reason: 'Respons oEmbed tidak mengandungi tajuk video yang sah.' };
  }

  return {
    status: 'EMBEDDABLE',
    metadata: {
      title: data.title.trim().slice(0, 300),
      authorName: typeof data.author_name === 'string' ? data.author_name.slice(0, 200) : null
    }
  };
}

function runYtDlp(url, options = {}) {
  const spawnImpl = options.spawnImpl || spawn;
  const executable = options.executable || process.env.YTDLP_PATH || 'yt-dlp';
  const timeoutMs = options.extractTimeoutMs || EXTRACT_TIMEOUT_MS;
  const maxBytes = options.maxOutputBytes || MAX_OUTPUT_BYTES;

  return new Promise((resolve, reject) => {
    let child;
    let stdout = '';
    let stderr = '';
    let outputBytes = 0;
    let settled = false;
    let timer;

    const finish = (handler, value) => {
      if (settled) return;
      settled = true;
      clearTimeout(timer);
      handler(value);
    };

    timer = setTimeout(() => {
      try { child && child.kill(); } catch { /* Process may have exited. */ }
      finish(reject, new Error('yt-dlp melebihi had masa ' + timeoutMs + ' ms.'));
    }, timeoutMs);
    if (timer.unref) timer.unref();

    try {
      child = spawnImpl(executable, [
        '--js-runtimes', 'node',
        '--dump-single-json',
        '--skip-download',
        '--no-playlist',
        '--no-warnings',
        url
      ], { windowsHide: true, stdio: ['ignore', 'pipe', 'pipe'] });
    } catch (error) {
      finish(reject, new Error('yt-dlp tidak dapat dimulakan: ' + (error.message || error)));
      return;
    }

    if (!child || !child.stdout || !child.stderr || !child.on) {
      try { child && child.kill && child.kill(); } catch { /* Ignore invalid process object. */ }
      finish(reject, new Error('Proses yt-dlp tidak menyediakan output yang sah.'));
      return;
    }

    child.stdout.on('data', chunk => {
      if (settled) return;
      outputBytes += Buffer.byteLength(chunk);
      if (outputBytes > maxBytes) {
        try { child.kill(); } catch { /* Process may have exited. */ }
        finish(reject, new Error('Output yt-dlp melebihi had keselamatan.'));
        return;
      }
      stdout += chunk.toString();
    });
    child.stderr.on('data', chunk => {
      if (!settled && stderr.length < 65536) stderr += chunk.toString();
    });

    const streamError = error => finish(reject, new Error('Stream yt-dlp gagal: ' + (error.message || error)));
    child.stdout.once('error', streamError);
    child.stderr.once('error', streamError);
    child.once('error', error => finish(reject, new Error('yt-dlp tidak dapat dijalankan: ' + (error.message || error))));
    child.once('close', code => {
      if (settled) return;
      if (code !== 0) {
        const lines = stderr.split(/\r?\n/).map(line => line.trim()).filter(Boolean);
        const error = new Error(lines.slice(-4).join(' ').slice(0, 700) || 'yt-dlp tamat dengan kod ' + code + '.');
        error.stderr = stderr;
        finish(reject, error);
        return;
      }
      try {
        const parsed = JSON.parse(stdout);
        const item = parsed.entries && parsed.entries[0] || parsed;
        if (!item || typeof item !== 'object') throw new Error('Metadata video tiada.');
        finish(resolve, item);
      } catch (error) {
        finish(reject, new Error('Respons yt-dlp tidak sah: ' + (error.message || error)));
      }
    });
  });
}

function isDirectProgressiveMp4(format) {
  if (!format || format.ext !== 'mp4' || format.has_drm === true ||
      !format.url || !format.acodec || format.acodec === 'none' ||
      !format.vcodec || format.vcodec === 'none') return false;

  const url = new URL(format.url);
  return ['http:', 'https:'].includes(url.protocol) &&
    !url.username && !url.password && url.href.length <= 8192 &&
    ['http', 'https'].includes(String(format.protocol || '').toLowerCase());
}

function selectProgressiveMp4(formats) {
  if (!Array.isArray(formats)) return null;
  const candidates = formats.filter(format => {
    try { return isDirectProgressiveMp4(format); } catch { return false; }
  });
  candidates.sort((a, b) => {
    const ah = Number(a.height) || 0;
    const bh = Number(b.height) || 0;
    const ap = ah <= 720 ? ah : 0;
    const bp = bh <= 720 ? bh : 0;
    if (ap !== bp) return bp - ap;
    if (ah !== bh) return bh - ah;
    return (Number(b.tbr) || 0) - (Number(a.tbr) || 0);
  });
  const selected = candidates[0];
  if (!selected) return null;
  return {
    url: selected.url,
    formatId: String(selected.format_id || ''),
    height: Number.isFinite(Number(selected.height)) ? Number(selected.height) : null,
    videoCodec: String(selected.vcodec),
    audioCodec: String(selected.acodec)
  };
}

function isEmbeddingRestriction(error) {
  const message = String(error && error.message || '') + '\n' + String(error && error.stderr || '');
  return /playback on other websites has been disabled by the video owner|embedding (?:is )?disabled|not allowed to be embedded/i.test(message);
}

async function inspectPlayback(input, options = {}) {
  let video;
  try {
    video = parseYouTubeUrl(input);
  } catch (error) {
    return { status: 'INVALID_URL', reason: error.message };
  }

  const gate = await checkEmbeddability(video, options);
  if (gate.status !== 'EMBEDDABLE') {
    return { status: gate.status, videoId: video.videoId, watchUrl: video.canonicalUrl, reason: gate.reason };
  }

  let item;
  try {
    item = await runYtDlp(video.canonicalUrl, options);
  } catch (error) {
    return {
      status: isEmbeddingRestriction(error) ? 'EMBEDDING_RESTRICTED' : 'EXTRACTION_FAILED',
      videoId: video.videoId,
      watchUrl: video.canonicalUrl,
      title: gate.metadata.title,
      reason: String(error.message || error).slice(0, 900)
    };
  }

  const candidate = selectProgressiveMp4(item.formats);
  if (!candidate) {
    return {
      status: 'NO_DISCORD_FRIENDLY_MP4',
      videoId: video.videoId,
      watchUrl: video.canonicalUrl,
      title: String(item.title || gate.metadata.title).slice(0, 300),
      liveStatus: String(item.live_status || (item.is_live ? 'is_live' : 'not_live')),
      reason: 'Tiada MP4 progresif gabungan audio/video. HLS/DASH dan aliran audio/video berasingan tidak dipilih.'
    };
  }

  return {
    status: 'CANDIDATE_READY',
    videoId: video.videoId,
    watchUrl: video.canonicalUrl,
    title: String(item.title || gate.metadata.title).slice(0, 300),
    liveStatus: String(item.live_status || (item.is_live ? 'is_live' : 'not_live')),
    candidate
  };
}

function printResult(result) {
  const lines = [
    'Status: ' + result.status,
    result.title ? 'Tajuk: ' + result.title : null,
    result.watchUrl ? 'YouTube: ' + result.watchUrl : null,
    result.reason ? 'Sebab: ' + result.reason : null
  ].filter(Boolean);

  if (result.status === 'CANDIDATE_READY') {
    const candidate = result.candidate;
    lines.push('Format: MP4 ' + (candidate.height ? candidate.height + 'p' : 'resolusi tidak diketahui') +
      ' (' + candidate.videoCodec + ' + ' + candidate.audioCodec + ')');
    lines.push('URL media sementara:');
    lines.push(candidate.url);
    lines.push('Salin secara manual ke channel Discord ujian; URL CDN boleh tamat tempoh dan preview belum disahkan.');
  } else if (result.status === 'EMBEDDING_RESTRICTED') {
    lines.push('Eksperimen dihentikan sebelum format media diminta.');
  }
  return lines.join('\n');
}

async function main(argv = process.argv.slice(2)) {
  if (!argv[0]) {
    process.stderr.write('Guna: node src/experiments/youtube-playback-experiment.js <URL-YouTube>\n');
    process.exitCode = 2;
    return;
  }
  const result = await inspectPlayback(argv[0]);
  process.stdout.write(printResult(result) + '\n');
  if (!['CANDIDATE_READY', 'NO_DISCORD_FRIENDLY_MP4'].includes(result.status)) process.exitCode = 1;
}

if (require.main === module) {
  main().catch(error => {
    process.stderr.write('Eksperimen gagal: ' + String(error.message || error).slice(0, 500) + '\n');
    process.exitCode = 1;
  });
}

module.exports = {
  parseYouTubeUrl,
  checkEmbeddability,
  runYtDlp,
  selectProgressiveMp4,
  isEmbeddingRestriction,
  inspectPlayback,
  printResult
};
