'use strict';

const path = require('node:path');
const fs = require('node:fs');
const { Readable, Transform } = require('node:stream');
const { pipeline } = require('node:stream/promises');
require('dotenv').config({ path: path.resolve(__dirname, '../../.env') });

const { inspectPlayback } = require('./youtube-playback-experiment');

const DISCORD_API_BASE = 'https://discord.com/api/v10';
const DOWNLOAD_TIMEOUT_MS = 45_000;
const DISCORD_TIMEOUT_MS = 30_000;
const DEFAULT_MAX_UPLOAD_BYTES = 20 * 1024 * 1024;
const MAX_CONFIGURED_UPLOAD_BYTES = 24 * 1024 * 1024;
const MAX_REDIRECTS = 3;
const CHANNEL_ID_PATTERN = /^\d{17,20}$/;

class ExperimentError extends Error {
  constructor(code, message) {
    super(message);
    this.name = 'ExperimentError';
    this.code = code;
  }
}

function parseChannelId(value) {
  const channelId = String(value || '').trim();
  if (!CHANNEL_ID_PATTERN.test(channelId)) {
    throw new ExperimentError('INVALID_CHANNEL_ID', 'Channel ID Discord tidak sah.');
  }
  return channelId;
}

function parseUploadLimit(value = process.env.KIRIN_EXPERIMENT_MAX_UPLOAD_BYTES) {
  if (value == null || value === '') return DEFAULT_MAX_UPLOAD_BYTES;
  const limit = Number(value);
  if (!Number.isSafeInteger(limit) || limit < 1024 * 1024 || limit > MAX_CONFIGURED_UPLOAD_BYTES) {
    throw new ExperimentError(
      'INVALID_UPLOAD_LIMIT',
      'KIRIN_EXPERIMENT_MAX_UPLOAD_BYTES mesti antara 1 MiB hingga 24 MiB.'
    );
  }
  return limit;
}

function validateMediaUrl(value) {
  let url;
  try {
    url = new URL(String(value || ''));
  } catch {
    throw new ExperimentError('INVALID_MEDIA_URL', 'URL media tidak sah.');
  }

  const host = url.hostname.toLowerCase();
  if (url.protocol !== 'https:' || !/(^|\.)googlevideo\.com$/.test(host) ||
      url.username || url.password || url.port) {
    throw new ExperimentError('INVALID_MEDIA_URL', 'Sumber media bukan host HTTPS Google Video yang dibenarkan.');
  }
  return url;
}

function validateCandidate(candidate) {
  if (!candidate || typeof candidate !== 'object' ||
      !candidate.videoCodec || candidate.videoCodec === 'none' ||
      !candidate.audioCodec || candidate.audioCodec === 'none') {
    throw new ExperimentError('INVALID_CANDIDATE', 'Calon media bukan MP4 progresif dengan audio dan video.');
  }
  return validateMediaUrl(candidate.url);
}

function abortSignal(timeoutMs) {
  return AbortSignal.timeout(timeoutMs);
}

async function cancelBody(response) {
  if (response && response.body && typeof response.body.cancel === 'function') {
    await response.body.cancel().catch(() => {});
  }
}

async function readLimitedMp4(response, maxBytes) {
  const contentType = String(response.headers?.get?.('content-type') || '').toLowerCase();
  if (contentType && !contentType.includes('video/mp4') && !contentType.includes('application/octet-stream')) {
    await cancelBody(response);
    throw new ExperimentError('INVALID_MEDIA_TYPE', 'Sumber tidak memulangkan kandungan MP4.');
  }

  const contentLengthHeader = response.headers?.get?.('content-length');
  const contentLength = contentLengthHeader == null ? null : Number(contentLengthHeader);
  if (contentLength != null && Number.isFinite(contentLength) && contentLength > maxBytes) {
    await cancelBody(response);
    throw new ExperimentError('FILE_TOO_LARGE', 'Fail melebihi had attachment ' + maxBytes + ' bait.');
  }
  if (!response.body) {
    throw new ExperimentError('EMPTY_MEDIA', 'Respons media tidak mempunyai kandungan.');
  }

  const chunks = [];
  let totalBytes = 0;
  const limiter = new Transform({
    transform(chunk, encoding, callback) {
      const data = Buffer.isBuffer(chunk) ? chunk : Buffer.from(chunk, encoding);
      totalBytes += data.length;
      if (totalBytes > maxBytes) {
        callback(new ExperimentError('FILE_TOO_LARGE', 'Fail melebihi had attachment ' + maxBytes + ' bait.'));
        return;
      }
      chunks.push(data);
      callback();
    }
  });

  try {
    await pipeline(Readable.fromWeb(response.body), limiter);
  } catch (error) {
    if (error && error.code === 'FILE_TOO_LARGE') throw error;
    throw new ExperimentError('MEDIA_DOWNLOAD_FAILED', 'Aliran muat turun MP4 terhenti: ' + String(error.message || error).slice(0, 240));
  }

  const buffer = Buffer.concat(chunks, totalBytes);
  if (buffer.length < 12 || buffer.toString('ascii', 4, 8) !== 'ftyp') {
    throw new ExperimentError('INVALID_MP4', 'Data yang diterima tidak mempunyai signature fail MP4 yang sah.');
  }
  return { buffer, bytes: totalBytes, contentType: contentType || 'video/mp4' };
}

async function downloadProgressiveMp4(candidate, options = {}) {
  const fetchImpl = options.fetchImpl || globalThis.fetch;
  const maxBytes = options.maxBytes ?? DEFAULT_MAX_UPLOAD_BYTES;
  const timeoutMs = options.timeoutMs || DOWNLOAD_TIMEOUT_MS;
  if (typeof fetchImpl !== 'function') {
    throw new ExperimentError('MEDIA_DOWNLOAD_FAILED', 'Node.js fetch tidak tersedia.');
  }
  if (!Number.isSafeInteger(maxBytes) || maxBytes <= 0) {
    throw new ExperimentError('INVALID_UPLOAD_LIMIT', 'Had muat naik mesti nombor bait positif.');
  }

  let currentUrl = validateCandidate(candidate);
  for (let redirectCount = 0; redirectCount <= MAX_REDIRECTS; redirectCount += 1) {
    let response;
    try {
      response = await fetchImpl(currentUrl, {
        method: 'GET',
        redirect: 'manual',
        headers: { accept: 'video/mp4, application/octet-stream;q=0.9' },
        signal: abortSignal(timeoutMs)
      });
    } catch (error) {
      throw new ExperimentError('MEDIA_DOWNLOAD_FAILED', 'Muat turun media gagal: ' + String(error.message || error).slice(0, 240));
    }

    if ([301, 302, 303, 307, 308].includes(response.status)) {
      const location = response.headers?.get?.('location');
      await cancelBody(response);
      if (!location || redirectCount === MAX_REDIRECTS) {
        throw new ExperimentError('MEDIA_REDIRECT_FAILED', 'Redirect media tidak sah atau melebihi had.');
      }
      try {
        currentUrl = validateMediaUrl(new URL(location, currentUrl).href);
      } catch (error) {
        throw new ExperimentError('MEDIA_REDIRECT_BLOCKED', error.message || 'Redirect media ditolak.');
      }
      continue;
    }

    if (!response.ok) {
      await cancelBody(response);
      throw new ExperimentError(
        'MEDIA_DOWNLOAD_FAILED',
        'CDN media menolak muat turun (HTTP ' + response.status + '). Jalankan semakan semula untuk URL sementara yang baharu.'
      );
    }
    return readLimitedMp4(response, maxBytes);
  }

  throw new ExperimentError('MEDIA_REDIRECT_FAILED', 'Had redirect media dicapai.');
}

async function loadLocalMp4(filePath, options = {}) {
  const maxBytes = options.maxBytes ?? DEFAULT_MAX_UPLOAD_BYTES;
  if (!Number.isSafeInteger(maxBytes) || maxBytes <= 0) {
    throw new ExperimentError('INVALID_UPLOAD_LIMIT', 'Had muat naik mesti nombor bait positif.');
  }

  const resolvedPath = path.resolve(String(filePath || '').trim());
  if (!String(filePath || '').trim()) {
    throw new ExperimentError('INVALID_FILE_PATH', 'Path fail MP4 tempatan diperlukan.');
  }

  let stat;
  try {
    stat = await fs.promises.stat(resolvedPath);
  } catch {
    throw new ExperimentError('FILE_NOT_FOUND', 'Fail MP4 tempatan tidak ditemui atau tidak boleh dibaca.');
  }
  if (!stat.isFile()) {
    throw new ExperimentError('INVALID_FILE', 'Path yang diberi bukan fail biasa.');
  }
  if (stat.size > maxBytes) {
    throw new ExperimentError('FILE_TOO_LARGE', 'Fail melebihi had attachment ' + maxBytes + ' bait.');
  }

  const stream = fs.createReadStream(resolvedPath);
  return readLimitedMp4({
    headers: {
      get(name) {
        const normalized = String(name).toLowerCase();
        if (normalized === 'content-type') return 'video/mp4';
        if (normalized === 'content-length') return String(stat.size);
        return null;
      }
    },
    body: Readable.toWeb(stream)
  }, maxBytes);
}

function safeFilename(title) {
  const base = String(title || 'youtube-video')
    .normalize('NFKC')
    .replace(/[\\/:*?"<>|\u0000-\u001f]/g, ' ')
    .replace(/\s+/g, ' ')
    .trim()
    .replace(/^\.+/, '')
    .trim()
    .replace(/\.mp4$/i, '')
    .slice(0, 90) || 'youtube-video';
  return base + '.mp4';
}

function safeMessageContent(title) {
  const cleanTitle = String(title || 'Video YouTube')
    .replace(/[\u0000-\u001f\u007f]/g, ' ')
    .replace(/\s+/g, ' ')
    .trim()
    .slice(0, 300) || 'Video YouTube';
  return cleanTitle;
}

async function sendMp4Attachment({ channelId, token, title, media }, options = {}) {
  const validChannelId = parseChannelId(channelId);
  const botToken = String(token || '').trim();
  if (!botToken) {
    throw new ExperimentError('MISSING_DISCORD_TOKEN', 'DISCORD_TOKEN belum diisi dalam .env.');
  }
  if (!media || !Buffer.isBuffer(media.buffer) || media.buffer.length < 12 ||
      media.buffer.toString('ascii', 4, 8) !== 'ftyp') {
    throw new ExperimentError('INVALID_MP4', 'Data MP4 untuk attachment tidak sah.');
  }

  const fetchImpl = options.fetchImpl || globalThis.fetch;
  if (typeof fetchImpl !== 'function') {
    throw new ExperimentError('DISCORD_SEND_FAILED', 'Node.js fetch tidak tersedia.');
  }

  const filename = safeFilename(title);
  const form = new FormData();
  form.append('payload_json', JSON.stringify({
    content: safeMessageContent(title),
    allowed_mentions: { parse: [] }
  }));
  form.append('files[0]', new Blob([media.buffer], { type: 'video/mp4' }), filename);

  let response;
  try {
    response = await fetchImpl(DISCORD_API_BASE + '/channels/' + validChannelId + '/messages', {
      method: 'POST',
      headers: { authorization: 'Bot ' + botToken },
      body: form,
      signal: abortSignal(options.timeoutMs || DISCORD_TIMEOUT_MS)
    });
  } catch (error) {
    throw new ExperimentError('DISCORD_SEND_FAILED', 'Permintaan Discord gagal: ' + String(error.message || error).slice(0, 240));
  }

  let payload = null;
  try { payload = await response.json(); } catch { /* Discord may return a non-JSON error body. */ }
  if (!response.ok) {
    const detail = payload && (payload.message || payload.code)
      ? String(payload.message || payload.code).slice(0, 220)
      : 'tiada butiran';
    throw new ExperimentError('DISCORD_SEND_FAILED', 'Discord API menolak attachment (HTTP ' + response.status + ': ' + detail + '). Semak permission Attach Files dan had fail channel.');
  }

  return {
    messageId: payload && typeof payload.id === 'string' ? payload.id : null,
    channelId: validChannelId,
    filename,
    bytes: media.bytes || media.buffer.length
  };
}

async function uploadLocalMp4(filePath, channelId, options = {}) {
  if (options.confirmRights !== true) {
    return {
      status: 'RIGHTS_CONFIRMATION_REQUIRED',
      reason: 'Sahkan bahawa kau mempunyai hak atau kebenaran untuk menghantar fail ini ke Discord.'
    };
  }

  let validChannelId;
  let token;
  let maxBytes;
  try {
    validChannelId = parseChannelId(channelId);
    token = String(options.token || process.env.DISCORD_TOKEN || '').trim();
    if (!token) throw new ExperimentError('MISSING_DISCORD_TOKEN', 'DISCORD_TOKEN belum diisi dalam .env.');
    maxBytes = options.maxBytes ?? parseUploadLimit();
  } catch (error) {
    return {
      status: error && error.code || 'INVALID_CONFIGURATION',
      reason: String(error && error.message || error).slice(0, 500)
    };
  }

  try {
    const media = await loadLocalMp4(filePath, { maxBytes });
    const title = options.title || path.basename(String(filePath), path.extname(String(filePath)));
    const sent = await sendMp4Attachment({
      channelId: validChannelId,
      token,
      title,
      media
    }, {
      fetchImpl: options.fetchImpl,
      timeoutMs: options.discordTimeoutMs || DISCORD_TIMEOUT_MS
    });

    return {
      status: 'ATTACHMENT_SENT',
      title,
      channelId: sent.channelId,
      messageId: sent.messageId,
      filename: sent.filename,
      bytes: sent.bytes,
      source: 'local-file'
    };
  } catch (error) {
    return {
      status: error && error.code || 'EXPERIMENT_FAILED',
      reason: String(error && error.message || error).slice(0, 600)
    };
  }
}

async function inspectAndSend(input, channelId, options = {}) {
  if (options.confirmRights !== true) {
    return {
      status: 'RIGHTS_CONFIRMATION_REQUIRED',
      reason: 'Sahkan pemilikan video atau kebenaran untuk memuat naik semula kandungannya.'
    };
  }

  let validChannelId;
  let token;
  let maxBytes;
  try {
    validChannelId = parseChannelId(channelId);
    token = String(options.token || process.env.DISCORD_TOKEN || '').trim();
    if (!token) throw new ExperimentError('MISSING_DISCORD_TOKEN', 'DISCORD_TOKEN belum diisi dalam .env.');
    maxBytes = options.maxBytes ?? parseUploadLimit();
  } catch (error) {
    return {
      status: error && error.code || 'INVALID_CONFIGURATION',
      reason: String(error && error.message || error).slice(0, 500)
    };
  }

  const inspectImpl = options.inspectPlaybackImpl || inspectPlayback;
  let inspected;
  try {
    inspected = await inspectImpl(input, options.inspectOptions || {});
  } catch (error) {
    return {
      status: 'INSPECTION_FAILED',
      reason: String(error && error.message || error).slice(0, 500)
    };
  }
  if (!inspected || inspected.status !== 'CANDIDATE_READY') {
    return {
      status: inspected && inspected.status || 'INSPECTION_FAILED',
      title: inspected && inspected.title || null,
      reason: inspected && inspected.reason || 'Tiada calon MP4 yang dibenarkan untuk diteruskan.'
    };
  }

  try {
    const media = await downloadProgressiveMp4(inspected.candidate, {
      fetchImpl: options.fetchImpl,
      maxBytes,
      timeoutMs: options.downloadTimeoutMs || DOWNLOAD_TIMEOUT_MS
    });
    const sent = await sendMp4Attachment({
      channelId: validChannelId,
      token,
      title: inspected.title,
      media
    }, {
      fetchImpl: options.fetchImpl,
      timeoutMs: options.discordTimeoutMs || DISCORD_TIMEOUT_MS
    });

    return {
      status: 'ATTACHMENT_SENT',
      title: inspected.title,
      videoId: inspected.videoId,
      channelId: sent.channelId,
      messageId: sent.messageId,
      filename: sent.filename,
      bytes: sent.bytes
    };
  } catch (error) {
    return {
      status: error && error.code || 'EXPERIMENT_FAILED',
      title: inspected.title,
      videoId: inspected.videoId,
      reason: String(error && error.message || error).slice(0, 600)
    };
  }
}

function printResult(result) {
  const lines = ['Status: ' + result.status];
  if (result.title) lines.push('Tajuk: ' + result.title);
  if (result.filename) lines.push('Fail: ' + result.filename);
  if (Number.isFinite(result.bytes)) lines.push('Saiz: ' + result.bytes + ' bait');
  if (result.messageId) lines.push('Discord Message ID: ' + result.messageId);
  if (result.reason) lines.push('Sebab: ' + result.reason);
  if (result.status === 'ATTACHMENT_SENT') lines.push('MP4 dihantar sebagai attachment. Semak player inline dalam Discord.');
  return lines.join('\n');
}

async function main(argv = process.argv.slice(2)) {
  const confirmRights = argv.includes('--confirm-rights');
  const args = argv.filter(argument => argument !== '--confirm-rights');
  let result;

  if (args[0] === '--file' && args.length === 3) {
    result = await uploadLocalMp4(args[1], args[2], { confirmRights: confirmRights });
  } else if (args.length === 2) {
    result = await inspectAndSend(args[0], args[1], { confirmRights: confirmRights });
  } else {
    process.stderr.write(
      'YouTube: node src/experiments/youtube-discord-attachment-experiment.js <URL-YouTube> <CHANNEL_ID> --confirm-rights\n' +
      'Fail tempatan: node src/experiments/youtube-discord-attachment-experiment.js --file <PATH_MP4> <CHANNEL_ID> --confirm-rights\n' +
      'Flag --confirm-rights mengesahkan hak/kebenaran menghantar kandungan sebagai attachment Discord.\n'
    );
    process.exitCode = 2;
    return;
  }

  process.stdout.write(printResult(result) + '\n');
  if (result.status !== 'ATTACHMENT_SENT') process.exitCode = 1;
}

if (require.main === module) {
  main().catch(error => {
    process.stderr.write('Eksperimen gagal: ' + String(error.message || error).slice(0, 500) + '\n');
    process.exitCode = 1;
  });
}

module.exports = {
  ExperimentError,
  parseChannelId,
  parseUploadLimit,
  validateMediaUrl,
  validateCandidate,
  readLimitedMp4,
  loadLocalMp4,
  downloadProgressiveMp4,
  safeFilename,
  safeMessageContent,
  sendMp4Attachment,
  uploadLocalMp4,
  inspectAndSend,
  printResult
};
