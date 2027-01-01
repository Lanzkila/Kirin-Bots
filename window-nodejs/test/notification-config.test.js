'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const {
  resolveNotificationSource,
  extractYoutubeChannelId,
  notificationChannelId
} = require('../src/notifications/config');

test('resolves a direct YouTube channel URL to its channel ID', async () => {
  const result = await resolveNotificationSource(
    'youtube',
    'https://www.youtube.com/channel/UC1234567890123456789012'
  );
  assert.equal(result.type, 'youtube');
  assert.equal(result.source, 'UC1234567890123456789012');
});

test('resolves YouTube handle URLs using the channel page metadata', async () => {
  const html = '<meta itemprop="channelId" content="UC1234567890123456789012">';
  const result = await resolveNotificationSource(
    'youtube',
    'https://www.youtube.com/@kirin',
    async url => ({ ok: true, status: 200, url, text: async () => html })
  );
  assert.equal(result.source, 'UC1234567890123456789012');
  assert.equal(result.url, 'https://www.youtube.com/@kirin');
});

test('extracts YouTube channel ID from page metadata formats', () => {
  assert.equal(extractYoutubeChannelId('{"externalId":"UC1234567890123456789012"}'), 'UC1234567890123456789012');
  assert.equal(extractYoutubeChannelId('<meta itemprop="channelId" content="UC1234567890123456789012">'), 'UC1234567890123456789012');
  assert.equal(extractYoutubeChannelId('<html></html>'), null);
});

test('resolves Twitch channel links to logins', async () => {
  const result = await resolveNotificationSource('twitch', 'https://www.twitch.tv/KirinLive');
  assert.equal(result.type, 'twitch');
  assert.equal(result.source, 'kirinlive');
});

test('resolves GitHub repository URLs to owner/repository', async () => {
  const result = await resolveNotificationSource('github', 'https://github.com/Lanzkila/Kirin-Bots/releases');
  assert.equal(result.type, 'github');
  assert.equal(result.source, 'Lanzkila/Kirin-Bots');
});

test('keeps RSS/Atom URLs as direct feeds', async () => {
  const result = await resolveNotificationSource('rss', 'https://feeds.example.com/updates.xml#latest');
  assert.equal(result.type, 'rss');
  assert.equal(result.source, 'https://feeds.example.com/updates.xml');
});

test('rejects mismatched platform URLs and insecure/local feed URLs', async () => {
  await assert.rejects(resolveNotificationSource('youtube', 'https://github.com/owner/repo'));
  await assert.rejects(resolveNotificationSource('twitch', 'http://twitch.tv/kirin'));
  await assert.rejects(resolveNotificationSource('rss', 'https://localhost/feed.xml'));
});

test('prefers the channel assigned to each feed', () => {
  assert.equal(notificationChannelId({ notifyChannelId: 'legacy-channel' }, { channelId: 'youtube-channel' }), 'youtube-channel');
  assert.equal(notificationChannelId({ notifyChannelId: 'legacy-channel' }, { channelId: 'twitch-channel' }), 'twitch-channel');
});

test('keeps the old guild channel only as a fallback for existing feeds', () => {
  assert.equal(notificationChannelId({ notifyChannelId: 'legacy-channel' }, {}), 'legacy-channel');
  assert.equal(notificationChannelId({}, { channelId: 'feed-channel' }), 'feed-channel');
  assert.equal(notificationChannelId({}, {}), null);
});
