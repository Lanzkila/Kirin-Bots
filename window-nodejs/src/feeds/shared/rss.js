'use strict';

const Parser = require('rss-parser');
const { safeHttps, fetchPublicHttps } = require('./url');

const parser = new Parser();

function cleanText(value = '', max = 1600) {
  return String(value || '')
    .replace(/<[^>]*>/g, ' ')
    .replace(/&amp;/gi, '&')
    .replace(/&nbsp;/gi, ' ')
    .replace(/&#39;|&apos;/gi, "'")
    .replace(/&quot;/gi, '"')
    .replace(/[ \t\r\n]+/g, ' ')
    .trim()
    .slice(0, max);
}

function imageUrl(item) {
  const candidates = [
    item?.enclosure?.url,
    item?.itunes?.image,
    item?.image?.url,
    item?.['media:thumbnail']?.$?.url,
    item?.['media:content']?.$?.url
  ];

  for (const candidate of candidates) {
    const safe = safeHttps(candidate);
    if (safe) return safe;
  }

  const html = String(item?.content || item?.description || item?.['content:encoded'] || '');
  const match = /<img\b[^>]*\bsrc=["']([^"']+)["']/i.exec(html);
  return match ? safeHttps(match[1].replace(/&amp;/gi, '&')) : null;
}

function normalizeItems(feed, fallbackAuthor = '') {
  return (feed?.items || []).map(item => {
    const link = safeHttps(item.link || item.guid || item.id) || '';
    const rawTitle = item.title || item.contentSnippet || item.summary || item.description
      || item.content || item['content:encoded'] || 'Kemas kini baru';

    return {
      key: String(item.guid || item.id || link || '').slice(0, 500) || null,
      title: cleanText(rawTitle, 320) || 'Kemas kini baru',
      author: cleanText(item.creator || item.author || fallbackAuthor || feed?.title || '', 180),
      description: cleanText(item.contentSnippet || item.summary || item.description
        || item.content || item['content:encoded'] || '', 1200),
      link,
      date: item.isoDate || item.pubDate || item.date || null,
      image: imageUrl(item)
    };
  }).filter(item => item.key);
}

async function readRss(value, options = {}) {
  const url = safeHttps(value);
  if (!url) throw new Error('URL feed mesti HTTPS dan menggunakan domain awam.');

  const response = await fetchPublicHttps(url, {
    fetchImpl: options.fetchImpl,
    headers: {
      'user-agent': 'KirinDiscordBot/2.x (public feed reader)',
      accept: 'application/rss+xml, application/atom+xml, application/xml, text/xml;q=0.9, */*;q=0.8'
    },
    signal: options.signal || AbortSignal.timeout(15_000),
    maxRedirects: 5
  });

  if (!response.ok) throw new Error('Gagal membaca RSS/Atom (HTTP ' + response.status + ').');

  const feed = await parser.parseString(await response.text());
  return { feed, items: normalizeItems(feed, options.author || '') };
}

module.exports = { cleanText, imageUrl, normalizeItems, readRss };
