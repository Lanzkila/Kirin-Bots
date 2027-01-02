'use strict';

const { parseHttpsUrl, decodePathParts, fetchPublicHttps } = require('../shared/url');
const { readRss } = require('../shared/rss');

const HOSTS = new Set(['youtube.com', 'www.youtube.com', 'm.youtube.com']);
const CHANNEL_ID = /^UC[A-Za-z0-9_-]{22}$/;

function extractChannelId(html) {
  const source = String(html || '');
  const patterns = [
    /"channelId"\s*:\s*"(UC[A-Za-z0-9_-]{22})"/,
    /"externalId"\s*:\s*"(UC[A-Za-z0-9_-]{22})"/,
    /<meta[^>]*itemprop=["']channelId["'][^>]*content=["'](UC[A-Za-z0-9_-]{22})["']/i,
    /<meta[^>]*content=["'](UC[A-Za-z0-9_-]{22})["'][^>]*itemprop=["']channelId["']/i
  ];
  for (const pattern of patterns) {
    const match = pattern.exec(source);
    if (match) return match[1];
  }
  return null;
}

async function resolve(value, fetchImpl = globalThis.fetch) {
  const url = parseHttpsUrl(value);
  if (!HOSTS.has(url.hostname.toLowerCase())) {
    throw new Error('Untuk source YouTube, masukkan URL channel YouTube.');
  }

  const parts = decodePathParts(url);
  let channelId = null;

  if (parts[0] === 'channel' && CHANNEL_ID.test(parts[1] || '')) {
    channelId = parts[1];
  } else if (parts[0]?.startsWith('@') || ['c', 'user'].includes(parts[0])) {
    if (!parts[1] && !parts[0]?.startsWith('@')) {
      throw new Error('URL channel YouTube tidak lengkap.');
    }

    const response = await fetchPublicHttps(url.href, {
      fetchImpl,
      headers: {
        'user-agent': 'Mozilla/5.0 (compatible; KirinBot/2.x)',
        accept: 'text/html'
      },
      signal: AbortSignal.timeout(12_000),
      maxRedirects: 3
    });

    if (!response.ok) {
      throw new Error('Gagal membaca channel YouTube (HTTP ' + response.status + ').');
    }

    const finalUrl = response.url || url.href;
    if (!HOSTS.has(new URL(finalUrl).hostname.toLowerCase())) {
      throw new Error('Redirect URL YouTube tidak sah.');
    }
    channelId = extractChannelId(await response.text());
  } else {
    throw new Error('URL YouTube mesti pautan channel seperti /@nama atau /channel/UC....');
  }

  if (!channelId) {
    throw new Error('Channel ID tidak dapat dikenal pasti daripada URL YouTube. Cuba pautan /channel/UC... secara terus.');
  }
  return { type: 'youtube', source: channelId, url: url.href };
}

async function fetch(feed, options = {}) {
  if (!CHANNEL_ID.test(String(feed.source || ''))) throw new Error('YouTube channel ID tidak sah.');
  const result = await readRss(
    'https://www.youtube.com/feeds/videos.xml?channel_id=' + encodeURIComponent(feed.source),
    options
  );

  return result.items.map(item => {
    const videoId = String(item.key || '').split(':').pop()
      || item.link?.match(/[?&]v=([^&]+)/)?.[1];
    return {
      ...item,
      author: item.author || result.feed.title || 'YouTube',
      image: videoId && /^[A-Za-z0-9_-]{6,20}$/.test(videoId)
        ? 'https://i.ytimg.com/vi/' + videoId + '/hqdefault.jpg'
        : item.image
    };
  });
}

module.exports = { resolve, fetch, extractChannelId };
