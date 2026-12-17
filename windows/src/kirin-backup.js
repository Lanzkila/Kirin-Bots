'use strict';

const fs = require('node:fs');
const path = require('node:path');
const crypto = require('node:crypto');

const DATA_DIR = path.join(__dirname, '..', 'data');
const STORE_IDS = Object.freeze(['bot', 'community', 'leveling', 'music', 'anime_watchlist']);
const BOT_SETTING_FIELDS = Object.freeze([
  'welcomeChannelId', 'leaveChannelId', 'logChannelId',
  'errorLogChannelId', 'autoRoleId'
]);
const MUSIC_SETTING_FIELDS = Object.freeze([
  'djMode', 'djRoleId', 'idleMinutes', 'requestChannelId',
  'twentyFourSeven', 'voteSkip', 'filter', 'playerColor',
  'playerColorMode', 'karaokeMode', 'bass', 'mid', 'treble',
  'volume', 'prefix', 'equalizer'
]);
const TRACK_FIELDS = Object.freeze([
  'id', 'url', 'title', 'duration', 'thumbnail', 'author', 'source',
  'album', 'year', 'bitrate', 'requesterId', 'requestId', 'playedAt', 'savedAt', 'requestId', 'playedAt', 'savedAt'
]);
const WATCH_FIELDS = Object.freeze([
  'id', 'title', 'url', 'status', 'averageScore', 'savedAt', 'updatedAt'
]);
const COMMUNITY_SETTING_FIELDS = Object.freeze(['suggestionChannelId', 'ticketCategoryId']);

function loadCore() {
  const candidates = [
    path.resolve(__dirname, '../../backup/src'),
    path.resolve(__dirname, '../backup/src')
  ];
  for (const candidate of candidates) {
    try {
      return require(candidate);
    } catch (error) {
      if (error?.code !== 'MODULE_NOT_FOUND') throw error;
    }
  }
  throw new Error('KirinBackup core tidak dijumpai. Pastikan folder backup/ disertakan dalam runtime.');
}

const {
  createKirinBackup,
  readKirinBackup,
  createStoreRegistry,
} = loadCore();

const registry = createStoreRegistry([
  {
    storeId: 'bot', schemaVersion: 1, scope: 'guild', required: true,
    portableFields: ['guilds.settings', 'guilds.warnings'],
    excludedFields: ['tokens', 'credentials', 'runtime', 'cache'],
    adapters: { android: 'BotDataStore', windows: 'settings.json + warnings.json' }
  },
  {
    storeId: 'community', schemaVersion: 1, scope: 'guild', required: true,
    portableFields: ['guilds.settings', 'guilds.suggestions', 'guilds.tickets', 'guilds.cases', 'guilds.roleMenus'],
    excludedFields: ['temporaryRoles', 'pendingDeletes', 'activeChannels', 'runtime'],
    adapters: { android: 'CommunityDataStore + BotDataStore', windows: 'features.json' }
  },
  {
    storeId: 'leveling', schemaVersion: 1, scope: 'guild', required: true,
    portableFields: ['guilds.users.xp', 'guilds.users.chatXp', 'guilds.users.voiceXp', 'guilds.users.lastChatAt', 'guilds.rewardRoles', 'guilds.stats', 'guilds.reminders'],
    excludedFields: ['voiceSessions', 'activeVoice', 'runtime'],
    adapters: { android: 'LevelingDataStore', windows: 'advanced.json' }
  },
  {
    storeId: 'music', schemaVersion: 1, scope: 'mixed', required: false,
    portableFields: ['guilds.settings', 'guilds.history', 'guilds.playlists', 'guilds.stats', 'users.favorites'],
    excludedFields: ['session', 'lastSession', 'voiceConnection', 'queueRuntime', 'credentials'],
    adapters: { android: 'MusicDataStore', windows: 'music.json' }
  },
  {
    storeId: 'anime_watchlist', schemaVersion: 1, scope: 'global', required: false,
    portableFields: ['users.watchlist'],
    excludedFields: ['tokens', 'credentials', 'cache'],
    adapters: { android: 'AnimeWatchlistDataStore', windows: 'features.json users.watchlist' }
  }
]);

function isRecord(value) {
  return value !== null && typeof value === 'object' && !Array.isArray(value);
}

function object(value) {
  return isRecord(value) ? value : {};
}

function pick(value, keys) {
  const source = object(value);
  const result = {};
  for (const key of keys) {
    if (Object.prototype.hasOwnProperty.call(source, key)) {
      const item = source[key];
      if (item !== undefined) result[key] = structuredClone(item);
    }
  }
  return result;
}

function pickArray(value, mapper, max = 5000) {
  if (!Array.isArray(value)) return [];
  return value.slice(0, max).map(mapper).filter(item => item !== null);
}

function readJson(dataDir, name) {
  const file = path.join(dataDir, name);
  if (!fs.existsSync(file)) return {};
  const stat = fs.statSync(file);
  if (!stat.isFile() || stat.size > 32 * 1024 * 1024) {
    throw new Error('Fail stor terlalu besar atau bukan fail biasa: ' + name);
  }
  try {
    return object(JSON.parse(fs.readFileSync(file, 'utf8')));
  } catch (error) {
    throw new Error('Data stor rosak; backup dibatalkan untuk mengelakkan data senyap tertinggal (' + name + '): ' + error.message);
  }
}

function cleanWarnings(value) {
  const result = {};
  for (const [userId, warnings] of Object.entries(object(value))) {
    if (!/^\d{17,20}$/.test(userId)) continue;
    result[userId] = pickArray(warnings, item => {
      if (!isRecord(item)) return null;
      return {
        reason: String(item.reason || '').slice(0, 500),
        moderatorId: String(item.moderatorId || '').slice(0, 32),
        at: Number.isFinite(Number(item.at)) ? Number(item.at) : 0
      };
    }, 1000);
  }
  return result;
}

function cleanTrack(track) {
  if (!isRecord(track)) return null;
  const url = typeof track.url === 'string' ? track.url : '';
  if (!/^https?:\/\//i.test(url) || !String(track.title || '').trim()) return null;
  const result = pick(track, TRACK_FIELDS);
  result.url = url.slice(0, 2048);
  result.title = String(track.title).slice(0, 300);
  result.duration = Number(track.duration ?? track.durationSeconds ?? 0);
  if (!Number.isFinite(result.duration) || result.duration < 0) result.duration = 0;
  result.author = String(track.author || 'Unknown').slice(0, 200);
  result.source = String(track.source || 'Unknown').slice(0, 80);
  result.requesterId = String(track.requesterId || track.requester || '').slice(0, 32);
  for (const key of ['thumbnail', 'album', 'year']) {
    if (result[key] !== undefined && result[key] !== null) result[key] = String(result[key]).slice(0, 2048);
  }
  if (result.bitrate !== undefined) {
    const bitrate = Number(result.bitrate);
    result.bitrate = Number.isFinite(bitrate) && bitrate > 0 ? Math.min(1000000, bitrate) : null;
  }
  return result;
}

function cleanTrackArray(value, max = 100) {
  return pickArray(value, cleanTrack, max);
}

function toWindowsTrack(value) {
  const item = cleanTrack(value);
  if (!item) return null;
  const { requesterId, id, ...portable } = item;
  return { ...portable, requester: requesterId || null };
}

function toWindowsTracks(value, max = 100) {
  return pickArray(value, toWindowsTrack, max);
}

function cleanStats(value) {
  const source = object(value);
  const result = {};
  for (const key of ['tracks', 'artists']) {
    const map = object(source[key]);
    const clean = {};
    for (const [id, raw] of Object.entries(map)) {
      const count = Number(raw);
      if (Number.isFinite(count) && count >= 0) clean[String(id).slice(0, 300)] = Math.min(Number.MAX_SAFE_INTEGER, count);
    }
    if (Object.keys(clean).length) result[key] = clean;
  }
  const users = {};
  for (const [userId, raw] of Object.entries(object(source.users))) {
    if (!/^\d{17,20}$/.test(userId)) continue;
    const user = object(raw);
    const counts = bucket => {
      const output = {};
      for (const [key, value] of Object.entries(object(bucket))) {
        const count = Number(value);
        if (Number.isFinite(count) && count >= 0) output[String(key).slice(0, 300)] = count;
      }
      return output;
    };
    users[userId] = {
      requests: Math.max(0, Number(user.requests) || 0),
      played: Math.max(0, Number(user.played) || 0),
      seconds: Math.max(0, Number(user.seconds) || 0),
      tracks: counts(user.tracks),
      artists: counts(user.artists)
    };
  }
  if (Object.keys(users).length) result.users = users;
  return result;
}

function cleanMusicSettings(value) {
  const result = pick(value, MUSIC_SETTING_FIELDS);
  if (result.equalizer !== undefined) {
    result.equalizer = pick(result.equalizer, ['bass', 'mid', 'treble']);
  }
  return result;
}

function cleanMusicStore(native) {
  const source = object(native);
  const guilds = {};
  for (const [guildId, raw] of Object.entries(object(source.guilds))) {
    if (!/^\d{17,20}$/.test(guildId)) continue;
    const item = object(raw);
    const data = {};
    if (isRecord(item.settings)) data.settings = cleanMusicSettings(item.settings);
    data.history = cleanTrackArray(item.history, 500);
    const rawPlaylists = object(item.playlists);
    const playlistUsers = object(rawPlaylists.users ?? rawPlaylists);
    const rawPlaylists = object(item.playlists);
    const playlistUsers = object(rawPlaylists.users ?? rawPlaylists);
    data.playlists = {};
    for (const [userId, rawBucket] of Object.entries(playlistUsers)) {
      if (!/^\d{17,20}$/.test(userId)) continue;
      const bucket = {};
      for (const [key, rawPlaylist] of Object.entries(object(rawBucket))) {
        const playlist = object(rawPlaylist);
        const tracks = cleanTrackArray(playlist.tracks, 100);
        if (!tracks.length) continue;
        bucket[String(key).slice(0, 80)] = {
          name: String(playlist.name || key).slice(0, 80),
          savedAt: Number(playlist.savedAt) || 0,
          tracks
        };
      }
      if (Object.keys(bucket).length) data.playlists[userId] = bucket;
    }
    data.stats = cleanStats(item.stats);
    guilds[guildId] = data;
  }

  const users = {};
  for (const [userId, raw] of Object.entries(object(source.users))) {
    if (!/^\d{17,20}$/.test(userId)) continue;
    const favorites = cleanTrackArray(object(raw).favorites, 100);
    users[userId] = { favorites };
  }
  return { guilds, users };
}

function cleanCommunityStore(native, botNative) {
  const source = object(native);
  const botGuilds = object(object(botNative).guilds);
  const guilds = {};
  for (const guildId of new Set([...Object.keys(object(source.guilds)), ...Object.keys(botGuilds)])) {
    if (!/^\d{17,20}$/.test(guildId)) continue;
    const raw = object(object(source.guilds)[guildId]);
    const bot = object(botGuilds[guildId]);
    const settings = {};
    const featureSettings = object(raw.settings ?? raw.communitySettings);
    for (const key of COMMUNITY_SETTING_FIELDS) {
      const value = featureSettings[key] ?? raw[key];
      if (value !== undefined && value !== null) settings[key] = value;
    }
    settings.automod = pick(featureSettings.automod ?? raw.automod, ['spam', 'duplicates', 'mentions', 'invites', 'caps']);

    const suggestionsSource = object(raw.suggestions);
    const suggestions = {
      counter: Math.max(0, Number(suggestionsSource.counter) || 0),
      items: {}
    };
    for (const [id, rawItem] of Object.entries(object(suggestionsSource.items))) {
      const item = object(rawItem);
      suggestions.items[id] = {
        ...pick(item, [
          'id', 'status', 'createdAt', 'updatedAt',
          'authorId', 'authorTag', 'text', 'channelId', 'messageId'
        ]),
        up: Array.isArray(item.up) ? item.up.filter(value => typeof value === 'string') :
          Array.isArray(item.upVotes) ? item.upVotes.filter(value => typeof value === 'string') : [],
        down: Array.isArray(item.down) ? item.down.filter(value => typeof value === 'string') :
          Array.isArray(item.downVotes) ? item.downVotes.filter(value => typeof value === 'string') : []
      };
    }

    const ticketsSource = object(raw.tickets);
    const tickets = {
      counter: Math.max(0, Number(ticketsSource.counter) || 0),
      channels: {},
      users: {}
    };
    for (const [channelId, rawItem] of Object.entries(object(ticketsSource.channels))) {
      const ticket = object(rawItem);
      tickets.channels[channelId] = {
        ...pick(ticket, ['id', 'channelId', 'openedAt', 'status']),
        userId: String(ticket.userId || ticket.uid || '').slice(0, 32)
      };
    }
    for (const [userId, channelId] of Object.entries(object(ticketsSource.users))) {
      if (typeof channelId === 'string') tickets.users[userId] = channelId;
    }

    const casesSource = object(raw.cases);
    const cases = {
      counter: Math.max(0, Number(casesSource.counter) || 0),
      items: {}
    };
    for (const [id, rawItem] of Object.entries(object(casesSource.items))) {
      cases.items[id] = pick(rawItem, ['id', 'type', 'targetId', 'moderatorId', 'reason', 'at', 'minutes']);
    }

    const roleMenusSource = object(raw.roleMenus);
    const roleMenus = {};
    for (const [messageId, rawMenu] of Object.entries(roleMenusSource)) {
      const menu = object(rawMenu);
      const roles = Array.isArray(menu.roles) ? menu.roles : Array.isArray(rawMenu) ? rawMenu : [];
      roleMenus[messageId] = {
        roles: roles.filter(value => typeof value === 'string' && /^\d{17,20}$/.test(value)).slice(0, 5),
        createdAt: Number(menu.createdAt) || 0
      };
    }
    const botRoleMenus = object(bot.roleMenus);
    for (const [messageId, rawRoles] of Object.entries(botRoleMenus)) {
      if (roleMenus[messageId]) continue;
      const roles = Array.isArray(rawRoles) ? rawRoles : [];
      roleMenus[messageId] = {
        roles: roles.filter(value => typeof value === 'string' && /^\d{17,20}$/.test(value)).slice(0, 5),
        createdAt: 0
      };
    }

    guilds[guildId] = { settings, suggestions, tickets, cases, roleMenus };
  }
  return { guilds };
}

function cleanLevelingStore(native, levelingReminders = []) {
  const source = object(native);
  const guilds = {};
  const guildIds = new Set([...Object.keys(object(source.guilds)), ...levelingReminders.map(item => item.guildId)]);
  for (const guildId of guildIds) {
    if (!/^\d{17,20}$/.test(guildId)) continue;
    const item = object(object(source.guilds)[guildId]);
    const users = {};
    for (const [userId, rawUser] of Object.entries(object(item.users))) {
      if (!/^\d{17,20}$/.test(userId)) continue;
      const user = object(rawUser);
      users[userId] = {
        xp: Math.max(0, Number(user.xp) || 0),
        chatXp: Math.max(0, Number(user.chatXp) || 0),
        voiceXp: Math.max(0, Number(user.voiceXp) || 0),
        lastChatAt: Math.max(0, Number(user.lastChatAt ?? user.lastChat) || 0)
      };
    }
    const stats = pick(item.stats, ['messages', 'voiceMinutes']);
    guilds[guildId] = {
      users,
      rewardRoles: pickArray(item.rewardRoles, role => pick(role, ['level', 'roleId', 'roleName']), 500),
      stats: {
        messages: Math.max(0, Number(stats.messages) || 0),
        voiceMinutes: Math.max(0, Number(stats.voiceMinutes) || 0)
      },
      reminders: levelingReminders.filter(reminder => reminder.guildId === guildId).map(reminder => ({
        userId: reminder.userId,
        channelId: reminder.channelId,
        text: reminder.text,
        dueAt: reminder.dueAt
      }))
    };
  }
  return { guilds };
}

function cleanWatchlistStore(native) {
  const source = object(native);
  const users = {};
  for (const [userId, rawUser] of Object.entries(object(source.users))) {
    if (!/^\d{17,20}$/.test(userId)) continue;
    const rawList = Array.isArray(rawUser) ? rawUser : object(rawUser).watchlist;
    const items = Array.isArray(rawList) ? rawList : Object.values(object(rawList));
    users[userId] = pickArray(items, raw => {
      const item = pick(raw, WATCH_FIELDS);
      const id = Number(item.id);
      if (!Number.isSafeInteger(id) || id <= 0) return null;
      item.id = id;
      item.title = String(item.title || '').slice(0, 200);
      item.url = String(item.url || '').slice(0, 2048);
      item.status = String(item.status || 'PLANNING').slice(0, 20);
      item.averageScore = Math.max(0, Math.min(100, Number(item.averageScore) || 0));
      item.savedAt = Math.max(0, Number(item.savedAt) || 0);
      item.updatedAt = Math.max(0, Number(item.updatedAt) || 0);
      return item;
    }, 500);
  }
  return { users };
}

function collectStores(dataDir = DATA_DIR) {
  const settings = readJson(dataDir, 'settings.json');
  const warnings = readJson(dataDir, 'warnings.json');
  const feature = readJson(dataDir, 'features.json');
  const advanced = readJson(dataDir, 'advanced.json');
  const music = readJson(dataDir, 'music.json');
  const levelingReminders = pickArray(advanced.reminders, item => {
    if (!isRecord(item) || !/^\d{17,20}$/.test(String(item.guildId || '')) ||
        !/^\d{17,20}$/.test(String(item.userId || '')) ||
        !/^\d{17,20}$/.test(String(item.channelId || ''))) return null;
    return {
      guildId: String(item.guildId),
      userId: String(item.userId),
      channelId: String(item.channelId),
      text: String(item.text || '').slice(0, 1000),
      dueAt: Math.max(0, Number(item.at ?? item.dueAt) || 0)
    };
  }, 10000);
  const botGuildIds = new Set([...Object.keys(settings), ...Object.keys(warnings)]);
  const botGuilds = {};
  for (const guildId of botGuildIds) {
    if (!/^\d{17,20}$/.test(guildId)) continue;
    botGuilds[guildId] = {
      settings: pick(settings[guildId], BOT_SETTING_FIELDS),
      warnings: cleanWarnings(warnings[guildId])
    };
  }

  return [
    { storeId: 'bot', schemaVersion: 1, required: true, data: { guilds: botGuilds } },
    { storeId: 'community', schemaVersion: 1, required: true, data: cleanCommunityStore(feature, {}) },
    { storeId: 'leveling', schemaVersion: 1, required: true, data: cleanLevelingStore(advanced, levelingReminders) },
    { storeId: 'music', schemaVersion: 1, required: false, data: cleanMusicStore(music) },
    { storeId: 'anime_watchlist', schemaVersion: 1, required: false, data: cleanWatchlistStore(feature) }
  ];
}

function createBackup(options = {}) {
  const dataDir = options.dataDir || DATA_DIR;
  const stores = collectStores(dataDir);
  const buffer = createKirinBackup({
    sourcePlatform: 'windows',
    scope: { type: 'full', guildId: null },
    appName: 'Kirin Bots',
    appVersion: options.appVersion || require('../package.json').version,
    stores,
    registry,
    readme: 'KirinBots.KirinBackup v1. Portable backup for Android and Windows. Credentials, tokens, active voice/music sessions, caches and runtime queues are excluded.'
  });
  const stamp = (options.now ? new Date(options.now) : new Date()).toISOString().replace(/[:.]/g, '-');
  return {
    buffer,
    name: 'KirinBots-' + stamp + '.kbu',
    files: stores.length,
    bytes: buffer.length,
    stores: stores.map(item => item.storeId)
  };
}

function inspectBackup(buffer) {
  const result = readKirinBackup(buffer, { supportedStoreIds: STORE_IDS });
  return {
    format: result.manifest.format,
    formatVersion: result.manifest.formatVersion,
    sourcePlatform: result.manifest.sourcePlatform,
    scope: result.manifest.scope,
    createdAtUtc: result.manifest.createdAtUtc,
    appVersion: result.manifest.app.version,
    stores: result.stores.map(store => ({
      storeId: store.storeId,
      schemaVersion: store.schemaVersion,
      required: store.required,
      entries: store.data && isRecord(store.data.guilds)
        ? Object.keys(store.data.guilds).length
        : store.data && isRecord(store.data.users)
          ? Object.keys(store.data.users).length
          : 0
    })),
    skippedStores: result.skippedStores
  };
}

function mergeObject(target, incoming) {
  const output = { ...object(target) };
  for (const [key, value] of Object.entries(object(incoming))) output[key] = structuredClone(value);
  return output;
}

function removeKeys(target, keys) {
  const output = { ...object(target) };
  for (const key of keys) delete output[key];
  return output;
}

function applyBotStore(settingsRoot, warningsRoot, data) {
  const guilds = object(data.guilds);
  const nextSettings = { ...object(settingsRoot) };
  const nextWarnings = {};
  for (const [guildId, rawGuild] of Object.entries(guilds)) {
    const source = object(rawGuild);
    const currentSettings = object(nextSettings[guildId]);
    const cleanSettings = removeKeys(currentSettings, BOT_SETTING_FIELDS);
    nextSettings[guildId] = mergeObject(cleanSettings, pick(source.settings, BOT_SETTING_FIELDS));
    nextWarnings[guildId] = cleanWarnings(source.warnings);
  }
  for (const guildId of Object.keys(nextSettings)) {
    if (!guilds[guildId]) nextSettings[guildId] = removeKeys(nextSettings[guildId], BOT_SETTING_FIELDS);
  }
  return [nextSettings, nextWarnings];
}

function applyCommunityStore(featureRoot, data) {
  const next = structuredClone(object(featureRoot));
  next.guilds = { ...object(next.guilds) };
  for (const [guildId, existing] of Object.entries(next.guilds)) {
    const guild = { ...object(existing) };
    guild.settings = removeKeys(guild.settings, COMMUNITY_SETTING_FIELDS.concat(['automod']));
    for (const key of ['suggestions', 'tickets', 'cases', 'roleMenus']) delete guild[key];
    next.guilds[guildId] = guild;
  }
  for (const [guildId, raw] of Object.entries(object(data.guilds))) {
    const source = object(raw);
    const current = { ...object(next.guilds[guildId]) };
    const settings = { ...object(current.settings) };
    for (const key of COMMUNITY_SETTING_FIELDS) {
      if (Object.prototype.hasOwnProperty.call(object(source.settings), key)) settings[key] = source.settings[key];
    }
    settings.automod = pick(source.settings?.automod, ['spam', 'duplicates', 'mentions', 'invites', 'caps']);
    current.settings = settings;
    const incomingSuggestions = object(source.suggestions);
    const suggestions = { counter: Math.max(0, Number(incomingSuggestions.counter) || 0), items: {} };
    for (const [id, rawItem] of Object.entries(object(incomingSuggestions.items))) {
      const item = object(rawItem);
      suggestions.items[id] = {
        ...pick(item, ['id', 'status', 'createdAt', 'updatedAt', 'authorId', 'authorTag', 'text', 'channelId', 'messageId']),
        up: Array.isArray(item.up) ? item.up.filter(value => typeof value === 'string') : [],
        down: Array.isArray(item.down) ? item.down.filter(value => typeof value === 'string') : []
      };
    }
    const incomingTickets = object(source.tickets);
    const tickets = { counter: Math.max(0, Number(incomingTickets.counter) || 0), channels: {}, users: {} };
    for (const [channelId, rawTicket] of Object.entries(object(incomingTickets.channels))) {
      const ticket = object(rawTicket);
      tickets.channels[channelId] = {
        ...pick(ticket, ['id', 'channelId', 'openedAt', 'status']),
        uid: String(ticket.userId || ticket.uid || '').slice(0, 32)
      };
    }
    for (const [userId, channelId] of Object.entries(object(incomingTickets.users))) {
      if (typeof channelId === 'string') tickets.users[userId] = channelId;
    }
    current.suggestions = suggestions;
    current.tickets = tickets;
    current.cases = structuredClone(object(source.cases));
    current.roleMenus = structuredClone(object(source.roleMenus));
    next.guilds[guildId] = current;
  }
  return next;
}

function applyLevelingStore(advancedRoot, data) {
  const next = structuredClone(object(advancedRoot));
  next.guilds = { ...object(next.guilds) };

  // Full restore replaces exported leveling fields while keeping unrelated local modules.
  const restoredGuildIds = new Set(Object.keys(object(data.guilds)));
  next.reminders = pickArray(next.reminders, reminder => {
    if (!restoredGuildIds.has(String(object(reminder).guildId || ''))) return reminder;
    return null;
  }, 10000);
  for (const [guildId, raw] of Object.entries(next.guilds)) {
    const current = { ...object(raw) };
    const users = { ...object(current.users) };
    for (const [userId, user] of Object.entries(users)) {
      users[userId] = removeKeys(user, ['xp', 'chatXp', 'voiceXp', 'lastChat', 'lastChatAt']);
    }
    current.users = users;
    current.stats = mergeObject(current.stats, { messages: 0, voiceMinutes: 0 });
    delete current.rewardRoles;
    next.guilds[guildId] = current;
  }

  for (const [guildId, raw] of Object.entries(object(data.guilds))) {
    const source = object(raw);
    const current = { ...object(next.guilds[guildId]) };
    const currentUsers = { ...object(current.users) };
    for (const [userId, rawUser] of Object.entries(object(source.users))) {
      if (!/^\d{17,20}$/.test(userId)) continue;
      currentUsers[userId] = mergeObject(currentUsers[userId], {
        xp: Math.max(0, Number(rawUser?.xp) || 0),
        chatXp: Math.max(0, Number(rawUser?.chatXp) || 0),
        voiceXp: Math.max(0, Number(rawUser?.voiceXp) || 0),
        lastChat: Math.max(0, Number(rawUser?.lastChatAt ?? rawUser?.lastChat) || 0)
      });
    }
    current.users = currentUsers;
    current.stats = mergeObject(current.stats, pick(source.stats, ['messages', 'voiceMinutes']));
    if (Array.isArray(source.rewardRoles)) current.rewardRoles = structuredClone(source.rewardRoles);
    for (const reminder of pickArray(source.reminders, item => {
      if (!isRecord(item) || !/^\d{17,20}$/.test(String(item.userId || '')) ||
          !/^\d{17,20}$/.test(String(item.channelId || ''))) return null;
      return {
        guildId,
        channelId: String(item.channelId),
        userId: String(item.userId),
        text: String(item.text || '').slice(0, 1000),
        at: Math.max(0, Number(item.dueAt ?? item.at) || 0)
      };
    }, 10000)) next.reminders.push(reminder);
    next.guilds[guildId] = current;
  }
  return next;
}
function applyMusicStore(musicRoot, data) {
  const next = structuredClone(object(musicRoot));
  next.guilds = { ...object(next.guilds) };
  next.users = { ...object(next.users) };

  // Replace portable preferences and library data, but retain active runtime sessions.
  for (const [guildId, raw] of Object.entries(next.guilds)) {
    const current = { ...object(raw) };
    current.settings = removeKeys(current.settings, MUSIC_SETTING_FIELDS);
    delete current.history;
    delete current.playlists;
    delete current.stats;
    next.guilds[guildId] = current;
  }
  for (const [userId, raw] of Object.entries(next.users)) {
    next.users[userId] = removeKeys(raw, ['favorites']);
  }

  for (const [guildId, raw] of Object.entries(object(data.guilds))) {
    const source = object(raw);
    const current = { ...object(next.guilds[guildId]) };
    current.settings = mergeObject(current.settings, cleanMusicSettings(source.settings));
    current.history = toWindowsTracks(source.history, 500);
    current.playlists = {};
    for (const [userId, rawBucket] of Object.entries(object(source.playlists))) {
      const bucket = {};
      for (const [key, rawPlaylist] of Object.entries(object(rawBucket))) {
        const playlist = object(rawPlaylist);
        const tracks = toWindowsTracks(playlist.tracks, 100);
        if (tracks.length) bucket[key] = {
          name: String(playlist.name || key).slice(0, 80),
          savedAt: Number(playlist.savedAt) || 0,
          tracks
        };
      }
      if (Object.keys(bucket).length) current.playlists[userId] = bucket;
    }
    current.stats = cleanStats(source.stats);
    // Active session and lastSession are deliberately preserved as runtime state.
    next.guilds[guildId] = current;
  }
  for (const [userId, raw] of Object.entries(object(data.users))) {
    const current = { ...object(next.users[userId]) };
    current.favorites = toWindowsTracks(object(raw).favorites, 100);
    next.users[userId] = current;
  }
  return next;
}
function applyWatchlistStore(featureRoot, data) {
  const next = structuredClone(object(featureRoot));
  next.users = { ...object(next.users) };
  for (const [userId, existing] of Object.entries(next.users)) {
    next.users[userId] = removeKeys(existing, ['watchlist']);
  }
  for (const [userId, raw] of Object.entries(object(data.users))) {
    const current = { ...object(next.users[userId]) };
    const watchlist = {};
    for (const item of pickArray(raw, value => pick(value, WATCH_FIELDS), 500)) {
      const id = Number(item.id);
      if (Number.isSafeInteger(id) && id > 0) watchlist[String(id)] = item;
    }
    current.watchlist = watchlist;
    next.users[userId] = current;
  }
  return next;
}

function atomicWrite(file, buffer) {
  fs.mkdirSync(path.dirname(file), { recursive: true });
  const temp = file + '.tmp-' + process.pid + '-' + crypto.randomBytes(6).toString('hex');
  let descriptor = null;
  try {
    descriptor = fs.openSync(temp, 'wx', 0o600);
    fs.writeFileSync(descriptor, buffer);
    fs.fsyncSync(descriptor);
    fs.closeSync(descriptor);
    descriptor = null;
    fs.renameSync(temp, file);
  } catch (error) {
    if (descriptor !== null) {
      try { fs.closeSync(descriptor); } catch {}
    }
    try { fs.unlinkSync(temp); } catch {}
    throw error;
  }
}

function restoreBackup(buffer, options = {}) {
  const dataDir = path.resolve(options.dataDir || DATA_DIR);
  if (options.requireStopped !== false) {
    const { isRuntimeActive } = require('./runtime-lock');
    if (isRuntimeActive(dataDir)) {
      throw new Error('Hentikan Windows bot dahulu sebelum restore KirinBackup.');
    }
  }
  const parsed = readKirinBackup(buffer, { supportedStoreIds: STORE_IDS });
  if (parsed.manifest.scope.type !== 'full') throw new Error('Windows adapter hanya menyokong backup full pada masa ini.');

  const stores = new Map(parsed.stores.map(store => [store.storeId, store.data]));
  const plan = new Map();
  const read = name => readJson(dataDir, name);
  if (stores.has('bot')) {
    const [settings, warnings] = applyBotStore(read('settings.json'), read('warnings.json'), stores.get('bot'));
    plan.set('settings.json', Buffer.from(JSON.stringify(settings, null, 2) + '\n'));
    plan.set('warnings.json', Buffer.from(JSON.stringify(warnings, null, 2) + '\n'));
  }
  if (stores.has('community') || stores.has('anime_watchlist')) {
    let features = read('features.json');
    if (stores.has('community')) features = applyCommunityStore(features, stores.get('community'));
    if (stores.has('anime_watchlist')) features = applyWatchlistStore(features, stores.get('anime_watchlist'));
    plan.set('features.json', Buffer.from(JSON.stringify(features, null, 2) + '\n'));
  }
  if (stores.has('leveling')) {
    plan.set('advanced.json', Buffer.from(JSON.stringify(applyLevelingStore(read('advanced.json'), stores.get('leveling')), null, 2) + '\n'));
  }
  if (stores.has('music')) {
    plan.set('music.json', Buffer.from(JSON.stringify(applyMusicStore(read('music.json'), stores.get('music')), null, 2) + '\n'));
  }
  if (!plan.size) throw new Error('Arkib tidak mengandungi stor yang boleh dipulihkan.');

  const stamp = new Date().toISOString().replace(/[:.]/g, '-');
  const snapshotDir = path.join(path.dirname(dataDir), 'kirin-backup-snapshots', 'pre-restore-' + stamp);
  fs.mkdirSync(snapshotDir, { recursive: true });
  const before = new Map();
  for (const name of plan.keys()) {
    const file = path.join(dataDir, name);
    const exists = fs.existsSync(file);
    const bytes = exists ? fs.readFileSync(file) : null;
    before.set(name, { exists, bytes });
    if (exists) fs.writeFileSync(path.join(snapshotDir, name), bytes, { mode: 0o600 });
  }

  const applied = [];
  try {
    for (const [name, bytes] of plan) {
      atomicWrite(path.join(dataDir, name), bytes);
      applied.push(name);
    }
  } catch (error) {
    const rollbackErrors = [];
    for (const name of applied.reverse()) {
      const previous = before.get(name);
      try {
        if (previous.exists) atomicWrite(path.join(dataDir, name), previous.bytes);
        else fs.rmSync(path.join(dataDir, name), { force: true });
      } catch (rollbackError) {
        rollbackErrors.push(name + ': ' + rollbackError.message);
      }
    }
    const detail = rollbackErrors.length
      ? ' Rollback tidak lengkap: ' + rollbackErrors.join('; ') + '. Snapshot: ' + snapshotDir
      : ' Perubahan dipulihkan; snapshot asal disimpan di ' + snapshotDir;
    throw new Error('Restore gagal: ' + error.message + '.' + detail);
  }

  return {
    restored: [...stores.keys()],
    files: [...plan.keys()],
    safetySnapshot: snapshotDir
  };
}

function writeBackup(targetPath, options = {}) {
  if (typeof targetPath !== 'string' || !targetPath.trim() || !path.isAbsolute(targetPath)) {
    throw new Error('Pilih laluan simpan backup yang sah.');
  }
  const output = path.resolve(targetPath);
  if (path.extname(output).toLowerCase() !== '.kbu') throw new Error('Fail backup universal mesti menggunakan sambungan .kbu.');
  const dataDir = path.resolve(options.dataDir || DATA_DIR);
  const { isRuntimeActive } = require('./runtime-lock');
  if (options.requireStopped !== false && isRuntimeActive(dataDir)) {
    throw new Error('Hentikan bot Windows dahulu sebelum membuat backup melalui CLI. Perintah /backup dalam bot berjalan menggunakan snapshot segerak.');
  }
  const relative = path.relative(dataDir, output);
  if (relative === '' || (!relative.startsWith('..' + path.sep) && relative !== '..' && !path.isAbsolute(relative))) {
    throw new Error('Simpan fail .kbu di luar folder data bot.');
  }
  const backup = createBackup(options);
  atomicWrite(output, backup.buffer);
  return { name: path.basename(output), path: output, files: backup.files, bytes: backup.bytes, stores: backup.stores };
}

module.exports = {
  DATA_DIR,
  STORE_IDS,
  createBackup,
  writeBackup,
  inspectBackup,
  restoreBackup,
  collectStores
};
