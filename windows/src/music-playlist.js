const YOUTUBE_HOSTS = new Set(['youtube.com', 'www.youtube.com', 'music.youtube.com', 'm.youtube.com', 'youtu.be', 'www.youtu.be']);

function youtubeHost(hostname) {
  const host = String(hostname || '').toLowerCase();
  return YOUTUBE_HOSTS.has(host)
    || host.endsWith('.youtube.com')
    || host.endsWith('.youtu.be');
}

function isPlaylistUrl(value) {
  let url;
  try {
    url = new URL(String(value || ''));
  } catch {
    return false;
  }

  if (!['http:', 'https:'].includes(url.protocol) || !youtubeHost(url.hostname)) return false;

  const listId = String(url.searchParams.get('list') || '').trim();
  if (!listId) return false;

  // YouTube Mix/radio IDs are generated streams, not finite user playlists.
  if (/^RD[A-Z0-9_-]*$/i.test(listId)) return false;
  return true;
}

function validYoutubeUrl(value) {
  try {
    const url = new URL(String(value || ''));
    return ['http:', 'https:'].includes(url.protocol) && youtubeHost(url.hostname) ? url : null;
  } catch {
    return null;
  }
}

function entryUrl(entry) {
  const id = String(entry?.id || '').trim();
  if (/^[A-Za-z0-9_-]{6,}$/.test(id)) {
    return 'https://www.youtube.com/watch?v=' + encodeURIComponent(id);
  }

  for (const value of [entry?.webpage_url, entry?.original_url, entry?.url]) {
    const url = validYoutubeUrl(value);
    if (!url) continue;

    if (url.hostname.endsWith('youtu.be')) {
      const videoId = url.pathname.split('/').filter(Boolean)[0];
      if (videoId) return 'https://www.youtube.com/watch?v=' + encodeURIComponent(videoId);
    }

    const videoId = url.searchParams.get('v');
    if (videoId) return 'https://www.youtube.com/watch?v=' + encodeURIComponent(videoId);
    if (url.pathname.startsWith('/watch/')) {
      const videoIdFromPath = url.pathname.split('/').filter(Boolean).at(-1);
      if (videoIdFromPath) return 'https://www.youtube.com/watch?v=' + encodeURIComponent(videoIdFromPath);
    }
  }

  return null;
}

function playlistTracksFromMetadata(metadata, requester) {
  if (!Array.isArray(metadata?.entries)) return [];

  return metadata.entries.map(entry => {
    if (!entry || entry.availability === 'private' || entry.is_private) return null;

    const title = String(entry.track || entry.title || '').trim();
    if (!title || /^(private|deleted) video$/i.test(title)) return null;

    const url = entryUrl(entry);
    if (!url) return null;

    const durationValue = Number(entry.duration || 0);
    const duration = Number.isFinite(durationValue) && durationValue > 0 ? durationValue : 0;
    const thumbnails = Array.isArray(entry.thumbnails) ? entry.thumbnails : [];
    const thumbnail = entry.thumbnail || thumbnails.slice().reverse().find(item => item?.url)?.url || null;
    const yearSource = entry.release_date || entry.upload_date || '';
    const year = entry.release_year || (String(yearSource).match(/^\d{4}/)?.[0] || null);
    const bitrateValue = Number(entry.abr);

    return {
      url,
      title,
      duration,
      thumbnail,
      author: entry.artist || entry.creator || entry.uploader || entry.channel || 'Tidak diketahui',
      source: 'YouTube Playlist',
      album: entry.album || null,
      year,
      bitrate: Number.isFinite(bitrateValue) && bitrateValue > 0 ? Math.round(bitrateValue) : null,
      requester
    };
  }).filter(Boolean);
}

module.exports = {
  isPlaylistUrl,
  playlistTracksFromMetadata
};
