'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const sync = require('../src/mal-news-sync');

const originalFetch = global.fetch;
const originalUrl = process.env.KIRIN_SYNC_URL;
const originalToken = process.env.KIRIN_SYNC_TOKEN;

function restoreEnvironment() {
  if (originalUrl === undefined) delete process.env.KIRIN_SYNC_URL;
  else process.env.KIRIN_SYNC_URL = originalUrl;
  if (originalToken === undefined) delete process.env.KIRIN_SYNC_TOKEN;
  else process.env.KIRIN_SYNC_TOKEN = originalToken;
  global.fetch = originalFetch;
}

function useCloudCredentials() {
  process.env.KIRIN_SYNC_URL = 'https://kirin-bots-sync.example.workers.dev';
  process.env.KIRIN_SYNC_TOKEN = 'test-sync-secret-which-is-long-enough-123456';
}

function response(payload, status = 200) {
  return { ok: status >= 200 && status < 300, status, json: async () => payload };
}

test('serializes RSS articles, tags and thumbnails into the shared snapshot format', () => {
  const item = sync.serialiseItem({
    title: 'New anime announcement',
    link: 'https://myanimelist.net/news/12345/Example',
    guid: 'mal-12345',
    contentSnippet: 'Summary',
    pubDate: 'Sat, 29 Nov 2026 01:00:00 GMT',
    thumbnail: { url: 'https://cdn.example.test/image.jpg' },
    tags: ['New Anime', { name: 'Preview', group: 1 }, { name: '', group: 0 }]
  });
  assert.equal(item.title, 'New anime announcement');
  assert.equal(item.link, 'https://myanimelist.net/news/12345/Example');
  assert.equal(item.description, 'Summary');
  assert.equal(item.thumbnail, 'https://cdn.example.test/image.jpg');
  assert.deepEqual(item.tags, [{ name: 'New Anime', group: 0 }, { name: 'Preview', group: 1 }]);
});

test('hydrates shared snapshot data back into rss-parser compatible items', () => {
  const publishedAt = Date.parse('2026-11-29T01:00:00.000Z');
  const [item] = sync.hydrateItems([{
    title: 'New anime announcement',
    link: 'https://myanimelist.net/news/12345/Example',
    guid: 'mal-12345',
    description: 'Summary',
    publishedAt,
    thumbnail: 'https://cdn.example.test/image.jpg',
    tags: [{ name: 'New Anime', group: 1 }]
  }]);
  assert.equal(item.title, 'New anime announcement');
  assert.equal(item.guid, 'mal-12345');
  assert.equal(item.contentSnippet, 'Summary');
  assert.equal(Date.parse(item.pubDate), publishedAt);
  assert.equal(item.thumbnail, 'https://cdn.example.test/image.jpg');
  assert.deepEqual(item.tags, [{ name: 'New Anime', group: 1 }]);
});

test('uses local RSS only when Cloud Sync has not been configured at all', async () => {
  delete process.env.KIRIN_SYNC_URL;
  delete process.env.KIRIN_SYNC_TOKEN;
  let localLoads = 0;
  try {
    const snapshot = await sync.sharedFeed(async () => { localLoads++; return [{ title: 'local' }]; });
    assert.equal(localLoads, 1);
    assert.deepEqual(items, [{ title: 'local' }]);
  } finally { restoreEnvironment(); }
});

test('a consumer uses the existing cloud snapshot without fetching RSS again', async () => {
  useCloudCredentials();
  const staleFeed = {
    fetchedAt: Date.now() - 20 * 60_000,
    revision: 4,
    items: [{
      title: 'Loaded by the other platform',
      link: 'https://myanimelist.net/news/98765/Existing',
      guid: 'mal-98765',
      description: 'Shared summary',
      publishedAt: Date.now() - 60_000,
      tags: []
    }]
  };
  let localLoads = 0;
  global.fetch = async url => {
    const path = new URL(url).pathname;
    if (path === '/v1/mal-news/state') return response({ ok: true, feed: staleFeed, guilds: [], lease: { ownerId: 'android-active', expiresAt: Date.now() + 90_000 } });
    if (path === '/v1/mal-news/lease') return response({ ok: true, acquired: false, ownerId: 'android-active', expiresAt: Date.now() + 90_000 });
    throw new Error('Unexpected request: ' + path);
  };
  try {
    const snapshot = await sync.sharedFeed(async () => { localLoads++; return []; });
    assert.equal(localLoads, 0);
    assert.equal(snapshot.items[0].title, 'Loaded by the other platform');
    assert.equal(snapshot.items[0].guid, 'mal-98765');
  } finally { restoreEnvironment(); }
});

test('the platform that acquires an expired lease loads and publishes one new snapshot', async () => {
  useCloudCredentials();
  let localLoads = 0;
  const published = [];
  const state = { ok: true, feed: null, guilds: [], lease: null };
  global.fetch = async (url, options = {}) => {
    const path = new URL(url).pathname;
    if (path === '/v1/mal-news/state') return response(state);
    if (path === '/v1/mal-news/lease') return response({ ok: true, acquired: true, leaseToken: 'lease-test-token', expiresAt: Date.now() + 150_000 });
    if (path === '/v1/mal-news/feed') {
      const body = JSON.parse(options.body);
      published.push(body);
      return response({ ok: true, fetchedAt: Date.now(), count: body.items.length });
    }
    throw new Error('Unexpected request: ' + path);
  };
  try {
    const items = await sync.sharedFeed(async () => {
      localLoads++;
      return [{
        title: 'Loaded by takeover platform',
        link: 'https://myanimelist.net/news/11111/Takeover',
        guid: 'mal-11111',
        contentSnippet: 'New snapshot',
        pubDate: 'Sat, 29 Nov 2026 01:00:00 GMT'
      }];
    });
    assert.equal(localLoads, 1);
    assert.equal(published.length, 1);
    assert.equal(published[0].ownerId.startsWith('windows-'), true);
    assert.equal(published[0].leaseToken, 'lease-test-token');
    assert.equal(published[0].items[0].guid, 'mal-11111');
    assert.equal(snapshot.items[0].guid, 'mal-11111');
  } finally { restoreEnvironment(); }
});

test('keeps local configuration edits marked dirty while Cloud Sync is not configured', async () => {
  delete process.env.KIRIN_SYNC_URL;
  delete process.env.KIRIN_SYNC_TOKEN;
  let writes = 0;
  const db = { write: () => { writes++; } };
  const settings = { channelId: '12345678901234567', roleId: null, lastGuid: 'news-1', lastSeenAt: 1234, syncDirty: false };
  try {
    const saved = await sync.saveGuild(db, '12345678901234567', settings);
    assert.equal(saved, false);
    assert.equal(settings.syncDirty, true);
    assert.equal(writes, 1);
  } finally { restoreEnvironment(); }
});

test('a channel-only edit patches only the channel and preserves the remote role', async () => {
  useCloudCredentials();
  const guildId = '12345678901234567';
  const remoteSettings = { channelId: '11111111111111111', roleId: '22222222222222222', lastGuid: 'news-2', lastSeenAt: 2222 };
  let putSettings = null;
  global.fetch = async (url, options = {}) => {
    const path = new URL(url).pathname;
    if (path === '/v1/mal-news/state') return response({ ok: true, feed: null, lease: null, guilds: [{ guildId, settings: remoteSettings }] });
    if (path === '/v1/mal-news/guild/' + guildId) {
      putSettings = JSON.parse(options.body).settings;
      return response({ ok: true, settings: { ...remoteSettings, ...putSettings } });
    }
    throw new Error('Unexpected request: ' + path);
  };
  const db = { write() {} };
  const local = { channelId: '33333333333333333', roleId: null, lastGuid: null, lastSeenAt: null, syncDirty: false, syncPending: {} };
  try {
    const saved = await sync.saveGuild(db, guildId, local, { channelId: local.channelId });
    assert.equal(saved, true);
    assert.deepEqual(putSettings, { channelId: '33333333333333333' });
    assert.equal(local.roleId, '22222222222222222');
    assert.equal(local.lastGuid, 'news-2');
    assert.equal(local.syncDirty, false);
  } finally { restoreEnvironment(); }
});

test('does not reapply the pre-write cloud snapshot after a successful local sync', async () => {
  useCloudCredentials();
  const guildId = '12345678901234567';
  const root = { guilds: {
    [guildId]: { malNews: {
      channelId: '33333333333333333',
      roleId: '22222222222222222',
      lastGuid: 'news-2',
      lastSeenAt: 2222,
      syncDirty: true,
      syncPending: { channelId: '33333333333333333' }
    } }
  } };
  global.fetch = async (url, options = {}) => {
    const path = new URL(url).pathname;
    if (path === '/v1/mal-news/state') return response({
      ok: true, feed: null, lease: null,
      guilds: [{ guildId, settings: { channelId: '11111111111111111', roleId: '22222222222222222', lastGuid: 'news-2', lastSeenAt: 2222 } }]
    });
    if (path === '/v1/mal-news/guild/' + guildId) {
      const patch = JSON.parse(options.body).settings;
      return response({ ok: true, settings: { channelId: '33333333333333333', roleId: '22222222222222222', lastGuid: 'news-2', lastSeenAt: 2222, ...patch } });
    }
    throw new Error('Unexpected request: ' + path);
  };
  const db = { read: () => root, write() {}, guild: id => root.guilds[id] };
  try {
    await sync.syncGuilds(db);
    assert.equal(root.guilds[guildId].malNews.channelId, '33333333333333333');
    assert.equal(root.guilds[guildId].malNews.roleId, '22222222222222222');
    assert.equal(root.guilds[guildId].malNews.syncDirty, false);
  } finally { restoreEnvironment(); }
});
