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

test('resolves public TikTok and Instagram profile links for /notify', async () => {
  const tiktok = await resolveNotificationSource('tiktok', 'https://www.tiktok.com/@Kirin');
  assert.equal(tiktok.type, 'tiktok');
  assert.equal(tiktok.source, 'Kirin');
  const instagram = await resolveNotificationSource('instagram', 'https://www.instagram.com/Kirin/');
  assert.equal(instagram.type, 'instagram');
  assert.equal(instagram.source, 'kirin');
  assert.equal(instagram.feedUrl, 'https://rsshub.app/picnob/user/kirin');
});

test('resolves public Bluesky profile links to the native RSS feed', async () => {
  const result = await resolveNotificationSource('bluesky', 'https://bsky.app/profile/Example.Bsky.Social');
  assert.equal(result.type, 'bluesky');
  assert.equal(result.source, 'example.bsky.social');
  assert.equal(result.url, 'https://bsky.app/profile/example.bsky.social/rss');
});

test('resolves Mastodon profile links to the instance RSS endpoint', async () => {
  const result = await resolveNotificationSource('mastodon', 'https://mastodon.social/@Kirin');
  assert.equal(result.type, 'mastodon');
  assert.equal(result.source, 'https://mastodon.social/@Kirin');
  assert.equal(result.url, 'https://mastodon.social/@Kirin.rss');
  assert.equal(result.feedUrl, 'https://mastodon.social/users/Kirin.rss');
});

test('resolves Medium profile, publication and custom-domain links', async () => {
  const profile = await resolveNotificationSource('medium', 'https://medium.com/@Kirin');
  assert.equal(profile.url, 'https://medium.com/feed/@Kirin');
  const publication = await resolveNotificationSource('medium', 'https://medium.com/kirin-stories');
  assert.equal(publication.url, 'https://medium.com/feed/kirin-stories');
  const customDomain = await resolveNotificationSource('medium', 'https://journal.example.com');
  assert.equal(customDomain.url, 'https://journal.example.com/feed');
});

test('resolves Tumblr blog links to the blog RSS endpoint', async () => {
  const result = await resolveNotificationSource('tumblr', 'https://kirin.tumblr.com');
  assert.equal(result.type, 'tumblr');
  assert.equal(result.url, 'https://kirin.tumblr.com/rss');
});

test('resolves Substack publication links to the publication feed', async () => {
  const result = await resolveNotificationSource('substack', 'https://kirin.substack.com');
  assert.equal(result.type, 'substack');
  assert.equal(result.url, 'https://kirin.substack.com/feed');
});

test('rejects profile URLs from the wrong platforms and custom ports', async () => {
  await assert.rejects(resolveNotificationSource('bluesky', 'https://mastodon.social/@kirin'));
  await assert.rejects(resolveNotificationSource('mastodon', 'https://mastodon.social:8443/@kirin'));
  await assert.rejects(resolveNotificationSource('medium', 'https://medium.com:8443/@kirin'));
  await assert.rejects(resolveNotificationSource('substack', 'https://substack.com/@kirin'));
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
