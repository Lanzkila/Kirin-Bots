'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const { safeHttps, fetchPublicHttps } = require('../src/feeds/shared/url');

test('safeHttps accepts public HTTPS URLs and rejects insecure, private and local destinations', () => {
  assert.equal(safeHttps('https://feeds.example.com/updates.xml'), 'https://feeds.example.com/updates.xml');
  for (const url of [
    'http://feeds.example.com/rss',
    'https://localhost/rss',
    'https://127.0.0.1/rss',
    'https://10.0.0.8/rss',
    'https://192.168.1.20/rss',
    'https://172.20.0.4/rss',
    'https://169.254.10.20/rss',
    'https://100.64.0.2/rss',
    'https://[::1]/rss',
    'https://[fe80::1]/rss',
    'https://[fd00::1]/rss',
    'https://user@feeds.example.com/rss',
    'https://feeds.example.com:8443/rss'
  ]) {
    assert.equal(safeHttps(url), null, url);
  }
});

test('fetchPublicHttps refuses a redirect to an internal address before requesting it', async () => {
  const calls = [];
  await assert.rejects(fetchPublicHttps('https://feeds.example.com/rss', {
    fetchImpl: async (url, options) => {
      calls.push({ url, redirect: options.redirect });
      return {
        status: 302,
        headers: { get: name => name.toLowerCase() === 'location' ? 'http://127.0.0.1/private' : null }
      };
    }
  }), /Redirect feed menuju URL tempatan/);

  assert.equal(calls.length, 1);
  assert.equal(calls[0].redirect, 'manual');
});

test('fetchPublicHttps follows a bounded chain of public HTTPS redirects manually', async () => {
  const calls = [];
  const response = await fetchPublicHttps('https://feed.example.com/start', {
    fetchImpl: async (url, options) => {
      calls.push({ url, redirect: options.redirect });
      if (url === 'https://feed.example.com/start') {
        return { status: 302, headers: { get: () => '/final' } };
      }
      return { status: 200, ok: true, url, text: async () => 'ok' };
    },
    maxRedirects: 2
  });

  assert.equal(response.status, 200);
  assert.equal(calls.length, 2);
  assert.equal(calls[0].redirect, 'manual');
  assert.equal(calls[1].url, 'https://feed.example.com/final');
});

test('fetchPublicHttps rejects a redirect chain that exceeds its configured limit', async () => {
  let calls = 0;
  await assert.rejects(fetchPublicHttps('https://feed.example.com/start', {
    maxRedirects: 1,
    fetchImpl: async () => {
      calls++;
      return { status: 302, headers: { get: () => '/again' } };
    }
  }), /terlalu banyak redirect/);
  assert.equal(calls, 2);
});
