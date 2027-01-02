'use strict';

const net = require('node:net');

const REDIRECT_STATUSES = new Set([301, 302, 303, 307, 308]);

function isPrivateIpv4(host) {
  const parts = host.split('.').map(Number);
  if (parts.length !== 4 || parts.some(part => !Number.isInteger(part) || part < 0 || part > 255)) return false;
  const [a, b, c] = parts;

  return a === 0
    || a === 10
    || a === 127
    || a >= 224
    || (a === 100 && b >= 64 && b <= 127)
    || (a === 169 && b === 254)
    || (a === 172 && b >= 16 && b <= 31)
    || (a === 192 && b === 168)
    || (a === 192 && b === 0 && c === 0)
    || (a === 192 && b === 0 && c === 2)
    || (a === 192 && b === 88 && c === 99)
    || (a === 198 && (b === 18 || b === 19))
    || (a === 198 && b === 51 && c === 100)
    || (a === 203 && b === 0 && c === 113);
}

function isPrivateIpv6(host) {
  const value = host.toLowerCase();
  if (value === '::' || value === '::1' || value.startsWith('::ffff:')) return true;
  if (/^(fc|fd)/.test(value) || /^fe[89ab]/.test(value) || /^ff/.test(value)) return true;
  return false;
}

function isUnsafeHostname(hostname) {
  const host = String(hostname || '').toLowerCase().replace(/^\[|\]$/g, '');
  if (!host || host === 'localhost' || host.endsWith('.localhost')
    || host.endsWith('.local') || host.endsWith('.localdomain')
    || host.endsWith('.internal') || host.endsWith('.lan')
    || host.endsWith('.home') || host.endsWith('.test')) return true;

  const version = net.isIP(host);
  if (version === 4) return isPrivateIpv4(host);
  if (version === 6) return isPrivateIpv6(host);
  return false;
}

function safeHttps(value) {
  try {
    const url = new URL(String(value || ''));
    if (url.protocol !== 'https:' || !url.hostname || url.username || url.password || url.port
      || isUnsafeHostname(url.hostname)) return null;
    return url.href;
  } catch {
    return null;
  }
}

function parseHttpsUrl(value) {
  const safe = safeHttps(String(value ?? '').trim());
  if (!safe) {
    throw new Error('URL source mesti menggunakan HTTPS, domain awam dan tiada credentials, port khusus atau alamat tempatan.');
  }
  const url = new URL(safe);
  url.hash = '';
  return url;
}

function decodePathParts(url) {
  try {
    return url.pathname.split('/').filter(Boolean).map(part => decodeURIComponent(part));
  } catch {
    throw new Error('URL mengandungi path yang tidak sah.');
  }
}

async function fetchPublicHttps(value, options = {}) {
  const fetchImpl = options.fetchImpl || globalThis.fetch;
  const maxRedirects = Number.isInteger(options.maxRedirects) ? Math.max(0, Math.min(options.maxRedirects, 8)) : 5;
  const { fetchImpl: ignoredFetch, maxRedirects: ignoredLimit, ...requestOptions } = options;
  let current = safeHttps(value);

  if (!current) throw new Error('URL feed mesti HTTPS dan menggunakan domain awam.');
  if (typeof fetchImpl !== 'function') throw new Error('Fetch API tidak tersedia dalam runtime ini.');

  for (let redirectCount = 0; redirectCount <= maxRedirects; redirectCount++) {
    const response = await fetchImpl(current, {
      ...requestOptions,
      redirect: 'manual'
    });

    if (!REDIRECT_STATUSES.has(response.status)) {
      if (!safeHttps(response.url || current)) {
        throw new Error('Redirect feed menuju URL yang tidak dibenarkan.');
      }
      return response;
    }

    const location = response.headers?.get?.('location');
    if (!location) throw new Error('Redirect feed tidak mempunyai lokasi destinasi.');
    if (redirectCount >= maxRedirects) throw new Error('Feed mempunyai terlalu banyak redirect.');

    let next;
    try {
      next = new URL(location, current).href;
    } catch {
      throw new Error('Destinasi redirect feed tidak sah.');
    }

    current = safeHttps(next);
    if (!current) throw new Error('Redirect feed menuju URL tempatan atau URL yang tidak dibenarkan.');
  }

  throw new Error('Feed mempunyai terlalu banyak redirect.');
}

module.exports = {
  parseHttpsUrl,
  decodePathParts,
  safeHttps,
  fetchPublicHttps,
  isUnsafeHostname
};
