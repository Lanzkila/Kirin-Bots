'use strict';

function normalizeNotificationFeedUrl(value) {
  const input = String(value ?? '').trim();
  let url;
  try {
    url = new URL(input);
  } catch {
    throw new Error('URL feed tidak sah. Masukkan URL RSS/Atom yang lengkap.');
  }

  if (url.protocol !== 'https:' || !url.hostname || url.username || url.password) {
    throw new Error('URL feed mesti menggunakan HTTPS dan tidak boleh mengandungi username/password.');
  }

  const host = url.hostname.toLowerCase();
  if (host === 'localhost' || host.endsWith('.localhost') || host.endsWith('.local') || host.endsWith('.internal')) {
    throw new Error('URL feed mesti menggunakan domain awam, bukan host localhost atau rangkaian dalaman.');
  }

  url.hash = '';
  return url.href;
}

function notificationChannelId(guild, feed) {
  return guild?.notifyChannelId || feed?.channelId || null;
}

module.exports = { normalizeNotificationFeedUrl, notificationChannelId };
