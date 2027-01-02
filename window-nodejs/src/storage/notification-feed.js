'use strict';

const fs = require('node:fs');
const path = require('node:path');
const crypto = require('node:crypto');
const { safeHttps } = require('../feeds/shared/url');

const DATA_DIR = path.join(__dirname, '..', '..', 'data');
const DATA_FILE = path.join(DATA_DIR, 'notification-feed.json');
const MAX_ENTRIES = 120;
const MAX_TEXT = 1600;

const PLATFORMS = new Set([
  'youtube', 'twitch', 'github', 'telegram', 'tiktok',
  'instagram', 'bluesky', 'mastodon', 'medium', 'tumblr', 'substack', 'rss'
]);

const LINK_HOSTS = {
  youtube: new Set(['youtube.com', 'www.youtube.com', 'm.youtube.com', 'youtu.be']),
  twitch: new Set(['twitch.tv', 'www.twitch.tv', 'm.twitch.tv']),
  github: new Set(['github.com', 'www.github.com']),
  telegram: new Set(['t.me', 'www.t.me', 'telegram.me', 'www.telegram.me']),
  tiktok: new Set(['tiktok.com', 'www.tiktok.com', 'm.tiktok.com']),
  instagram: new Set(['instagram.com', 'www.instagram.com']),
  bluesky: new Set(['bsky.app'])
};

const DYNAMIC_LINK_PLATFORMS = new Set(['mastodon', 'medium', 'tumblr', 'substack', 'rss']);
const DYNAMIC_IMAGE_PLATFORMS = new Set([
  'instagram', 'bluesky', 'mastodon', 'medium', 'tumblr', 'substack', 'rss'
]);

const IMAGE_HOSTS = new Set([
  'i.ytimg.com',
  'static-cdn.jtvnw.net',
  'avatars.githubusercontent.com',
  'user-images.githubusercontent.com',
  'miro.medium.com',
  'media.tumblr.com',
  'cdn.bsky.app'
]);

function cleanText(value, max = MAX_TEXT) {
  return String(value ?? '')
    .replace(/<[^>]*>/g, ' ')
    .replace(/[\u0000-\u001f\u007f]/g, ' ')
    .replace(/\s+/g, ' ')
    .trim()
    .slice(0, max);
}

function safeUrl(value, hosts, options = {}) {
  if (typeof value !== 'string' || value.length > 2048) return null;

  const safe = safeHttps(value);
  if (!safe) return null;

  try {
    const host = new URL(safe).hostname.toLowerCase();
    const allowTikTokCdn = options.allowTikTokCdn
      && (host === 'tiktokcdn.com' || host.endsWith('.tiktokcdn.com'));
    const allowed = allowTikTokCdn
      || options.allowAnyPublicHost
      || hosts?.has(host);

    return allowed ? safe : null;
  } catch {
    return null;
  }
}

function timestamp(value, now) {
  const parsed = typeof value === 'number' ? value : Date.parse(String(value ?? ''));
  return !Number.isFinite(parsed) || parsed <= 0 ? now : Math.min(parsed, now + 300_000);
}

function createStore(file = DATA_FILE, clock = Date.now) {
  function read() {
    fs.mkdirSync(path.dirname(file), { recursive: true });
    try {
      const value = JSON.parse(fs.readFileSync(file, 'utf8'));
      return {
        version: 1,
        notifications: Array.isArray(value.notifications) ? value.notifications : []
      };
    } catch (error) {
      if (error.code !== 'ENOENT' && !(error instanceof SyntaxError)) throw error;
      return { version: 1, notifications: [] };
    }
  }

  function write(state) {
    const temporary = file + '.' + process.pid + '.tmp';
    try {
      fs.writeFileSync(temporary, JSON.stringify(state, null, 2), { mode: 0o600 });
      fs.renameSync(temporary, file);
    } catch (error) {
      try {
        if (fs.existsSync(temporary)) fs.unlinkSync(temporary);
      } catch {}
      throw error;
    }
  }

  function normalize(entry) {
    const platform = String(entry?.platform || '').toLowerCase();
    if (!PLATFORMS.has(platform)) throw new Error('Unsupported notification platform.');

    const title = cleanText(entry.title, 180);
    if (!title) throw new Error('Notification title cannot be empty.');

    const allowAnyLinkHost = DYNAMIC_LINK_PLATFORMS.has(platform);
    const allowAnyImageHost = DYNAMIC_IMAGE_PLATFORMS.has(platform);
    const source = cleanText(entry.source, 180);
    const body = cleanText(entry.body, MAX_TEXT);
    const url = safeUrl(entry.url, LINK_HOSTS[platform], { allowAnyPublicHost: allowAnyLinkHost });
    const imageUrl = safeUrl(entry.imageUrl, IMAGE_HOSTS, {
      allowTikTokCdn: platform === 'tiktok',
      allowAnyPublicHost: allowAnyImageHost
    });
    const now = clock();
    const publishedAt = timestamp(entry.publishedAt, now);
    const key = cleanText(entry.key, 240);
    const identity = (key
      ? [platform, source, key]
      : [platform, source, url || title, publishedAt]
    ).join('|');
    const id = crypto.createHash('sha256').update(identity).digest('hex').slice(0, 32);

    return {
      id,
      platform,
      title,
      body,
      source,
      url,
      imageUrl,
      publishedAt,
      recordedAt: now,
      guildId: cleanText(entry.guildId, 24),
      channelId: cleanText(entry.channelId, 24),
      status: entry.status === 'queued' ? 'queued' : 'sent'
    };
  }

  function record(entry) {
    const item = normalize(entry);
    const state = read();
    const existingIndex = state.notifications.findIndex(value => value?.id === item.id);

    if (existingIndex >= 0) {
      if (state.notifications[existingIndex].status === 'sent') item.status = 'sent';
      state.notifications.splice(existingIndex, 1);
    }

    state.notifications.push(item);
    state.notifications.sort((a, b) =>
      Number(b.recordedAt || b.publishedAt || 0) - Number(a.recordedAt || a.publishedAt || 0)
    );
    state.notifications = state.notifications.slice(0, MAX_ENTRIES);
    write(state);
    return item;
  }

  function list(limit = MAX_ENTRIES) {
    const count = Math.max(1, Math.min(MAX_ENTRIES, Number.isInteger(limit) ? limit : MAX_ENTRIES));
    return read().notifications
      .filter(item => item && PLATFORMS.has(item.platform))
      .sort((a, b) =>
        Number(b.recordedAt || b.publishedAt || 0) - Number(a.recordedAt || a.publishedAt || 0)
      )
      .slice(0, count);
  }

  return { record, list };
}

const store = createStore();

module.exports = {
  record: store.record,
  list: store.list,
  createStore,
  MAX_ENTRIES,
  PLATFORMS
};
