'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const {
  normalizeNotificationFeedUrl,
  notificationChannelId
} = require('../src/notification-config');

test('normalizes HTTPS RSS/Atom URLs and removes fragments', () => {
  assert.equal(
    normalizeNotificationFeedUrl(' https://feeds.example.com/updates.xml?token=abc#latest '),
    'https://feeds.example.com/updates.xml?token=abc'
  );
});

test('rejects malformed, insecure, credentialed, and local feed URLs', () => {
  for (const value of [
    'not-a-url',
    'http://feeds.example.com/rss.xml',
    'javascript:alert(1)',
    'https://user:pass@feeds.example.com/rss.xml',
    'https://localhost/rss.xml',
    'https://updates.local/rss.xml'
  ]) {
    assert.throws(() => normalizeNotificationFeedUrl(value), Error, value);
  }
});

test('prefers the server notification channel and keeps legacy feed fallback', () => {
  assert.equal(notificationChannelId({ notifyChannelId: 'server-channel' }, { channelId: 'old-channel' }), 'server-channel');
  assert.equal(notificationChannelId({}, { channelId: 'old-channel' }), 'old-channel');
  assert.equal(notificationChannelId({}, {}), null);
});
