'use strict';

const API_BASE = 'https://lrclib.net';
const LIRIQO_API_BASE = 'https://api.liriqo-alfarrizi.my.id/v1';
const USER_AGENT = 'Kirin-Bots/2.1.0 (https://github.com/Lanzkila/Kirin-Bots)';
const LIRIQO_USER_AGENT = USER_AGENT;
const CACHE_TTL_MS = 10 * 60 * 1000;
const MISS_TTL_MS = 90 * 1000;
const PAGE_CHAR_LIMIT = 3500;
const cache = new Map();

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

function bestMatch(records, track) {
  if (!Array.isArray(records)) return null;
  const targetTitle = String(track?.title || '').trim();
  const targetArtist = String(track?.author || '').trim();
  if (!targetTitle || !targetArtist || /^unknown$/i.test(targetArtist)) return null;

  const ranked = records.map(record => {
    const titleScore = titleSimilarity(targetTitle, record?.trackName || record?.name);
    const artistScore = artistSimilarity(targetArtist, record?.artistName);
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
  if (!best || best.titleScore < 0.72 || best.artistScore < 0.72) return null;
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

function containsJapaneseScript(value) {
  return /[\u3040-\u30ff\u3400-\u9fff]/u.test(String(value || ''));
}

function normalizeTitleForMatch(value) {
  const cleaned = String(value || '')
    .replace(/\s*[\[(](?:official\s+)?(?:lyric(?:s)?(?:\s+video)?|audio|music\s+video|visuali[sz]er|karaoke|remaster(?:ed)?|album\s+version|radio\s+edit|acoustic(?:\s+version)?|live(?:\s+version)?|sped\s+up|slowed(?:\s+and\s+reverb)?)[^\])]*[\])\s*/gi, ' ')
    .replace(/\s*[-–—|]\s*(?:official\s+)?(?:lyrics?|audio|music\s+video|visuali[sz]er|karaoke)\b.*$/i, '');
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

function formatLrcTimestamp(milliseconds) {
  const centiseconds = Math.max(0, Math.floor(Number(milliseconds || 0) / 10));
  const minutes = Math.floor(centiseconds / 6000);
  const seconds = Math.floor((centiseconds % 6000) / 100);
  const fraction = centiseconds % 100;
  return '[' + String(minutes).padStart(2, '0') + ':' +
    String(seconds).padStart(2, '0') + '.' + String(fraction).padStart(2, '0') + ']';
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

function chooseLiriQoCandidate(data, track) {
  const candidates = [];
  const seen = new Set();
  const add = candidate => {
    if (!candidate || typeof candidate !== 'object' || !hasLiriQoLyrics(candidate)) return;
    const key = String(candidate.provider || '') + '|' +
      String(candidate.upstreamProvider || candidate.lyricsSource || '');
    if (seen.has(key)) return;
    seen.add(key);
    candidates.push(candidate);
  };

  // The API-selected primary is authoritative; remaining tracks are pre-ranked.
  add(data?.primary);
  if (Array.isArray(data?.tracks)) data.tracks.forEach(add);
  if (!candidates.length) return null;

  const metadata = data?.metadata || {};
  const metadataTitle = String(metadata.title || metadata.trackName || '').trim();
  const metadataArtist = String(metadata.artist || metadata.artistName || '').trim();
  const hasVideoIdentity = Boolean(youtubeVideoId(track.url));

  if (metadataTitle && titleSimilarity(track.title, metadataTitle) < 0.72) {
    const crossScript = containsJapaneseScript(track.title) !== containsJapaneseScript(metadataTitle);
    if (!crossScript || !hasVideoIdentity) return null;
  }
  if (metadataArtist && artistSimilarity(track.author, metadataArtist) < 0.72) {
    const crossScript = containsJapaneseScript(track.author) !== containsJapaneseScript(metadataArtist);
    if (!crossScript || !hasVideoIdentity) return null;
  }

  // LiriQo returns the selected primary and remaining tracks in ranked order.
  // Do not override its matching decision with a fixed provider preference.
  return candidates[0];
}

function toLiriQoRecord(data, track) {
  const raw = chooseLiriQoCandidate(data, track);
  if (!raw) return null;
  const metadata = data.metadata || {};
  const timed = Array.isArray(raw.timed) ? raw.timed : [];
  const generatedLrc = timed
    .filter(line => Number.isFinite(Number(line?.start)) && String(line?.text || '').trim())
    .map(line => formatLrcTimestamp(line.start) + String(line.text).trim())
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
  const synced = String(raw.lrc || generatedLrc).trim();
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
    duration: Number(metadata.duration || track.duration) || 0,
    instrumental: Boolean(raw.isInstrumental || raw.instrumental || metadata.instrumental),
    plainLyrics: plain,
    syncedLyrics: synced,
    providerId: provider,
    providerName,
    sourceUrl: 'https://github.com/AlFarrizi-Studio/LiriQo'
  };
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
  return [
    normalize(track?.title),
    normalize(track?.author),
    normalize(track?.album),
    Math.round(Number(track?.duration || 0)),
    youtubeVideoId(track?.url) || ''
  ].join('|');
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

  let liriQoError = null;
  try {
    const enriched = await lookupLiriQo(track, fetchImpl);
    if (enriched) {
      const value = { record: enriched, reason: null };
      if (useCache) cache.set(key, { value, expiresAt: Date.now() + CACHE_TTL_MS });
      return value;
    }
  } catch (error) {
    liriQoError = error;
  }

  const album = String(track?.album || '').trim();
  const duration = Math.round(Number(track?.duration || 0));
  let raw = null;

  // LRCLIB is the independent fallback when the multi-provider gateway has no match.
  if (album && duration >= 1 && duration <= 3600) {
    const params = new URLSearchParams({
      track_name: title,
      artist_name: artist,
      album_name: album,
      duration: String(duration)
    });
    raw = await requestJson(API_BASE + '/api/get?' + params.toString(), fetchImpl);
  }

  if (raw && (
    titleSimilarity(title, raw.trackName || raw.name) < 0.72 ||
    artistSimilarity(artist, raw.artistName) < 0.72
  )) raw = null;

  if (!raw) {
    if (album && duration >= 1 && duration <= 3600) await new Promise(resolve => setTimeout(resolve, 300));
    const search = new URLSearchParams({ track_name: title, artist_name: artist });
    const results = await requestJson(API_BASE + '/api/search?' + search.toString(), fetchImpl);
    raw = bestMatch(results, track);
  }

  const lrclibRecord = toRecord(raw);
  const record = lrclibRecord ? { ...lrclibRecord, providerId: 'lrclib',
    providerName: 'LRCLIB', sourceUrl: 'https://lrclib.net' } : null;
  const value = {
    record,
    reason: record ? null : (liriQoError
      ? 'LiriQo dan LRCLIB tidak dapat menemukan lirik untuk lagu ini.'
      : 'Lirik untuk lagu ini belum dijumpai di LiriQo atau LRCLIB.')
  };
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
  LIRIQO_API_BASE,
  normalize,
  similarity,
  bestMatch,
  containsJapaneseScript,
  youtubeVideoId,
  formatLrcTimestamp,
  liriQoProviderOrder,
  chooseLiriQoCandidate,
  toLiriQoRecord,
  lookupLiriQo,
  toRecord,
  splitPages,
  lyricsPages,
  lookupLyrics,
  clearLyricsCache
};
