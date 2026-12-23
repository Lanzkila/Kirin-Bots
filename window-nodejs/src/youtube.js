'use strict';

const { spawn } = require('node:child_process');
const fs = require('node:fs/promises');
const os = require('node:os');
const path = require('node:path');
const { Readable, Transform } = require('node:stream');
const { pipeline } = require('node:stream/promises');

const OEMBED_ENDPOINT = 'https://www.youtube.com/oembed';
const OEMBED_TIMEOUT_MS = 12_000;
const YTDLP_TIMEOUT_MS = 45_000;
const DOWNLOAD_TIMEOUT_MS = 45_000;
const TRANSCODE_TIMEOUT_MS = 180_000;
const DEFAULT_MAX_SOURCE_BYTES = 256 * 1024 * 1024;
const MIN_MAX_SOURCE_BYTES = 16 * 1024 * 1024;
const MAX_CONFIGURED_SOURCE_BYTES = 512 * 1024 * 1024;
const DEFAULT_MAX_UPLOAD_BYTES = 19_000_000;
const MIN_MAX_UPLOAD_BYTES = 1024 * 1024;
const MAX_CONFIGURED_UPLOAD_BYTES = 24 * 1024 * 1024;
const MAX_REDIRECTS = 3;
const MAX_STDOUT_BYTES = 8 * 1024 * 1024;
const MAX_STDERR_BYTES = 64 * 1024;
const LIVE_METADATA_TIMEOUT_MS = 25_000;
const LIVE_PANEL_FOOTER = 'Kirin-Bots · YouTube Live';
const LIVE_PANEL_REFRESH_PREFIX = 'kirin:ytlive:refresh:';
const VIDEO_PANEL_FOOTER = 'Kirin-Bots · YouTube Video';
const VIDEO_PANEL_REFRESH_PREFIX = 'kirin:ytvideo:refresh:';
const VIDEO_PLAYER_PANEL_FOOTER = 'Kirin-Bots · YouTube Video Player';
const VIDEO_ID_PATTERN = /^[A-Za-z0-9_-]{11}$/;
// YouTube Music watch links carry the same video ID. Normalize them to the
// regular YouTube watch URL so /yt uses Discord's video thumbnail/player, never audio playback.
const YOUTUBE_HOSTS = new Set([
  'youtube.com',
  'www.youtube.com',
  'm.youtube.com',
  'music.youtube.com',
  'youtu.be'
]);

class YouTubeError extends Error {
  constructor(code, message) {
    super(message);
    this.name = 'YouTubeError';
    this.code = code;
  }
}

function parseYouTubeUrl(input) {
  let url;
  try {
    url = new URL(String(input || '').trim());
  } catch {
    throw new YouTubeError('INVALID_YOUTUBE_URL', 'Masukkan pautan video YouTube yang sah.');
  }

  const hostname = url.hostname.toLowerCase();
  if (url.protocol !== 'https:' || !YOUTUBE_HOSTS.has(hostname) ||
      url.username || url.password || url.port) {
    throw new YouTubeError('INVALID_YOUTUBE_URL', 'Command /yt hanya menerima pautan HTTPS YouTube.');
  }

  const segments = url.pathname.split('/').filter(Boolean);
  let videoId = '';

  if (hostname === 'youtu.be') {
    videoId = segments[0] || '';
  } else if (url.pathname === '/watch' || url.pathname === '/watch/') {
    videoId = url.searchParams.get('v') || '';
  } else if (['live', 'shorts', 'embed', 'v'].includes(segments[0])) {
    videoId = segments[1] || '';
  }

  if (!VIDEO_ID_PATTERN.test(videoId)) {
    throw new YouTubeError('INVALID_VIDEO_ID', 'Pautan mesti menuju kepada satu video, bukan channel atau playlist.');
  }

  return {
    videoId,
    canonicalUrl: 'https://www.youtube.com/watch?v=' + videoId
  };
}

function isYouTubeLiveUrl(input) {
  try {
    parseYouTubeUrl(input);
    const url = new URL(String(input || '').trim());
    const segments = url.pathname.split('/').filter(Boolean);
    return url.hostname !== 'youtu.be' && segments[0] === 'live';
  } catch {
    return false;
  }
}

function parseSourceLimit(value = process.env.KIRIN_YOUTUBE_MAX_SOURCE_BYTES) {
  if (value == null || value === '') return DEFAULT_MAX_SOURCE_BYTES;
  const limit = Number(value);
  if (!Number.isSafeInteger(limit) ||
      limit < MIN_MAX_SOURCE_BYTES ||
      limit > MAX_CONFIGURED_SOURCE_BYTES) {
    throw new YouTubeError(
      'INVALID_SOURCE_LIMIT',
      'KIRIN_YOUTUBE_MAX_SOURCE_BYTES mesti antara 16 MiB hingga 512 MiB.'
    );
  }
  return limit;
}

function parseUploadLimit(value = process.env.KIRIN_YOUTUBE_MAX_UPLOAD_BYTES) {
  if (value == null || value === '') return DEFAULT_MAX_UPLOAD_BYTES;
  const limit = Number(value);
  if (!Number.isSafeInteger(limit) ||
      limit < MIN_MAX_UPLOAD_BYTES ||
      limit > MAX_CONFIGURED_UPLOAD_BYTES) {
    throw new YouTubeError(
      'INVALID_UPLOAD_LIMIT',
      'KIRIN_YOUTUBE_MAX_UPLOAD_BYTES mesti antara 1 MiB hingga 24 MiB.'
    );
  }
  return limit;
}

function timeoutSignal(timeoutMs) {
  return AbortSignal.timeout(timeoutMs);
}

async function checkEmbeddability(parsed, options = {}) {
  if (!parsed || !VIDEO_ID_PATTERN.test(String(parsed.videoId || '')) ||
      typeof parsed.canonicalUrl !== 'string') {
    return {
      status: 'PRECHECK_FAILED',
      reason: 'Maklumat video untuk semakan embedding tidak sah.'
    };
  }

  const fetchImpl = options.fetchImpl || globalThis.fetch;
  if (typeof fetchImpl !== 'function') {
    return {
      status: 'PRECHECK_UNAVAILABLE',
      reason: 'Fetch API Node.js tidak tersedia.'
    };
  }

  const endpoint = new URL(OEMBED_ENDPOINT);
  endpoint.searchParams.set('url', parsed.canonicalUrl);
  endpoint.searchParams.set('format', 'json');

  let response;
  try {
    response = await fetchImpl(endpoint, {
      method: 'GET',
      headers: { accept: 'application/json' },
      signal: timeoutSignal(options.timeoutMs || OEMBED_TIMEOUT_MS)
    });
  } catch (error) {
    return {
      status: 'PRECHECK_UNAVAILABLE',
      reason: 'Semakan YouTube gagal: ' + String(error && error.message || error).slice(0, 240)
    };
  }

  if (response.status === 401) {
    return {
      status: 'PRECHECK_UNAVAILABLE',
      reason: 'YouTube oEmbed memulangkan HTTP 401. Respons ini tidak membuktikan embedding disekat dan status video belum dapat dipastikan; proses dihentikan.'
    };
  }
  if (response.status === 403) {
    return {
      status: 'ACCESS_RESTRICTED',
      reason: 'YouTube menolak akses oEmbed (HTTP 403). Puncanya tidak dapat disahkan; proses dihentikan.'
    };
  }
  if (response.status === 404) {
    return {
      status: 'VIDEO_UNAVAILABLE',
      reason: 'Video tidak tersedia menurut YouTube.'
    };
  }
  if (!response.ok) {
    return {
      status: response.status === 429 || response.status >= 500
        ? 'PRECHECK_UNAVAILABLE'
        : 'PRECHECK_FAILED',
      reason: 'YouTube oEmbed memulangkan HTTP ' + response.status + '.'
    };
  }

  let metadata;
  try {
    metadata = await response.json();
  } catch {
    return {
      status: 'PRECHECK_FAILED',
      reason: 'Respons oEmbed YouTube bukan JSON yang sah.'
    };
  }

  if (!metadata || typeof metadata !== 'object' ||
      typeof metadata.title !== 'string' ||
      !metadata.title.trim()) {
    return {
      status: 'PRECHECK_FAILED',
      reason: 'YouTube tidak memulangkan metadata video yang sah.'
    };
  }

  return {
    status: 'EMBEDDING_ALLOWED',
    title: metadata.title.trim().slice(0, 300),
    author: typeof metadata.author_name === 'string'
      ? metadata.author_name.trim().slice(0, 160)
      : null
  };
}

function validateMediaUrl(value) {
  let url;
  try {
    url = new URL(String(value || ''));
  } catch {
    throw new YouTubeError('INVALID_MEDIA_URL', 'URL media tidak sah.');
  }

  const host = url.hostname.toLowerCase();
  if (url.protocol !== 'https:' ||
      !/(^|\.)googlevideo\.com$/.test(host) ||
      url.username || url.password || url.port) {
    throw new YouTubeError(
      'INVALID_MEDIA_URL',
      'Sumber media mesti HTTPS daripada googlevideo.com.'
    );
  }
  return url;
}

function progressiveFormats(formats) {
  if (!Array.isArray(formats)) return [];

  return formats.filter(format => {
    if (!format || typeof format !== 'object') return false;
    const protocol = String(format.protocol || '').toLowerCase();
    const extension = String(format.ext || '').toLowerCase();
    const audioCodec = String(format.acodec || '').toLowerCase();
    const videoCodec = String(format.vcodec || '').toLowerCase();

    if (extension !== 'mp4' ||
        protocol !== 'https' ||
        !audioCodec || audioCodec === 'none' ||
        !videoCodec || videoCodec === 'none' ||
        format.has_drm === true) {
      return false;
    }

    try {
      validateMediaUrl(format.url);
      return true;
    } catch {
      return false;
    }
  });
}

function formatSize(format) {
  const exact = Number(format.filesize);
  if (Number.isSafeInteger(exact) && exact > 0) return exact;
  const approximate = Number(format.filesize_approx);
  if (Number.isSafeInteger(approximate) && approximate > 0) return approximate;
  return null;
}

function selectProgressiveMp4(formats, maxBytes = DEFAULT_MAX_UPLOAD_BYTES) {
  const eligible = progressiveFormats(formats);
  if (eligible.length === 0) return null;

  const fits = eligible.filter(format => {
    const size = formatSize(format);
    return size == null || size <= maxBytes;
  });

  if (fits.length === 0) return null;

  fits.sort((a, b) => {
    const heightDifference = (Number(b.height) || 0) - (Number(a.height) || 0);
    if (heightDifference !== 0) return heightDifference;
    const fpsDifference = (Number(b.fps) || 0) - (Number(a.fps) || 0);
    if (fpsDifference !== 0) return fpsDifference;
    return (formatSize(a) || Number.MAX_SAFE_INTEGER) -
      (formatSize(b) || Number.MAX_SAFE_INTEGER);
  });

  const selected = fits[0];
  return {
    formatId: String(selected.format_id || ''),
    url: selected.url,
    videoCodec: String(selected.vcodec),
    audioCodec: String(selected.acodec),
    height: Number.isFinite(Number(selected.height)) ? Number(selected.height) : null,
    width: Number.isFinite(Number(selected.width)) ? Number(selected.width) : null,
    filesize: formatSize(selected)
  };
}

function selectCompressionSource(formats, maxSourceBytes = DEFAULT_MAX_SOURCE_BYTES) {
  const eligible = progressiveFormats(formats).filter(format => {
    const size = formatSize(format);
    return size == null || size <= maxSourceBytes;
  });
  if (eligible.length === 0) return null;

  eligible.sort((a, b) => {
    const sizeDifference = (formatSize(a) || Number.MAX_SAFE_INTEGER) -
      (formatSize(b) || Number.MAX_SAFE_INTEGER);
    if (sizeDifference !== 0) return sizeDifference;
    return (Number(a.height) || Number.MAX_SAFE_INTEGER) -
      (Number(b.height) || Number.MAX_SAFE_INTEGER);
  });

  const selected = eligible[0];
  return {
    formatId: String(selected.format_id || ''),
    url: selected.url,
    videoCodec: String(selected.vcodec),
    audioCodec: String(selected.acodec),
    height: Number.isFinite(Number(selected.height)) ? Number(selected.height) : null,
    width: Number.isFinite(Number(selected.width)) ? Number(selected.width) : null,
    filesize: formatSize(selected)
  };
}

function runYtDlp(canonicalUrl, options = {}) {
  const spawnImpl = options.spawnImpl || spawn;
  const executable = String(options.ytdlpPath || process.env.YTDLP_PATH || 'yt-dlp').trim();
  const timeoutMs = options.timeoutMs || YTDLP_TIMEOUT_MS;
  const args = [
    '--js-runtimes', 'node',
    '--ignore-config',
    '--no-warnings',
    '--no-progress',
    '--no-call-home',
    '--no-playlist',
    '--skip-download',
    '--dump-single-json',
    '--socket-timeout', '15',
    canonicalUrl
  ];

  return new Promise((resolve, reject) => {
    let child;
    let settled = false;
    let stdout = '';
    let stderr = '';
    let stdoutBytes = 0;
    let stderrBytes = 0;
    let timer;

    const finish = (error, value) => {
      if (settled) return;
      settled = true;
      if (timer) clearTimeout(timer);
      if (error) reject(error);
      else resolve(value);
    };

    try {
      child = spawnImpl(executable, args, {
        stdio: ['ignore', 'pipe', 'pipe'],
        windowsHide: true
      });
    } catch (error) {
      finish(new YouTubeError(
        'EXTRACTION_FAILED',
        'yt-dlp tidak dapat dimulakan: ' + String(error && error.message || error).slice(0, 240)
      ));
      return;
    }

    if (!child || !child.stdout || !child.stderr ||
        typeof child.on !== 'function') {
      finish(new YouTubeError('EXTRACTION_FAILED', 'Proses yt-dlp tidak menghasilkan pipe output yang sah.'));
      if (child && typeof child.kill === 'function') child.kill();
      return;
    }

    child.stdout.on('data', chunk => {
      if (settled) return;
      const data = Buffer.isBuffer(chunk) ? chunk : Buffer.from(chunk);
      stdoutBytes += data.length;
      if (stdoutBytes > MAX_STDOUT_BYTES) {
        if (typeof child.kill === 'function') child.kill();
        finish(new YouTubeError('EXTRACTION_OUTPUT_TOO_LARGE', 'Output metadata yt-dlp melebihi had.'));
        return;
      }
      stdout += data.toString('utf8');
    });

    child.stderr.on('data', chunk => {
      if (settled) return;
      const data = Buffer.isBuffer(chunk) ? chunk : Buffer.from(chunk);
      const remaining = MAX_STDERR_BYTES - stderrBytes;
      if (remaining <= 0) return;
      const limited = data.subarray(0, remaining);
      stderr += limited.toString('utf8');
      stderrBytes += limited.length;
    });

    child.on('error', error => {
      finish(new YouTubeError(
        'EXTRACTION_FAILED',
        'yt-dlp gagal dijalankan: ' + String(error && error.message || error).slice(0, 240)
      ));
    });

    child.on('close', code => {
      if (settled) return;
      if (code !== 0) {
        const detail = stderr.trim() || 'yt-dlp keluar dengan kod ' + code + '.';
        if (/playback on other websites has been disabled|embedding.*disabled|embed.*disabled/i.test(detail)) {
          finish(new YouTubeError('EMBEDDING_RESTRICTED', 'Pemilik video menyekat playback di laman luar.'));
        } else if (/private video|video unavailable|has been removed/i.test(detail)) {
          finish(new YouTubeError('VIDEO_UNAVAILABLE', 'yt-dlp melaporkan video tidak tersedia.'));
        } else if (/sign in to confirm|login required|members.only|members-only/i.test(detail)) {
          finish(new YouTubeError('ACCESS_RESTRICTED', 'Video memerlukan akses akaun atau keahlian. Bot tidak akan cuba log masuk.'));
        } else {
          finish(new YouTubeError('EXTRACTION_FAILED', 'yt-dlp gagal membaca video: ' + detail.slice(0, 420)));
        }
        return;
      }

      try {
        const metadata = JSON.parse(stdout.trim());
        if (!metadata || typeof metadata !== 'object' || Array.isArray(metadata)) {
          throw new Error('Metadata bukan objek JSON.');
        }
        finish(null, metadata);
      } catch (error) {
        finish(new YouTubeError(
          'EXTRACTION_FAILED',
          'Output metadata yt-dlp tidak sah: ' + String(error && error.message || error).slice(0, 160)
        ));
      }
    });

    timer = setTimeout(() => {
      if (typeof child.kill === 'function') child.kill();
      finish(new YouTubeError('EXTRACTION_TIMEOUT', 'Pemeriksaan yt-dlp melebihi had masa.'));
    }, timeoutMs);
  });
}

async function inspectYouTube(input, options = {}) {
  let parsed;
  try {
    parsed = parseYouTubeUrl(input);
  } catch (error) {
    return {
      status: error.code || 'INVALID_YOUTUBE_URL',
      reason: error.message
    };
  }

  let maxBytes;
  try {
    maxBytes = options.maxBytes ?? parseUploadLimit();
  } catch (error) {
    return {
      status: error.code || 'INVALID_UPLOAD_LIMIT',
      reason: error.message
    };
  }

  const precheck = await checkEmbeddability(parsed, {
    fetchImpl: options.fetchImpl,
    timeoutMs: options.precheckTimeoutMs
  });

  if (precheck.status !== 'EMBEDDING_ALLOWED') {
    return {
      status: precheck.status,
      videoId: parsed.videoId,
      watchUrl: parsed.canonicalUrl,
      reason: precheck.reason
    };
  }

  let metadata;
  try {
    metadata = await runYtDlp(parsed.canonicalUrl, {
      spawnImpl: options.spawnImpl,
      ytdlpPath: options.ytdlpPath,
      timeoutMs: options.extractionTimeoutMs
    });
  } catch (error) {
    return {
      status: error.code || 'EXTRACTION_FAILED',
      videoId: parsed.videoId,
      watchUrl: parsed.canonicalUrl,
      title: precheck.title,
      reason: error.message
    };
  }

  const title = typeof metadata.title === 'string' && metadata.title.trim()
    ? metadata.title.trim().slice(0, 300)
    : precheck.title;
  const liveStatus = String(metadata.live_status || '').toLowerCase();
  const liveLifecycleDetected = metadata.is_live === true ||
    metadata.is_upcoming === true ||
    metadata.was_live === true ||
    ['is_live', 'is_upcoming', 'was_live', 'post_live', 'is_post_live', 'ended'].includes(liveStatus);

  if (liveLifecycleDetected) {
    const resolvedLiveStatus = liveStatus ||
      (metadata.is_upcoming === true ? 'is_upcoming' :
        metadata.was_live === true ? 'was_live' : 'is_live');
    return {
      status: 'LIVE_STREAM_DETECTED',
      videoId: parsed.videoId,
      watchUrl: parsed.canonicalUrl,
      title,
      liveStatus: resolvedLiveStatus,
      liveMetadata: {
        title,
        channel: metadata.channel || metadata.uploader || metadata.creator || null,
        description: metadata.description || null,
        thumbnail: metadata.thumbnail || null,
        thumbnails: metadata.thumbnails || null,
        is_live: metadata.is_live === true,
        is_upcoming: metadata.is_upcoming === true,
        was_live: metadata.was_live === true,
        live_status: resolvedLiveStatus,
        concurrent_view_count: metadata.concurrent_view_count ?? null,
        duration: metadata.duration ?? null,
        release_timestamp: metadata.release_timestamp ?? null
      },
      reason: 'Siaran atau arkib YouTube Live dikesan dan dihantar menggunakan panel YouTube Live.'
    };
  }

  const candidates = progressiveFormats(metadata.formats);
  const candidate = selectProgressiveMp4(metadata.formats, maxBytes);
  const maxSourceBytes = options.maxSourceBytes ?? DEFAULT_MAX_SOURCE_BYTES;
  const compressionCandidate = candidate || selectCompressionSource(metadata.formats, maxSourceBytes);
  const videoMetadata = {
    title,
    channel: metadata.channel || metadata.uploader || metadata.creator || precheck.author || null,
    description: metadata.description || null,
    thumbnail: metadata.thumbnail || null,
    thumbnails: metadata.thumbnails || null,
    duration: metadata.duration ?? null,
    height: (candidate || compressionCandidate)?.height ?? null
  };

  if (!candidate) {
    const allKnownTooLarge = candidates.length > 0 &&
      candidates.every(format => formatSize(format) != null && formatSize(format) > maxBytes);
    if (allKnownTooLarge && compressionCandidate) {
      return {
        status: 'COMPRESS_REQUIRED',
        videoId: parsed.videoId,
        watchUrl: parsed.canonicalUrl,
        title,
        author: precheck.author,
        compressionCandidate,
        videoMetadata,
        reason: 'Semua MP4 progresif melebihi had attachment; video akan dimampatkan menggunakan FFmpeg.'
      };
    }
    return {
      status: allKnownTooLarge ? 'FILE_TOO_LARGE' : 'NO_DISCORD_FRIENDLY_MP4',
      videoId: parsed.videoId,
      watchUrl: parsed.canonicalUrl,
      title,
      liveStatus: metadata.live_status || (metadata.is_live ? 'is_live' : null),
      reason: allKnownTooLarge
        ? 'Semua MP4 progresif melebihi had attachment dan saiz sumber melebihi had pemprosesan ' + maxSourceBytes + ' bait.'
        : metadata.is_live || metadata.live_status === 'is_live'
          ? 'Live stream tidak menyediakan satu MP4 progresif dengan audio dan video.'
          : 'Tiada MP4 progresif yang sesuai dengan audio dan video dalam satu fail.'
    };
  }

  return {
    status: 'CANDIDATE_READY',
    videoId: parsed.videoId,
    watchUrl: parsed.canonicalUrl,
    title,
    author: precheck.author,
    candidate,
    compressionCandidate,
    videoMetadata
  };
}

async function cancelBody(response) {
  if (response && response.body && typeof response.body.cancel === 'function') {
    await response.body.cancel().catch(() => {});
  }
}

async function readLimitedMp4(response, maxBytes) {
  const contentType = String(response.headers?.get?.('content-type') || '').toLowerCase();
  if (contentType && !contentType.includes('video/mp4') &&
      !contentType.includes('application/octet-stream')) {
    await cancelBody(response);
    throw new YouTubeError('INVALID_MEDIA_TYPE', 'CDN tidak memulangkan kandungan MP4.');
  }

  const contentLengthHeader = response.headers?.get?.('content-length');
  const contentLength = contentLengthHeader == null ? null : Number(contentLengthHeader);
  if (contentLength != null && Number.isFinite(contentLength) && contentLength > maxBytes) {
    await cancelBody(response);
    throw new YouTubeError('FILE_TOO_LARGE', 'MP4 melebihi had attachment ' + maxBytes + ' bait.');
  }
  if (!response.body) {
    throw new YouTubeError('EMPTY_MEDIA', 'Respons media tidak mempunyai kandungan.');
  }

  const chunks = [];
  let totalBytes = 0;
  const limiter = new Transform({
    transform(chunk, encoding, callback) {
      const data = Buffer.isBuffer(chunk) ? chunk : Buffer.from(chunk, encoding);
      totalBytes += data.length;
      if (totalBytes > maxBytes) {
        callback(new YouTubeError('FILE_TOO_LARGE', 'MP4 melebihi had attachment ' + maxBytes + ' bait.'));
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
    throw new YouTubeError(
      'MEDIA_DOWNLOAD_FAILED',
      'Aliran muat turun MP4 terhenti: ' + String(error && error.message || error).slice(0, 220)
    );
  }

  const buffer = Buffer.concat(chunks, totalBytes);
  if (buffer.length < 12 || buffer.toString('ascii', 4, 8) !== 'ftyp') {
    throw new YouTubeError('INVALID_MP4', 'Data yang diterima bukan fail MP4 yang sah.');
  }
  return { buffer, bytes: totalBytes };
}


async function runFfmpegEncode(inputBuffer, outputPath, videoKbps, maxWidth, options = {}) {
  const spawnImpl = options.spawnImpl || spawn;
  const executable = String(options.ffmpegPath || process.env.FFMPEG_PATH || 'ffmpeg').trim();
  const audioKbps = options.audioKbps || 48;
  const args = [
    '-hide_banner',
    '-loglevel', 'error',
    '-y',
    '-i', 'pipe:0',
    '-map', '0:v:0',
    '-map', '0:a:0?',
    '-sn',
    '-dn',
    '-vf', "scale='min(" + maxWidth + ",iw)':-2",
    '-c:v', 'libx264',
    '-preset', 'ultrafast',
    '-b:v', videoKbps + 'k',
    '-maxrate', videoKbps + 'k',
    '-bufsize', Math.max(videoKbps * 2, 128) + 'k',
    '-pix_fmt', 'yuv420p',
    '-c:a', 'aac',
    '-b:a', audioKbps + 'k',
    '-ar', '44100',
    '-ac', '2',
    '-movflags', '+faststart',
    '-f', 'mp4',
    outputPath
  ];

  let child;
  try {
    child = spawnImpl(executable, args, {
      stdio: ['pipe', 'ignore', 'pipe'],
      windowsHide: true
    });
  } catch (error) {
    throw new YouTubeError('FFMPEG_NOT_AVAILABLE',
      'FFmpeg tidak dapat dimulakan: ' + String(error && error.message || error).slice(0, 200));
  }

  if (!child || !child.stdin || !child.stderr || typeof child.on !== 'function') {
    if (child && typeof child.kill === 'function') child.kill();
    throw new YouTubeError('TRANSCODE_FAILED', 'Proses FFmpeg tidak menyediakan pipe input/output yang sah.');
  }

  let stderr = '';
  let processError = null;
  child.stderr.on('data', chunk => {
    const value = Buffer.isBuffer(chunk) ? chunk.toString('utf8') : String(chunk);
    stderr = (stderr + value).slice(-MAX_STDERR_BYTES);
  });

  const closed = new Promise((resolve, reject) => {
    child.once('error', error => {
      processError = error;
      reject(new YouTubeError(
        error && error.code === 'ENOENT' ? 'FFMPEG_NOT_AVAILABLE' : 'TRANSCODE_FAILED',
        'FFmpeg gagal dijalankan: ' + String(error && error.message || error).slice(0, 220)
      ));
    });
    child.once('close', (code, signal) => {
      if (code === 0) resolve();
      else reject(new YouTubeError(
        'TRANSCODE_FAILED',
        'FFmpeg gagal mengekod MP4 (exit ' + code + (signal ? ', ' + signal : '') + '). ' +
          stderr.trim().slice(-260)
      ));
    });
  });

  let timeout;
  const stopChild = () => {
    if (child.stdin && !child.stdin.destroyed) child.stdin.destroy();
    if (typeof child.kill === 'function' && !child.killed) child.kill();
  };

  // Start feeding FFmpeg and observing process exit at the same time.
  // Promise.all attaches rejection handlers to both operations immediately.
  const inputPipeline = pipeline(Readable.from([inputBuffer]), child.stdin);
  const encodeOperation = Promise.all([inputPipeline, closed]);
  const timeoutPromise = new Promise((_, reject) => {
    timeout = setTimeout(() => {
      reject(new YouTubeError('TRANSCODE_TIMEOUT', 'Pemampatan video melebihi had masa.'));
      stopChild();
    }, options.timeoutMs || TRANSCODE_TIMEOUT_MS);
  });

  try {
    await Promise.race([encodeOperation, timeoutPromise]);
  } catch (error) {
    stopChild();
    if (processError && processError.code === 'ENOENT') {
      throw new YouTubeError('FFMPEG_NOT_AVAILABLE', 'FFmpeg tidak ditemui. Pasang FFmpeg atau tetapkan FFMPEG_PATH.');
    }
    if (error && error.code === 'EPIPE') {
      throw new YouTubeError('TRANSCODE_FAILED', 'FFmpeg menutup input terlalu awal. ' + stderr.trim().slice(-220));
    }
    if (error && error.code) throw error;
    throw new YouTubeError('TRANSCODE_FAILED',
      'Aliran input FFmpeg gagal: ' + String(error && error.message || error).slice(0, 220));
  } finally {
    if (timeout) clearTimeout(timeout);
  }
}

async function transcodeMp4ForDiscord(inputBuffer, options = {}) {
  const maxBytes = options.maxBytes ?? DEFAULT_MAX_UPLOAD_BYTES;
  const duration = Number(options.duration);
  if (!Buffer.isBuffer(inputBuffer) || inputBuffer.length < 12 ||
      inputBuffer.toString('ascii', 4, 8) !== 'ftyp') {
    throw new YouTubeError('INVALID_MP4', 'Sumber pemampatan bukan MP4 yang sah.');
  }
  if (!Number.isSafeInteger(maxBytes) || maxBytes <= 0) {
    throw new YouTubeError('INVALID_UPLOAD_LIMIT', 'Had output pemampatan tidak sah.');
  }
  if (!Number.isFinite(duration) || duration <= 0) {
    throw new YouTubeError('TRANSCODE_METADATA_MISSING', 'Durasi video tidak tersedia untuk mengira bitrate output.');
  }

  const directory = await fs.mkdtemp(path.join(os.tmpdir(), 'kirin-youtube-'));
  const outputPath = path.join(directory, 'youtube-compressed.mp4');
  const audioKbps = 48;
  const targetKbps = Math.floor((maxBytes * 8 * 0.86) / (duration * 1000));
  const baseVideoKbps = Math.max(48, targetKbps - audioKbps);
  const attempts = [1, 0.84, 0.68, 0.54];
  const deadline = Date.now() + (options.timeoutMs || TRANSCODE_TIMEOUT_MS);

  try {
    for (const factor of attempts) {
      const remainingMs = deadline - Date.now();
      if (remainingMs <= 0) {
        throw new YouTubeError('TRANSCODE_TIMEOUT', 'Jumlah masa pemampatan video melebihi had.');
      }
      await fs.rm(outputPath, { force: true });
      const videoKbps = Math.max(40, Math.floor(baseVideoKbps * factor));
      const maxWidth = videoKbps < 160 ? 426
        : videoKbps < 280 ? 640
          : videoKbps < 560 ? 854 : 1280;

      await runFfmpegEncode(inputBuffer, outputPath, videoKbps, maxWidth, {
        spawnImpl: options.spawnImpl,
        ffmpegPath: options.ffmpegPath,
        audioKbps: videoKbps < 100 ? 32 : audioKbps,
        timeoutMs: remainingMs
      });

      const stat = await fs.stat(outputPath).catch(() => null);
      if (!stat || !stat.isFile() || stat.size < 12) {
        throw new YouTubeError('TRANSCODE_FAILED', 'FFmpeg tidak menghasilkan fail output MP4 yang sah.');
      }
      if (stat.size > maxBytes) continue;

      const buffer = await fs.readFile(outputPath);
      if (buffer.toString('ascii', 4, 8) !== 'ftyp') {
        throw new YouTubeError('INVALID_MP4', 'Output FFmpeg bukan MP4 yang sah.');
      }
      const sourceWidth = Number(options.sourceWidth);
      const sourceHeight = Number(options.sourceHeight);
      const outputWidth = Number.isFinite(sourceWidth) && sourceWidth > 0
        ? Math.min(sourceWidth, maxWidth)
        : maxWidth;
      const outputHeight = Number.isFinite(sourceWidth) && sourceWidth > 0 &&
        Number.isFinite(sourceHeight) && sourceHeight > 0
        ? Math.round((outputWidth * sourceHeight / sourceWidth) / 2) * 2
        : Math.round((outputWidth * 9 / 16) / 2) * 2;
      return {
        buffer,
        bytes: buffer.length,
        compressed: true,
        height: outputHeight
      };
    }

    throw new YouTubeError('TRANSCODE_TARGET_NOT_MET',
      'Video masih melebihi had selepas empat percubaan pemampatan. Had semasa ' + maxBytes + ' bait.');
  } finally {
    await fs.rm(directory, { recursive: true, force: true }).catch(() => {});
  }
}


async function downloadWithYtDlp(canonicalUrl, candidate, options = {}) {
  const parsed = parseYouTubeUrl(canonicalUrl);
  const formatId = String(candidate && candidate.formatId || '').trim();
  const maxBytes = options.maxBytes ?? DEFAULT_MAX_UPLOAD_BYTES;
  const timeoutMs = options.timeoutMs || 180_000;
  const spawnImpl = options.spawnImpl || spawn;
  const executable = String(options.ytdlpPath || process.env.YTDLP_PATH || 'yt-dlp').trim();

  if (!formatId || formatId.length > 64 || !/^[A-Za-z0-9][A-Za-z0-9._+-]{0,63}$/.test(formatId)) {
    throw new YouTubeError('INVALID_FORMAT_ID', 'ID format MP4 yt-dlp tidak sah.');
  }
  if (!Number.isSafeInteger(maxBytes) || maxBytes <= 0) {
    throw new YouTubeError('INVALID_UPLOAD_LIMIT', 'Had muat turun MP4 tidak sah.');
  }

  const directory = await fs.mkdtemp(path.join(os.tmpdir(), 'kirin-youtube-download-'));
  const outputTemplate = path.join(directory, 'video.%(ext)s');

  try {
    const args = [
      '--js-runtimes', 'node',
      '--ignore-config',
      '--no-warnings',
      '--no-progress',
      '--no-call-home',
      '--no-playlist',
      '--abort-on-error',
      '--format', formatId,
      '--max-filesize', String(maxBytes),
      '--no-part',
      '--output', outputTemplate,
      parsed.canonicalUrl
    ];

    await new Promise((resolve, reject) => {
      let child;
      let settled = false;
      let stderr = '';
      let timer = null;

      const finish = (error) => {
        if (settled) return;
        settled = true;
        if (timer) clearTimeout(timer);
        if (error) reject(error);
        else resolve();
      };

      try {
        child = spawnImpl(executable, args, {
          stdio: ['ignore', 'ignore', 'pipe'],
          windowsHide: true
        });
      } catch (error) {
        finish(new YouTubeError(
          'YTDLP_DOWNLOAD_FAILED',
          'yt-dlp tidak dapat memulakan muat turun: ' +
            String(error && error.message || error).slice(0, 220)
        ));
        return;
      }

      if (!child || !child.stderr || typeof child.on !== 'function') {
        if (child && typeof child.kill === 'function') child.kill();
        finish(new YouTubeError(
          'YTDLP_DOWNLOAD_FAILED',
          'Proses yt-dlp tidak menghasilkan saluran ralat yang sah.'
        ));
        return;
      }

      child.stderr.on('data', chunk => {
        const data = Buffer.isBuffer(chunk) ? chunk : Buffer.from(chunk);
        const remaining = MAX_STDERR_BYTES - Buffer.byteLength(stderr);
        if (remaining > 0) stderr += data.subarray(0, remaining).toString('utf8');
      });

      child.on('error', error => {
        finish(new YouTubeError(
          'YTDLP_DOWNLOAD_FAILED',
          'Proses muat turun yt-dlp gagal: ' +
            String(error && error.message || error).slice(0, 220)
        ));
      });

      child.on('close', code => {
        if (code === 0) {
          finish(null);
          return;
        }

        const detail = stderr
          .replace(/https?:\/\/\S+/gi, '[URL media]')
          .trim()
          .slice(0, 320);
        if (/larger than max-filesize|maximum file size/i.test(detail)) {
          finish(new YouTubeError(
            'FILE_TOO_LARGE',
            'MP4 melebihi had muat turun ' + maxBytes + ' bait.'
          ));
          return;
        }

        finish(new YouTubeError(
          'YTDLP_DOWNLOAD_FAILED',
          'yt-dlp gagal memuat turun MP4' +
            (detail ? ': ' + detail : ' (kod keluar ' + code + ').')
        ));
      });

      timer = setTimeout(() => {
        if (child && typeof child.kill === 'function') child.kill();
        finish(new YouTubeError(
          'YTDLP_DOWNLOAD_TIMEOUT',
          'Muat turun terus melalui yt-dlp melebihi had masa.'
        ));
      }, timeoutMs);
    });

    const entries = await fs.readdir(directory);
    const mp4Files = entries.filter(name => path.extname(name).toLowerCase() === '.mp4');
    if (mp4Files.length !== 1) {
      throw new YouTubeError(
        'YTDLP_DOWNLOAD_EMPTY',
        'yt-dlp tidak menghasilkan satu fail MP4 yang sah.'
      );
    }

    const outputPath = path.join(directory, mp4Files[0]);
    const stat = await fs.stat(outputPath);
    if (!stat.isFile() || stat.size < 12) {
      throw new YouTubeError('INVALID_MP4', 'Fail hasil yt-dlp kosong atau tidak lengkap.');
    }
    if (stat.size > maxBytes) {
      throw new YouTubeError(
        'FILE_TOO_LARGE',
        'MP4 melebihi had muat turun ' + maxBytes + ' bait.'
      );
    }

    const buffer = await fs.readFile(outputPath);
    if (buffer.toString('ascii', 4, 8) !== 'ftyp') {
      throw new YouTubeError('INVALID_MP4', 'yt-dlp tidak menghasilkan kandungan MP4 yang sah.');
    }

    return {
      buffer,
      bytes: buffer.length,
      compressed: false,
      height: Number.isFinite(Number(candidate.height)) ? Number(candidate.height) : null,
      width: Number.isFinite(Number(candidate.width)) ? Number(candidate.width) : null
    };
  } finally {
    await fs.rm(directory, { recursive: true, force: true }).catch(() => {});
  }
}

async function downloadYouTubeCandidate(parsed, candidate, options = {}) {
  const maxBytes = options.maxBytes ?? DEFAULT_MAX_UPLOAD_BYTES;
  try {
    return await downloadProgressiveMp4(candidate, {
      fetchImpl: options.fetchImpl,
      maxBytes,
      timeoutMs: options.timeoutMs
    });
  } catch (error) {
    if (!error || !['MEDIA_DOWNLOAD_FAILED', 'MEDIA_REDIRECT_FAILED'].includes(error.code)) {
      throw error;
    }

    return downloadWithYtDlp(parsed.canonicalUrl, candidate, {
      maxBytes,
      timeoutMs: options.ytdlpDownloadTimeoutMs,
      ytdlpPath: options.ytdlpPath,
      spawnImpl: options.downloadSpawnImpl
    });
  }
}

async function downloadProgressiveMp4(candidate, options = {}) {
  const fetchImpl = options.fetchImpl || globalThis.fetch;
  const maxBytes = options.maxBytes ?? DEFAULT_MAX_UPLOAD_BYTES;
  const timeoutMs = options.timeoutMs || DOWNLOAD_TIMEOUT_MS;
  if (typeof fetchImpl !== 'function') {
    throw new YouTubeError('MEDIA_DOWNLOAD_FAILED', 'Fetch API Node.js tidak tersedia.');
  }
  if (!Number.isSafeInteger(maxBytes) || maxBytes <= 0) {
    throw new YouTubeError('INVALID_UPLOAD_LIMIT', 'Had muat turun tidak sah.');
  }

  let currentUrl = validateMediaUrl(candidate && candidate.url);
  for (let redirectCount = 0; redirectCount <= MAX_REDIRECTS; redirectCount += 1) {
    let response;
    try {
      response = await fetchImpl(currentUrl, {
        method: 'GET',
        redirect: 'manual',
        headers: { accept: 'video/mp4, application/octet-stream;q=0.9' },
        signal: timeoutSignal(timeoutMs)
      });
    } catch (error) {
      throw new YouTubeError(
        'MEDIA_DOWNLOAD_FAILED',
        'Muat turun media gagal: ' + String(error && error.message || error).slice(0, 220)
      );
    }

    if ([301, 302, 303, 307, 308].includes(response.status)) {
      const location = response.headers?.get?.('location');
      await cancelBody(response);
      if (!location || redirectCount === MAX_REDIRECTS) {
        throw new YouTubeError('MEDIA_REDIRECT_FAILED', 'Redirect media tidak sah atau melebihi had.');
      }
      try {
        currentUrl = validateMediaUrl(new URL(location, currentUrl).href);
      } catch (error) {
        throw new YouTubeError('MEDIA_REDIRECT_BLOCKED', error.message || 'Redirect media ditolak.');
      }
      continue;
    }

    if (!response.ok) {
      await cancelBody(response);
      throw new YouTubeError(
        'MEDIA_DOWNLOAD_FAILED',
        'CDN media menolak muat turun (HTTP ' + response.status + '). URL sementara mungkin tamat tempoh.'
      );
    }
    return readLimitedMp4(response, maxBytes);
  }

  throw new YouTubeError('MEDIA_REDIRECT_FAILED', 'Had redirect media dicapai.');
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
  return String(title || 'Video YouTube')
    .replace(/[\u0000-\u001f\u007f]/g, ' ')
    .replace(/\s+/g, ' ')
    .trim()
    .slice(0, 1800) || 'Video YouTube';
}


function resolveLiveState(metadata = {}) {
  const status = String(metadata.live_status || '').toLowerCase();
  if (metadata.is_live === true || status === 'is_live') {
    return { key: 'LIVE', label: '🔴 LIVE NOW', color: 0xED4245 };
  }
  if (metadata.is_upcoming === true || status === 'is_upcoming') {
    return { key: 'UPCOMING', label: '🟡 AKAN BERMULA', color: 0xF1C40F };
  }
  if (metadata.was_live === true || ['was_live', 'post_live', 'is_post_live', 'ended'].includes(status)) {
    return { key: 'ENDED', label: '⚪ SIARAN TAMAT', color: 0x747F8D };
  }
  if (metadata.is_live === false || status === 'not_live') {
    return { key: 'NOT_LIVE', label: 'BUKAN SIARAN LIVE', color: 0x5865F2 };
  }
  return { key: 'UNKNOWN', label: 'STATUS TIDAK DIKETAHUI', color: 0x747F8D };
}

function formatViewerCount(value) {
  if (value == null || value === '') return 'Tidak tersedia';
  const count = Number(value);
  if (!Number.isSafeInteger(count) || count < 0) return 'Tidak tersedia';
  return new Intl.NumberFormat('en-US').format(count);
}

function formatLiveDuration(value) {
  if (value == null || value === '') return null;
  const seconds = Number(value);
  if (!Number.isFinite(seconds) || seconds < 0) return null;
  const total = Math.floor(seconds);
  const hours = Math.floor(total / 3600);
  const minutes = Math.floor((total % 3600) / 60);
  const remaining = total % 60;
  return hours > 0
    ? hours + ':' + String(minutes).padStart(2, '0') + ':' + String(remaining).padStart(2, '0')
    : minutes + ':' + String(remaining).padStart(2, '0');
}

function liveThumbnail(metadata, videoId) {
  const candidates = [
    ...(Array.isArray(metadata.thumbnails) ? metadata.thumbnails.slice() : []),
    ...(metadata.thumbnail ? [{
      url: metadata.thumbnail,
      width: metadata.thumbnail_width,
      height: metadata.thumbnail_height
    }] : [])
  ];

  const qualityScore = candidate => {
    const width = Number(candidate && candidate.width);
    const height = Number(candidate && candidate.height);
    const declaredArea = Number.isFinite(width * height) && width > 0 && height > 0
      ? width * height
      : 0;
    const rawUrl = String(typeof candidate === 'string' ? candidate : candidate && candidate.url || '');
    let presetArea = 0;
    if (/\/maxresdefault(?:_live)?\./i.test(rawUrl)) presetArea = 1280 * 720;
    else if (/\/sddefault\./i.test(rawUrl)) presetArea = 640 * 480;
    else if (/\/hqdefault\./i.test(rawUrl)) presetArea = 480 * 360;
    else if (/\/mqdefault\./i.test(rawUrl)) presetArea = 320 * 180;
    else if (/\/default\./i.test(rawUrl)) presetArea = 120 * 90;
    return Math.max(declaredArea, presetArea);
  };

  candidates.sort((a, b) => qualityScore(b) - qualityScore(a));
  for (const candidate of candidates) {
    try {
      const rawUrl = typeof candidate === 'string' ? candidate : candidate && candidate.url;
      const url = new URL(String(rawUrl || ''));
      if (url.protocol === 'https:' &&
          (url.hostname === 'i.ytimg.com' || url.hostname === 'img.youtube.com') &&
          !url.username && !url.password && !url.port) {
        return url.href;
      }
    } catch {
      // Ignore invalid thumbnails and continue with the next highest-quality candidate.
    }
  }
  return 'https://i.ytimg.com/vi/' + videoId + '/maxresdefault.jpg';
}

function createLivePanelPayload(parsed, metadata = {}, options = {}) {
  const state = resolveLiveState(metadata);
  const title = safeMessageContent(metadata.title || 'YouTube Live').slice(0, 256);
  const channel = safeMessageContent(metadata.channel || metadata.uploader || metadata.creator || 'Channel YouTube').slice(0, 256);
  const description = metadata._lookupError
    ? 'Metadata siaran belum dapat dibaca. Preview YouTube masih dicuba melalui pautan asal; tekan REFRESH untuk menyemak semula metadata.'
    : safeMessageContent(metadata.description || (
      state.key === 'LIVE' ? 'Siaran langsung sedang berlangsung.' :
      state.key === 'UPCOMING' ? 'Siaran langsung belum bermula.' :
      state.key === 'ENDED' ? 'Siaran langsung ini telah tamat.' :
      'Status siaran belum dapat dipastikan.'
    )).slice(0, 900);
  const duration = formatLiveDuration(metadata.duration) ||
    (state.key === 'LIVE' ? 'Sedang berlangsung' :
      state.key === 'UPCOMING' ? 'Belum bermula' : 'Tidak tersedia');
  const viewerValue = state.key === 'LIVE'
    ? formatViewerCount(metadata.concurrent_view_count)
    : '—';

  const fields = [
    { name: 'STATUS', value: state.label, inline: true },
    { name: 'PENONTON', value: viewerValue, inline: true },
    { name: 'DURASI', value: duration, inline: true },
    { name: 'CHANNEL', value: channel, inline: false }
  ];

  const releaseTimestamp = Number(metadata.release_timestamp);
  if (state.key === 'UPCOMING' && Number.isFinite(releaseTimestamp) && releaseTimestamp > 0) {
    fields.push({
      name: 'MULA',
      value: '<t:' + Math.floor(releaseTimestamp) + ':R>',
      inline: true
    });
  }

  const components = [{
    type: 1,
    components: [
      {
        type: 2,
        style: 5,
        label: 'TONTON LIVE',
        url: 'https://www.youtube.com/live/' + parsed.videoId
      },
      ...(options.includeRefresh === false ? [] : [{
        type: 2,
        style: 2,
        label: 'REFRESH',
        custom_id: LIVE_PANEL_REFRESH_PREFIX + parsed.videoId
      }])
    ]
  }];

  return {
    embeds: [{
      color: state.color,
      author: { name: 'KIRIN LIVE PLAYER' },
      title,
      description,
      image: { url: liveThumbnail(metadata, parsed.videoId) },
      fields,
      footer: { text: LIVE_PANEL_FOOTER }
    }],
    ...(components.length ? { components } : {}),
    allowedMentions: { parse: [] }
  };
}


function createYouTubeVideoPanelPayload(parsed, metadata = {}, candidate = {}, options = {}) {
  const title = safeMessageContent(metadata.title || 'YouTube Video').slice(0, 256);
  const channel = safeMessageContent(metadata.channel || metadata.uploader || metadata.creator || 'Channel YouTube').slice(0, 256);
  const description = safeMessageContent(metadata.description || 'Video YouTube berjaya diproses sebagai attachment MP4.')
    .slice(0, 900);
  const duration = formatLiveDuration(metadata.duration) || 'Tidak tersedia';
  const height = Number(candidate && candidate.height || metadata.height);
  const resolution = Number.isFinite(height) && height > 0 ? height + 'p' : 'Tidak tersedia';

  const components = [{
    type: 1,
    components: [
      {
        type: 2,
        style: 5,
        label: 'TONTON VIDEO',
        url: parsed.canonicalUrl
      },
      ...(options.includeRefresh === false ? [] : [{
        type: 2,
        style: 2,
        label: 'REFRESH',
        custom_id: VIDEO_PANEL_REFRESH_PREFIX + parsed.videoId
      }])
    ]
  }];

  return {
    embeds: [{
      color: 0x5865F2,
      title,
      url: parsed.canonicalUrl,
      description,
      image: { url: liveThumbnail(metadata, parsed.videoId) },
      fields: [
        { name: 'DURASI', value: duration, inline: true },
        { name: 'RESOLUSI', value: resolution, inline: true },
        { name: 'FORMAT', value: 'MP4', inline: true },
        { name: 'CHANNEL', value: channel, inline: false }
      ],
      footer: { text: VIDEO_PANEL_FOOTER }
    }],
    components,
    allowedMentions: { parse: [] }
  };
}

async function refreshYouTubeVideoPanel(interaction, options = {}) {
  const customId = String(interaction && interaction.customId || '');
  const match = /^kirin:ytvideo:refresh:([A-Za-z0-9_-]{11})$/.exec(customId);
  if (!match) {
    return { status: 'INVALID_VIDEO_PANEL', reason: 'ID refresh panel video tidak sah.' };
  }

  const message = interaction.message;
  const botUserId = interaction.client && interaction.client.user && interaction.client.user.id;
  const messageAuthorId = message && message.author && message.author.id;
  const footerMatches = Array.isArray(message && message.embeds) &&
    message.embeds.some(embed => embed && embed.footer && embed.footer.text === VIDEO_PANEL_FOOTER);
  if (!message || !botUserId || messageAuthorId !== botUserId || !footerMatches ||
      typeof message.edit !== 'function') {
    return { status: 'INVALID_VIDEO_PANEL', reason: 'Mesej ini bukan panel YouTube Video milik bot.' };
  }

  const parsed = {
    videoId: match[1],
    canonicalUrl: 'https://www.youtube.com/watch?v=' + match[1]
  };

  await interaction.deferUpdate();

  let metadata;
  try {
    metadata = await runYtDlp(parsed.canonicalUrl, {
      spawnImpl: options.spawnImpl,
      ytdlpPath: options.ytdlpPath,
      timeoutMs: options.refreshTimeoutMs || YTDLP_TIMEOUT_MS
    });
  } catch (error) {
    return {
      status: 'VIDEO_PANEL_REFRESH_FAILED',
      reason: String(error && error.message || error).slice(0, 300)
    };
  }

  let candidate = null;
  try {
    candidate = selectProgressiveMp4(metadata.formats, options.maxBytes ?? parseUploadLimit());
  } catch {
    // Metadata can still refresh if upload-size configuration is unavailable.
  }

  const retainedAttachments = Array.from(message.attachments?.values?.() || []).map(attachment => ({
    id: attachment.id,
    filename: attachment.name,
    ...(attachment.description ? { description: attachment.description } : {})
  }));

  await message.edit({
    ...createYouTubeVideoPanelPayload(parsed, metadata, candidate || {}),
    attachments: retainedAttachments
  });

  return {
    status: 'VIDEO_PANEL_REFRESHED',
    videoId: parsed.videoId,
    title: safeMessageContent(metadata.title || 'YouTube Video')
  };
}

async function readLiveMetadata(parsed, options = {}) {
  try {
    return await runYtDlp(parsed.canonicalUrl, {
      spawnImpl: options.spawnImpl,
      ytdlpPath: options.ytdlpPath,
      timeoutMs: options.liveMetadataTimeoutMs || LIVE_METADATA_TIMEOUT_MS
    });
  } catch (error) {
    return {
      _lookupError: String(error && error.message || error).slice(0, 220)
    };
  }
}

function checkChannelAccess(channel, options = {}) {
  if (!channel || typeof channel.send !== 'function') {
    throw new YouTubeError('INVALID_CHANNEL', 'Channel ini tidak menyokong penghantaran mesej.');
  }

  if (typeof channel.isTextBased === 'function' && !channel.isTextBased()) {
    throw new YouTubeError('INVALID_CHANNEL', 'Command /yt hanya boleh digunakan dalam text channel.');
  }

  const botMember = channel.guild?.members?.me;
  if (typeof channel.permissionsFor === 'function' && botMember) {
    const permissions = channel.permissionsFor(botMember);
    const required = ['ViewChannel', 'SendMessages'];
    if (options.requireAttachments !== false) required.push('AttachFiles');

    if (!permissions || typeof permissions.has !== 'function' ||
        required.some(permission => !permissions.has(permission))) {
      const missing = options.requireAttachments === false
        ? 'View Channel dan Send Messages'
        : 'View Channel, Send Messages dan Attach Files';
      throw new YouTubeError(
        'MISSING_CHANNEL_PERMISSIONS',
        'Bot memerlukan permission ' + missing + '.'
      );
    }

    return { embedLinksAllowed: permissions.has('EmbedLinks') };
  }

  return { embedLinksAllowed: null };
}

async function sendLiveLinkToChannel(channel, parsed, options = {}) {
  let access;
  try {
    access = checkChannelAccess(channel, { requireAttachments: false });
  } catch (error) {
    return {
      status: error.code || 'INVALID_CHANNEL',
      reason: error.message
    };
  }

  const metadata = options.metadata || {};
  const title = safeMessageContent(options.title || metadata.title || 'YouTube Live');
  const embedAllowed = access.embedLinksAllowed !== false;
  const previewUrl = 'https://www.youtube.com/live/' + parsed.videoId;

  try {
    const previewMessage = await channel.send({
      content: previewUrl,
      allowedMentions: { parse: [] }
    });

    if (!embedAllowed) {
      return {
        status: 'LIVE_PREVIEW_SENT',
        videoId: parsed.videoId,
        watchUrl: parsed.canonicalUrl,
        title,
        previewMessageId: previewMessage && previewMessage.id || null,
        liveState: resolveLiveState(metadata).key,
        previewAllowed: false
      };
    }

    try {
      const panel = createLivePanelPayload(parsed, metadata);
      const panelMessage = await channel.send(panel);
      return {
        status: 'LIVE_PANEL_SENT',
        videoId: parsed.videoId,
        watchUrl: parsed.canonicalUrl,
        title,
        liveState: resolveLiveState(metadata).key,
        previewMessageId: previewMessage && previewMessage.id || null,
        panelMessageId: panelMessage && panelMessage.id || null,
        messageId: panelMessage && panelMessage.id || null,
        previewAllowed: true
      };
    } catch (error) {
      return {
        status: 'LIVE_PREVIEW_SENT',
        videoId: parsed.videoId,
        watchUrl: parsed.canonicalUrl,
        title,
        previewMessageId: previewMessage && previewMessage.id || null,
        liveState: resolveLiveState(metadata).key,
        previewAllowed: true,
        reason: 'Preview asal berjaya dihantar tetapi panel metadata gagal dihantar: ' +
          String(error && error.message || error).slice(0, 320)
      };
    }
  } catch (error) {
    return {
      status: 'DISCORD_SEND_FAILED',
      videoId: parsed.videoId,
      watchUrl: parsed.canonicalUrl,
      reason: 'Discord gagal menghantar pautan preview YouTube Live: ' +
        String(error && error.message || error).slice(0, 420)
    };
  }
}

async function refreshLivePanel(interaction, options = {}) {
  const customId = String(interaction && interaction.customId || '');
  const match = /^kirin:ytlive:refresh:([A-Za-z0-9_-]{11})$/.exec(customId);
  if (!match) {
    return { status: 'INVALID_LIVE_PANEL', reason: 'ID refresh panel tidak sah.' };
  }

  const message = interaction.message;
  const botUserId = interaction.client && interaction.client.user && interaction.client.user.id;
  const messageAuthorId = message && message.author && message.author.id;
  const footerMatches = Array.isArray(message && message.embeds) &&
    message.embeds.some(embed => embed && embed.footer && embed.footer.text === LIVE_PANEL_FOOTER);
  if (!message || !botUserId || messageAuthorId !== botUserId || !footerMatches ||
      typeof message.edit !== 'function') {
    return { status: 'INVALID_LIVE_PANEL', reason: 'Mesej ini bukan panel YouTube Live milik bot.' };
  }

  const parsed = {
    videoId: match[1],
    canonicalUrl: 'https://www.youtube.com/watch?v=' + match[1]
  };

  await interaction.deferUpdate();
  const metadata = await readLiveMetadata(parsed, options);
  await message.edit(createLivePanelPayload(parsed, metadata));
  return {
    status: 'LIVE_PANEL_REFRESHED',
    videoId: parsed.videoId,
    liveState: resolveLiveState(metadata).key,
    metadataAvailable: !metadata._lookupError
  };
}



function hasLiveLifecycle(metadata = {}) {
  const status = String(metadata.live_status || '').toLowerCase();
  return metadata.is_live === true ||
    metadata.is_upcoming === true ||
    metadata.was_live === true ||
    ['is_live', 'is_upcoming', 'was_live', 'post_live', 'is_post_live', 'ended'].includes(status);
}

function highestVideoResolution(metadata = {}) {
  const heights = [];
  const directHeight = Number(metadata.height);
  if (Number.isFinite(directHeight) && directHeight > 0) heights.push(directHeight);

  if (Array.isArray(metadata.formats)) {
    for (const format of metadata.formats) {
      const height = Number(format && format.height);
      if (Number.isFinite(height) && height > 0) heights.push(height);
    }
  }

  return heights.length ? Math.max(...heights) : null;
}

function createYouTubePlayerPanelPayload(parsed, metadata = {}) {
  const title = safeMessageContent(metadata.title || 'YouTube Video').slice(0, 256);
  const channel = safeMessageContent(
    metadata.channel || metadata.uploader || metadata.creator || 'Channel YouTube'
  ).slice(0, 256);
  const description = metadata._lookupError
    ? 'Metadata video belum tersedia. Gunakan preview YouTube asal yang dihantar di atas.'
    : safeMessageContent(metadata.description ||
      'Gunakan player preview YouTube yang dipaparkan oleh Discord untuk menonton video.')
      .slice(0, 900);
  const duration = formatLiveDuration(metadata.duration) || 'Tidak tersedia';
  const height = highestVideoResolution(metadata);
  const resolution = height ? height + 'p maksimum sumber' : 'Auto';

  return {
    embeds: [{
      color: 0x5865F2,
      author: { name: 'KIRIN VIDEO PLAYER' },
      title,
      url: parsed.canonicalUrl,
      description,
      image: { url: liveThumbnail(metadata, parsed.videoId) },
      fields: [
        { name: 'CHANNEL', value: channel, inline: true },
        { name: 'DURASI', value: duration, inline: true },
        { name: 'RESOLUSI SUMBER', value: resolution, inline: true },
        { name: 'PLAYER', value: 'YouTube · Discord native preview', inline: false }
      ],
      footer: { text: VIDEO_PLAYER_PANEL_FOOTER }
    }],
    components: [{
      type: 1,
      components: [{
        type: 2,
        style: 5,
        label: 'BUKA YOUTUBE',
        url: parsed.canonicalUrl
      }]
    }],
    allowedMentions: { parse: [] }
  };
}

async function prepareYouTubePlayerRequest(input, options = {}) {
  let parsed;
  try {
    parsed = parseYouTubeUrl(input);
  } catch (error) {
    return {
      status: error.code || 'INVALID_YOUTUBE_URL',
      reason: error.message
    };
  }

  const metadata = await readLiveMetadata(parsed, {
    ...options,
    liveMetadataTimeoutMs: options.metadataTimeoutMs || YTDLP_TIMEOUT_MS
  });

  // Disabled by request: route every accepted YouTube URL through the same native
  // Discord thumbnail/player path, including URLs that yt-dlp identifies as Live.
  // Keep this Live lifecycle detection block for later re-enabling:
  // if (isYouTubeLiveUrl(input) || hasLiveLifecycle(metadata)) {
  //   return {
  //     status: 'LIVE_STREAM_DETECTED',
  //     videoId: parsed.videoId,
  //     watchUrl: parsed.canonicalUrl,
  //     parsed,
  //     metadata
  //   };
  // }

  return {
    status: 'VIDEO_PLAYER_READY',
    videoId: parsed.videoId,
    watchUrl: parsed.canonicalUrl,
    parsed,
    metadata,
    payload: createYouTubePlayerPanelPayload(parsed, metadata),
    metadataAvailable: !metadata._lookupError
  };
}

async function sendPlayerToChannel(channel, input, options = {}) {
  let access;
  try {
    access = checkChannelAccess(channel, { requireAttachments: false });
  } catch (error) {
    return {
      status: error.code || 'INVALID_CHANNEL',
      reason: error.message
    };
  }

  const prepared = await prepareYouTubePlayerRequest(input, options);
  if (prepared.status !== 'VIDEO_PLAYER_READY') return prepared;

  // Disabled by request: do not create the separate KIRIN LIVE PLAYER panel.
  // Keep the original routing branch below commented for later re-enabling:
  // if (prepared.status === 'LIVE_STREAM_DETECTED') {
  //   return sendLiveLinkToChannel(channel, prepared.parsed, {
  //     metadata: prepared.metadata
  //   });
  // }

  try {
    const previewMessage = await channel.send({
      content: prepared.watchUrl,
      allowedMentions: { parse: [] }
    });

    if (access.embedLinksAllowed === false) {
      return {
        status: 'VIDEO_PREVIEW_SENT',
        videoId: prepared.videoId,
        watchUrl: prepared.watchUrl,
        previewMessageId: previewMessage && previewMessage.id || null,
        previewAllowed: false,
        metadataAvailable: prepared.metadataAvailable
      };
    }

    try {
      const panelMessage = await channel.send(prepared.payload);
      return {
        status: 'VIDEO_PLAYER_PANEL_SENT',
        videoId: prepared.videoId,
        watchUrl: prepared.watchUrl,
        title: safeMessageContent(prepared.metadata.title || 'YouTube Video'),
        previewMessageId: previewMessage && previewMessage.id || null,
        panelMessageId: panelMessage && panelMessage.id || null,
        messageId: panelMessage && panelMessage.id || null,
        previewAllowed: true,
        metadataAvailable: prepared.metadataAvailable
      };
    } catch (error) {
      return {
        status: 'VIDEO_PREVIEW_SENT',
        videoId: prepared.videoId,
        watchUrl: prepared.watchUrl,
        previewMessageId: previewMessage && previewMessage.id || null,
        previewAllowed: true,
        metadataAvailable: prepared.metadataAvailable,
        reason: 'Preview YouTube berjaya dihantar tetapi panel metadata gagal dihantar: ' +
          String(error && error.message || error).slice(0, 320)
      };
    }
  } catch (error) {
    return {
      status: 'PLAYER_PANEL_SEND_FAILED',
      videoId: prepared.videoId,
      reason: String(error && error.message || error).slice(0, 400)
    };
  }
}

function formatPlayerResult(result) {
  if (result.status === 'LIVE_PANEL_SENT' || result.status === 'LIVE_PREVIEW_SENT') {
    return formatResult(result);
  }
  if (result.status === 'VIDEO_PLAYER_PANEL_SENT') {
    const metadataText = result.metadataAvailable
      ? 'Panel metadata Kirin turut dihantar.'
      : 'Metadata belum tersedia; pautan asal tetap dihantar.';
    return '✅ Preview YouTube dihantar ke channel menggunakan player native Discord. ' + metadataText;
  }
  if (result.status === 'VIDEO_PREVIEW_SENT') {
    const permissionText = result.previewAllowed
      ? 'Panel metadata tambahan tidak dapat dihantar.'
      : 'Permission Embed Links tiada, jadi Discord mungkin hanya memaparkan pautan tanpa player preview.';
    return '✅ Pautan YouTube dihantar ke channel. ' + permissionText +
      (result.reason ? '\nSebab: ' + String(result.reason).slice(0, 320) : '');
  }

  const messages = {
    INVALID_YOUTUBE_URL: 'Pautan YouTube tidak sah.',
    INVALID_VIDEO_ID: 'Pautan mesti menuju kepada satu video YouTube.',
    MISSING_CHANNEL_PERMISSIONS: 'Bot memerlukan permission View Channel dan Send Messages.',
    INVALID_CHANNEL: 'Channel ini tidak menyokong penghantaran player YouTube.',
    PLAYER_PANEL_SEND_FAILED: 'Discord gagal menghantar pautan preview YouTube.'
  };
  const heading = messages[result.status] ||
    'Video Player tidak dapat dibuka (' + String(result.status || 'UNKNOWN') + ').';
  return '❌ ' + heading +
    (result.reason ? '\nSebab: ' + String(result.reason).slice(0, 400) : '');
}

// Compatibility path for verified MP4 attachment sends. The /yt and ~yt commands
// use sendPlayerToChannel() so Discord can render the original YouTube thumbnail/player.
async function sendToChannel(channel, input, options = {}) {
  let parsed;
  try {
    parsed = parseYouTubeUrl(input);
  } catch (error) {
    return {
      status: error.code || 'INVALID_YOUTUBE_URL',
      reason: error.message
    };
  }

  // Disabled by request: the compatibility MP4 sender must not create a Live panel.
  // Keep this original direct-Live routing branch for later re-enabling:
  // if (isYouTubeLiveUrl(input)) {
  //   try {
  //     checkChannelAccess(channel, { requireAttachments: false });
  //   } catch (error) {
  //     return {
  //       status: error.code || 'INVALID_CHANNEL',
  //       reason: error.message
  //     };
  //   }
  //   const metadata = await readLiveMetadata(parsed, options);
  //   return sendLiveLinkToChannel(channel, parsed, { metadata });
  // }

  let maxBytes;
  let maxSourceBytes;
  let access;
  try {
    maxBytes = options.maxBytes ?? parseUploadLimit();
    maxSourceBytes = options.maxSourceBytes ?? parseSourceLimit();
    access = checkChannelAccess(channel);
  } catch (error) {
    return {
      status: error.code || 'INVALID_CONFIGURATION',
      reason: error.message
    };
  }

  const inspectOptions = {
    fetchImpl: options.fetchImpl,
    spawnImpl: options.spawnImpl,
    ytdlpPath: options.ytdlpPath,
    maxBytes,
    maxSourceBytes,
    precheckTimeoutMs: options.precheckTimeoutMs,
    extractionTimeoutMs: options.extractionTimeoutMs
  };

  const inspected = await inspectYouTube(parsed.canonicalUrl, inspectOptions);
  // Disabled by request: do not turn a detected Live stream into KIRIN LIVE PLAYER.
  // Keep the original metadata-based Live panel route for later re-enabling:
  // if (inspected.status === 'LIVE_STREAM_DETECTED') {
  //   return sendLiveLinkToChannel(channel, parsed, {
  //     title: inspected.title,
  //     metadata: inspected.liveMetadata || { title: inspected.title, live_status: inspected.liveStatus }
  //   });
  // }
  if (!['CANDIDATE_READY', 'COMPRESS_REQUIRED'].includes(inspected.status)) return inspected;

  try {
    let media;
    let selectedCandidate = inspected.candidate || inspected.compressionCandidate;
    let wasCompressed = inspected.status === 'COMPRESS_REQUIRED';

    if (!wasCompressed) {
      try {
        media = await downloadYouTubeCandidate(parsed, selectedCandidate, {
          fetchImpl: options.fetchImpl,
          maxBytes,
          timeoutMs: options.downloadTimeoutMs,
          ytdlpDownloadTimeoutMs: options.ytdlpDownloadTimeoutMs,
          ytdlpPath: options.ytdlpPath,
          downloadSpawnImpl: options.downloadSpawnImpl
        });
      } catch (error) {
        if (!error || error.code !== 'FILE_TOO_LARGE') throw error;
        wasCompressed = true;
        selectedCandidate = inspected.compressionCandidate || selectedCandidate;
      }
    }

    if (wasCompressed) {
      let original;
      try {
        original = await downloadYouTubeCandidate(parsed, selectedCandidate, {
          fetchImpl: options.fetchImpl,
          maxBytes: maxSourceBytes,
          timeoutMs: options.sourceDownloadTimeoutMs || options.downloadTimeoutMs,
          ytdlpDownloadTimeoutMs: options.ytdlpDownloadTimeoutMs,
          ytdlpPath: options.ytdlpPath,
          downloadSpawnImpl: options.downloadSpawnImpl
        });
      } catch (error) {
        if (error && error.code === 'FILE_TOO_LARGE') {
          throw new YouTubeError('SOURCE_FILE_TOO_LARGE',
            'Sumber MP4 melebihi had pemprosesan ' + maxSourceBytes + ' bait.');
        }
        throw error;
      }
      media = await transcodeMp4ForDiscord(original.buffer, {
        maxBytes,
        duration: inspected.videoMetadata && inspected.videoMetadata.duration,
        sourceHeight: selectedCandidate && selectedCandidate.height,
        sourceWidth: selectedCandidate && selectedCandidate.width,
        ffmpegPath: options.ffmpegPath,
        spawnImpl: options.ffmpegSpawnImpl,
        timeoutMs: options.transcodeTimeoutMs
      });
    }

    const filename = safeFilename(inspected.title);
    const parsedVideo = {
      videoId: inspected.videoId,
      canonicalUrl: inspected.watchUrl
    };
    const embedAllowed = access.embedLinksAllowed !== false;
    const panel = createYouTubeVideoPanelPayload(
      parsedVideo,
      inspected.videoMetadata || { title: inspected.title, author: inspected.author },
      { ...(selectedCandidate || {}), height: media.height || (selectedCandidate && selectedCandidate.height) },
      { includeRefresh: embedAllowed }
    );
    const files = [{
      attachment: media.buffer,
      name: filename,
      description: 'Video YouTube MP4'
    }];
    const payload = embedAllowed
      ? { ...panel, files }
      : {
        content: safeMessageContent(inspected.title),
        components: panel.components.map(row => ({
          ...row,
          components: row.components.filter(component => component.style === 5)
        })),
        files,
        allowedMentions: { parse: [] }
      };
    const sent = await channel.send(payload);

    return {
      status: 'ATTACHMENT_SENT',
      title: inspected.title,
      videoId: inspected.videoId,
      messageId: sent && sent.id || null,
      filename,
      bytes: media.bytes,
      compressed: Boolean(media.compressed),
      panel: embedAllowed,
      previewAllowed: embedAllowed
    };
  } catch (error) {
    return {
      status: error.code || 'DISCORD_SEND_FAILED',
      title: inspected.title,
      videoId: inspected.videoId,
      reason: String(error.message || error).slice(0, 500)
    };
  }
}

function formatResult(result) {
  if (result.status === 'LIVE_PREVIEW_SENT') {
    const panelError = result.reason ? ' ' + result.reason : '';
    if (result.previewAllowed === false) {
      return '✅ Pautan YouTube Live dihantar sebagai mesej berasingan. Bot tiada permission Embed Links, jadi panel status tidak dihantar.' + panelError;
    }
    return '✅ Preview YouTube Live dihantar secara berasingan. Panel status gagal dihantar.' + panelError;
  }
  if (result.status === 'LIVE_PANEL_SENT') {
    return '✅ Preview YouTube Live dan panel status dihantar sebagai dua mesej berasingan. Cuba player pada preview asal; gunakan REFRESH pada panel untuk mengemas kini status.';
  }
  if (result.status === 'ATTACHMENT_SENT') {
    const panelText = result.panel === false
      ? 'Panel metadata tidak dipaparkan kerana permission Embed Links tiada.'
      : 'Panel YouTube Video turut dipaparkan.';
    const compressionText = result.compressed
      ? ' Video dimampatkan semula menggunakan FFmpeg.'
      : '';
    return '✅ Video **' + safeMessageContent(result.title) +
      '** dihantar sebagai attachment MP4. ' + panelText + compressionText + ' semak paparan player dalam channel.';
  }
  const messages = {
    EMBEDDING_RESTRICTED: 'Video ini menyekat embedding luar. Tiada cubaan memintas sekatan dibuat.',
    ACCESS_RESTRICTED: 'Akses video disekat atau memerlukan akaun. Bot tidak akan cuba log masuk.',
    VIDEO_UNAVAILABLE: 'Video tidak tersedia atau telah dipadam.',
    NO_DISCORD_FRIENDLY_MP4: 'Tiada MP4 progresif dengan audio dan video dalam satu fail.',
    FILE_TOO_LARGE: 'Saiz MP4 melebihi had attachment Discord yang ditetapkan.',
    SOURCE_FILE_TOO_LARGE: 'Fail sumber YouTube melebihi had pemprosesan yang dikonfigurasi.',
    FFMPEG_NOT_AVAILABLE: 'FFmpeg tidak ditemui. Pasang FFmpeg atau tetapkan FFMPEG_PATH untuk pemampatan automatik.',
    TRANSCODE_METADATA_MISSING: 'Durasi video tiada; pemampatan automatik tidak dapat mengira bitrate dengan selamat.',
    TRANSCODE_TIMEOUT: 'Pemampatan video mengambil masa terlalu lama dan dihentikan.',
    TRANSCODE_TARGET_NOT_MET: 'Video masih melebihi had selepas pemampatan; tiada attachment dihantar.',
    INVALID_YOUTUBE_URL: 'Pautan YouTube tidak sah.',
    INVALID_VIDEO_ID: 'Pautan mesti menuju kepada satu video YouTube.',
    PRECHECK_UNAVAILABLE: 'Semakan YouTube tidak dapat disahkan. Cuba semula kemudian.',
    PRECHECK_FAILED: 'Semakan YouTube gagal. Proses dihentikan.',
    EXTRACTION_FAILED: 'yt-dlp gagal membaca video. Semak pemasangan atau versi yt-dlp.',
    EXTRACTION_TIMEOUT: 'Pemeriksaan yt-dlp mengambil masa terlalu lama.',
    MEDIA_DOWNLOAD_FAILED: 'CDN gagal menghantar MP4 atau URL sementara telah tamat tempoh.',
    MEDIA_REDIRECT_BLOCKED: 'Redirect media ke host yang tidak dibenarkan telah ditolak.',
    INVALID_MP4: 'Data yang diterima bukan fail MP4 yang sah.',
    INVALID_MEDIA_TYPE: 'Sumber media bukan MP4.',
    MISSING_CHANNEL_PERMISSIONS: 'Bot tiada permission untuk menghantar attachment dalam channel ini.',
    DISCORD_SEND_FAILED: 'Discord gagal menerima attachment.'
  };
  const heading = messages[result.status] || 'Video tidak dapat dihantar (' + result.status + ').';
  return '❌ ' + heading + (result.reason ? '\nSebab: ' + String(result.reason).slice(0, 400) : '');
}

module.exports = {
  YouTubeError,
  parseYouTubeUrl,
  isYouTubeLiveUrl,
  parseUploadLimit,
  parseSourceLimit,
  checkEmbeddability,
  validateMediaUrl,
  progressiveFormats,
  selectProgressiveMp4,
  selectCompressionSource,
  runYtDlp,
  inspectYouTube,
  downloadProgressiveMp4,
  downloadWithYtDlp,
  downloadYouTubeCandidate,
  transcodeMp4ForDiscord,
  safeFilename,
  safeMessageContent,
  checkChannelAccess,
  resolveLiveState,
  formatLiveDuration,
  createLivePanelPayload,
  createYouTubeVideoPanelPayload,
  createYouTubePlayerPanelPayload,
  prepareYouTubePlayerRequest,
  sendPlayerToChannel,
  formatPlayerResult,
  sendLiveLinkToChannel,
  refreshLivePanel,
  refreshYouTubeVideoPanel,
  sendToChannel,
  formatResult
};
