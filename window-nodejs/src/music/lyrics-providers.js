'use strict';

const DEFAULT_TIMEOUT_MS = 6500;
const BROWSER_USER_AGENT = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36';

const DIRECT_PROVIDERS = Object.freeze([
  { id: 'lyricsplus', name: 'LyricsPlus', type: 'direct', endpoint: 'lyricsplus.prjktla.my.id' },
  { id: 'lrcred', name: 'LrcRed', type: 'direct', endpoint: 'lrc.red' },
  { id: 'blyrics', name: 'bLyrics', type: 'direct', endpoint: 'api.betterlyrics.org' },
  { id: 'amll', name: 'AMLL', type: 'direct', endpoint: 'api.amll.dev' },
  { id: 'genius', name: 'Genius', type: 'direct', endpoint: 'genius.com' }
]);

// Morphe's complete provider registry. "gateway" providers are currently queried
// through LiriQo when that service returns them; "not-integrated" entries are not
// represented as working sources in this Node.js runtime.
const MORPHE_PROVIDER_CATALOG = Object.freeze([
  { id: 'apple', name: 'Apple Music', support: 'gateway' },
  { id: 'lyricsplus', name: 'LyricsPlus', support: 'direct' },
  { id: 'lrcred', name: 'LrcRed', support: 'direct' },
  { id: 'blyrics', name: 'bLyrics', support: 'direct' },
  { id: 'lyricify', name: 'Lyricify', support: 'not-integrated' },
  { id: 'unison', name: 'Unison', support: 'gateway' },
  { id: 'petitlyrics', name: 'PetitLyrics', support: 'gateway' },
  { id: 'amll', name: 'AMLL', support: 'direct' },
  { id: 'qq', name: 'QQ Music', support: 'gateway' },
  { id: 'simpmusic', name: 'SimpMusic', support: 'not-integrated' },
  { id: 'kugou', name: 'KuGou', support: 'gateway' },
  { id: 'musixmatch', name: 'Musixmatch', support: 'gateway' },
  { id: 'ytmusic', name: 'YouTube Music', support: 'gateway' },
  { id: 'lrclib', name: 'LRCLIB', support: 'direct' },
  { id: 'netease', name: 'NetEase Cloud Music', support: 'gateway' },
  { id: 'luna', name: 'Luna', support: 'not-integrated' },
  { id: 'kuwo', name: 'Kuwo', support: 'gateway' },
  { id: 'lunabeat', name: 'LunaBeat', support: 'not-integrated' },
  { id: 'captions', name: 'YouTube Captions', support: 'not-integrated' },
  { id: 'spotify', name: 'Spotify', support: 'not-integrated' },
  { id: 'deezer', name: 'Deezer', support: 'not-integrated' },
  { id: 'spicylyrics', name: 'Spicy Lyrics', support: 'not-integrated' },
  { id: 'genius', name: 'Genius', support: 'direct' }
]);

function cleanText(value) {
  return String(value || '').replace(/\u0000/g, '').trim();
}

function decodeHtml(value) {
  return String(value || '')
    .replace(/&nbsp;|&#160;/gi, ' ')
    .replace(/&amp;/gi, '&')
    .replace(/&quot;/gi, '"')
    .replace(/&#39;|&apos;/gi, "'")
    .replace(/&lt;/gi, '<')
    .replace(/&gt;/gi, '>')
    .replace(/&#(\d+);/g, (_, raw) => {
      const code = Number(raw);
      return Number.isInteger(code) && code >= 0 && code <= 0x10ffff
        ? String.fromCodePoint(code)
        : '';
    })
    .replace(/&#x([0-9a-f]+);/gi, (_, raw) => {
      const code = Number.parseInt(raw, 16);
      return Number.isInteger(code) && code >= 0 && code <= 0x10ffff
        ? String.fromCodePoint(code)
        : '';
    });
}

function parseTimeMs(value) {
  const raw = cleanText(value);
  if (!raw) return null;

  const unit = /^(-?\d+(?:\.\d+)?)(ms|s)$/i.exec(raw);
  if (unit) {
    const number = Number(unit[1]);
    if (!Number.isFinite(number)) return null;
    return Math.max(0, Math.round(number * (unit[2].toLowerCase() === 's' ? 1000 : 1)));
  }

  const parts = raw.split(':');
  if (parts.length < 2 || parts.length > 3) return null;
  const seconds = Number(parts.pop());
  const minutes = Number(parts.pop());
  const hours = parts.length ? Number(parts.pop()) : 0;
  if (![hours, minutes, seconds].every(Number.isFinite) ||
      minutes < 0 || minutes >= 60 || seconds < 0 || seconds >= 60 || hours < 0) {
    return null;
  }
  return Math.max(0, Math.round((hours * 3600 + minutes * 60 + seconds) * 1000));
}

function htmlToPlain(value) {
  return decodeHtml(String(value || '')
    .replace(/<br\s*\/?>/gi, '\n')
    .replace(/<\/(?:p|div|li|h[1-6])\s*>/gi, '\n')
    .replace(/<[^>]+>/g, ''))
    .replace(/\r\n?/g, '\n')
    .split('\n')
    .map(line => line.replace(/[ \t]+/g, ' ').trim())
    .filter(Boolean)
    .join('\n')
    .trim();
}

function parseTtml(ttml, metadata, providerName, sourceUrl, formatLrcTimestamp) {
  const xml = String(ttml || '');
  if (!/<(?:[\w.-]+:)?tt\b/i.test(xml) && !/<(?:[\w.-]+:)?p\b/i.test(xml)) return null;

  const paragraphs = [];
  const pPattern = /<(?:[\w.-]+:)?p\b([^>]*)>([\s\S]*?)<\/(?:[\w.-]+:)?p\s*>/gi;
  let match;
  while ((match = pPattern.exec(xml)) !== null) {
    const attrs = match[1] || '';
    const body = match[2] || '';
    const beginMatch = /\b(?:begin|start)\s*=\s*["']([^"']+)["']/i.exec(attrs);
    const endMatch = /\b(?:end|finish)\s*=\s*["']([^"']+)["']/i.exec(attrs);
    const text = htmlToPlain(body);
    if (!text) continue;
    paragraphs.push({
      startMs: beginMatch ? parseTimeMs(beginMatch[1]) : null,
      endMs: endMatch ? parseTimeMs(endMatch[1]) : null,
      text
    });
  }

  if (!paragraphs.length) {
    const plain = htmlToPlain(xml.replace(/<head\b[\s\S]*?<\/head>/gi, ''));
    if (!plain) return null;
    return {
      id: null,
      title: cleanText(metadata?.title),
      artist: cleanText(metadata?.artist),
      album: cleanText(metadata?.album),
      duration: Number(metadata?.duration) || 0,
      instrumental: false,
      plainLyrics: plain,
      syncedLyrics: '',
      providerId: providerName.toLowerCase().replace(/[^a-z0-9]+/g, ''),
      providerName,
      sourceUrl
    };
  }

  const plainLyrics = paragraphs.map(line => line.text).join('\n');
  const syncedLyrics = paragraphs.every(line => Number.isFinite(line.startMs))
    ? paragraphs.map(line => formatLrcTimestamp(line.startMs) + line.text).join('\n')
    : '';
  return {
    id: null,
    title: cleanText(metadata?.title),
    artist: cleanText(metadata?.artist),
    album: cleanText(metadata?.album),
    duration: Number(metadata?.duration) || 0,
    instrumental: false,
    plainLyrics,
    syncedLyrics,
    providerId: providerName.toLowerCase().replace(/[^a-z0-9]+/g, ''),
    providerName,
    sourceUrl
  };
}

async function fetchText(url, options = {}) {
  const fetchImpl = options.fetchImpl || fetch;
  const response = await fetchImpl(url, {
    headers: {
      'User-Agent': BROWSER_USER_AGENT,
      Accept: 'application/json, text/html, application/xml, text/xml, */*',
      ...(options.headers || {})
    },
    signal: AbortSignal.timeout(options.timeoutMs || DEFAULT_TIMEOUT_MS)
  });
  if (response.status === 404 || response.status === 204) return null;
  if (response.status === 429 || response.status === 503) {
    const retryAfter = response.headers?.get?.('Retry-After');
    throw new Error(options.providerName + ' HTTP ' + response.status +
      (retryAfter ? '; Retry-After ' + retryAfter + 's.' : '.'));
  }
  if (!response.ok) return null;
  return response.text();
}

async function fetchJson(url, options = {}) {
  const text = await fetchText(url, options);
  if (!text) return null;
  try {
    return JSON.parse(text);
  } catch {
    return null;
  }
}

function toRecordFromText(plainLyrics, metadata, providerName, sourceUrl) {
  const plain = cleanText(plainLyrics);
  if (!plain) return null;
  return {
    id: null,
    title: cleanText(metadata?.title),
    artist: cleanText(metadata?.artist),
    album: cleanText(metadata?.album),
    duration: Number(metadata?.duration) || 0,
    instrumental: false,
    plainLyrics: plain,
    syncedLyrics: '',
    providerId: providerName.toLowerCase().replace(/[^a-z0-9]+/g, ''),
    providerName,
    sourceUrl
  };
}

function scoreHit(hit, track, helpers) {
  const titleList = Array.isArray(hit?.musicNames) ? hit.musicNames : [];
  const artistList = Array.isArray(hit?.artistNames) ? hit.artistNames : [];
  const title = cleanText(hit?.title || hit?.trackName || hit?.musicName || titleList[0]);
  const artist = cleanText(hit?.artist || hit?.artistName ||
    hit?.primary_artist?.name || artistList[0] || artistList.join(', '));
  if (!title || !artist) return null;
  const durationMs = Number(hit?.durationMs) || 0;
  const duration = Number(hit?.duration || hit?.durationSeconds) ||
    (durationMs > 0 ? durationMs / 1000 : 0);
  const titleScore = helpers.titleSimilarity(track.title, title);
  const artistScore = helpers.artistSimilarity(track.author, artist);
  const durationScore = helpers.durationSimilarity(track.duration, duration);
  if (titleScore < 0.72 || artistScore < 0.68) return null;
  return {
    title,
    artist,
    album: cleanText(hit?.album || hit?.albumName),
    duration,
    score: titleScore * 0.55 + artistScore * 0.35 + durationScore * 0.1,
    hit
  };
}

function bestHit(items, track, helpers) {
  if (!Array.isArray(items)) return null;
  return items.map(item => scoreHit(item, track, helpers))
    .filter(Boolean)
    .sort((a, b) => b.score - a.score)[0] || null;
}

async function lookupAml(track, options, helpers) {
  const base = 'https://api.amll.dev/v1/lyrics';
  const params = new URLSearchParams({
    musicName: track.title,
    artistName: track.author
  });
  if (track.album) params.set('albumName', track.album);
  const search = await fetchJson(base + '/search?' + params.toString(), {
    ...options, providerName: 'AMLL'
  });
  const data = search?.data;
  const selected = bestHit(data?.items, track, helpers);
  if (!selected || selected.hit?.id == null) return null;

  const response = await fetchJson(base + '/get?' + new URLSearchParams({
    id: String(selected.hit.id),
    format: 'ttml'
  }).toString(), { ...options, providerName: 'AMLL' });
  const ttml = cleanText(response?.data?.lyrics || response?.lyrics || response?.ttml);
  if (!ttml) return null;
  return parseTtml(ttml, selected, 'AMLL',
    selected.hit?.path ? 'https://amlldb.bikonoo.com/view-lyric.html?file=' + encodeURIComponent(selected.hit.path) : null,
    helpers.formatLrcTimestamp);
}

async function lookupLyricsPlus(track, options, helpers) {
  const hosts = [
    'https://lyricsplus.prjktla.my.id',
    'https://lyricsplus.binimum.org',
    'https://lyricsplus.prjktla.workers.dev'
  ];
  for (const host of hosts) {
    const params = new URLSearchParams({
      title: track.title,
      artist: track.author
    });
    if (track.album) params.set('album', track.album);
    if (Number(track.duration) > 0) params.set('duration', String(Math.round(track.duration)));

    const response = await fetchJson(host + '/v1/ttml/get?' + params.toString(), {
      ...options, providerName: 'LyricsPlus'
    }).catch(() => null);
    const selected = response?.processingTime?.selectedSongMetadata || {};
    const selectedTitle = cleanText(selected.title || selected.trackName);
    const selectedArtist = cleanText(selected.artist || selected.artistName);
    if (selectedTitle && helpers.titleSimilarity(track.title, selectedTitle) < 0.72) continue;
    if (selectedArtist && helpers.artistSimilarity(track.author, selectedArtist) < 0.68) continue;

    const ttml = cleanText(response?.ttml || response?.data?.ttml || response?.data?.lyrics);
    if (ttml) {
      return parseTtml(ttml, {
        title: selectedTitle || track.title,
        artist: selectedArtist || track.author,
        album: selected.album || track.album,
        duration: selected.duration || track.duration
      }, 'LyricsPlus', null, helpers.formatLrcTimestamp);
    }
  }
  return null;
}

async function lookupBLyrics(track, options, helpers) {
  const params = new URLSearchParams({
    s: track.title,
    a: track.author
  });
  if (Number(track.duration) > 0) params.set('d', String(Math.round(track.duration)));
  if (track.album) params.set('al', track.album);

  const root = await fetchJson('https://api.betterlyrics.org/getLyrics?' + params.toString(), {
    ...options, providerName: 'bLyrics'
  });
  const ttml = cleanText(root?.ttml);
  if (!ttml) return null;
  return parseTtml(ttml, track, 'bLyrics', null, helpers.formatLrcTimestamp);
}

async function lookupLrcRed(track, options, helpers) {
  const params = new URLSearchParams({ track: track.title });
  if (track.author) params.set('artist', track.author);
  if (track.album) params.set('album', track.album);
  if (Number(track.duration) > 0) params.set('duration', String(Math.round(track.duration)));

  let root = await fetchJson('https://lrc.red/match.json?' + params.toString(), {
    ...options, providerName: 'LrcRed'
  });
  let hits = root?.hits;
  if (!Array.isArray(hits) || !hits.length) {
    const searchParams = new URLSearchParams({ q: track.title });
    if (track.author) searchParams.set('artist', track.author);
    root = await fetchJson('https://lrc.red/search.json?' + searchParams.toString(), {
      ...options, providerName: 'LrcRed'
    });
    hits = root?.hits;
  }

  const selected = bestHit(hits, track, helpers);
  const isrc = cleanText(selected?.hit?.isrc);
  if (!selected || !isrc || !/^[A-Z]{2}[A-Z0-9]{3}\d{7}$/.test(isrc)) return null;

  const song = await fetchJson('https://lrc.red/s/' + encodeURIComponent(isrc) + '.song.json', {
    ...options, providerName: 'LrcRed'
  });
  const ttml = cleanText(song?.source);
  if (!ttml) return null;
  return parseTtml(ttml, selected, 'LrcRed', 'https://lrc.red/s/' + encodeURIComponent(isrc),
    helpers.formatLrcTimestamp);
}

function extractGeniusLyrics(html) {
  const source = String(html || '');
  const marker = /<div\b[^>]*data-lyrics-container\s*=\s*["']true["'][^>]*>/ig;
  const parts = [];
  let match;

  while ((match = marker.exec(source)) !== null) {
    const openStart = match.index;
    const openEnd = marker.lastIndex;
    let depth = 1;
    let cursor = openEnd;
    const tagPattern = /<\/?div\b[^>]*>/ig;
    tagPattern.lastIndex = openEnd;
    let tag;

    while ((tag = tagPattern.exec(source)) !== null) {
      if (/^<\/div/i.test(tag[0])) depth -= 1;
      else if (!/\/\s*>$/.test(tag[0])) depth += 1;
      cursor = tagPattern.lastIndex;
      if (depth === 0) break;
    }
    if (depth !== 0) continue;

    let block = source.slice(openEnd, tag.index);
    block = block
      .replace(/<[^>]*data-exclude-from-selection[^>]*>[\s\S]*?<\/[^>]+>/gi, '')
      .replace(/<br\s*\/?>/gi, '\n')
      .replace(/<div\b[^>]*>/gi, '\n')
      .replace(/<\/(?:p|div|li)\s*>/gi, '\n')
      .replace(/<[^>]+>/g, '');
    const text = decodeHtml(block).replace(/\r\n?/g, '\n')
      .split('\n').map(line => line.trim()).filter(Boolean).join('\n').trim();
    if (text) parts.push(text);
    marker.lastIndex = cursor;
  }
  return parts.join('\n\n').trim() || null;
}

async function lookupGenius(track, options, helpers) {
  const query = encodeURIComponent(track.author + ' ' + track.title);
  const root = await fetchJson('https://genius.com/api/search/multi?q=' + query, {
    ...options,
    providerName: 'Genius',
    headers: { Referer: 'https://genius.com/' }
  });
  const sections = root?.response?.sections;
  if (!Array.isArray(sections)) return null;

  const hits = [];
  for (const section of sections) {
    if (!['top_hit', 'song'].includes(section?.type) || !Array.isArray(section.hits)) continue;
    for (const wrapper of section.hits) {
      const hit = wrapper?.result;
      if (hit && (hit._type === 'song' || hit.type === 'song') && hit.url) hits.push(hit);
    }
  }

  const selected = bestHit(hits.map(hit => ({
    title: hit.title,
    artist: hit.primary_artist?.name,
    duration: 0,
    raw: hit
  })), track, helpers);
  const hit = selected?.hit?.raw;
  if (!hit?.url) return null;

  const html = await fetchText(hit.url, {
    ...options,
    providerName: 'Genius',
    headers: { Referer: 'https://genius.com/' },
    timeoutMs: 8500
  }).catch(() => null);
  const lyrics = extractGeniusLyrics(html);
  if (!lyrics) return null;
  return toRecordFromText(lyrics, {
    title: selected.title,
    artist: selected.artist,
    album: '',
    duration: 0
  }, 'Genius', hit.url);
}

async function lookupAdditionalLyrics(track, options = {}, helpers) {
  if (!track?.title || !track?.author || !helpers ||
      typeof helpers.titleSimilarity !== 'function' ||
      typeof helpers.artistSimilarity !== 'function' ||
      typeof helpers.durationSimilarity !== 'function' ||
      typeof helpers.formatLrcTimestamp !== 'function') {
    return null;
  }

  const providers = [
    ['LyricsPlus', lookupLyricsPlus],
    ['LrcRed', lookupLrcRed],
    ['bLyrics', lookupBLyrics],
    ['AMLL', lookupAml],
    ['Genius', lookupGenius]
  ];

  for (const [name, lookup] of providers) {
    try {
      const record = await lookup(track, options, helpers);
      if (record && (record.plainLyrics || record.syncedLyrics)) return record;
    } catch (error) {
      if (options.onProviderError) options.onProviderError(name, error);
    }
  }
  return null;
}

module.exports = {
  DIRECT_PROVIDERS,
  MORPHE_PROVIDER_CATALOG,
  decodeHtml,
  parseTimeMs,
  parseTtml,
  extractGeniusLyrics,
  lookupAdditionalLyrics
};
