'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const {
  normalize,
  parseLrc,
  normalizeLrc,
  parseLyricsSearchQuery,
  similarity,
  titleSimilarity,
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
  assert.deepEqual(lyricsPages(record), ['[00:12.00]Synced verse']);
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

test('exposes plain and timestamped lyric pages independently', () => {
  const record = {
    instrumental: false,
    plainLyrics: 'Plain verse',
    syncedLyrics: '[00:01.00]Timed verse'
  };
  assert.deepEqual(lyricsPages(record, 'plain'), ['Plain verse']);
  assert.deepEqual(lyricsPages(record, 'synced'), ['[00:01.00]Timed verse']);
  assert.deepEqual(lyricsPages(record), ['[00:01.00]Timed verse']);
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
