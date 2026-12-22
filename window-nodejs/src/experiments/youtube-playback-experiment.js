'use strict';

const { spawn } = require('node:child_process');

const OEMBED_ENDPOINT = 'https://www.youtube.com/oembed';
const OEMBED_TIMEOUT_MS = 12_000;
const YTDLP_TIMEOUT_MS = 45_000;
const MAX_STDOUT_BYTES = 8 * 1024 * 1024;
const MAX_STDERR_BYTES = 64 * 1024;
const VIDEO_ID_PATTERN = /^[A-Za-z0-9_-]{11}$/;
const YOUTUBE_HOSTS = new Set([
  'youtube.com',
  'www.youtube.com',
  'm.youtube.com',
  'music.youtube.com',
  'youtube-nocookie.com',
  'www.youtube-nocookie.com',
  'youtu.be'
]);

class PlaybackExperimentError extends Error {
  constructor(code, message) {
    super(message);
    this.name = 'PlaybackExperimentError';
    this.code = code;
  }
}

function parseYouTubeUrl(input) {
  let url;
  try {
    url = new URL(String(input || '').trim());
  } catch {
    throw new PlaybackExperimentError('INVALID_YOUTUBE_URL', 'URL YouTube tidak sah.');
  }

  const hostname = url.hostname.toLowerCase();
  if (!['https:', 'http:'].includes(url.protocol) ||
      !YOUTUBE_HOSTS.has(hostname) ||
      url.username ||
      url.password ||
      url.port) {
    throw new PlaybackExperimentError(
      'INVALID_YOUTUBE_URL',
      'Eksperimen hanya menerima pautan YouTube yang sah.'
    );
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
    throw new PlaybackExperimentError('INVALID_VIDEO_ID', 'ID video YouTube tidak sah atau URL bukan video tunggal.');
  }

  return {
    videoId,
    canonicalUrl: 'https://www.youtube.com/watch?v=' + videoId
  };
}

function timeoutSignal(timeoutMs) {
  return AbortSignal.timeout(timeoutMs);
}

async function checkEmbeddability(parsedUrl, options = {}) {
  if (!parsedUrl || !VIDEO_ID_PATTERN.test(String(parsedUrl.videoId || '')) ||
      typeof parsedUrl.canonicalUrl !== 'string') {
    return {
      status: 'PRECHECK_FAILED',
      reason: 'Maklumat URL untuk semakan embedding tidak sah.'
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
  endpoint.searchParams.set('url', parsedUrl.canonicalUrl);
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
      reason: 'Semakan YouTube oEmbed gagal: ' + String(error && error.message || error).slice(0, 240)
    };
  }

  if (response.status === 401) {
    return {
      status: 'EMBEDDING_RESTRICTED',
      reason: 'YouTube oEmbed menolak akses (HTTP 401); extraction dihentikan.'
    };
  }
  if (response.status === 403) {
    return {
      status: 'ACCESS_RESTRICTED',
      reason: 'YouTube oEmbed menolak akses (HTTP 403); sebab tepat tidak dapat dipastikan.'
    };
  }
  if (response.status === 404) {
    return {
      status: 'VIDEO_UNAVAILABLE',
      reason: 'Video tidak tersedia menurut YouTube oEmbed.'
    };
  }
  if (!response.ok) {
    return {
      status: response.status >= 500 || response.status === 429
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
      reason: 'Respons YouTube oEmbed bukan JSON yang sah.'
    };
  }

  if (!metadata || typeof metadata !== 'object' ||
      typeof metadata.title !== 'string' ||
      !metadata.title.trim()) {
    return {
      status: 'PRECHECK_FAILED',
      reason: 'Respons YouTube oEmbed tidak mengandungi metadata video yang sah.'
    };
  }

  return {
    status: 'EMBEDDING_ALLOWED',
    title: metadata.title.trim().slice(0, 300),
    authorName: typeof metadata.author_name === 'string'
      ? metadata.author_name.trim().slice(0, 160)
      : null
  };
}

function isHttpMediaUrl(value) {
  try {
    const url = new URL(String(value || ''));
    return ['https:', 'http:'].includes(url.protocol) &&
      !url.username &&
      !url.password;
  } catch {
    return false;
  }
}

function selectProgressiveMp4(formats) {
  if (!Array.isArray(formats)) return null;

  const candidates = formats.filter(format => {
    if (!format || typeof format !== 'object') return false;
    const protocol = String(format.protocol || '').toLowerCase();
    const extension = String(format.ext || '').toLowerCase();
    const audioCodec = String(format.acodec || '').toLowerCase();
    const videoCodec = String(format.vcodec || '').toLowerCase();

    return extension === 'mp4' &&
      (protocol === 'https' || protocol === 'http') &&
      isHttpMediaUrl(format.url) &&
      audioCodec !== '' &&
      audioCodec !== 'none' &&
      videoCodec !== '' &&
      videoCodec !== 'none' &&
      format.has_drm !== true;
  });

  if (candidates.length === 0) return null;

  candidates.sort((a, b) => {
    const heightDifference = (Number(b.height) || 0) - (Number(a.height) || 0);
    if (heightDifference !== 0) return heightDifference;

    const fpsDifference = (Number(b.fps) || 0) - (Number(a.fps) || 0);
    if (fpsDifference !== 0) return fpsDifference;

    const bitrateDifference = (Number(b.tbr) || 0) - (Number(a.tbr) || 0);
    if (bitrateDifference !== 0) return bitrateDifference;

    return String(b.format_id || '').localeCompare(String(a.format_id || ''), undefined, {
      numeric: true,
      sensitivity: 'base'
    });
  });

  const selected = candidates[0];
  return {
    formatId: String(selected.format_id || ''),
    url: selected.url,
    ext: 'mp4',
    protocol: String(selected.protocol).toLowerCase(),
    videoCodec: String(selected.vcodec),
    audioCodec: String(selected.acodec),
    height: Number.isFinite(Number(selected.height)) ? Number(selected.height) : null,
    fps: Number.isFinite(Number(selected.fps)) ? Number(selected.fps) : null,
    filesize: Number.isFinite(Number(selected.filesize))
      ? Number(selected.filesize)
      : (Number.isFinite(Number(selected.filesize_approx)) ? Number(selected.filesize_approx) : null)
  };
}

function runYtDlp(canonicalUrl, options = {}) {
  const spawnImpl = options.spawnImpl || spawn;
  const executable = String(options.ytdlpPath || process.env.YTDLP_PATH || 'yt-dlp').trim();
  const timeoutMs = options.timeoutMs || YTDLP_TIMEOUT_MS;
  const args = [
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
      finish(new PlaybackExperimentError(
        'EXTRACTION_FAILED',
        'yt-dlp tidak dapat dimulakan: ' + String(error && error.message || error).slice(0, 240)
      ));
      return;
    }

    if (!child || !child.stdout || !child.stderr ||
        typeof child.on !== 'function') {
      finish(new PlaybackExperimentError('EXTRACTION_FAILED', 'Proses yt-dlp tidak menghasilkan pipe output yang sah.'));
      if (child && typeof child.kill === 'function') child.kill();
      return;
    }

    child.stdout.on('data', chunk => {
      if (settled) return;
      const data = Buffer.isBuffer(chunk) ? chunk : Buffer.from(chunk);
      stdoutBytes += data.length;
      if (stdoutBytes > MAX_STDOUT_BYTES) {
        if (typeof child.kill === 'function') child.kill();
        finish(new PlaybackExperimentError('EXTRACTION_OUTPUT_TOO_LARGE', 'Metadata yt-dlp melebihi had output yang dibenarkan.'));
        return;
      }
      stdout += data.toString('utf8');
    });

    child.stderr.on('data', chunk => {
      if (settled) return;
      const data = Buffer.isBuffer(chunk) ? chunk : Buffer.from(chunk);
      const remaining = MAX_STDERR_BYTES - stderrBytes;
      if (remaining > 0) {
        const limited = data.subarray(0, remaining);
        stderr += limited.toString('utf8');
        stderrBytes += limited.length;
      }
    });

    child.on('error', error => {
      finish(new PlaybackExperimentError(
        'EXTRACTION_FAILED',
        'yt-dlp gagal dijalankan: ' + String(error && error.message || error).slice(0, 240)
      ));
    });

    child.on('close', code => {
      if (settled) return;
      if (code !== 0) {
        const message = stderr.trim() || 'yt-dlp keluar dengan kod ' + code + '.';
        if (/playback on other websites has been disabled|embedding.*disabled|embed.*disabled/i.test(message)) {
          finish(new PlaybackExperimentError('EMBEDDING_RESTRICTED', 'Pemilik video menyekat playback di laman luar. Extraction dihentikan.'));
          return;
        }
        if (/private video|video unavailable|has been removed|account associated with this video has been terminated/i.test(message)) {
          finish(new PlaybackExperimentError('VIDEO_UNAVAILABLE', 'yt-dlp melaporkan video tidak tersedia.'));
          return;
        }
        if (/sign in to confirm|login required|members.only|members-only/i.test(message)) {
          finish(new PlaybackExperimentError('ACCESS_RESTRICTED', 'Video memerlukan akses akaun atau keahlian; eksperimen tidak cuba log masuk.'));
          return;
        }
        finish(new PlaybackExperimentError(
          'EXTRACTION_FAILED',
          'yt-dlp gagal membaca metadata: ' + message.slice(0, 500)
        ));
        return;
      }

      try {
        const metadata = JSON.parse(stdout.trim());
        if (!metadata || typeof metadata !== 'object' || Array.isArray(metadata)) {
          throw new Error('Metadata bukan objek JSON.');
        }
        finish(null, metadata);
      } catch (error) {
        finish(new PlaybackExperimentError(
          'EXTRACTION_FAILED',
          'Output metadata yt-dlp tidak sah: ' + String(error && error.message || error).slice(0, 180)
        ));
      }
    });

    timer = setTimeout(() => {
      if (typeof child.kill === 'function') child.kill();
      finish(new PlaybackExperimentError('EXTRACTION_TIMEOUT', 'yt-dlp melebihi had masa pemeriksaan.'));
    }, timeoutMs);

    if (timer && typeof timer.unref === 'function') timer.unref();
  });
}

async function inspectPlayback(input, options = {}) {
  let parsed;
  try {
    parsed = parseYouTubeUrl(input);
  } catch (error) {
    return {
      status: error && error.code || 'INVALID_YOUTUBE_URL',
      reason: String(error && error.message || error).slice(0, 400)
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
      reason: precheck.reason || 'Semakan embedding tidak lulus.'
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
      status: error && error.code || 'EXTRACTION_FAILED',
      videoId: parsed.videoId,
      watchUrl: parsed.canonicalUrl,
      title: precheck.title,
      reason: String(error && error.message || error).slice(0, 600)
    };
  }

  const candidate = selectProgressiveMp4(metadata.formats);
  if (!candidate) {
    return {
      status: 'NO_DISCORD_FRIENDLY_MP4',
      videoId: parsed.videoId,
      watchUrl: parsed.canonicalUrl,
      title: typeof metadata.title === 'string' && metadata.title.trim()
        ? metadata.title.trim().slice(0, 300)
        : precheck.title,
      liveStatus: metadata.live_status || (metadata.is_live ? 'is_live' : null),
      reason: metadata.is_live || metadata.live_status === 'is_live'
        ? 'Sumber live tidak menyediakan satu MP4 progresif dengan audio dan video.'
        : 'Tiada format MP4 progresif gabungan audio dan video yang sesuai.'
    };
  }

  return {
    status: 'CANDIDATE_READY',
    videoId: parsed.videoId,
    watchUrl: parsed.canonicalUrl,
    title: typeof metadata.title === 'string' && metadata.title.trim()
      ? metadata.title.trim().slice(0, 300)
      : precheck.title,
    author: typeof metadata.uploader === 'string'
      ? metadata.uploader.slice(0, 160)
      : precheck.authorName,
    candidate
  };
}

function printPlaybackResult(result) {
  const lines = ['Status: ' + result.status];
  if (result.title) lines.push('Tajuk: ' + result.title);
  if (result.videoId) lines.push('Video ID: ' + result.videoId);
  if (result.candidate) {
    lines.push('Format: ' + result.candidate.formatId);
    lines.push('Resolusi: ' + (result.candidate.height || 'tidak diketahui') + 'p');
    lines.push('Codec: ' + result.candidate.videoCodec + ' + ' + result.candidate.audioCodec);
    lines.push('URL calon: ' + result.candidate.url);
    lines.push('Nota: calon URL sementara sahaja; playback Discord belum disahkan.');
  }
  if (result.reason) lines.push('Sebab: ' + result.reason);
  return lines.join('\n');
}

async function main(argv = process.argv.slice(2)) {
  if (argv.length !== 1) {
    process.stderr.write(
      'Penggunaan: node src/experiments/youtube-playback-experiment.js <URL_VIDEO_YOUTUBE>\n'
    );
    process.exitCode = 2;
    return;
  }

  const result = await inspectPlayback(argv[0]);
  process.stdout.write(printPlaybackResult(result) + '\n');
  if (result.status !== 'CANDIDATE_READY') process.exitCode = 1;
}

if (require.main === module) {
  main().catch(error => {
    process.stderr.write('Eksperimen playback gagal: ' + String(error && error.message || error).slice(0, 500) + '\n');
    process.exitCode = 1;
  });
}

module.exports = {
  PlaybackExperimentError,
  parseYouTubeUrl,
  checkEmbeddability,
  selectProgressiveMp4,
  runYtDlp,
  inspectPlayback,
  printPlaybackResult
};
