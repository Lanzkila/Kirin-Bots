'use strict';

const Parser = require('rss-parser');
const { normalizeTikTokUsername } = require('./profile');
const { fetchPublicHttps } = require('../shared/url');

const parser = new Parser();

function clean(value = '') {
  return String(value || '').replace(/<[^>]+>/g, ' ').replace(/\s+/g, ' ').trim();
}

function safeImage(value) {
  const candidate = typeof value === 'string' ? value : value?.url || value?.href || value?.$?.url;
  try {
    const url = new URL(String(candidate || ''));
    const host = url.hostname.toLowerCase();
    const isTikTokCdn = host === 'tiktokcdn.com' || host.endsWith('.tiktokcdn.com');
    if (url.protocol !== 'https:' || url.username || url.password || url.port || url.href.length > 2048 || !isTikTokCdn) return null;
    return url.href.replaceAll('(', '%28').replaceAll(')', '%29');
  } catch {
    return null;
  }
}

function extractVideoCover(value) {
  const html = String(value || '').replace(/&amp;/gi, '&');
  const patterns = [
    /\bposter\s*=\s*["']([^"']+)["']/i,
    /<img\b[^>]*\bsrc\s*=\s*["']([^"']+)["']/i
  ];
  for (const pattern of patterns) {
    const match = pattern.exec(html);
    const image = match ? safeImage(match[1]) : null;
    if (image) return image;
  }
  return null;
}

function tiktokVideoLink(value) {
  try {
    const url = new URL(String(value || ''));
    const host = url.hostname.toLowerCase().replace(/^www\./, '');
    if (url.protocol !== 'https:' || url.username || url.password || url.port || url.href.length > 2048) return null;
    if (host !== 'tiktok.com' && host !== 'm.tiktok.com') return null;
    return url.href.replaceAll('(', '%28').replaceAll(')', '%29');
  } catch {
    return null;
  }
}

function tiktokFeedUrl(username) {
  const handle = normalizeTikTokUsername(username);
  return 'https://rsshub.app/tiktok/user/@' + encodeURIComponent(handle);
}

async function tiktokItems(username, options = {}) {
  const url = tiktokFeedUrl(username);
  const response = await fetchPublicHttps(url, {
    fetchImpl: options.fetchImpl,
    headers: {
      'user-agent': 'KirinDiscordBot/2.x (TikTok RSS reader)',
      accept: 'application/rss+xml, application/atom+xml, application/xml, text/xml;q=0.9, */*;q=0.8'
    },
    signal: options.signal || AbortSignal.timeout(15_000),
    maxRedirects: 5
  });

  if (!response.ok) {
    throw new Error('RSSHub TikTok gagal membaca profil (HTTP ' + response.status + ').');
  }

  const feed = await parser.parseString(await response.text());
  const profileImage = safeImage(feed.image?.url || feed.image?.href || feed.itunes?.image || feed['media:thumbnail']?.$?.url);
  const profileDescription = clean(feed.description || feed.itunes?.summary || '').slice(0, 420);
  const items = (feed.items || []).map(item => {
    const date = item.isoDate || item.pubDate || item.date;
    const link = item.link || item.guid || item.id;
    return {
      kind: 'video',
      key: item.id || item.guid || link || String(username) + ':' + (date || item.title),
      title: clean(item.title || item.contentSnippet || item.description || 'Video baru @' + username),
      author: clean(item.creator || item.author || feed.title || '@' + username),
      link,
      date,
      description: clean(item.contentSnippet || item.summary || item.description || item.content).slice(0, 700),
      profileDescription,
      avatar: profileImage,
      image: safeImage(item.enclosure?.url || item.itunes?.image || item['media:content']?.$?.url || item['media:thumbnail']?.$?.url || item.image?.url)
        || extractVideoCover(item.description || item.content || item['content:encoded'])
        || profileImage
    };
  }).filter(item => item.key && tiktokVideoLink(item.link));

  return items;
}

module.exports = { tiktokFeedUrl, tiktokItems, extractVideoCover };
