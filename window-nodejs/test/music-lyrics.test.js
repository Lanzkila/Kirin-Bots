'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const { parseTtml, extractGeniusLyrics, lookupAdditionalLyrics, MORPHE_PROVIDER_CATALOG } = require('../src/music-lyrics-providers');
const { splitTranslationChunks, detectLyricsSourceLanguage, translateLyrics, romanizeLyrics, clearTranslationCache } = require('../src/music-lyrics-localization');

const {
  normalize,
  parseLrc,
  normalizeLrc,
  parseLyricsSearchQuery,
  similarity,
  titleSimilarity,
  artistSimilarity,
  durationSimilarity,
  bestMatch,
  toRecord,
  splitPages,
  lyricsPages,
  lookupLyrics,
  prefetchLyrics,
  liriQoProviderOrder,
  toLiriQoRecord,
  formatLrcTimestamp,
  youtubeVideoId
} = require('../src/music-lyrics');

test('normalizes song and artist metadata consistently', () => {
  assert.equal(normalize('YOASOBI — アイドル'), 'yoasobi アイドル');
  assert.equal(normalize('アイドル'), 'アイドル');
  assert.equal(similarity('Idol', 'Idol'), 1);
  assert.equal(titleSimilarity('The Beginning (Album Version)', 'The Beginning'), 1);
});

test('search fallback selects matching title and artist rather than unrelated results', () => {
  const track = { title: 'Idol', author: 'YOASOBI', duration: 210 };
  const result = bestMatch([
    { trackName: 'Idol', artistName: 'Random Artist', duration: 210 },
    { trackName: 'Idol', artistName: 'YOASOBI', duration: 210 }
  ], track);
  assert.equal(result.artistName, 'YOASOBI');
  assert.equal(bestMatch([{ trackName: 'Idol', artistName: 'Another Singer' }], track), null);
});

test('rejects a short Malay title that only partially overlaps a different song', () => {
  const track = { title: 'Cinta', author: 'Insomniacks', duration: 210 };
  assert.equal(bestMatch([
    { trackName: 'Cinta Kita', artistName: 'Insomniacks', duration: 210 }
  ], track), null);
});

test('accepts a genuine title when only an official-audio suffix differs', () => {
  const track = { title: 'Pulang', author: 'Insomniacks', duration: 220 };
  const result = bestMatch([
    { trackName: 'Pulang (Official Audio)', artistName: 'Insomniacks', duration: 220 }
  ], track);
  assert.equal(result.trackName, 'Pulang (Official Audio)');
});

test('uses LiriQo primary instead of overriding it with the local YouTube Music preference', () => {
  const track = { title: 'Pulang', author: 'Insomniacks', album: 'Single', duration: 220 };
  const record = toLiriQoRecord({
    metadata: { title: 'Pulang', artist: 'Insomniacks', album: 'Single', duration: 220 },
    primary: { provider: 'netease', plain: 'Lyrics selected by LiriQo primary' },
    tracks: [
      { provider: 'ytm_line', plain: 'Different provider lyrics from list' },
      { provider: 'netease', plain: 'Duplicate ranked candidate' }
    ]
  }, track);
  assert.equal(record.providerId, 'netease');
  assert.equal(record.plainLyrics, 'Lyrics selected by LiriQo primary');
});

test('converts LRCLIB records and keeps synced LRC when available', () => {
  const record = toRecord({
    id: 12,
    trackName: 'Song',
    artistName: 'Artist',
    albumName: 'Album',
    duration: 180,
    plainLyrics: 'Plain verse',
    syncedLyrics: '[00:12.00]Synced verse'
  });
  assert.equal(record.id, 12);
  assert.deepEqual(lyricsPages(record), ['Plain verse']);
});

test('splits long lyric text into complete pages within Discord embed limits', () => {
  const source = Array.from({ length: 80 }, (_, index) => ('Line ' + index + ' - ' + 'lyric '.repeat(8)).trimEnd()).join('\n');
  const pages = splitPages(source, 500);
  assert.ok(pages.length > 1);
  assert.ok(pages.every(page => page.length <= 500));
  assert.equal(pages.join('\n'), source);
});

test('requests an exact LRCLIB signature with a client identifying User-Agent', async () => {
  let capturedUrl;
  let capturedHeaders;
  const result = await lookupLyrics(
    { title: 'Song Name', author: 'Artist Name', album: 'Album Name', duration: 180 },
    {
      useCache: false,
      fetchImpl: async (url, options) => {
        capturedUrl = new URL(url);
        capturedHeaders = options.headers;
        return {
          ok: true,
          status: 200,
          headers: { get: () => null },
          json: async () => ({
            id: 44, trackName: 'Song Name', artistName: 'Artist Name',
            albumName: 'Album Name', duration: 180, plainLyrics: 'Verse'
          })
        };
      }
    }
  );
  assert.equal(capturedUrl.pathname, '/api/get');
  assert.equal(capturedUrl.searchParams.get('track_name'), 'Song Name');
  assert.equal(capturedUrl.searchParams.get('artist_name'), 'Artist Name');
  assert.equal(capturedUrl.searchParams.get('duration'), '180');
  assert.match(capturedHeaders['User-Agent'], /^Kirin-Bots\//);
  assert.equal(result.record.title, 'Song Name');
});

test('extracts YouTube video IDs for exact lyrics lookups', () => {
  assert.equal(youtubeVideoId('https://www.youtube.com/watch?v=abcdefghijk'), 'abcdefghijk');
  assert.equal(youtubeVideoId('https://youtu.be/abcdefghijk?t=30'), 'abcdefghijk');
  assert.equal(youtubeVideoId('https://example.com/watch?v=abcdefghijk'), null);
});

test('prioritizes PetitLyrics for Japanese metadata and keeps broad providers for other languages', () => {
  assert.equal(liriQoProviderOrder({ title: 'アイドル', author: 'YOASOBI' })[0], 'petitlyrics');
  assert.equal(liriQoProviderOrder({ title: 'Pulang', author: 'Insomniacks' })[0], 'ytm_line');
  assert.equal(formatLrcTimestamp(12345), '[00:12.34]');
});

test('selects the Japanese PetitLyrics candidate and preserves its timestamped lines', () => {
  const track = { title: 'アイドル', author: 'YOASOBI', album: 'THE BOOK 3', duration: 210 };
  const record = toLiriQoRecord({
    metadata: { title: 'アイドル', artist: 'YOASOBI', album: 'THE BOOK 3', duration: 210 },
    primary: {
      provider: 'petitlyrics',
      upstreamProvider: 'PetitLyrics',
      timed: [{ start: 12345, end: 15000, text: 'Japanese line' }]
    },
    tracks: [
      { provider: 'ytm_line', upstreamProvider: 'LyricFind', plain: 'YTM line' },
      {
        provider: 'petitlyrics',
        upstreamProvider: 'PetitLyrics',
        timed: [{ start: 12345, end: 15000, text: 'Japanese line' }]
      }
    ]
  }, { ...track, url: 'https://www.youtube.com/watch?v=abcdefghijk' });
  assert.equal(record.providerId, 'petitlyrics');
  assert.equal(record.providerName, 'PetitLyrics (LiriQo)');
  assert.equal(record.syncedLyrics, '[00:12.34]Japanese line');
  assert.equal(record.plainLyrics, 'Japanese line');
});

test('LiriQo lookup sends title, artist and full provider mode and returns the provider result', async () => {
  const track = { title: 'Pulang', author: 'Insomniacks', album: 'Single', duration: 220 };
  let requestedUrl;
  const result = await lookupLyrics(track, {
    useCache: false,
    fetchImpl: async (url, options) => {
      requestedUrl = new URL(url);
      assert.ok(options.headers['User-Agent'].startsWith('Kirin-Bots/'));
      return {
        ok: true,
        status: 200,
        headers: { get: () => null },
        json: async () => ({
          metadata: { title: 'Pulang', artist: 'Insomniacks', album: 'Single', duration: 220 },
          primary: {
            provider: 'ytm_line',
            upstreamProvider: 'LyricFind',
            timed: [{ start: 1000, text: 'Line one' }]
          },
          tracks: []
        })
      };
    }
  });
  assert.equal(requestedUrl.hostname, 'api.liriqo-alfarrizi.my.id');
  assert.equal(requestedUrl.searchParams.get('title'), 'Pulang');
  assert.equal(requestedUrl.searchParams.get('artist'), 'Insomniacks');
  assert.equal(requestedUrl.searchParams.get('full'), '1');
  assert.equal(result.record.providerId, 'ytm_line');
  assert.equal(result.record.syncedLyrics, '[00:01.00]Line one');
});

test('accepts romanized metadata for a Japanese-script query when artist identity still matches', () => {
  const record = toLiriQoRecord({
    metadata: { title: 'Idol', artist: 'YOASOBI', duration: 210 },
    primary: { provider: 'ytm_line', plain: 'Matched provider line' }
  }, { title: 'アイドル', author: 'YOASOBI', duration: 210, url: 'https://www.youtube.com/watch?v=abcdefghijk' });
  assert.equal(record.title, 'Idol');
  assert.equal(record.providerId, 'ytm_line');
});


test('parses LRC metadata, repeated timestamps and signed offsets in timeline order', () => {
  const parsed = parseLrc([
    '[ti:Example]',
    '[ar:Artist]',
    '[offset:-100]',
    '[00:02.00][00:03.00]Repeated line',
    '[00:01.500]Earlier line',
    '[00:03.00]Repeated line'
  ].join('\n'));
  assert.deepEqual(parsed, [
    { timeMs: 1400, text: 'Earlier line' },
    { timeMs: 1900, text: 'Repeated line' },
    { timeMs: 2900, text: 'Repeated line' }
  ]);
  assert.equal(normalizeLrc('[00:02.00]Line'), '[00:02.00]Line');
});

test('renders lyric text without timestamps for plain and synced-only provider results', () => {
  const plainRecord = {
    instrumental: false,
    plainLyrics: 'Plain verse\nSecond line',
    syncedLyrics: '[00:01.00]Timed verse'
  };
  assert.deepEqual(lyricsPages(plainRecord), ['Plain verse\nSecond line']);

  const syncedOnlyRecord = {
    instrumental: false,
    plainLyrics: '',
    syncedLyrics: '[00:01.00]Timed verse\n[00:03.50]Second timed line'
  };
  assert.deepEqual(lyricsPages(syncedOnlyRecord), ['Timed verse\nSecond timed line']);

  const timestampedPlainRecord = {
    instrumental: false,
    plainLyrics: '[00:02.00]Plain field with accidental timecode',
    syncedLyrics: ''
  };
  assert.deepEqual(lyricsPages(timestampedPlainRecord), ['Plain field with accidental timecode']);
  assert.doesNotMatch(lyricsPages(syncedOnlyRecord).join('\n'), /\[\d{1,3}:\d{2}/);
});

test('manual lyrics search requires and parses a title plus artist', () => {
  assert.deepEqual(parseLyricsSearchQuery('Pulang - Insomniacks'), {
    title: 'Pulang',
    author: 'Insomniacks',
    album: '',
    duration: 0,
    url: null
  });
  assert.deepEqual(parseLyricsSearchQuery('アイドル | YOASOBI').author, 'YOASOBI');
  assert.throws(() => parseLyricsSearchQuery('Pulang sahaja'), /Tajuk Lagu - Nama Artis/);
  assert.throws(() => parseLyricsSearchQuery(' - Insomniacks'), /mesti diisi/);
});

test('rejects a mismatched primary candidate and selects the correctly identified provider result', () => {
  const record = toLiriQoRecord({
    metadata: { title: 'Pulang', artist: 'Insomniacks', duration: 220 },
    primary: {
      provider: 'netease',
      trackName: 'Wrong Song',
      artistName: 'Wrong Artist',
      plain: 'Wrong lyrics'
    },
    tracks: [{
      provider: 'ytm_line',
      trackName: 'Pulang',
      artistName: 'Insomniacks',
      lrc: '[00:01.00]Correct timed lyric'
    }]
  }, { title: 'Pulang', author: 'Insomniacks', duration: 220 });
  assert.equal(record.providerId, 'ytm_line');
  assert.equal(record.syncedLyrics, '[00:01.00]Correct timed lyric');
});

test('deduplicates concurrent lookups for the same track', async () => {
  const track = { title: 'Concurrent Test Song', author: 'Kirin Test Artist', album: '', duration: 0 };
  let requests = 0;
  let release;
  const gate = new Promise(resolve => { release = resolve; });
  const fetchImpl = async () => {
    requests += 1;
    await gate;
    return {
      ok: true,
      status: 200,
      headers: { get: () => null },
      json: async () => ({
        metadata: { title: track.title, artist: track.author },
        primary: { provider: 'ytm_line', plain: 'Concurrent lyric result' },
        tracks: []
      })
    };
  };
  const first = lookupLyrics(track, { fetchImpl });
  const second = lookupLyrics(track, { fetchImpl });
  await new Promise(resolve => setImmediate(resolve));
  assert.equal(requests, 1);
  release();
  const [a, b] = await Promise.all([first, second]);
  assert.equal(a.record.title, track.title);
  assert.equal(b.record.title, track.title);
  assert.equal(requests, 1);
});


test('prefetches upcoming lyrics sequentially and deduplicates the same queued track', async () => {
  const firstTrack = { title: 'Prefetch One', author: 'Kirin Test Artist', album: '', duration: 0 };
  const nextTrack = { title: 'Prefetch Two', author: 'Kirin Test Artist', album: '', duration: 0 };
  let requests = 0;
  let release;
  const gate = new Promise(resolve => { release = resolve; });
  const fetchImpl = async url => {
    requests += 1;
    const params = new URL(url).searchParams;
    await gate;
    return {
      ok: true,
      status: 200,
      headers: { get: () => null },
      json: async () => ({
        metadata: { title: params.get('title'), artist: params.get('artist') },
        primary: { provider: 'ytm_line', plain: 'Prefetched lyric' },
        tracks: []
      })
    };
  };

  const first = prefetchLyrics(firstTrack, { fetchImpl });
  const duplicate = prefetchLyrics(firstTrack, { fetchImpl });
  const next = prefetchLyrics(nextTrack, { fetchImpl });
  await new Promise(resolve => setImmediate(resolve));
  assert.equal(requests, 1);
  release();
  const results = await Promise.all([first, duplicate, next]);
  assert.ok(results.every(result => result.record));
  assert.equal(results[0].record.title, firstTrack.title);
  assert.equal(results[2].record.title, nextTrack.title);
  assert.equal(requests, 2);
});


test('Morphe provider catalogue distinguishes active gateway, direct and non-integrated sources', () => {
  const byId = Object.fromEntries(MORPHE_PROVIDER_CATALOG.map(provider => [provider.id, provider]));
  assert.equal(byId.lyricsplus.support, 'direct');
  assert.equal(byId.blyrics.support, 'direct');
  assert.equal(byId.amll.support, 'direct');
  assert.equal(byId.genius.support, 'direct');
  assert.equal(byId.ytmusic.support, 'gateway');
  assert.equal(byId.deezer.support, 'not-integrated');
  assert.equal(MORPHE_PROVIDER_CATALOG.length, 23);
});

test('parses TTML provider results into plain and synced LRC lyrics', () => {
  const record = parseTtml(
    '<tt><body><div><p begin="00:00:01.200" end="00:00:02.500">First &amp; line</p>' +
    '<p begin="00:00:03.000">Second line</p></div></body></tt>',
    { title: 'Song', artist: 'Artist', duration: 180 },
    'LyricsPlus',
    'https://lyricsplus.example/song',
    formatLrcTimestamp
  );
  assert.equal(record.providerName, 'LyricsPlus');
  assert.equal(record.plainLyrics, 'First & line\nSecond line');
  assert.equal(record.syncedLyrics, '[00:01.20]First & line\n[00:03.00]Second line');
});

test('extracts Genius lyric containers while preserving nested line breaks', () => {
  const html = '<div data-lyrics-container="true">Line one<br/>Line <b>two</b>' +
    '<div>Nested line</div></div><div data-lyrics-container="true">Last line</div>';
  assert.equal(extractGeniusLyrics(html), 'Line one\nLine two\nNested line\n\nLast line');
});

test('additional provider lookup uses LyricsPlus before other direct providers', async () => {
  const urls = [];
  const providerErrors = [];
  const record = await lookupAdditionalLyrics(
    { title: 'Pulang', author: 'Insomniacks', album: 'Single', duration: 220 },
    {
      fetchImpl: async url => {
        urls.push(String(url));
        return {
          ok: true,
          status: 200,
          text: async () => JSON.stringify({
            ttml: '<tt><body><div><p begin="00:00:01.000">Lirik LyricsPlus</p></div></body></tt>',
            processingTime: {
              selectedSongMetadata: { title: 'Pulang', artist: 'Insomniacks', album: 'Single' }
            }
          })
        };
      },
      onProviderError: (name, error) => providerErrors.push(name + ': ' + error.message)
    },
    { titleSimilarity, artistSimilarity, durationSimilarity, formatLrcTimestamp }
  );
  assert.ok(record, providerErrors.join('; '));
  assert.equal(record.providerName, 'LyricsPlus');
  assert.match(urls[0], /lyricsplus\.prjktla\.my\.id\/v1\/ttml\/get/);
  assert.equal(urls.length, 1);
});

test('additional provider fallback continues when a provider has no result', async () => {
  const requested = [];
  const providerErrors = [];
  const record = await lookupAdditionalLyrics(
    { title: 'Song', author: 'Artist', album: '', duration: 0 },
    {
      fetchImpl: async url => {
        requested.push(String(url));
        if (String(url).includes('lyricsplus.prjktla.my.id')) {
          return { ok: true, status: 200, text: async () => JSON.stringify({}) };
        }
        if (String(url).includes('lyricsplus.binimum.org')) {
          throw new Error('mirror unavailable');
        }
        if (String(url).includes('lyricsplus.prjktla.workers.dev')) {
          return { ok: true, status: 200, text: async () => JSON.stringify({}) };
        }
        if (String(url).includes('lrc.red')) {
          return { ok: false, status: 404, text: async () => '' };
        }
        if (String(url).includes('betterlyrics.org')) {
          return {
            ok: true,
            status: 200,
            text: async () => JSON.stringify({
              ttml: '<tt><body><div><p begin="00:00:02.000">bLyrics result</p></div></body></tt>'
            })
          };
        }
        throw new Error('Unexpected provider request');
      },
      onProviderError: (name, error) => providerErrors.push(name + ': ' + error.message)
    },
    { titleSimilarity, artistSimilarity, durationSimilarity, formatLrcTimestamp }
  );
  assert.ok(record, providerErrors.join('; '));
  assert.equal(record.providerName, 'bLyrics');
  assert.ok(requested.some(url => url.includes('lrc.red/match.json')));
  assert.ok(requested.some(url => url.includes('api.betterlyrics.org/getLyrics')));
});

test('main lookup reaches direct providers after LiriQo has no match', async () => {
  const track = { title: 'Direct Provider Song', author: 'Direct Provider Artist', album: '', duration: 0 };
  const result = await lookupLyrics(track, {
    useCache: false,
    fetchImpl: async url => {
      const value = String(url);
      if (value.includes('api.liriqo-alfarrizi.my.id')) {
        return { ok: false, status: 404, headers: { get: () => null }, text: async () => '' };
      }
      if (value.includes('lyricsplus.prjktla.my.id')) {
        return {
          ok: true,
          status: 200,
          text: async () => JSON.stringify({
            ttml: '<tt><body><div><p begin="00:00:01.000">Direct fallback line</p></div></body></tt>'
          })
        };
      }
      throw new Error('No further provider should be queried');
    }
  });
  assert.equal(result.record.providerName, 'LyricsPlus');
  assert.equal(result.record.syncedLyrics, '[00:01.00]Direct fallback line');
});


test('AMLL adapter matches musicNames and artistNames arrays before fetching TTML', async () => {
  const requests = [];
  const record = await lookupAdditionalLyrics(
    { title: 'Pulang', author: 'Insomniacks', album: 'Single', duration: 220 },
    {
      fetchImpl: async url => {
        const value = String(url);
        requests.push(value);
        if (value.includes('lyricsplus.') || value.includes('lrc.red') || value.includes('betterlyrics.org')) {
          return { ok: false, status: 404, text: async () => '' };
        }
        if (value.includes('/search?')) {
          return {
            ok: true,
            status: 200,
            text: async () => JSON.stringify({
              data: {
                items: [{
                  id: 77,
                  musicNames: ['Pulang'],
                  artistNames: ['Insomniacks'],
                  durationMs: 220000
                }]
              }
            })
          };
        }
        if (value.includes('/get?')) {
          return {
            ok: true,
            status: 200,
            text: async () => JSON.stringify({
              data: {
                lyrics: '<tt><body><div><p begin="00:00:02.000">AMLL lyric line</p></div></body></tt>'
              }
            })
          };
        }
        throw new Error('Unexpected AMLL request');
      }
    },
    { titleSimilarity, artistSimilarity, durationSimilarity, formatLrcTimestamp }
  );
  assert.ok(record);
  assert.equal(record.providerName, 'AMLL');
  assert.equal(record.syncedLyrics, '[00:02.00]AMLL lyric line');
  assert.ok(requests.some(url => url.includes('musicName=Pulang') && url.includes('artistName=Insomniacks')));
  assert.ok(requests.some(url => url.includes('id=77') && url.includes('format=ttml')));
});


test('lyrics translation chunks stay below the MyMemory UTF-8 byte ceiling', () => {
  const source = 'a'.repeat(1000);
  const chunks = splitTranslationChunks(source);
  assert.ok(chunks.length > 2);
  assert.ok(chunks.every(chunk => Buffer.byteLength(chunk, 'utf8') <= 450));
  assert.equal(chunks.join('\n').replace(/\n/g, ''), source);
});

test('translation never combines separate lyric paragraphs into one request', () => {
  const chunks = splitTranslationChunks('First verse line one\nFirst verse line two\n\nSecond verse line one');
  assert.deepEqual(chunks, [
    'First verse line one\nFirst verse line two',
    'Second verse line one'
  ]);
});

test('detects common lyric source scripts and Malay words before translation', () => {
  assert.equal(detectLyricsSourceLanguage('あいしてる'), 'ja');
  assert.equal(detectLyricsSourceLanguage('안녕하세요'), 'ko');
  assert.equal(detectLyricsSourceLanguage('汉语拼音'), 'zh-CN');
  assert.equal(detectLyricsSourceLanguage('aku tak mahu kau pergi'), 'ms');
  assert.equal(detectLyricsSourceLanguage('hello, I miss you tonight'), 'en');
});

test('translates lyrics through MyMemory using explicit source and target languages', async () => {
  clearTranslationCache();
  const requests = [];
  const result = await translateLyrics('Hello world', 'ms', {
    email: 'lyrics@example.test',
    requestGapMs: 0,
    fetchImpl: async url => {
      const parsed = new URL(url);
      requests.push(parsed);
      return {
        ok: true,
        status: 200,
        json: async () => ({
          responseStatus: 200,
          responseData: { translatedText: 'Helo dunia' }
        })
      };
    }
  });

  assert.equal(result.text, 'Helo dunia');
  assert.equal(result.sourceLanguage, 'en');
  assert.equal(result.targetLanguage, 'ms');
  assert.equal(requests.length, 1);
  assert.equal(requests[0].searchParams.get('langpair'), 'en|ms');
  assert.equal(requests[0].searchParams.get('mt'), '1');
  assert.equal(requests[0].searchParams.get('de'), 'lyrics@example.test');
});

test('translation splits long text, joins translated parts, and caches successful output', async () => {
  clearTranslationCache();
  const source = 'a'.repeat(700);
  let requests = 0;
  const fetchImpl = async url => {
    requests += 1;
    const parsed = new URL(url);
    assert.ok(Buffer.byteLength(parsed.searchParams.get('q'), 'utf8') <= 450);
    return {
      ok: true,
      status: 200,
      json: async () => ({
        responseStatus: 200,
        responseData: { translatedText: 'translated-' + requests }
      })
    };
  };

  const first = await translateLyrics(source, 'ms', { fetchImpl, requestGapMs: 0 });
  assert.equal(requests, 2);
  assert.equal(first.text, 'translated-1\ntranslated-2');

  const second = await translateLyrics(source, 'ms', { fetchImpl, requestGapMs: 0 });
  assert.equal(second.cached, true);
  assert.equal(second.text, first.text);
  assert.equal(requests, 2);
});

test('translation reports provider quota and same-language responses without returning broken text', async () => {
  clearTranslationCache();
  await assert.rejects(
    translateLyrics('Hello there', 'ms', {
      fetchImpl: async () => ({
        ok: true,
        status: 200,
        json: async () => ({ quotaFinished: true, responseStatus: 403, responseDetails: 'Quota finished' })
      })
    }),
    /Kuota terjemahan harian/
  );
  await assert.rejects(
    translateLyrics('kau tak perlu pergi', 'ms', {
      fetchImpl: async () => { throw new Error('same language should not call fetch'); }
    }),
    /sudah dikesan sebagai Bahasa Melayu/
  );
});

test('romanizes Japanese kana, Korean Hangul and Chinese Han characters locally', () => {
  const japanese = romanizeLyrics('あいしてる');
  const korean = romanizeLyrics('안녕하세요');
  const chinese = romanizeLyrics('汉语拼音');

  assert.match(japanese.text.toLowerCase(), /aishiteru/);
  assert.match(korean.text.toLowerCase(), /annyeonghaseyo/);
  assert.match(chinese.text.toLowerCase(), /han yu pin yin/);
  assert.ok(japanese.languages.some(language => language.includes('Japanese')));
  assert.ok(korean.languages.some(language => language.includes('Korean')));
  assert.ok(chinese.languages.some(language => language.includes('Pinyin')));
});

test('Japanese mixed Kanji and Kana romanization preserves Kanji with an explicit note', () => {
  const result = romanizeLyrics('私の夢を見て');
  assert.match(result.text, /私/);
  assert.match(result.text, /no/);
  assert.match(result.note, /Kanji dikekalkan/);

  const hanOnly = romanizeLyrics('漢字だけ');
  assert.match(hanOnly.note, /assumed to be Mandarin/);
});

test('romanization rejects lyrics that contain no supported source script', () => {
  assert.throws(() => romanizeLyrics('I miss you tonight'), /Tiada tulisan Jepun/);
});
