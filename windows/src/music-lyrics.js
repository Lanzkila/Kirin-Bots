'use strict';

const API_BASE = 'https://lrclib.net';
const USER_AGENT = 'Kirin-Bots/2.1.0 (https://github.com/Lanzkila/Kirin-Bots)';
const CACHE_TTL_MS = 10 * 60 * 1000;
const MISS_TTL_MS = 90 * 1000;
const PAGE_CHAR_LIMIT = 3500;
const cache = new Map();

function normalize(value) {
  return String(value || '')
    .normalize('NFKD')
    .replace(/[\u0300-\u036f]/g, '')
    .toLowerCase()
    .replace(/&/g, ' and ')
    .replace(/[^a-z0-9]+/g, ' ')
    .trim()
    .replace(/\s+/g, ' ');
}

function similarity(left, right) {
  const a = normalize(left);
  const b = normalize(right);
  if (!a || !b) return 0;
  if (a === b) return 1;
  const aa = new Set(a.split(' '));
  const bb = new Set(b.split(' '));
  const smaller = aa.size <= bb.size ? aa : bb;
  const larger = smaller === aa ? bb : aa;
  if ([...smaller].every(token => larger.has(token))) {
    return 0.72 + (smaller.size / larger.size) * 0.25;
  }
  const overlap = [...aa].filter(token => bb.has(token)).length;
  return (2 * overlap) / (aa.size + bb.size);
}

function bestMatch(records, track) {
  if (!Array.isArray(records)) return null;
  const targetTitle = String(track?.title || '').trim();
  const targetArtist = String(track?.author || '').trim();
  if (!targetTitle || !targetArtist || /^unknown$/i.test(targetArtist)) return null;

  const ranked = records.map(record => {
    const titleScore = similarity(targetTitle, record?.trackName || record?.name);
    const artistScore = similarity(targetArtist, record?.artistName);
    const targetDuration = Number(track?.duration || 0);
    const recordDuration = Number(record?.duration || 0);
    const durationScore = targetDuration > 0 && recordDuration > 0
      ? Math.max(0, 1 - Math.abs(targetDuration - recordDuration) / 90)
      : 0.5;
    return {
      record,
      titleScore,
      artistScore,
      score: titleScore * 0.68 + artistScore * 0.27 + durationScore * 0.05
    };
  }).sort((a, b) => b.score - a.score);

  const best = ranked[0];
  if (!best || best.titleScore < 0.72 || best.artistScore < 0.55) return null;
  return best.record;
}

function toRecord(raw) {
  if (!raw || typeof raw !== 'object') return null;
  const title = String(raw.trackName || raw.name || '').trim();
  const artist = String(raw.artistName || '').trim();
  if (!title || !artist) return null;
  return {
    id: Number.isFinite(Number(raw.id)) ? Number(raw.id) : null,
    title,
    artist,
    album: String(raw.albumName || '').trim(),
    duration: Number(raw.duration) || 0,
    instrumental: Boolean(raw.instrumental),
    plainLyrics: typeof raw.plainLyrics === 'string' ? raw.plainLyrics.trim() : '',
    syncedLyrics: typeof raw.syncedLyrics === 'string' ? raw.syncedLyrics.trim() : ''
  };
}

function splitPages(value, limit = PAGE_CHAR_LIMIT) {
  const source = String(value || '').replace(/\r\n/g, '\n').trim();
  if (!source) return [];
  const pages = [];
  let page = '';

  for (const line of source.split('\n')) {
    if (line.length > limit) {
      if (page) {
        pages.push(page);
        page = '';
      }
      let remaining = line;
      while (remaining.length > limit) {
        let cut = remaining.lastIndexOf(' ', limit);
        if (cut < Math.floor(limit * 0.5)) cut = limit;
        pages.push(remaining.slice(0, cut));
        remaining = remaining.slice(cut).trimStart();
      }
      if (remaining) page = remaining;
      continue;
    }
    const next = page ? page + '\n' + line : line;
    if (next.length > limit) {
      pages.push(page);
      page = line;
    } else {
      page = next;
    }
  }
  if (page) pages.push(page);
  return pages.length ? pages : ['Lirik tidak tersedia.'];
}

function lyricsPages(record) {
  if (!record || record.instrumental) return [];
  const synced = String(record.syncedLyrics || '').trim();
  const plain = String(record.plainLyrics || '').trim();
  return splitPages(synced || plain);
}

function cacheKey(track) {
  return [normalize(track?.title), normalize(track?.author), normalize(track?.album)].join('|');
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

async function lookupLyrics(track, { fetchImpl = fetch, useCache = true } = {}) {
  const title = String(track?.title || '').trim();
  const artist = String(track?.author || '').trim();
  if (!title || !artist || /^unknown$/i.test(artist)) {
    return { record: null, reason: 'Metadata tajuk atau artis lagu tidak mencukupi.' };
  }

  const key = cacheKey(track);
  if (useCache) {
    const cached = cache.get(key);
    if (cached && cached.expiresAt > Date.now()) return cached.value;
    if (cached) cache.delete(key);
  }

  const album = String(track?.album || '').trim();
  const duration = Math.round(Number(track?.duration || 0));
  let raw = null;

  // LRCLIB's exact-signature endpoint requires title, artist, album and duration.
  if (album && duration >= 1 && duration <= 3600) {
    const params = new URLSearchParams({
      track_name: title,
      artist_name: artist,
      album_name: album,
      duration: String(duration)
    });
    raw = await requestJson(API_BASE + '/api/get?' + params.toString(), fetchImpl);
  }

  if (!raw) {
    // A single delayed search is used when exact metadata is absent or no exact record exists.
    if (album && duration >= 1 && duration <= 3600) {
      await new Promise(resolve => setTimeout(resolve, 300));
    }
    const search = new URLSearchParams({ track_name: title, artist_name: artist });
    const results = await requestJson(API_BASE + '/api/search?' + search.toString(), fetchImpl);
    raw = bestMatch(results, track);
  }

  const record = toRecord(raw);
  const value = { record, reason: record ? null : 'Lirik untuk lagu ini belum dijumpai di LRCLIB.' };
  if (useCache) {
    cache.set(key, {
      value,
      expiresAt: Date.now() + (record ? CACHE_TTL_MS : MISS_TTL_MS)
    });
  }
  return value;
}

function clearLyricsCache() {
  cache.clear();
}

module.exports = {
  API_BASE,
  normalize,
  similarity,
  bestMatch,
  toRecord,
  splitPages,
  lyricsPages,
  lookupLyrics,
  clearLyricsCache
};
