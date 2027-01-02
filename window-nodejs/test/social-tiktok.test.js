'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const { parseLink, message, restoreInfo, makeTikTokLiveEvent, infoKey } = require('../src/feeds/social');
const { normalizeTikTokUsername, parseTikTokProfileUrl, tiktokFeedUrl, tiktokItems, liveStatusFromItem, tiktokLiveItem } = require('../src/feeds/tiktok');

const TIKTOK_RSS = `<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0">
  <channel>
    <title>Creator (@creator)</title>
    <description>Creator profile bio</description>
    <image><url>https://p16-sign.tiktokcdn.com/avatar.jpeg</url></image>
    <item>
      <guid>tiktok-video-123456789</guid>
      <title>First TikTok video</title>
      <link>https://www.tiktok.com/@creator/video/123456789</link>
      <author>Creator (@creator)</author>
      <pubDate>Wed, 30 Dec 2026 10:00:00 GMT</pubDate>
      <description><![CDATA[<video controls loop poster="https://p16-sign.tiktokcdn.com/video-cover.jpeg">Video description</video>]]></description>
    </item>
  </channel>
</rss>`;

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

test('parseLink rejects insecure TikTok profile URLs and URL credentials or custom ports', () => {
  assert.throws(() => parseLink('http://www.tiktok.com/@creator'), /HTTPS/);
  assert.throws(() => parseLink('https://user@www.tiktok.com/@creator'), /HTTPS/);
  assert.throws(() => parseLink('https://www.tiktok.com:8443/@creator'), /HTTPS/);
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

test('tiktokItems parses an RSSHub RSS 2.0 feed and normalizes its video metadata', async () => {
  let requestedUrl;
  const items = await tiktokItems('creator', {
    fetchImpl: async (url, options) => {
      requestedUrl = url;
      assert.equal(options.redirect, 'manual');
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
  assert.equal(items[0].image, 'https://p16-sign.tiktokcdn.com/video-cover.jpeg');
  assert.equal(items[0].avatar, 'https://p16-sign.tiktokcdn.com/avatar.jpeg');
  assert.equal(items[0].profileDescription, 'Creator profile bio');
});


test('TikTok video feed filters non-standard-port URLs', async () => {
  const invalidFeed = TIKTOK_RSS.replace(
    'https://www.tiktok.com/@creator/video/123456789',
    'https://www.tiktok.com:8443/@creator/video/123456789'
  );
  const items = await tiktokItems('creator', {
    fetchImpl: async () => ({ ok: true, status: 200, text: async () => invalidFeed }),
    signal: AbortSignal.timeout(1000)
  });
  assert.equal(items.length, 0);
});

test('TikTok notification cards reject non-standard-port source links', () => {
  const source = { type: 'tiktok', source: 'creator', url: 'https://www.tiktok.com/@creator' };
  assert.throws(() => message(source, {
    kind: 'live',
    liveStatus: 'live',
    liveEvent: 'started',
    title: 'Invalid external link',
    author: 'Creator',
    link: 'https://www.tiktok.com:8443/@creator/live'
  }), /Pautan notifikasi TikTok tidak sah/);
});

test('TikTok video items fall back to the creator avatar when a cover is absent', async () => {
  const feed = `<?xml version="1.0" encoding="UTF-8"?>
  <rss version="2.0">
    <channel>
      <title>Creator (@creator)</title>
      <image><url>https://p16-sign.tiktokcdn.com/avatar.jpeg</url><title>Creator</title><link>https://www.tiktok.com/@creator</link></image>
      <item>
        <guid>tiktok-video-no-cover</guid>
        <title>Video without cover metadata</title>
        <link>https://www.tiktok.com/@creator/video/987654321</link>
        <pubDate>Tue, 30 Dec 2026 10:00:00 GMT</pubDate>
      </item>
    </channel>
  </rss>`;
  const items = await tiktokItems('creator', {
    fetchImpl: async () => ({ ok: true, status: 200, text: async () => feed }),
    signal: AbortSignal.timeout(1000)
  });
  assert.equal(items[0].image, 'https://p16-sign.tiktokcdn.com/avatar.jpeg');
});

const TIKTOK_LIVE_RSS = `<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0">
  <channel>
    <title>Creator</title>
    <description>Creator profile bio</description>
    <image><url>https://p16-sign.tiktokcdn.com/avatar.jpeg</url></image>
    <item>
      <title>Creator's live stream title</title>
      <link>https://www.tiktok.com/@creator/live</link>
      <guid isPermaLink="false">room-123:stream-456:2</guid>
      <pubDate>Tue, 30 Dec 2026 10:00:00 GMT</pubDate>
      <author>Creator</author>
    </item>
  </channel>
</rss>`;

test('TikTok LIVE status is read from the RSSHub status suffix, not the stream title', () => {
  assert.equal(liveStatusFromItem({ guid: 'room-123:stream-456:2', title: 'Offline title' }), 'live');
  assert.equal(liveStatusFromItem({ guid: 'room-123:stream-456:4', title: 'Going live now' }), 'offline');
  assert.equal(liveStatusFromItem({ guid: 'room-123:stream-456:9', title: 'Creator title' }), 'unknown');
});


test('tiktokLiveItem rejects insecure custom-port or oversized TikTok LIVE links', async () => {
  const invalidFeed = TIKTOK_LIVE_RSS.replace(
    'https://www.tiktok.com/@creator/live',
    'https://www.tiktok.com:8443/@creator/live'
  );
  await assert.rejects(
    tiktokLiveItem('creator', {
      fetchImpl: async () => ({ ok: true, status: 200, text: async () => invalidFeed }),
      signal: AbortSignal.timeout(1000)
    }),
    /Pautan TikTok LIVE daripada feed tidak sah/
  );
});

test('tiktokLiveItem parses the public RSSHub LIVE status feed', async () => {
  let requestedUrl;
  const item = await tiktokLiveItem('creator', {
    fetchImpl: async url => {
      requestedUrl = url;
      return { ok: true, status: 200, text: async () => TIKTOK_LIVE_RSS };
    },
    signal: AbortSignal.timeout(1000)
  });
  assert.equal(requestedUrl, 'https://rsshub.app/tiktok/live/@creator');
  assert.equal(item.kind, 'live');
  assert.equal(item.liveStatus, 'live');
  assert.equal(item.title, "Creator's live stream title");
  assert.equal(item.author, 'Creator');
  assert.equal(item.link, 'https://www.tiktok.com/@creator/live');
  assert.equal(item.key, 'room-123:stream-456:2');
  assert.equal(item.image, 'https://p16-sign.tiktokcdn.com/avatar.jpeg');
  assert.equal(item.avatar, 'https://p16-sign.tiktokcdn.com/avatar.jpeg');
  assert.equal(item.profileDescription, 'Creator profile bio');
});

test('TikTok video and LIVE states use separate notification panel layouts', () => {
  const source = { type: 'tiktok', source: 'creator', url: 'https://www.tiktok.com/@creator' };
  const video = message(source, {
    kind: 'video', key: 'video-1', title: 'A new video', author: 'Creator',
    description: 'Video caption', profileDescription: 'Creator bio', avatar: 'https://p16-sign.tiktokcdn.com/avatar.jpeg',
    image: 'https://p16-sign.tiktokcdn.com/video-cover.jpeg',
    link: 'https://www.tiktok.com/@creator/video/123', date: '2026-12-30T10:00:00.000Z'
  });
  const live = message(source, {
    kind: 'live', liveStatus: 'live', liveEvent: 'started', key: 'room-123:stream-456:2',
    title: 'Live stream title', author: 'Creator', description: 'Creator is live', profileDescription: 'Creator bio',
    avatar: 'https://p16-sign.tiktokcdn.com/avatar.jpeg', image: 'https://p16-sign.tiktokcdn.com/avatar.jpeg',
    link: 'https://www.tiktok.com/@creator/live', date: '2026-12-30T10:00:00.000Z'
  });
  const ended = message(source, {
    kind: 'live', liveStatus: 'offline', liveEvent: 'ended', key: 'room-123:stream-456:4',
    title: 'Siaran LIVE telah tamat', author: 'Creator', description: 'Creator is offline',
    profileDescription: 'Creator bio', avatar: 'https://p16-sign.tiktokcdn.com/avatar.jpeg',
    link: 'https://www.tiktok.com/@creator/live', date: '2026-12-30T10:00:00.000Z'
  });
  const videoJson = JSON.stringify(video);
  const liveJson = JSON.stringify(live);
  const endedJson = JSON.stringify(ended);
  assert.match(videoJson, /VIDEO BAHARU/);
  assert.match(videoJson, /Tonton Video/);
  assert.match(videoJson, /type\":12/);
  assert.match(videoJson, /video-cover/);
  assert.match(videoJson, /Bio Creator/);
  assert.match(videoJson, /@creator/);
  assert.match(liveJson, /LIVE BERMULA/);
  assert.match(liveJson, /Masuk LIVE/);
  assert.match(liveJson, /Mula LIVE/);
  assert.match(liveJson, /Bio Creator/);
  assert.match(liveJson, /Profil Creator/);
  assert.match(endedJson, /LIVE TAMAT/);
  assert.match(endedJson, /Buka Profil/);
  assert.match(endedJson, /Status LIVE: Tidak sedang bersiaran/);
  const findButtons = value => {
    if (!value || typeof value !== 'object') return [];
    const own = value.type === 2 ? [value] : [];
    const nested = Object.values(value).flatMap(child =>
      Array.isArray(child) ? child.flatMap(findButtons)
        : child && typeof child === 'object' ? findButtons(child) : []
    );
    return own.concat(nested);
  };
  const activeButtons = findButtons(live);
  const endedButtons = findButtons(ended);
  assert.equal(activeButtons.find(button => button.label === 'Masuk LIVE')?.url, 'https://www.tiktok.com/@creator/live');
  assert.equal(activeButtons.find(button => button.label === 'Profil Creator')?.url, source.url);
  assert.equal(endedButtons.find(button => button.label === 'Buka Profil')?.url, source.url);
  assert.equal(endedButtons.some(button => button.label === 'Profil Creator'), false);

  const collectTextDisplays = value => {
    if (!value || typeof value !== 'object') return [];
    const own = value.type === 10 && typeof value.content === 'string' ? [value.content] : [];
    const nested = Object.values(value).flatMap(child =>
      Array.isArray(child) ? child.flatMap(collectTextDisplays)
        : child && typeof child === 'object' ? collectTextDisplays(child) : []
    );
    return own.concat(nested);
  };
  const offlineProfileUrl = endedButtons.find(button => button.label === 'Buka Profil')?.url;
  const restoredEnded = restoreInfo('tiktok', offlineProfileUrl, collectTextDisplays(ended));
  assert.equal(restoredEnded.link, source.url);
  assert.equal(restoredEnded.date, null);
  assert.equal(restoredEnded.liveStatus, 'offline');
  assert.equal(restoredEnded.liveEvent, 'ended');
  const infoButton = endedButtons.find(button => button.custom_id?.startsWith('social_info:open:tiktok:'));
  const expectedInfoKey = infoKey('tiktok', source.url, null, 'live:offline:ended');
  assert.equal(infoButton?.custom_id, 'social_info:open:tiktok:' + expectedInfoKey);
  assert.doesNotMatch(endedJson, /<t:\d+/);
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

test('TikTok LIVE transition events do not reuse the previous room start time after ending', () => {
  const started = {
    kind: 'live',
    liveStatus: 'live',
    key: 'room-123:stream-456:2',
    title: 'Creator live title',
    date: '2026-12-30T10:00:00.000Z'
  };
  const startedEvent = makeTikTokLiveEvent(started);
  assert.equal(startedEvent.liveEvent, 'started');
  assert.equal(startedEvent.date, started.date);
  assert.equal(startedEvent.title, 'Creator live title');

  const offline = {
    ...started,
    liveStatus: 'offline',
    key: 'room-123:stream-456:4'
  };
  const endedEvent = makeTikTokLiveEvent(offline);
  assert.equal(endedEvent.liveEvent, 'ended');
  assert.equal(endedEvent.date, null);
  assert.equal(endedEvent.title, 'Siaran LIVE telah tamat');
});

test('TikTok Info restoration unescapes backticks in card titles', () => {
  const restored = restoreInfo('tiktok', 'https://www.tiktok.com/@creator/video/123', [
    '-# 🎵 TIKTOK • VIDEO BAHARU',
    "### [A \\\x60quoted\\\x60 title](https://www.tiktok.com/@creator/video/123)\n**Creator** · @creator"
  ]);
  assert.equal(restored.title, 'A ' + String.fromCharCode(96) + 'quoted' + String.fromCharCode(96) + ' title');
  assert.equal(restored.handle, 'creator');
});

