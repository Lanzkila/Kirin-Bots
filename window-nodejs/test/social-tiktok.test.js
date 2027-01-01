'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const { parseLink } = require('../src/feeds/social');
const { normalizeTikTokUsername, parseTikTokProfileUrl, tiktokFeedUrl, tiktokItems } = require('../src/feeds/tiktok');

const TIKTOK_RSS = `<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom">
  <title>Creator (@creator)</title>
  <entry>
    <id>tiktok-video-123456789</id>
    <title>First TikTok video</title>
    <link rel="alternate" href="https://www.tiktok.com/@creator/video/123456789" />
    <published>2026-12-30T10:00:00Z</published>
    <summary>Video description</summary>
  </entry>
</feed>`;

test('parseLink accepts TikTok public profile links and normalizes the saved source', () => {
  assert.deepEqual(parseLink('https://www.tiktok.com/@Creator/?lang=en'), {
    type: 'tiktok',
    source: 'Creator',
    url: 'https://www.tiktok.com/@Creator'
  });
  assert.deepEqual(parseLink('https://m.tiktok.com/@creator'), {
    type: 'tiktok',
    source: 'creator',
    url: 'https://www.tiktok.com/@creator'
  });
});

test('TikTok profile module validates usernames and isolates unrelated hosts', () => {
  assert.equal(normalizeTikTokUsername('@creator.name'), 'creator.name');
  assert.equal(parseTikTokProfileUrl(new URL('https://www.youtube.com/@creator')), null);
  assert.throws(() => normalizeTikTokUsername('creator/video'), /Nama pengguna TikTok/);
});

test('parseLink rejects TikTok video URLs when a profile feed is required', () => {
  assert.throws(() => parseLink('https://www.tiktok.com/@creator/video/123456789'), /profil TikTok/);
});

test('TikTok feed URL always uses the public RSSHub instance', () => {
  assert.equal(
    tiktokFeedUrl('@creator'),
    'https://rsshub.app/tiktok/user/@creator'
  );
  assert.equal(
    tiktokFeedUrl('Creator.Name'),
    'https://rsshub.app/tiktok/user/@Creator.Name'
  );
});

test('TikTok feed URL rejects invalid handles', () => {
  assert.throws(() => tiktokFeedUrl('creator/video'), /Nama pengguna TikTok/);
});

test('tiktokItems parses an RSSHub Atom feed and normalizes its video metadata', async () => {
  let requestedUrl;
  const items = await tiktokItems('creator', {
    fetchImpl: async (url, options) => {
      requestedUrl = url;
      assert.equal(options.redirect, 'follow');
      assert.match(options.headers.accept, /application\/atom\+xml/);
      return { ok: true, status: 200, text: async () => TIKTOK_RSS };
    },
    signal: AbortSignal.timeout(1000)
  });
  assert.equal(requestedUrl, 'https://rsshub.app/tiktok/user/@creator');
  assert.equal(items.length, 1);
  assert.equal(items[0].key, 'tiktok-video-123456789');
  assert.equal(items[0].title, 'First TikTok video');
  assert.equal(items[0].author, 'Creator (@creator)');
  assert.equal(items[0].link, 'https://www.tiktok.com/@creator/video/123456789');
  assert.equal(items[0].date, '2026-12-30T10:00:00.000Z');
  assert.equal(items[0].description, 'Video description');
});

test('tiktokItems reports RSSHub HTTP failures instead of silently accepting an empty feed', async () => {
  await assert.rejects(
    tiktokItems('creator', {
      fetchImpl: async () => ({ ok: false, status: 503, text: async () => '' }),
      signal: AbortSignal.timeout(1000)
    }),
    /HTTP 503/
  );
});
