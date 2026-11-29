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
    const items = await sync.sharedFeed(async () => { localLoads++; return [{ title: 'local' }]; });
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
    const items = await sync.sharedFeed(async () => { localLoads++; return []; });
    assert.equal(localLoads, 0);
    assert.equal(items[0].title, 'Loaded by the other platform');
    assert.equal(items[0].guid, 'mal-98765');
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
    assert.equal(items[0].guid, 'mal-11111');
  } finally { restoreEnvironment(); }
});
