const fs = require('node:fs');
const path = require('node:path');

const file = path.join(__dirname, '..', '..', 'data', 'music.json');
let cache = null;

const DEFAULT_SETTINGS = {
  djMode: false,
  djRoleId: null,
  idleMinutes: 5,
  requestChannelId: null,
  twentyFourSeven: false,
  voteSkip: false,
  filter: 'off',
  playerColor: '#5865F2',
  playerColorMode: 'rgb',
  karaokeMode: false,
  equalizer: { bass: 0, mid: 0, treble: 0 }
};

function read() {
  if (cache) return cache;
  try { cache = JSON.parse(fs.readFileSync(file, 'utf8')); }
  catch { cache = { guilds: {}, users: {} }; }
  cache.guilds ||= {};
  cache.users ||= {};
  return cache;
}

function reload() {
  cache = null;
  return read();
}

function write() {
  fs.mkdirSync(path.dirname(file), { recursive: true });
  const temp = `${file}.tmp`;
  fs.writeFileSync(temp, JSON.stringify(read(), null, 2));
  fs.renameSync(temp, file);
}

function cleanTrack(track) {
  if (!track) return null;
  return {
    url: track.url,
    title: track.title,
    duration: Number(track.duration || 0),
    thumbnail: track.thumbnail || null,
    author: track.author || 'Tidak diketahui',
    source: track.source || 'Unknown',
    album: track.album || null,
    year: track.year || null,
    bitrate: track.bitrate || null,
    requester: track.requester || null
  };
}

function guild(guildId) {
  const root = read();
  const g = root.guilds[guildId] ||= {};
  const previousSettings = g.settings || {};
  g.settings = { ...DEFAULT_SETTINGS, ...(g.settings || {}) };
  // Warna HEX tersuai lama kekal; warna biru asal beralih kepada RGB.
  if (!previousSettings.playerColorMode && previousSettings.playerColor
      && String(previousSettings.playerColor).toUpperCase() !== DEFAULT_SETTINGS.playerColor) {
    g.settings.playerColorMode = 'static';
  }
  g.settings.equalizer = { bass: 0, mid: 0, treble: 0, ...(g.settings.equalizer || {}) };
  g.history ||= [];
  g.playlists ||= {};
  g.stats ||= { users: {}, tracks: {}, artists: {} };
  g.stats.users ||= {};
  g.stats.tracks ||= {};
  g.stats.artists ||= {};
  if (!Object.prototype.hasOwnProperty.call(g, 'session')) g.session = null;
  if (!Object.prototype.hasOwnProperty.call(g, 'lastSession')) g.lastSession = null;
  return g;
}

function user(userId) {
  const root = read();
  const u = root.users[userId] ||= {};
  u.favorites ||= [];
  return u;
}

function settings(guildId) {
  return guild(guildId).settings;
}

function updateSettings(guildId, patch) {
  const s = settings(guildId);
  Object.assign(s, patch);
  write();
  return s;
}

function addHistory(guildId, track) {
  const item = cleanTrack(track);
  if (!item?.url) return;
  const list = guild(guildId).history;
  list.push({ ...item, playedAt: Date.now(), requester: track.requester || null });
  if (list.length > 50) list.splice(0, list.length - 50);
  write();
}

function history(guildId) {
  return [...guild(guildId).history];
}

function favorites(userId) {
  return [...user(userId).favorites];
}

function toggleFavorite(userId, track) {
  const item = cleanTrack(track);
  if (!item?.url) return { added: false, item: null };
  const list = user(userId).favorites;
  const index = list.findIndex(x => x.url === item.url);
  if (index >= 0) {
    const [removed] = list.splice(index, 1);
    write();
    return { added: false, item: removed };
  }
  list.unshift({ ...item, savedAt: Date.now() });
  if (list.length > 100) list.length = 100;
  write();
  return { added: true, item };
}

function playlistBucket(guildId, userId) {
  const g = guild(guildId);
  return g.playlists[userId] ||= {};
}

function savePlaylist(guildId, userId, name, tracks) {
  const key = String(name || '').trim().toLowerCase();
  if (!key) throw new Error('Nama playlist tidak boleh kosong.');
  const clean = tracks.map(cleanTrack).filter(x => x?.url).slice(0, 100);
  if (!clean.length) throw new Error('Tiada lagu untuk disimpan.');
  playlistBucket(guildId, userId)[key] = {
    name: String(name).trim().slice(0, 50),
    savedAt: Date.now(),
    tracks: clean
  };
  write();
  return playlistBucket(guildId, userId)[key];
}

function getPlaylist(guildId, userId, name) {
  return playlistBucket(guildId, userId)[String(name || '').trim().toLowerCase()] || null;
}

function deletePlaylist(guildId, userId, name) {
  const bucket = playlistBucket(guildId, userId);
  const key = String(name || '').trim().toLowerCase();
  if (!bucket[key]) return false;
  delete bucket[key];
  write();
  return true;
}


function renamePlaylist(guildId, userId, oldName, newName) {
  const name = String(newName || '').trim();
  if (!name) throw new Error('Nama playlist tidak boleh kosong.');
  if (name.length > 50) throw new Error('Nama playlist maksimum 50 aksara.');

  const bucket = playlistBucket(guildId, userId);
  const oldKey = String(oldName || '').trim().toLowerCase();
  const newKey = name.toLowerCase();
  const existing = bucket[oldKey];
  if (!existing) throw new Error('Playlist itu tidak dijumpai.');
  if (newKey !== oldKey && bucket[newKey]) throw new Error('Nama playlist itu sudah digunakan.');

  const renamed = { ...existing, name };
  if (newKey !== oldKey) delete bucket[oldKey];
  bucket[newKey] = renamed;
  write();
  return renamed;
}

function listPlaylists(guildId, userId) {
  return Object.values(playlistBucket(guildId, userId)).sort((a, b) => (b.savedAt || 0) - (a.savedAt || 0));
}

function statUser(guildId, userId) {
  const g = guild(guildId);
  return g.stats.users[userId] ||= { requests: 0, played: 0, seconds: 0, tracks: {}, artists: {} };
}

function incrementMap(map, key, amount = 1) {
  if (!key) return;
  map[key] = Number(map[key] || 0) + amount;
}

function recordRequest(guildId, userId, track) {
  if (!userId || !track) return;
  const s = statUser(guildId, userId);
  s.requests += 1;
  incrementMap(s.tracks, track.title || track.url);
  incrementMap(s.artists, track.author || 'Unknown');
  write();
}

function recordRequests(guildId, userId, tracks) {
  const items = Array.isArray(tracks) ? tracks.filter(Boolean) : [];
  if (!userId || !items.length) return;

  const stats = statUser(guildId, userId);
  stats.requests += items.length;
  for (const track of items) {
    incrementMap(stats.tracks, track.title || track.url);
    incrementMap(stats.artists, track.author || 'Unknown');
  }
  write();
}

function recordPlayed(guildId, userId, track, seconds = 0) {
  if (!userId || !track) return;
  const g = guild(guildId);
  const s = statUser(guildId, userId);
  s.played += 1;
  s.seconds += Math.max(0, Math.round(Number(seconds || 0)));
  incrementMap(g.stats.tracks, track.title || track.url);
  incrementMap(g.stats.artists, track.author || 'Unknown');
  write();
}

function topEntry(map) {
  const entries = Object.entries(map || {}).sort((a, b) => b[1] - a[1]);
  return entries[0] || null;
}

function userStats(guildId, userId) {
  const s = statUser(guildId, userId);
  return {
    ...s,
    topTrack: topEntry(s.tracks),
    topArtist: topEntry(s.artists)
  };
}

function serverStats(guildId) {
  const g = guild(guildId);
  const topRequester = Object.entries(g.stats.users)
    .sort((a, b) => (b[1].requests || 0) - (a[1].requests || 0))[0] || null;
  return { topRequester, topTrack: topEntry(g.stats.tracks), topArtist: topEntry(g.stats.artists) };
}

function saveSession(guildId, session) {
  const g = guild(guildId);
  g.session = session ? JSON.parse(JSON.stringify(session)) : null;
  if (g.session) g.lastSession = JSON.parse(JSON.stringify(g.session));
  write();
}

function getSession(guildId) {
  const s = guild(guildId).session;
  return s ? JSON.parse(JSON.stringify(s)) : null;
}

function clearSession(guildId) {
  const g = guild(guildId);
  // Simpan sesi format lama juga apabila Stop ditekan selepas memasang patch.
  if (!g.lastSession && g.session) g.lastSession = JSON.parse(JSON.stringify(g.session));
  g.session = null;
  write();
}

function saveLastSession(guildId, session) {
  guild(guildId).lastSession = session ? JSON.parse(JSON.stringify(session)) : null;
  write();
}

function getLastSession(guildId) {
  const g = guild(guildId);
  const saved = g.lastSession || g.session;
  return saved ? JSON.parse(JSON.stringify(saved)) : null;
}

function sessions() {
  const out = [];
  for (const [guildId, g] of Object.entries(read().guilds)) {
    if (g?.session?.voiceChannelId && (g.session.current || g.session.queue?.length)) out.push([guildId, JSON.parse(JSON.stringify(g.session))]);
  }
  return out;
}

module.exports = {
  read,
  reload,
  write,
  cleanTrack,
  settings,
  updateSettings,
  addHistory,
  history,
  favorites,
  toggleFavorite,
  savePlaylist,
  getPlaylist,
  deletePlaylist,
  renamePlaylist,
  listPlaylists,
  recordRequest,
  recordRequests,
  recordPlayed,
  userStats,
  serverStats,
  saveSession,
  getSession,
  clearSession,
  saveLastSession,
  getLastSession,
  sessions
};
