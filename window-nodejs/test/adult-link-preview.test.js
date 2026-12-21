'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const {
  ADULT_HOSTS,
  safeHttpUrl,
  hostAllowed,
  extractPageInfo,
  fetchPageInfo
} = require('../src/adult-link-preview');

test('extracts Open Graph metadata and resolves relative preview images', () => {
  const html = [
    '<html><head>',
    '<meta content="../images/cosplay-cover.jpg" property="og:image">',
    '<meta name="og:title" content="Cosplay Collection">',
    '<meta name="description" content="A&amp;B description">',
    '</head></html>'
  ].join('');

  assert.deepEqual(
    extractPageInfo(html, 'https://cosplaytele.com/posts/123'),
    {
      title: 'Cosplay Collection',
      description: 'A&B description',
      image: 'https://cosplaytele.com/images/cosplay-cover.jpg'
    }
  );
});

test('uses Twitter Card image metadata when Open Graph image is absent', () => {
  const html = '<meta name="twitter:image" content="//cdn.example.com/preview.webp">';
  const info = extractPageInfo(html, 'https://hentainexus.com/title/1');

  assert.equal(info.image, 'https://cdn.example.com/preview.webp');
});

test('accepts only configured source hosts and rejects local addresses', () => {
  assert.equal(hostAllowed('www.cosplaytele.com', ADULT_HOSTS), true);
  assert.equal(hostAllowed('notcosplaytele.com', ADULT_HOSTS), false);
  assert.equal(safeHttpUrl('http://127.0.0.1/private'), null);
  assert.equal(safeHttpUrl('http://localhost/admin'), null);
  assert.equal(safeHttpUrl('javascript:alert(1)'), null);
});

test('follows same-source redirects before reading metadata', async t => {
  const originalFetch = global.fetch;
  t.after(() => { global.fetch = originalFetch; });

  const requests = [];
  global.fetch = async (url, options) => {
    requests.push({ url: String(url), redirect: options.redirect });
    if (requests.length === 1) {
      return new Response(null, {
        status: 302,
        headers: { location: 'https://www.cosplaytele.com/posts/123' }
      });
    }
    return new Response(
      '<html><head><meta property="og:image" content="//cdn.example.com/cover.jpg"></head></html>',
      { status: 200, headers: { 'content-type': 'text/html; charset=utf-8' } }
    );
  };

  const info = await fetchPageInfo('https://cosplaytele.com/go/123');
  assert.equal(requests.length, 2);
  assert.equal(requests[0].redirect, 'manual');
  assert.equal(info.image, 'https://cdn.example.com/cover.jpg');
});

test('blocks redirects to a different allowlisted source domain', async t => {
  const originalFetch = global.fetch;
  t.after(() => { global.fetch = originalFetch; });

  let calls = 0;
  global.fetch = async () => {
    calls += 1;
    return new Response(null, {
      status: 302,
      headers: { location: 'https://hentainexus.com/redirected' }
    });
  };

  const info = await fetchPageInfo('https://cosplaytele.com/go/123');
  assert.deepEqual(info, {});
  assert.equal(calls, 1);
});

test('does not fetch domains outside the three Adult source groups', async t => {
  const originalFetch = global.fetch;
  t.after(() => { global.fetch = originalFetch; });

  let calls = 0;
  global.fetch = async () => { calls += 1; throw new Error('unexpected fetch'); };

  const info = await fetchPageInfo('https://notcosplaytele.com/post/123');
  assert.deepEqual(info, {});
  assert.equal(calls, 0);
});
