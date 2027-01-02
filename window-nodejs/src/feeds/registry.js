'use strict';

const providers = Object.freeze({
  youtube: require('./youtube'),
  twitch: require('./twitch'),
  github: require('./github'),
  tiktok: require('./tiktok'),
  instagram: require('./instagram'),
  bluesky: require('./bluesky'),
  mastodon: require('./mastodon'),
  medium: require('./medium'),
  tumblr: require('./tumblr'),
  substack: require('./substack'),
  rss: require('./rss')
});

const labels = Object.freeze({
  youtube: 'YouTube',
  twitch: 'Twitch',
  github: 'GitHub',
  tiktok: 'TikTok',
  instagram: 'Instagram',
  bluesky: 'Bluesky',
  mastodon: 'Mastodon',
  medium: 'Medium',
  tumblr: 'Tumblr',
  substack: 'Substack',
  rss: 'RSS/Atom'
});

async function resolveNotificationSource(type, value, fetchImpl = globalThis.fetch) {
  const provider = providers[String(type || '').toLowerCase()];
  if (!provider) {
    throw new Error('Source tidak disokong. Pilih platform dalam /notify add.');
  }
  return provider.resolve(value, fetchImpl);
}

module.exports = { providers, labels, resolveNotificationSource };
