'use strict';

const Parser = require('rss-parser');
const { normalizeTikTokUsername } = require('./profile');

const parser = new Parser();

function clean(value = '') {
  return String(value || '').replace(/<[^>]+>/g, ' ').replace(/\s+/g, ' ').trim();
}

function tiktokVideoLink(value) {
  try {
    const url = new URL(String(value || ''));
    const host = url.hostname.toLowerCase().replace(/^www\./, '');
    if (url.protocol !== 'https:' || url.username || url.password || url.href.length > 2048) return null;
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
  const fetchImpl = options.fetchImpl || globalThis.fetch;
  const response = await fetchImpl(url, {
    headers: {
      'user-agent': 'KirinDiscordBot/2.x (TikTok RSS reader)',
      accept: 'application/rss+xml, application/atom+xml, application/xml, text/xml;q=0.9, */*;q=0.8'
    },
    redirect: 'follow',
    signal: options.signal || AbortSignal.timeout(15_000)
  });

  if (!response.ok) {
    throw new Error('RSSHub TikTok gagal membaca profil (HTTP ' + response.status + ').');
  }

  const feed = await parser.parseString(await response.text());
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
      image: item.enclosure?.url || item.itunes?.image || item['media:content']?.$?.url || null
    };
  }).filter(item => item.key && tiktokVideoLink(item.link));

  if (!items.length) {
    throw new Error('Feed TikTok kosong atau profil tidak dapat dibaca. Pastikan profil awam dan RSSHub boleh mengakses TikTok.');
  }

  return items;
}

module.exports = { tiktokFeedUrl, tiktokItems };
