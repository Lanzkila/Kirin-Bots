'use strict';

const Parser = require('rss-parser');
const { normalizeTikTokUsername } = require('./profile');
const { fetchPublicHttps } = require('../shared/url');

const parser = new Parser();

function clean(value = '') {
  return String(value || '').replace(/<[^>]+>/g, ' ').replace(/\s+/g, ' ').trim();
}

function liveStatusFromItem(item) {
  const guid = String(item?.guid || item?.id || '');
  const statusCode = /:(\d+)$/.exec(guid)?.[1];
  if (statusCode === '2') return 'live';
  if (statusCode === '4') return 'offline';

  const title = String(item?.title || '').toLowerCase();
  if (/\bgoing live now\b|\bis live\b/.test(title)) return 'live';
  if (/\bnot live currently\b|\bis not live\b/.test(title)) return 'offline';
  return 'unknown';
}

async function tiktokLiveItem(username, options = {}) {
  const handle = normalizeTikTokUsername(username);
  const url = 'https://rsshub.app/tiktok/live/@' + encodeURIComponent(handle);
  const response = await fetchPublicHttps(url, {
    fetchImpl: options.fetchImpl,
    headers: {
      'user-agent': 'KirinDiscordBot/2.x (TikTok LIVE status reader)',
      accept: 'application/rss+xml, application/atom+xml, application/xml, text/xml;q=0.9, */*;q=0.8'
    },
    signal: options.signal || AbortSignal.timeout(15_000),
    maxRedirects: 5
  });

  if (!response.ok) {
    throw new Error('RSSHub TikTok LIVE gagal membaca status (HTTP ' + response.status + ').');
  }

  const feed = await parser.parseString(await response.text());
  const item = feed.items?.[0];
  if (!item) throw new Error('Feed TikTok LIVE kosong atau profil tidak dapat dibaca.');

  const liveStatus = liveStatusFromItem(item);
  if (liveStatus === 'unknown') {
    throw new Error('Status TikTok LIVE tidak dikenali daripada feed RSSHub.');
  }

  const link = item.link || 'https://www.tiktok.com/@' + handle + '/live';
  let safeLink = null;
  try {
    const parsed = new URL(link);
    const host = parsed.hostname.toLowerCase().replace(/^www\./, '');
    if (parsed.protocol === 'https:' && !parsed.username && !parsed.password && !parsed.port && parsed.href.length <= 2048 && (host === 'tiktok.com' || host === 'm.tiktok.com')) {
      safeLink = parsed.href;
    }
  } catch {}

  if (!safeLink) throw new Error('Pautan TikTok LIVE daripada feed tidak sah.');

  const date = item.isoDate || item.pubDate || item.date || null;
  const profileDescription = clean(feed.description || '').slice(0, 420);
  const avatar = feed.image?.url || feed.image?.href || null;
  const key = item.guid || item.id || (handle + ':' + liveStatus + ':' + (date || 'unknown'));

  return {
    kind: 'live',
    liveStatus,
    key: String(key),
    title: liveStatus === 'live' ? String(item.title || 'Sedang bersiaran').trim() : 'Tidak sedang LIVE',
    author: String(item.author || feed.title || '@' + handle).trim(),
    link: safeLink,
    date,
    description: liveStatus === 'live'
      ? 'Creator sedang bersiaran secara langsung di TikTok.'
      : 'Creator kini tidak lagi bersiaran secara langsung.',
    profileDescription,
    image: avatar,
    avatar
  };
}

module.exports = { liveStatusFromItem, tiktokLiveItem };
