'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const { createStore, MAX_ENTRIES } = require('../src/storage/notification-feed');

function fixture(t) {
  const directory = fs.mkdtempSync(path.join(os.tmpdir(), 'kirin-feed-'));
  t.after(() => fs.rmSync(directory, { recursive: true, force: true }));
  let now = 1800000000000;
  return {
    db: createStore(path.join(directory, 'feed.json'), () => now),
    advance: value => { now = value; }
  };
}

test('stores YouTube and Telegram events newest first', t => {
  const { db, advance } = fixture(t);
  db.record({
    platform: 'youtube', title: 'New video', source: 'Channel',
    url: 'https://www.youtube.com/watch?v=abc',
    imageUrl: 'https://i.ytimg.com/vi/abc/hqdefault.jpg',
    key: 'yt:abc', publishedAt: 1799999000000
  });
  advance(1800000010000);
  db.record({
    platform: 'telegram', title: 'New post', source: 'Chat',
    url: 'https://t.me/example/42', key: 'tg:42',
    publishedAt: 1800000010000, status: 'queued'
  });
  assert.equal(db.list()[0].platform, 'telegram');
  assert.equal(db.list()[1].imageUrl, 'https://i.ytimg.com/vi/abc/hqdefault.jpg');
});

test('deduplicates repeated source IDs', t => {
  const { db } = fixture(t);
  const item = {
    platform: 'github', title: 'v1', source: 'owner/repo',
    url: 'https://github.com/owner/repo/releases/tag/v1',
    key: 'release:v1', publishedAt: 1799999000000
  };
  db.record(item);
  db.record({ ...item, body: 'Updated', publishedAt: 1799999500000 });
  assert.equal(db.list().length, 1);
  assert.equal(db.list()[0].body, 'Updated');
});

test('rejects unsupported platforms and strips unsafe URLs', t => {
  const { db } = fixture(t);
  assert.throws(() => db.record({ platform: 'unknown', title: 'X' }));
  const item = db.record({
    platform: 'twitch', title: 'Live',
    url: 'javascript:alert(1)', imageUrl: 'https://evil.example/x',
    key: 'live', publishedAt: 1799999000000
  });
  assert.equal(item.url, null);
  assert.equal(item.imageUrl, null);
});

test('stores TikTok video and LIVE notifications with TikTok CDN thumbnails', t => {
  const { db, advance } = fixture(t);
  const video = db.record({
    platform: 'tiktok', title: 'New video', source: 'creator',
    url: 'https://www.tiktok.com/@creator/video/123',
    imageUrl: 'https://p16-sign.tiktokcdn.com/video-cover.jpeg',
    key: 'video:123', publishedAt: 1799999000000
  });
  advance(1800000001000);
  const live = db.record({
    platform: 'tiktok', title: 'LIVE started', source: 'creator',
    url: 'https://www.tiktok.com/@creator/live',
    imageUrl: 'https://p16-sign-va.tiktokcdn.com/avatar.jpeg',
    key: 'live:456', publishedAt: 1799999500000
  });
  assert.equal(video.platform, 'tiktok');
  assert.equal(video.url, 'https://www.tiktok.com/@creator/video/123');
  assert.equal(video.imageUrl, 'https://p16-sign.tiktokcdn.com/video-cover.jpeg');
  assert.equal(live.imageUrl, 'https://p16-sign-va.tiktokcdn.com/avatar.jpeg');
  assert.equal(db.list().length, 2);
  assert.equal(db.list()[0].title, 'LIVE started');
});

test('stores every newly supported public provider in notification history', t => {
  const { db } = fixture(t);
  const entries = [
    ['instagram', 'https://www.instagram.com/p/ABC123/'],
    ['bluesky', 'https://bsky.app/profile/user.bsky.social/post/abc'],
    ['mastodon', 'https://mastodon.example.org/@user/123'],
    ['medium', 'https://medium.com/@writer/story'],
    ['tumblr', 'https://blog.tumblr.com/post/123'],
    ['substack', 'https://newsletter.substack.com/p/story'],
    ['rss', 'https://publisher.example.org/news/123']
  ];

  for (const [platform, url] of entries) {
    db.record({
      platform,
      title: platform + ' update',
      source: 'Author',
      url,
      imageUrl: 'https://images.example-cdn.org/' + platform + '.jpg',
      key: platform + ':item-1',
      publishedAt: 1799999000000
    });
  }

  const stored = db.list();
  assert.equal(stored.length, entries.length);
  for (const [platform, url] of entries) {
    const item = stored.find(value => value.platform === platform);
    assert.equal(item.url, url);
    assert.equal(item.imageUrl, 'https://images.example-cdn.org/' + platform + '.jpg');
  }
});

test('TikTok history rejects non-TikTok hosts and unsafe thumbnail suffixes', t => {
  const { db } = fixture(t);
  const item = db.record({
    platform: 'tiktok',
    title: 'Bad media',
    url: 'https://evil.example/@creator',
    imageUrl: 'https://tiktokcdn.com.attacker.example/x.jpg',
    key: 'bad',
    publishedAt: 1799999000000
  });
  assert.equal(item.url, null);
  assert.equal(item.imageUrl, null);
});

test('bounds history to the newest 120 entries', t => {
  const { db, advance } = fixture(t);
  for (let index = 0; index < MAX_ENTRIES + 8; index++) {
    advance(1800000000000 + index);
    db.record({
      platform: 'telegram',
      title: 'Post ' + index,
      source: 'Chat',
      key: 'p:' + index,
      url: 'https://t.me/chat/' + (index + 1),
      publishedAt: 1800000000000 + index
    });
  }
  assert.equal(db.list().length, MAX_ENTRIES);
  assert.equal(db.list()[0].title, 'Post 127');
  assert.equal(db.list().at(-1).title, 'Post 8');
});
