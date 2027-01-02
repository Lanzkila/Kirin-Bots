'use strict';

const { isIP } = require('node:net');

const ADULT_HOSTS = [
  'cosplaytele.com',
  'hentainexus.com',
  'hentaifox.com',
  'hentaimama.io',
  'hentaimama.com',
  'oppai.stream'
];

function safeHttpUrl(value, base) {
  try {
    const url = base ? new URL(String(value || '').trim(), base) : new URL(String(value || '').trim());
    const hostname = url.hostname.toLowerCase().replace(/^\[|\]$/g, '');
    if (!['http:', 'https:'].includes(url.protocol) || url.username || url.password || !hostname) return null;
    if (isIP(hostname) || hostname === 'localhost' || hostname.endsWith('.localhost')) return null;
    if (/\.(?:local|internal|test|invalid)$/i.test(hostname)) return null;
    return url;
  } catch {
    return null;
  }
}

function allowedHostRoot(hostname, allowedHosts) {
  const host = String(hostname || '').toLowerCase();
  for (const entry of allowedHosts || []) {
    const root = String(entry || '').toLowerCase().replace(/^www\./, '');
    if (root && (host === root || host === 'www.' + root || host.endsWith('.' + root))) return root;
  }
  return null;
}

function hostAllowed(hostname, allowedHosts) {
  return Boolean(allowedHostRoot(hostname, allowedHosts));
}

function decodeHtml(value) {
  return String(value || '')
    .replace(/&amp;/gi, '&')
    .replace(/&quot;/gi, '"')
    .replace(/&#39;|&apos;/gi, "'")
    .replace(/&lt;/gi, '<')
    .replace(/&gt;/gi, '>')
    .replace(/&nbsp;/gi, ' ')
    .replace(/&#(\d+);/g, (_, value) => {
      const code = Number(value);
      return Number.isFinite(code) && code > 0 && code <= 0x10ffff ? String.fromCodePoint(code) : _;
    })
    .replace(/&#x([0-9a-f]+);/gi, (_, value) => {
      const code = Number.parseInt(value, 16);
      return Number.isFinite(code) && code > 0 && code <= 0x10ffff ? String.fromCodePoint(code) : _;
    });
}

function attributes(tag) {
  const result = {};
  const source = String(tag || '').replace(/^<[a-z][^\s/>]*/i, '').replace(/\/?>$/, '');
  const pattern = /([^\s=/>]+)(?:\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s"'=<>]+)))?/g;
  let match;
  while ((match = pattern.exec(source))) {
    const key = match[1].toLowerCase();
    result[key] = match[2] ?? match[3] ?? match[4] ?? '';
  }
  return result;
}

function findMeta(html, keys) {
  const wanted = new Set(keys.map(key => key.toLowerCase()));
  const tags = String(html || '').match(/<meta\b[^>]*>/gi) || [];
  for (const tag of tags) {
    const values = attributes(tag);
    const key = String(values.property || values.name || values.itemprop || '').toLowerCase();
    if (wanted.has(key) && values.content) return decodeHtml(values.content).trim();
  }
  return '';
}

function findImageSource(html) {
  const tags = String(html || '').match(/<link\b[^>]*>/gi) || [];
  for (const tag of tags) {
    const values = attributes(tag);
    const rel = String(values.rel || '').toLowerCase().split(/\s+/);
    if (rel.includes('image_src') && values.href) return decodeHtml(values.href).trim();
  }
  return '';
}

function extractPageInfo(html, finalUrl) {
  const titleTag = (String(html || '').match(/<title[^>]*>([\s\S]*?)<\/title>/i) || [])[1] || '';
  const title = findMeta(html, ['og:title', 'twitter:title']) || decodeHtml(titleTag.replace(/<[^>]+>/g, '')).trim();
  const description = findMeta(html, ['og:description', 'twitter:description', 'description']);
  const imageValue = findMeta(html, [
    'og:image',
    'og:image:secure_url',
    'twitter:image',
    'twitter:image:src'
  ]) || findImageSource(html);
  const imageUrl = imageValue ? safeHttpUrl(imageValue, finalUrl) : null;

  return {
    title: title.slice(0, 250),
    description: description.slice(0, 900),
    image: imageUrl ? imageUrl.href : ''
  };
}

async function fetchPageInfo(rawUrl, allowedHosts = ADULT_HOSTS) {
  const initialUrl = safeHttpUrl(rawUrl);
  if (!initialUrl || !hostAllowed(initialUrl.hostname, allowedHosts)) return {};

  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), 7000);
  let currentUrl = initialUrl;
  const sourceRoot = allowedHostRoot(initialUrl.hostname, allowedHosts);

  try {
    for (let redirectCount = 0; redirectCount <= 5; redirectCount += 1) {
      const response = await fetch(currentUrl.href, {
        signal: controller.signal,
        redirect: 'manual',
        headers: {
          'User-Agent': 'KirinBots-LinkPreview/2.0',
          Accept: 'text/html,application/xhtml+xml;q=0.9'
        }
      });

      if (response.status >= 300 && response.status < 400) {
        const location = response.headers.get('location');
        await response.body?.cancel().catch(() => {});
        if (!location || redirectCount === 5) return {};
        const nextUrl = safeHttpUrl(location, currentUrl.href);
        if (!nextUrl || allowedHostRoot(nextUrl.hostname, allowedHosts) !== sourceRoot) return {};
        currentUrl = nextUrl;
        continue;
      }

      const contentType = String(response.headers.get('content-type') || '').toLowerCase();
      if (!response.ok || !/(text\/html|application\/xhtml\+xml)/i.test(contentType)) {
        await response.body?.cancel().catch(() => {});
        return {};
      }

      const reader = response.body?.getReader();
      if (!reader) return {};

      const decoder = new TextDecoder();
      let html = '';
      let bytes = 0;
      while (bytes < 1024 * 1024) {
        const { done, value } = await reader.read();
        if (done) break;
        bytes += value.byteLength;
        html += decoder.decode(value, { stream: true });
        if (/<\/head\s*>/i.test(html)) break;
      }
      html += decoder.decode();
      await reader.cancel().catch(() => {});
      return extractPageInfo(html, currentUrl.href);
    }
  } catch {
    return {};
  } finally {
    clearTimeout(timeout);
  }

  return {};
}

module.exports = {
  ADULT_HOSTS,
  safeHttpUrl,
  hostAllowed,
  extractPageInfo,
  fetchPageInfo
};
