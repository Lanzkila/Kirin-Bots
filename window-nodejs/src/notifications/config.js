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
  if (url.protocol !== 'https:' || !url.hostname || url.username || url.password || url.port) {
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

  if (type === 'bluesky') {
    if (host !== 'bsky.app') throw new Error('Untuk source Bluesky, masukkan link profil bsky.app.');
    const match = url.pathname.match(/^\/profile\/([A-Za-z0-9.-]{1,253})(?:\/rss)?\/?$/i);
    if (!match || !match[1].split('.').every(part => /^[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?$/.test(part))) {
      throw new Error('URL Bluesky mesti berupa profil seperti https://bsky.app/profile/nama.bsky.social.');
    }
    const handle = match[1].toLowerCase();
    return {
      type: 'bluesky',
      source: handle,
      url: 'https://bsky.app/profile/' + encodeURIComponent(handle) + '/rss'
    };
  }

  if (type === 'mastodon') {
    const match = url.pathname.match(/^\/@([A-Za-z0-9_.-]{1,64})(?:\.rss)?\/?$/i);
    if (!match) {
      throw new Error('URL Mastodon mesti berupa profil awam seperti https://mastodon.social/@nama.');
    }
    const username = match[1];
    return {
      type: 'mastodon',
      source: url.origin + '/@' + username,
      url: url.origin + '/@' + encodeURIComponent(username) + '.rss'
    };
  }

  if (type === 'medium') {
    const mediumHost = host === 'medium.com' || host === 'www.medium.com' || host.endsWith('.medium.com');
    const normalizedPath = url.pathname.replace(/\/+$/, '');
    let feedPath;
    if (normalizedPath === '/feed' || normalizedPath.startsWith('/feed/')) {
      feedPath = normalizedPath;
    } else if (host.endsWith('.medium.com') && mediumHost) {
      feedPath = '/feed';
    } else {
      const mediumParts = normalizedPath.split('/').filter(Boolean).map(decodeURIComponent);
      if (!mediumParts.length) {
        if (mediumHost && host !== 'medium.com' && host !== 'www.medium.com') feedPath = '/feed';
        else if (!mediumHost) feedPath = '/feed';
        else throw new Error('Masukkan profil atau publication Medium, bukan halaman utama medium.com.');
      } else if (mediumParts[0] === 'tag' && mediumParts[1]) {
        feedPath = '/feed/tag/' + encodeURIComponent(mediumParts[1]);
      } else if (mediumParts[0].startsWith('@')) {
        if (!/^@[A-Za-z0-9._-]{1,64}$/.test(mediumParts[0])) {
          throw new Error('Username profil Medium tidak sah.');
        }
        feedPath = '/feed/' + mediumParts[0];
      } else if (mediumParts[0] && mediumParts[0] !== 'p') {
        feedPath = '/feed/' + encodeURIComponent(mediumParts[0]);
        if (mediumParts[1] === 'tagged' && mediumParts[2]) {
          feedPath += '/tagged/' + encodeURIComponent(mediumParts[2]);
        }
      } else {
        throw new Error('URL Medium mesti berupa profil, publication atau topic.');
      }
    }
    const identity = mediumHost ? url.origin + normalizedPath : url.origin;
    return {
      type: 'medium',
      source: identity,
      url: new URL(feedPath, url.origin).href
    };
  }

  if (type === 'tumblr') {
    const normalizedPath = url.pathname.replace(/\/+$/, '');
    const isTumblrSubdomain = host.endsWith('.tumblr.com') && host !== 'www.tumblr.com';
    let feedPath;
    if (normalizedPath === '/rss' || normalizedPath.endsWith('/rss')) {
      feedPath = normalizedPath;
    } else if (normalizedPath === '' || normalizedPath === '/') {
      feedPath = '/rss';
    } else if (isTumblrSubdomain && normalizedPath.startsWith('/tagged/')) {
      feedPath = normalizedPath + '/rss';
    } else {
      throw new Error('URL Tumblr mesti berupa blog awam, contoh https://nama.tumblr.com.');
    }
    return {
      type: 'tumblr',
      source: url.origin + (normalizedPath === '/rss' ? '' : normalizedPath),
      url: new URL(feedPath, url.origin).href
    };
  }

  if (type === 'substack') {
    const isSubstackSubdomain = host.endsWith('.substack.com') && host !== 'substack.com';
    const normalizedPath = url.pathname.replace(/\/+$/, '');
    if (!isSubstackSubdomain && normalizedPath !== '/feed' && normalizedPath !== '') {
      throw new Error('URL Substack mesti berupa publication seperti https://nama.substack.com.');
    }
    return {
      type: 'substack',
      source: isSubstackSubdomain ? url.origin : url.origin,
      url: new URL('/feed', url.origin).href
    };
  }

  if (type === 'rss') {
    return { type: 'rss', source: url.href, url: url.href };
  }

  throw new Error('Source tidak disokong. Pilih YouTube, Twitch, GitHub, Bluesky, Mastodon, Medium, Tumblr, Substack atau RSS.');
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
