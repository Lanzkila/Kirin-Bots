'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const { feedItem } = require('../src/feeds/shared/normalize');

test('feed items use post text when a platform RSS feed omits its title', () => {
  const item = feedItem({
    guid: 'at://did:plc:example/app.bsky.feed.post/123',
    description: '<p>Bluesky post text from the profile feed.</p>',
    link: 'https://bsky.app/profile/example.com/post/123',
    pubDate: '2027-01-02T08:00:00.000Z'
  });
  assert.equal(item.key, 'at://did:plc:example/app.bsky.feed.post/123');
  assert.equal(item.title, 'Bluesky post text from the profile feed.');
  assert.equal(item.link, 'https://bsky.app/profile/example.com/post/123');
});

test('feed item text strips HTML and neutralizes automatic mentions', () => {
  const item = feedItem({
    guid: 'mastodon-1',
    description: '<p>Hello @everyone</p><p>New post</p>',
    link: 'https://mastodon.social/@someone/123'
  });
  assert.equal(item.title, 'Hello @\u200beveryone New post');
});

test('feed item links must be HTTPS without credentials or custom ports', () => {
  for (const link of [
    'http://example.com/post',
    'https://user@example.com/post',
    'https://example.com:8443/post',
    'javascript:alert(1)'
  ]) {
    assert.equal(feedItem({ guid: link, title: 'Unsafe', link }).link, '');
  }
});
