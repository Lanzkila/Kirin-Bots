'use strict';

const wanakana = require('wanakana');
const hangulRomanization = require('hangul-romanization');
const { pinyin } = require('pinyin-pro');

const TRANSLATION_ENDPOINT = 'https://api.mymemory.translated.net/get';
const TRANSLATION_TIMEOUT_MS = 10_000;
const TRANSLATION_CHUNK_BYTES = 450;
const MAX_TRANSLATION_CHARS = 4500;
const MAX_TRANSLATION_CHUNKS = 12;
const TRANSLATION_CACHE_TTL_MS = 6 * 60 * 60 * 1000;
const MAX_TRANSLATION_CACHE_ENTRIES = 80;
const REQUEST_GAP_MS = 350;

const TARGET_LANGUAGES = Object.freeze({
  ms: 'Bahasa Melayu',
  en: 'English'
});

const translationCache = new Map();

function cleanText(value) {
  return String(value || '')
    .replace(/\u0000/g, '')
    .replace(/\r\n?/g, '\n')
    .trim();
}

function byteLength(value) {
  return Buffer.byteLength(String(value || ''), 'utf8');
}

function splitLongLine(line, maxBytes) {
  const tokens = String(line || '').match(/\s+|[^\s]+/gu) || [];
  const parts = [];
  let current = '';

  const flush = () => {
    if (current) parts.push(current);
    current = '';
  };

  for (const token of tokens) {
    if (byteLength(token) > maxBytes) {
      flush();
      for (const character of Array.from(token)) {
        if (byteLength(current + character) > maxBytes) flush();
        current += character;
      }
      continue;
    }

    if (byteLength(current + token) > maxBytes) flush();
    current += token;
  }

  flush();
  return parts;
}

function splitTranslationChunks(value, maxBytes = TRANSLATION_CHUNK_BYTES) {
  const source = String(value || '').replace(/\r\n?/g, '\n');
  if (!source) return [];

  const safeLimit = Math.max(64, Math.min(480, Number(maxBytes) || TRANSLATION_CHUNK_BYTES));
  const chunks = [];

  for (const paragraph of source.split(/\n\s*\n+/)) {
    let current = '';
    const flush = () => {
      if (current.trim()) chunks.push(current.trim());
      current = '';
    };

    for (const line of paragraph.split('\n')) {
      if (byteLength(line) > safeLimit) {
        flush();
        chunks.push(...splitLongLine(line, safeLimit).map(part => part.trim()).filter(Boolean));
        continue;
      }

      const candidate = current ? current + '\n' + line : line;
      if (byteLength(candidate) > safeLimit) {
        flush();
        current = line;
      } else {
        current = candidate;
      }
    }

    flush();
  }

  return chunks;
}

function detectLyricsSourceLanguage(value) {
  const source = String(value || '');
  if (/[\u3040-\u30ff\u31f0-\u31ff]/u.test(source)) return 'ja';
  if (/[\u1100-\u11ff\u3130-\u318f\ua960-\ua97f\uac00-\ud7af\ud7b0-\ud7ff]/u.test(source)) return 'ko';
  if (/[\u3400-\u4dbf\u4e00-\u9fff]/u.test(source)) return 'zh-CN';
  if (/[\u0400-\u052f]/u.test(source)) return 'ru';
  if (/[\u0600-\u06ff]/u.test(source)) return 'ar';

  const words = new Set((source.toLocaleLowerCase('en').match(/\p{L}+/gu) || []));
  const malayMarkers = [
    'kau', 'awak', 'tak', 'dah', 'nak', 'kat', 'korang', 'macam',
    'boleh', 'sebab', 'sangat', 'untuk', 'dengan'
  ];
  const indonesianMarkers = [
    'kamu', 'enggak', 'nggak', 'banget', 'sudah', 'belum', 'bisa',
    'karena', 'gak', 'tidak', 'aku'
  ];
  const malayScore = malayMarkers.reduce((score, word) => score + Number(words.has(word)), 0);
  const indonesianScore = indonesianMarkers.reduce((score, word) => score + Number(words.has(word)), 0);

  if (malayScore >= 2 && malayScore >= indonesianScore) return 'ms';
  if (indonesianScore >= 2 && indonesianScore > malayScore) return 'id';
  return 'en';
}

function decodeHtml(value) {
  return String(value || '')
    .replace(/<br\s*\/?>/gi, '\n')
    .replace(/<\/(?:p|div|li)\s*>/gi, '\n')
    .replace(/<[^>]+>/g, '')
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
    })
    .replace(/\r\n?/g, '\n')
    .trim();
}

function cacheRead(key) {
  const entry = translationCache.get(key);
  if (!entry) return null;
  if (entry.expiresAt <= Date.now()) {
    translationCache.delete(key);
    return null;
  }
  translationCache.delete(key);
  translationCache.set(key, entry);
  return entry.value;
}

function cacheWrite(key, value) {
  translationCache.delete(key);
  translationCache.set(key, {
    value,
    expiresAt: Date.now() + TRANSLATION_CACHE_TTL_MS
  });
  while (translationCache.size > MAX_TRANSLATION_CACHE_ENTRIES) {
    const oldest = translationCache.keys().next().value;
    if (oldest === undefined) break;
    translationCache.delete(oldest);
  }
}

function delay(milliseconds) {
  return new Promise(resolve => setTimeout(resolve, milliseconds));
}

async function translateChunk(chunk, sourceLanguage, targetLanguage, options) {
  const fetchImpl = options.fetchImpl || fetch;
  const params = new URLSearchParams({
    q: chunk,
    langpair: sourceLanguage + '|' + targetLanguage,
    mt: '1'
  });
  const email = String(options.email ?? process.env.LYRICS_TRANSLATE_EMAIL ?? '').trim();
  if (email) params.set('de', email);

  let response;
  try {
    response = await fetchImpl(TRANSLATION_ENDPOINT + '?' + params.toString(), {
      headers: {
        Accept: 'application/json',
        'User-Agent': 'Kirin-Bots-Music-Lyrics/2.2.0'
      },
      signal: AbortSignal.timeout(options.timeoutMs || TRANSLATION_TIMEOUT_MS)
    });
  } catch (error) {
    throw new Error('Sambungan terjemahan gagal: ' + (error.message || 'network error'));
  }

  if (response.status === 429 || response.status === 503) {
    throw new Error('Servis terjemahan sedang mengehadkan permintaan. Cuba lagi kemudian.');
  }
  if (!response.ok) {
    throw new Error('Servis terjemahan memberi respons HTTP ' + response.status + '.');
  }

  let data;
  try {
    data = await response.json();
  } catch {
    throw new Error('Respons servis terjemahan tidak dapat dibaca.');
  }

  if (data?.quotaFinished) {
    throw new Error('Kuota terjemahan harian sudah habis. Cuba lagi esok atau tetapkan LYRICS_TRANSLATE_EMAIL.');
  }
  if (Number(data?.responseStatus) !== 200) {
    const detail = String(data?.responseDetails || 'Terjemahan tidak tersedia.').trim();
    throw new Error(detail.slice(0, 220));
  }

  const translated = decodeHtml(data?.responseData?.translatedText);
  if (!translated) throw new Error('Provider tidak memulangkan teks terjemahan.');
  return translated;
}

async function translateLyrics(value, targetLanguage, options = {}) {
  const sourceText = cleanText(value);
  const target = String(targetLanguage || '').trim().toLowerCase();
  if (!sourceText) throw new Error('Tiada teks lirik untuk diterjemahkan.');
  if (!Object.hasOwn(TARGET_LANGUAGES, target)) {
    throw new Error('Bahasa sasaran tidak disokong.');
  }

  const characterCount = Array.from(sourceText).length;
  if (characterCount > MAX_TRANSLATION_CHARS) {
    throw new Error('Lirik terlalu panjang untuk satu permintaan terjemahan. Muat turun lirik asal atau gunakan bahagian yang lebih pendek.');
  }

  const source = String(options.sourceLanguage || detectLyricsSourceLanguage(sourceText));
  if (source.toLowerCase() === target.toLowerCase()) {
    throw new Error('Lirik ini sudah dikesan sebagai ' + TARGET_LANGUAGES[target] + '.');
  }

  const cacheKey = source + '|' + target + '|' + sourceText;
  const cached = cacheRead(cacheKey);
  if (cached) return { ...cached, cached: true };

  const chunks = splitTranslationChunks(sourceText);
  if (!chunks.length) throw new Error('Tiada teks lirik yang boleh diterjemahkan.');
  if (chunks.length > MAX_TRANSLATION_CHUNKS) {
    throw new Error('Lirik ini memerlukan terlalu banyak permintaan terjemahan. Cuba muat turun lirik asal.');
  }

  const translatedChunks = [];
  for (let index = 0; index < chunks.length; index++) {
    translatedChunks.push(await translateChunk(chunks[index], source, target, options));
    if (index < chunks.length - 1) {
      const gap = options.requestGapMs == null ? REQUEST_GAP_MS : Math.max(0, Number(options.requestGapMs) || 0);
      await delay(gap);
    }
  }

  const result = {
    text: translatedChunks.join('\n').trim(),
    sourceLanguage: source,
    targetLanguage: target,
    targetName: TARGET_LANGUAGES[target]
  };
  if (!result.text) throw new Error('Provider tidak menghasilkan teks terjemahan.');
  cacheWrite(cacheKey, result);
  return { ...result, cached: false };
}

function romanizeLyrics(value) {
  const source = cleanText(value);
  if (!source) throw new Error('Tiada teks lirik untuk diromanisasikan.');

  const hasKana = /[\u3040-\u30ff\u31f0-\u31ff]/u.test(source);
  const hasKanji = /[\u3400-\u4dbf\u4e00-\u9fff]/u.test(source);
  const hasHangul = /[\u1100-\u11ff\u3130-\u318f\ua960-\ua97f\uac00-\ud7af\ud7b0-\ud7ff]/u.test(source);
  let text = source;
  const languages = [];
  const notes = [];

  if (hasHangul) {
    text = hangulRomanization.convert(text);
    languages.push('Korean Revised Romanization');
  }
  if (hasKana) {
    text = wanakana.toRomaji(text);
    languages.push('Japanese kana / Hepburn');
    if (hasKanji) notes.push('Kanji dikekalkan; hanya hiragana dan katakana diromanisasikan.');
  } else if (!hasHangul && hasKanji) {
    text = pinyin(text, { toneType: 'none', traditional: true });
    languages.push('Mandarin Pinyin');
    notes.push('Han-only text is assumed to be Mandarin; Japanese Kanji without Kana cannot be identified reliably.');
  }

  if (!languages.length || text === source) {
    throw new Error('Tiada tulisan Jepun (kana), Korea (Hangul) atau Cina yang dapat diromanisasikan.');
  }

  return {
    text,
    languages,
    note: notes.join(' '),
    changed: text !== source
  };
}

function clearTranslationCache() {
  translationCache.clear();
}

module.exports = {
  TARGET_LANGUAGES,
  TRANSLATION_ENDPOINT,
  TRANSLATION_CHUNK_BYTES,
  MAX_TRANSLATION_CHARS,
  MAX_TRANSLATION_CHUNKS,
  splitTranslationChunks,
  detectLyricsSourceLanguage,
  translateLyrics,
  romanizeLyrics,
  clearTranslationCache
};
