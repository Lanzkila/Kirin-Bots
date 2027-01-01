'use strict';

const YOUTUBE_HOSTS = new Set(['youtube.com', 'www.youtube.com', 'm.youtube.com']);
const TWITCH_HOSTS = new Set(['twitch.tv', 'www.twitch.tv', 'm.twitch.tv']);
const GITHUB_HOSTS = new Set(['github.com', 'www.github.com']);
const CHANNEL_ID_PATTERN = /UC[A-Za-z0-9_-]{22}/;

function parseHttpsUrl(value) {
  let url;
  try {
    url = new URL(String(value ?? '').trim());
  } catch {
    throw new Error('URL tidak sah. Masukkan pautan penuh source.');
  }
  if (url.protocol !== 'https:' || !url.hostname || url.username || url.password) {
    throw new Error('URL source mesti menggunakan HTTPS dan tidak boleh mengandungi username/password.');
  }
  const host = url.hostname.toLowerCase();
  if (host === 'localhost' || host.endsWith('.localhost') || host.endsWith('.local') || host.endsWith('.internal')) {
    throw new Error('URL source mesti menggunakan domain awam.');
  }
  url.hash = '';
  return url;
}

function extractYoutubeChannelId(html) {
  const text = String(html || '');
  const patterns = [
    /"channelId"\s*:\s*"(UC[A-Za-z0-9_-]{22})"/,
    /"externalId"\s*:\s*"(UC[A-Za-z0-9_-]{22})"/,
    /<meta[^>]*itemprop=["']channelId["'][^>]*content=["'](UC[A-Za-z0-9_-]{22})["']/i,
    /<meta[^>]*content=["'](UC[A-Za-z0-9_-]{22})["'][^>]*itemprop=["']channelId["']/i
  ];
  for (const pattern of patterns) {
    const match = text.match(pattern);
    if (match) return match[1];
  }
  return null;
}

async function resolveNotificationSource(sourceType, value, fetchImpl = globalThis.fetch) {
  const type = String(sourceType || '').toLowerCase();
  const url = parseHttpsUrl(value);
  const host = url.hostname.toLowerCase();
  const parts = url.pathname.split('/').filter(Boolean).map(decodeURIComponent);

  if (type === 'youtube') {
    if (!YOUTUBE_HOSTS.has(host)) throw new Error('Untuk source YouTube, masukkan URL channel YouTube.');
    let channelId = null;
    if (parts[0] === 'channel' && parts[1] && CHANNEL_ID_PATTERN.test(parts[1])) {
      channelId = parts[1];
    } else if (parts[0]?.startsWith('@') || ['c', 'user'].includes(parts[0])) {
      if (!parts[1] && parts[0] !== undefined && !parts[0].startsWith('@')) {
        throw new Error('URL channel YouTube tidak lengkap.');
      }
      const response = await fetchImpl(url.href, {
        headers: { 'user-agent': 'Mozilla/5.0 (compatible; KirinBot/1.0)', accept: 'text/html' },
        redirect: 'follow',
        signal: AbortSignal.timeout(12000)
      });
      if (!response.ok) throw new Error(`Gagal membaca channel YouTube (HTTP ${response.status}).`);
      const finalUrl = new URL(response.url || url.href);
      if (!YOUTUBE_HOSTS.has(finalUrl.hostname.toLowerCase())) throw new Error('Redirect URL YouTube tidak sah.');
      channelId = extractYoutubeChannelId(await response.text());
    } else {
      throw new Error('URL YouTube mesti pautan channel seperti /@nama atau /channel/UC....');
    }
    if (!channelId) throw new Error('Channel ID tidak dapat dikenal pasti daripada URL YouTube. Cuba pautan /channel/UC... secara terus.');
    return { type: 'youtube', source: channelId, url: url.href };
  }

  if (type === 'twitch') {
    if (!TWITCH_HOSTS.has(host)) throw new Error('Untuk source Twitch, masukkan URL channel Twitch.');
    const login = parts[0] || '';
    if (parts.length !== 1 || !/^[A-Za-z0-9_]{1,25}$/.test(login)) {
      throw new Error('URL Twitch mesti berupa pautan channel seperti https://www.twitch.tv/nama.');
    }
    return { type: 'twitch', source: login.toLowerCase(), url: url.href };
  }

  if (type === 'github') {
    if (!GITHUB_HOSTS.has(host)) throw new Error('Untuk source GitHub, masukkan URL repository GitHub.');
    if (parts.length < 2) throw new Error('URL GitHub mesti mengandungi owner dan nama repository.');
    const owner = parts[0];
    const repository = parts[1].replace(/\.git$/i, '');
    if (!/^[A-Za-z0-9_.-]{1,100}$/.test(owner) || !/^[A-Za-z0-9_.-]{1,100}$/.test(repository)) {
      throw new Error('URL repository GitHub tidak sah.');
    }
    return { type: 'github', source: `${owner}/${repository}`, url: url.href };
  }

  if (type === 'rss') {
    return { type: 'rss', source: url.href, url: url.href };
  }

  throw new Error('Source tidak disokong. Pilih YouTube, Twitch, GitHub atau RSS.');
}

function notificationChannelId(guild, feed) {
  // Prefer each feed's own destination; keep the guild value only for legacy feeds.
  return feed?.channelId || guild?.notifyChannelId || null;
}

module.exports = {
  resolveNotificationSource,
  extractYoutubeChannelId,
  notificationChannelId
};
