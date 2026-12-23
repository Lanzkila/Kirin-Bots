'use strict';

const { MORPHE_PROVIDER_CATALOG, lookupAdditionalLyrics } = require('./music-lyrics-providers');

const API_BASE = 'https://lrclib.net';
const LIRIQO_API_BASE = 'https://api.liriqo-alfarrizi.my.id/v1';
const USER_AGENT = 'Kirin-Bots/2.2.0 (https://github.com/Lanzkila/Kirin-Bots)';
const LIRIQO_USER_AGENT = USER_AGENT;
const CACHE_TTL_MS = 10 * 60 * 1000;
const MISS_TTL_MS = 90 * 1000;
const MAX_CACHE_ENTRIES = 300;
const PAGE_CHAR_LIMIT = 3500;
const cache = new Map();
const inFlightLookups = new Map();
const prefetchQueue = [];
const queuedPrefetches = new Map();
const MAX_PREFETCH_QUEUE = 5;
let prefetchRunning = false;

function normalize(value) {
  return String(value || '')
    .normalize('NFKC')
    .toLowerCase()
    .replace(/&/g, ' and ')
    .replace(/[^\p{L}\p{N}]+/gu, ' ')
    .trim()
    .replace(/\s+/g, ' ');
}

function similarity(left, right) {
  const a = normalize(left);
  const b = normalize(right);
  if (!a || !b) return 0;
  if (a === b) return 1;
  if (/[\u3040-\u30ff\u3400-\u9fff]/u.test(a + b)) {
    const compactA = Array.from(a.replace(/\s/g, ''));
    const compactB = Array.from(b.replace(/\s/g, ''));
    if (compactA.length < 2 || compactB.length < 2) return 0;
    const gramsA = new Set(compactA.slice(0, -1).map((char, index) => char + compactA[index + 1]));
    const gramsB = new Set(compactB.slice(0, -1).map((char, index) => char + compactB[index + 1]));
    const overlap = [...gramsA].filter(gram => gramsB.has(gram)).length;
    return (2 * overlap) / (gramsA.size + gramsB.size);
  }
  const aa = new Set(a.split(' '));
  const bb = new Set(b.split(' '));
  const overlap = [...aa].filter(token => bb.has(token)).length;
  return (2 * overlap) / (aa.size + bb.size);
}

function normalizeTitleForMatch(value) {
  const cleaned = String(value || '').replace(
    /\s*(?:[-–—|:]?\s*)?[\[(]?(?:official\s+)?(?:lyric(?:s)?(?:\s+video)?|audio|music\s+video|visuali[sz]er|karaoke|remaster(?:ed)?|album\s+version|radio\s+edit|acoustic(?:\s+version)?|live(?:\s+version)?|sped\s+up|slowed(?:\s+and\s+reverb)?)[\]\)]?\s*$/i,
    ''
  );
  return normalize(cleaned);
}

function normalizeArtistForMatch(value) {
  return normalize(String(value || '').replace(/\s+(?:feat(?:uring)?|ft)\.?\s+.+$/i, ''));
}

function titleSimilarity(left, right) {
  return similarity(normalizeTitleForMatch(left), normalizeTitleForMatch(right));
}

function artistSimilarity(left, right) {
  return similarity(normalizeArtistForMatch(left), normalizeArtistForMatch(right));
}

function durationSimilarity(left, right) {
  const a = Number(left || 0);
  const b = Number(right || 0);
  if (!Number.isFinite(a) || !Number.isFinite(b) || a <= 0 || b <= 0) return 0.5;
  return Math.max(0, 1 - Math.abs(a - b) / 45);
}

function bestMatch(records, track) {
  if (!Array.isArray(records)) return null;
  const targetTitle = String(track?.title || '').trim();
  const targetArtist = String(track?.author || '').trim();
  if (!targetTitle || !targetArtist || /^unknown$/i.test(targetArtist)) return null;

  const ranked = records.map(record => {
    const titleScore = titleSimilarity(targetTitle, record?.trackName || record?.name);
    const artistScore = artistSimilarity(targetArtist, record?.artistName);
    const durationScore = durationSimilarity(track?.duration, record?.duration);
    return {
      record,
      titleScore,
      artistScore,
      durationScore,
      score: titleScore * 0.58 + artistScore * 0.32 + durationScore * 0.10
    };
  }).sort((a, b) => b.score - a.score);

  const best = ranked[0];
  if (!best || best.titleScore < 0.72 || best.artistScore < 0.72) return null;
  if (best.durationScore < 0.20 && Number(track?.duration) > 0 && Number(best.record?.duration) > 0) return null;
  return best.record;
}

function toRecord(raw) {
  if (!raw || typeof raw !== 'object') return null;
  const title = String(raw.trackName || raw.name || '').trim();
  const artist = String(raw.artistName || '').trim();
  if (!title || !artist) return null;
  const syncedLyrics = typeof raw.syncedLyrics === 'string' ? raw.syncedLyrics.trim() : '';
  const normalizedSynced = normalizeLrc(syncedLyrics);
  return {
    id: Number.isFinite(Number(raw.id)) ? Number(raw.id) : null,
    title,
    artist,
    album: String(raw.albumName || '').trim(),
    duration: Number(raw.duration) || 0,
    instrumental: Boolean(raw.instrumental),
    plainLyrics: typeof raw.plainLyrics === 'string' ? raw.plainLyrics.trim() : '',
    syncedLyrics: normalizedSynced || syncedLyrics,
    providerId: 'lrclib',
    providerName: 'LRCLIB',
    sourceUrl: 'https://lrclib.net'
  };
}

function containsJapaneseScript(value) {
  return /[\u3040-\u30ff\u3400-\u9fff]/u.test(String(value || ''));
}

function formatLrcTimestamp(milliseconds) {
  const centiseconds = Math.max(0, Math.floor(Number(milliseconds || 0) / 10));
  const minutes = Math.floor(centiseconds / 6000);
  const seconds = Math.floor((centiseconds % 6000) / 100);
  const fraction = centiseconds % 100;
  return '[' + String(minutes).padStart(2, '0') + ':' +
    String(seconds).padStart(2, '0') + '.' + String(fraction).padStart(2, '0') + ']';
}

/**
 * Parse standard LRC timestamps, repeated timestamps, and [offset:] metadata.
 * Invalid metadata lines are ignored; timed lyric lines are returned in playback order.
 */
function parseLrc(value) {
  const source = String(value || '').replace(/\r\n?/g, '\n');
  if (!source.trim()) return [];
  let offsetMs = 0;
  let order = 0;
  const parsed = [];
  const timestampPattern = /\[(\d{1,3}):(\d{2})(?:[.:](\d{1,3}))?\]/g;

  for (const rawLine of source.split('\n')) {
    const line = rawLine.trim();
    if (!line) continue;
    const offset = /^\[offset\s*:\s*([+-]?\d+)\]$/i.exec(line);
    if (offset) {
      const nextOffset = Number(offset[1]);
      if (Number.isSafeInteger(nextOffset)) offsetMs = nextOffset;
      continue;
    }

    const timestamps = [];
    let match;
    let end = 0;
    timestampPattern.lastIndex = 0;
    while ((match = timestampPattern.exec(line)) !== null) {
      const minutes = Number(match[1]);
      const seconds = Number(match[2]);
      end = timestampPattern.lastIndex;
      const fraction = String(match[3] || '0');
      if (seconds >= 60) continue;
      const fractionMs = fraction.length === 1
        ? Number(fraction) * 100
        : fraction.length === 2
          ? Number(fraction) * 10
          : Number(fraction.slice(0, 3));
      const timeMs = Math.max(0, minutes * 60_000 + seconds * 1000 + fractionMs + offsetMs);
      timestamps.push(timeMs);
    }

    if (!timestamps.length) continue;
    const text = line.slice(end).trim();
    if (!text) continue;
    for (const timeMs of timestamps) {
      parsed.push({ timeMs, text, order: order++ });
    }
  }

  parsed.sort((a, b) => a.timeMs - b.timeMs || a.order - b.order);
  const seen = new Set();
  return parsed.filter(line => {
    const key = line.timeMs + '|' + line.text;
    if (seen.has(key)) return false;
    seen.add(key);
    return true;
  }).map(({ timeMs, text }) => ({ timeMs, text }));
}

function normalizeLrc(value) {
  const parsed = parseLrc(value);
  if (!parsed.length) return '';
  return parsed.map(line => formatLrcTimestamp(line.timeMs) + line.text).join('\n');
}

function hasLiriQoLyrics(candidate) {
  return Boolean(candidate && (
    String(candidate.plain || '').trim() ||
    String(candidate.lrc || '').trim() ||
    (Array.isArray(candidate.timed) && candidate.timed.some(line => String(line?.text || '').trim()))
  ));
}

function liriQoProviderOrder(track) {
  if (containsJapaneseScript(track?.title) || containsJapaneseScript(track?.author)) {
    return ['petitlyrics', 'apple_music_liriqo', 'ytm_line', 'netease',
      'qq_portato', 'kuwo', 'migu', 'unison_community', 'lrclib'];
  }
  return ['ytm_line', 'apple_music_liriqo', 'unison_community', 'netease',
    'lrclib', 'qq_portato', 'kuwo', 'migu', 'kugou_legato', 'petitlyrics'];
}

function youtubeVideoId(value) {
  try {
    const url = new URL(String(value || ''));
    const host = url.hostname.toLowerCase();
    let id = null;
    if (host === 'youtu.be') id = url.pathname.split('/').filter(Boolean)[0] || null;
    else if (['youtube.com', 'www.youtube.com', 'music.youtube.com', 'm.youtube.com',
      'youtube-nocookie.com', 'www.youtube-nocookie.com'].includes(host)) {
      id = url.searchParams.get('v');
      if (!id) {
        const parts = url.pathname.split('/').filter(Boolean);
        if (['embed', 'shorts', 'live', 'v'].includes(parts[0])) id = parts[1] || null;
      }
    }
    return /^[A-Za-z0-9_-]{11}$/.test(String(id || '')) ? id : null;
  } catch {
    return null;
  }
}

function candidateScore(raw, metadata, track, isPrimary) {
  const metadataTitle = String(metadata?.title || metadata?.trackName || '').trim();
  const metadataArtist = String(metadata?.artist || metadata?.artistName || '').trim();
  const candidateTitle = String(raw?.trackName || raw?.title || metadataTitle).trim();
  const candidateArtist = String(raw?.artistName || raw?.artist || metadataArtist).trim();
  const videoId = youtubeVideoId(track?.url);
  const provider = String(raw?.provider || '').toLowerCase();
  const videoBoundProvider = videoId && (
    provider === 'ytm_line' || provider === 'youtube_music' || provider === 'captions'
  );

  const titleScore = candidateTitle ? titleSimilarity(track.title, candidateTitle) : 0;
  const artistScore = candidateArtist ? artistSimilarity(track.author, candidateArtist) : 0;
  const crossScriptTitle = candidateTitle &&
    containsJapaneseScript(track.title) !== containsJapaneseScript(candidateTitle);
  const crossScriptArtist = candidateArtist &&
    containsJapaneseScript(track.author) !== containsJapaneseScript(candidateArtist);

  if (candidateTitle && titleScore < 0.72 && !(crossScriptTitle && videoBoundProvider)) return null;
  if (candidateArtist && artistScore < 0.72 && !(crossScriptArtist && videoBoundProvider)) return null;
  if (!candidateTitle && !videoBoundProvider) return null;
  if (!candidateArtist && !videoBoundProvider) return null;

  const effectiveTitleScore = candidateTitle ? Math.max(titleScore, crossScriptTitle ? 0.78 : 0) : 0.78;
  const effectiveArtistScore = candidateArtist ? Math.max(artistScore, crossScriptArtist ? 0.78 : 0) : 0.78;
  const durationScore = durationSimilarity(track?.duration, metadata?.duration || raw?.duration);
  const synced = Boolean(String(raw?.lrc || '').trim() ||
    (Array.isArray(raw?.timed) && raw.timed.some(line => String(line?.text || '').trim())));
  const plainLength = String(raw?.plain || '').trim().length;
  const qualityBonus = (synced ? 0.055 : 0) + Math.min(plainLength, 1800) / 1800 * 0.015;
  const primaryBonus = isPrimary ? 0.025 : 0;
  const videoBonus = videoBoundProvider ? 0.015 : 0;
  return {
    score: effectiveTitleScore * 0.47 + effectiveArtistScore * 0.38 +
      durationScore * 0.10 + qualityBonus + primaryBonus + videoBonus,
    synced,
    isPrimary
  };
}

function chooseLiriQoCandidate(data, track) {
  const metadata = data?.metadata || {};
  const candidates = [];
  const seen = new Set();
  const add = (candidate, isPrimary) => {
    if (!candidate || typeof candidate !== 'object' || !hasLiriQoLyrics(candidate)) return;
    const key = String(candidate.provider || '') + '|' +
      String(candidate.upstreamProvider || candidate.lyricsSource || '');
    if (seen.has(key)) return;
    seen.add(key);
    const score = candidateScore(candidate, metadata, track, isPrimary);
    if (!score) return;
    candidates.push({ candidate, score });
  };

  add(data?.primary, true);
  if (Array.isArray(data?.tracks)) data.tracks.forEach(candidate => add(candidate, false));
  candidates.sort((a, b) => b.score.score - a.score.score);
  return candidates[0]?.candidate || null;
}

function toLiriQoRecord(data, track) {
  const raw = chooseLiriQoCandidate(data, track);
  if (!raw) return null;
  const metadata = data.metadata || {};
  const timed = Array.isArray(raw.timed) ? raw.timed : [];
  const generatedLrc = timed
    .filter(line => Number.isFinite(Number(line?.start)) && String(line?.text || '').trim())
    .map(line => ({ timeMs: Math.max(0, Number(line.start)), text: String(line.text).trim() }))
    .sort((a, b) => a.timeMs - b.timeMs)
    .map(line => formatLrcTimestamp(line.timeMs) + line.text)
    .join('\n');
  const provider = String(raw.provider || 'LiriQo');
  const upstream = String(raw.upstreamProvider || raw.lyricsSource || '').trim();
  const providerNames = {
    apple_music_liriqo: 'Apple Music',
    unison_community: 'Unison',
    netease: 'NetEase Cloud Music',
    petitlyrics: 'PetitLyrics',
    kugou_legato: 'KuGou',
    kuwo: 'Kuwo',
    migu: 'Migu',
    qq_portato: 'QQ Music',
    lrclib: 'LRCLIB',
    ytm_line: 'YouTube Music',
    musixmatch: 'Musixmatch'
  };
  const plain = String(raw.plain || timed.map(line => line?.text || '').filter(Boolean).join('\n')).trim();
  const synced = normalizeLrc(String(raw.lrc || generatedLrc).trim()) || String(raw.lrc || generatedLrc).trim();
  if (!plain && !synced) return null;
  const displayProvider = providerNames[provider] || provider;
  const providerName = upstream && upstream.toLowerCase() !== displayProvider.toLowerCase()
    ? displayProvider + ' / ' + upstream + ' (LiriQo)'
    : displayProvider + ' (LiriQo)';
  return {
    id: Number.isFinite(Number(raw.id)) ? Number(raw.id) : null,
    title: String(metadata.title || metadata.trackName || track.title).trim(),
    artist: String(metadata.artist || metadata.artistName || track.author).trim(),
    album: String(metadata.album || metadata.albumName || track.album || '').trim(),
    duration: Number(metadata.duration || raw.duration || track.duration) || 0,
    instrumental: Boolean(raw.isInstrumental || raw.instrumental || metadata.instrumental),
    plainLyrics: plain || parseLrc(synced).map(line => line.text).join('\n'),
    syncedLyrics: synced,
    providerId: provider,
    providerName,
    sourceUrl: 'https://github.com/AlFarrizi-Studio/LiriQo'
  };
}

async function lookupLiriQo(track, fetchImpl = fetch) {
  const params = new URLSearchParams({
    title: String(track.title || '').trim(),
    artist: String(track.author || '').trim(),
    full: '1'
  });
  const videoId = youtubeVideoId(track.url);
  if (videoId) params.set('v', videoId);
  const duration = Math.round(Number(track.duration || 0));
  if (duration >= 1 && duration <= 3600) params.set('duration', String(duration));
  const album = String(track.album || '').trim();
  if (album) params.set('album', album);

  let response;
  try {
    response = await fetchImpl(LIRIQO_API_BASE + '/lyrics?' + params.toString(), {
      headers: { 'User-Agent': LIRIQO_USER_AGENT, Accept: 'application/json' },
      signal: AbortSignal.timeout(30_000)
    });
  } catch (error) {
    throw new Error('Sambungan ke LiriQo gagal: ' + (error.message || 'network error'));
  }
  if (response.status === 404) return null;
  if (response.status === 429 || response.status === 503) {
    const retryAfter = response.headers?.get?.('Retry-After');
    throw new Error('LiriQo HTTP ' + response.status +
      (retryAfter ? '; cuba semula selepas ' + retryAfter + ' saat.' : '; cuba semula kemudian.'));
  }
  if (!response.ok) throw new Error('LiriQo memberi respons HTTP ' + response.status + '.');
  let data;
  try {
    data = await response.json();
  } catch {
    throw new Error('Respons LiriQo tidak dapat dibaca.');
  }
  if (data?.error) throw new Error(String(data.error));
  return toLiriQoRecord(data, track);
}

function splitPages(value, limit = PAGE_CHAR_LIMIT) {
  const source = String(value || '').replace(/\r\n/g, '\n').trim();
  if (!source) return [];
  const safeLimit = Math.max(100, Math.min(3900, Number(limit) || PAGE_CHAR_LIMIT));
  const pages = [];
  let page = '';

  for (const line of source.split('\n')) {
    if (line.length > safeLimit) {
      if (page) {
        pages.push(page);
        page = '';
      }
      let remaining = line;
      while (remaining.length > safeLimit) {
        let cut = remaining.lastIndexOf(' ', safeLimit);
        if (cut < Math.floor(safeLimit * 0.5)) cut = safeLimit;
        pages.push(remaining.slice(0, cut));
        remaining = remaining.slice(cut).trimStart();
      }
      if (remaining) page = remaining;
      continue;
    }
    const next = page ? page + '\n' + line : line;
    if (next.length > safeLimit) {
      if (page) pages.push(page);
      page = line;
    } else {
      page = next;
    }
  }
  if (page) pages.push(page);
  return pages;
}

function lyricsPages(record) {
  if (!record || record.instrumental) return [];

  const plain = String(record.plainLyrics || '').trim();
  const parsedPlain = parseLrc(plain);
  const plainText = parsedPlain.length
    ? parsedPlain.map(line => line.text).join('\n')
    : plain;
  if (plainText) return splitPages(plainText);

  const syncedLines = parseLrc(record.syncedLyrics);
  if (syncedLines.length) {
    return splitPages(syncedLines.map(line => line.text).join('\n'));
  }

  const fallback = String(record.syncedLyrics || '')
    .replace(/^\[\d{1,3}:\d{2}(?:[.:]\d{1,3})?\]/gm, '')
    .trim();
  return splitPages(fallback);
}

function cacheKey(track) {
  return [
    normalize(track?.title),
    normalize(track?.author),
    normalize(track?.album),
    Math.round(Number(track?.duration || 0)),
    youtubeVideoId(track?.url) || ''
  ].join('|');
}

function cacheRead(key) {
  const entry = cache.get(key);
  if (!entry) return null;
  if (entry.expiresAt <= Date.now()) {
    cache.delete(key);
    return null;
  }
  cache.delete(key);
  cache.set(key, entry);
  return entry.value;
}

function cacheWrite(key, value, ttl) {
  cache.delete(key);
  cache.set(key, { value, expiresAt: Date.now() + ttl });
  while (cache.size > MAX_CACHE_ENTRIES) {
    const oldest = cache.keys().next().value;
    if (oldest === undefined) break;
    cache.delete(oldest);
  }
}

async function requestJson(url, fetchImpl = fetch) {
  let response;
  try {
    response = await fetchImpl(url, {
      headers: { 'User-Agent': USER_AGENT, Accept: 'application/json' },
      signal: AbortSignal.timeout(12_000)
    });
  } catch (error) {
    throw new Error('Sambungan ke LRCLIB gagal: ' + (error.message || 'network error'));
  }

  if (response.status === 404) return null;
  if (response.status === 429 || response.status === 503) {
    const retryAfter = response.headers?.get?.('Retry-After');
    const retryText = retryAfter ? ' Cuba semula selepas ' + retryAfter + ' saat.' : ' Cuba semula kemudian.';
    throw new Error('LRCLIB sedang mengehadkan permintaan (' + response.status + ').' + retryText);
  }
  if (!response.ok) throw new Error('LRCLIB memberi respons HTTP ' + response.status + '.');
  try {
    return await response.json();
  } catch {
    throw new Error('Respons LRCLIB tidak dapat dibaca.');
  }
}

async function lookupLyricsUncached(track, options) {
  const fetchImpl = options.fetchImpl || fetch;
  let liriQoError = null;
  try {
    const enriched = await lookupLiriQo(track, fetchImpl);
    if (enriched) return { record: enriched, reason: null };
  } catch (error) {
    liriQoError = error;
  }

  try {
    const additional = await lookupAdditionalLyrics(track, { fetchImpl }, {
      titleSimilarity,
      artistSimilarity,
      durationSimilarity,
      formatLrcTimestamp
    });
    if (additional) return { record: additional, reason: null };
  } catch (error) {
    // Individual providers are isolated; LRCLIB remains the independent final fallback.
    liriQoError = liriQoError || error;
  }

  const album = String(track?.album || '').trim();
  const duration = Math.round(Number(track?.duration || 0));
  let raw = null;

  if (album && duration >= 1 && duration <= 3600) {
    const params = new URLSearchParams({
      track_name: String(track.title).trim(),
      artist_name: String(track.author).trim(),
      album_name: album,
      duration: String(duration)
    });
    raw = await requestJson(API_BASE + '/api/get?' + params.toString(), fetchImpl);
  }

  if (raw && (
    titleSimilarity(track.title, raw.trackName || raw.name) < 0.72 ||
    artistSimilarity(track.author, raw.artistName) < 0.72
  )) raw = null;

  if (!raw) {
    if (album && duration >= 1 && duration <= 3600) {
      await new Promise(resolve => setTimeout(resolve, 300));
    }
    const search = new URLSearchParams({
      track_name: String(track.title).trim(),
      artist_name: String(track.author).trim()
    });
    const results = await requestJson(API_BASE + '/api/search?' + search.toString(), fetchImpl);
    raw = bestMatch(results, track);
  }

  const record = toRecord(raw);
  return {
    record,
    reason: record ? null : (liriQoError
      ? 'LiriQo dan LRCLIB tidak dapat menemukan lirik untuk lagu ini.'
      : 'Lirik untuk lagu ini belum dijumpai di LiriQo atau LRCLIB.')
  };
}

async function lookupLyrics(track, options = {}) {
  const title = String(track?.title || '').trim();
  const artist = String(track?.author || '').trim();
  if (!title || !artist || /^unknown$/i.test(artist)) {
    return { record: null, reason: 'Metadata tajuk atau artis lagu tidak mencukupi.' };
  }

  const key = cacheKey(track);
  const useCache = options.useCache !== false;
  if (useCache) {
    const cached = cacheRead(key);
    if (cached) return cached;
  }

  const existing = inFlightLookups.get(key);
  if (existing) return existing;

  const operation = lookupLyricsUncached(track, options).then(result => {
    if (useCache) {
      cacheWrite(key, result, result.record ? CACHE_TTL_MS : MISS_TTL_MS);
    }
    return result;
  }).finally(() => {
    if (inFlightLookups.get(key) === operation) inFlightLookups.delete(key);
  });

  inFlightLookups.set(key, operation);
  return operation;
}

function parseLyricsSearchQuery(value) {
  const query = String(value || '').trim();
  if (!query) return null;
  if (query.length > 240) {
    throw new Error('Carian lirik maksimum 240 aksara.');
  }

  const match = /\s+(?:-|–|—|\|)\s+|\s+by\s+|^[-–—|]\s+/i.exec(query);
  if (!match) {
    throw new Error('Gunakan format carian: Tajuk Lagu - Nama Artis.');
  }
  const title = query.slice(0, match.index).trim();
  const author = query.slice(match.index + match[0].length).trim();
  if (!title || !author) {
    throw new Error('Tajuk lagu dan nama artis mesti diisi.');
  }
  if (title.length > 120 || author.length > 100) {
    throw new Error('Tajuk maksimum 120 aksara dan nama artis maksimum 100 aksara.');
  }
  return { title, author, album: '', duration: 0, url: null };
}

function prefetchLyrics(track, options = {}) {
  const title = String(track?.title || '').trim();
  const artist = String(track?.author || '').trim();
  if (!title || !artist || /^unknown$/i.test(artist)) {
    return Promise.resolve({ record: null, reason: 'Metadata tajuk atau artis lagu tidak mencukupi.' });
  }

  const key = cacheKey(track);
  const cached = cacheRead(key);
  if (cached) return Promise.resolve(cached);
  const inFlight = inFlightLookups.get(key);
  if (inFlight) return inFlight;
  const queued = queuedPrefetches.get(key);
  if (queued) return queued.promise;

  let resolveJob;
  const promise = new Promise(resolve => { resolveJob = resolve; });
  const job = { key, track, options, promise, resolve: resolveJob };

  if (prefetchQueue.length >= MAX_PREFETCH_QUEUE) {
    const discarded = prefetchQueue.shift();
    if (discarded) {
      queuedPrefetches.delete(discarded.key);
      discarded.resolve({
        record: null,
        reason: 'Prefetch digantikan oleh lagu yang lebih hampir dalam queue.'
      });
    }
  }

  prefetchQueue.push(job);
  queuedPrefetches.set(key, job);
  if (!prefetchRunning) void drainPrefetchQueue();
  return promise;
}

async function drainPrefetchQueue() {
  if (prefetchRunning) return;
  prefetchRunning = true;
  try {
    while (prefetchQueue.length) {
      const job = prefetchQueue.shift();
      if (!job) continue;
      try {
        job.resolve(await lookupLyrics(job.track, job.options));
      } catch (error) {
        job.resolve({
          record: null,
          reason: String(error?.message || 'Prefetch lirik gagal.')
        });
      } finally {
        if (queuedPrefetches.get(job.key) === job) {
          queuedPrefetches.delete(job.key);
        }
      }
    }
  } finally {
    prefetchRunning = false;
    if (prefetchQueue.length) void drainPrefetchQueue();
  }
}

function clearLyricsCache() {
  cache.clear();
}

module.exports = {
  API_BASE,
  LIRIQO_API_BASE,
  MORPHE_PROVIDER_CATALOG,
  normalize,
  similarity,
  titleSimilarity,
  artistSimilarity,
  durationSimilarity,
  bestMatch,
  containsJapaneseScript,
  youtubeVideoId,
  formatLrcTimestamp,
  parseLrc,
  normalizeLrc,
  liriQoProviderOrder,
  chooseLiriQoCandidate,
  toLiriQoRecord,
  lookupLiriQo,
  toRecord,
  splitPages,
  lyricsPages,
  parseLyricsSearchQuery,
  lookupLyrics,
  prefetchLyrics,
  clearLyricsCache
};
