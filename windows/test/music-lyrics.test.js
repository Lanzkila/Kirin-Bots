'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const {
  normalize,
  similarity,
  bestMatch,
  toRecord,
  splitPages,
  lyricsPages,
  lookupLyrics
} = require('../src/music-lyrics');

test('normalizes song and artist metadata consistently', () => {
  assert.equal(normalize('YOASOBI — アイドル'), 'yoasobi アイドル');
  assert.equal(normalize('アイドル'), 'アイドル');
  assert.equal(similarity('Idol', 'Idol'), 1);
  assert.ok(similarity('The Beginning (Album Version)', 'The Beginning') > 0.7);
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
