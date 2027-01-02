'use strict';

function normalizeTikTokUsername(value) {
  const username = String(value || '').trim().replace(/^@/, '');
  if (!/^[A-Za-z0-9._]{2,24}$/.test(username)) {
    throw new Error('Nama pengguna TikTok tidak sah. Gunakan link profil awam seperti https://www.tiktok.com/@nama.');
  }
  return username;
}

function parseTikTokProfileUrl(url) {
  const host = url.hostname.toLowerCase().replace(/^www\./, '');
  if (host !== 'tiktok.com' && host !== 'm.tiktok.com') return null;
  if (url.protocol !== 'https:' || url.username || url.password || url.port) {
    throw new Error('Pautan profil TikTok mesti menggunakan HTTPS tanpa credentials atau port khusus.');
  }

  const match = url.pathname.match(/^\/@([A-Za-z0-9._]{2,24})\/?$/);
  if (!match) {
    throw new Error('Masukkan link profil TikTok seperti https://www.tiktok.com/@nama, bukan pautan video.');
  }

  const username = normalizeTikTokUsername(match[1]);
  return {
    type: 'tiktok',
    source: username,
    url: 'https://www.tiktok.com/@' + username
  };
}

module.exports = { normalizeTikTokUsername, parseTikTokProfileUrl };
