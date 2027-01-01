'use strict';

const fs = require('node:fs');
const path = require('node:path');
const crypto = require('node:crypto');

const DATA_DIR = path.join(__dirname, '..', '..', 'data');
const STORE_IDS = Object.freeze([
  'bot', 'community', 'leveling', 'music', 'anime_watchlist',
  'server_integrations', 'social_subscriptions', 'telegram_bridges',
  'notification_preferences', 'presence_preferences'
]);
const WINDOWS_INTEGRATION_FIELDS = Object.freeze([
  'aiChannelId', 'tempCreatorId', 'feeds', 'social', 'anime', 'malNews', 'levelRewards'
]);
const WINDOWS_OPTIONAL_STORE_IDS = new Set([
  'server_integrations',
  'social_subscriptions',
  'telegram_bridges',
  'notification_preferences',
  'presence_preferences'
]);
const LEGACY_JSON_FILES = Object.freeze([
  'settings.json', 'warnings.json', 'features.json', 'advanced.json',
  'music.json', 'telegram.json', 'notification-center.json', 'presence.json'
]);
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
  'album', 'year', 'bitrate', 'requesterId', 'requestId', 'playedAt', 'savedAt'
]);
const WATCH_FIELDS = Object.freeze([
  'id', 'title', 'url', 'status', 'averageScore', 'savedAt', 'updatedAt'
]);
const COMMUNITY_SETTING_FIELDS = Object.freeze(['suggestionChannelId', 'ticketCategoryId']);

function resolveCorePath(relativePath) {
  const candidates = [
    path.resolve(__dirname, '../../../backup/src', relativePath),
    path.resolve(__dirname, '../../backup/src', relativePath)
  ];
  for (const candidate of candidates) {
    if (fs.existsSync(candidate)) return candidate;
  }
  throw new Error('KirinBackup core tidak lengkap. Fail hilang: ' + relativePath);
}

function loadCore() {
  return require(resolveCorePath('index.js'));
}

const {
  createKirinBackup,
  readKirinBackup,
  createStoreRegistry
} = loadCore();
const { readZip } = require(resolveCorePath('zip.js'));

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
  },
  {
    storeId: 'server_integrations', schemaVersion: 1, scope: 'guild', required: false,
    portableFields: ['guilds.aiChannelId', 'guilds.tempCreatorId', 'guilds.feeds', 'guilds.anime', 'guilds.malNews', 'guilds.levelRewards'],
    excludedFields: ['guilds.seen', 'guilds.voiceSessions', 'guilds.anime.sent', 'guilds.anime.userSent', 'guilds.levelRewardRuntime', 'guilds.malNews.lastGuid', 'guilds.malNews.lastSeenAt', 'feeds.lastKey', 'feeds.lastSeenAt', 'feeds.lastCheckedAt'],
    adapters: { android: 'Optional Windows-only settings; skipped by current Android reader', windows: 'advanced.json' }
  },
  {
    storeId: 'social_subscriptions', schemaVersion: 1, scope: 'guild', required: false,
    portableFields: ['guilds.social.type', 'guilds.social.source', 'guilds.social.channelId', 'guilds.social.roleId'],
    excludedFields: ['lastKey', 'lastSeenAt', 'lastCheckedAt', 'lastError', 'runtime', 'cache'],
    adapters: { android: 'Optional Windows-only subscriptions; skipped by current Android reader', windows: 'advanced.json guilds.social' }
  },
  {
    storeId: 'telegram_bridges', schemaVersion: 1, scope: 'guild', required: false,
    portableFields: ['guilds.bridges.id', 'guilds.bridges.telegramChatId', 'guilds.bridges.title', 'guilds.bridges.username', 'guilds.bridges.type', 'guilds.bridges.discordChannelId', 'guilds.bridges.roleId', 'guilds.bridges.enabled', 'guilds.bridges.createdAt'],
    excludedFields: ['lastUpdateId', 'seenChats', 'pending', 'lastDeliveredUpdateId', 'lastDeliveredMessageId', 'lastError', 'credentials', 'attachments'],
    adapters: { android: 'Optional Windows-only settings; skipped by current Android reader', windows: 'telegram.json' }
  },
  {
    storeId: 'notification_preferences', schemaVersion: 1, scope: 'guild', required: false,
    portableFields: ['guilds.quiet.enabled', 'guilds.quiet.start', 'guilds.quiet.end', 'guilds.quiet.timezone'],
    excludedFields: ['pending', 'deliveryLog', 'runtime', 'notification-pending attachments'],
    adapters: { android: 'Optional Windows-only settings; skipped by current Android reader', windows: 'notification-center.json' }
  },
  {
    storeId: 'presence_preferences', schemaVersion: 1, scope: 'global', required: false,
    portableFields: ['config.mode', 'config.manual', 'config.auto.intervalSeconds'],
    excludedFields: ['Discord token', 'Gateway session', 'runtime'],
    adapters: { android: 'Optional Windows-only settings; skipped by current Android reader', windows: 'presence.json' }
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
    const levelRewardConfig = object(item.levelRewards);
    const hasRewardRoles = Array.isArray(item.rewardRoles) ||
      Object.prototype.hasOwnProperty.call(levelRewardConfig, 'roles');
    const rawRewardRoles = Array.isArray(item.rewardRoles)
      ? item.rewardRoles
      : Object.entries(object(levelRewardConfig.roles)).map(([level, roleId]) => ({ level: Number(level), roleId }));
    const rewardRoles = pickArray(rawRewardRoles, rawRole => {
      const role = object(rawRole);
      const level = Number(role.level);
      if (!Number.isInteger(level) || level < 1 || level > 10000 || !validSnowflake(String(role.roleId || ''))) return null;
      return {
        level,
        roleId: String(role.roleId),
        ...(typeof role.roleName === 'string' ? { roleName: role.roleName.slice(0, 80) } : {})
      };
    }, 500);
    const store = {
      users,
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
    if (hasRewardRoles) store.rewardRoles = rewardRoles;
    guilds[guildId] = store;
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


function validSnowflake(value) {
  return typeof value === 'string' && /^\d{17,20}$/.test(value);
}

function cleanTimestamp(value) {
  const number = Number(value);
  return Number.isFinite(number) && number > 0 ? Math.min(Number.MAX_SAFE_INTEGER, Math.floor(number)) : null;
}

function cleanFeedSource(type, source) {
  const value = String(source || '').trim();
  if (!value || value.length > 2048) return null;
  if (type === 'youtube') return /^UC[A-Za-z0-9_-]{20,30}$/.test(value) ? value : null;
  if (type === 'twitch') return /^[A-Za-z0-9_]{1,25}$/.test(value) ? value.toLowerCase() : null;
  if (type === 'github') return /^[A-Za-z0-9_.-]{1,39}\/[A-Za-z0-9_.-]{1,100}$/.test(value) ? value : null;
  if (type !== 'rss') return null;

  try {
    const url = new URL(value);
    if (!['http:', 'https:'].includes(url.protocol) || url.username || url.password) return null;
    for (const key of url.searchParams.keys()) {
      if (/(token|secret|password|passwd|api[_-]?key|access[_-]?key|signature|auth)/i.test(key)) return null;
    }
    url.hash = '';
    return url.href.slice(0, 2048);
  } catch {
    return null;
  }
}

function cleanAnimeSubscriptions(value, includeChannel = false) {
  return pickArray(value, raw => {
    if (!isRecord(raw)) return null;
    const id = Number(raw.id);
    if (!Number.isSafeInteger(id) || id <= 0) return null;
    const item = {
      id,
      title: String(raw.title || ('AniList #' + id)).slice(0, 200)
    };
    if (includeChannel && validSnowflake(String(raw.channelId || ''))) item.channelId = String(raw.channelId);
    const addedAt = cleanTimestamp(raw.addedAt);
    if (addedAt !== null) item.addedAt = addedAt;
    return item;
  }, 500);
}

function cleanServerIntegrationsStore(native) {
  const source = object(native);
  const guilds = {};
  for (const [guildId, raw] of Object.entries(object(source.guilds))) {
    if (!validSnowflake(guildId)) continue;
    const item = object(raw);
    const data = {
      aiChannelId: validSnowflake(String(item.aiChannelId || '')) ? String(item.aiChannelId) : null,
      tempCreatorId: validSnowflake(String(item.tempCreatorId || '')) ? String(item.tempCreatorId) : null,
      feeds: [],
      anime: {
        channelId: validSnowflake(String(object(item.anime).channelId || '')) ? String(object(item.anime).channelId) : null,
        roleId: validSnowflake(String(object(item.anime).roleId || '')) ? String(object(item.anime).roleId) : null,
        subscriptions: cleanAnimeSubscriptions(object(item.anime).subscriptions)
      },
      malNews: {
        channelId: validSnowflake(String(object(item.malNews).channelId || '')) ? String(object(item.malNews).channelId) : null,
        roleId: validSnowflake(String(object(item.malNews).roleId || '')) ? String(object(item.malNews).roleId) : null
      },
      levelRewards: {
        enabled: Boolean(object(item.levelRewards).enabled),
        channelId: validSnowflake(String(object(item.levelRewards).channelId || '')) ? String(object(item.levelRewards).channelId) : null,
        roles: {}
      }
    };

    data.feeds = pickArray(item.feeds, rawFeed => {
      if (!isRecord(rawFeed)) return null;
      const type = String(rawFeed.type || '').toLowerCase();
      const source = cleanFeedSource(type, rawFeed.source);
      if (!source || !validSnowflake(String(rawFeed.channelId || ''))) return null;
      const feed = { type, source, channelId: String(rawFeed.channelId) };
      const createdAt = cleanTimestamp(rawFeed.createdAt);
      if (createdAt !== null) feed.createdAt = createdAt;
      return feed;
    }, 100);

    data.anime.userSubscriptions = {};
    for (const [userId, subscriptions] of Object.entries(object(object(item.anime).userSubscriptions))) {
      if (!validSnowflake(userId)) continue;
      const clean = cleanAnimeSubscriptions(subscriptions, true);
      if (clean.length) data.anime.userSubscriptions[userId] = clean;
    }

    for (const [level, roleId] of Object.entries(object(object(item.levelRewards).roles))) {
      if (!/^(?:[1-9]\d{0,4})$/.test(level) || Number(level) > 10000) continue;
      if (validSnowflake(String(roleId || ''))) data.levelRewards.roles[level] = String(roleId);
    }
    guilds[guildId] = data;
  }
  return { guilds };
}

function cleanSocialSubscriptionStore(native) {
  const guilds = {};
  for (const [guildId, raw] of Object.entries(object(object(native).guilds))) {
    if (!validSnowflake(guildId)) continue;
    const sources = pickArray(object(raw).social, item => {
      if (!isRecord(item)) return null;
      const type = String(item.type || '').toLowerCase();
      const source = cleanFeedSource(type, item.source);
      if (!source || !validSnowflake(String(item.channelId || ''))) return null;
      const url = type === 'youtube'
        ? 'https://www.youtube.com/channel/' + source
        : type === 'twitch'
          ? 'https://www.twitch.tv/' + source
          : 'https://github.com/' + source;
      const result = { type, source, url, channelId: String(item.channelId) };
      if (validSnowflake(String(item.roleId || ''))) result.roleId = String(item.roleId);
      return result;
    }, 100);
    guilds[guildId] = { social: sources };
  }
  return { guilds };
}

function cleanTelegramBridgeStore(native) {
  const guilds = {};
  for (const [guildId, raw] of Object.entries(object(object(native).guilds))) {
    if (!validSnowflake(guildId)) continue;
    const bridges = pickArray(object(raw).bridges, item => {
      if (!isRecord(item)) return null;
      const chatId = String(item.telegramChatId || '');
      const type = String(item.type || '').toLowerCase();
      if (!/^-?\d{1,20}$/.test(chatId) || !['channel', 'group', 'supergroup'].includes(type)) return null;
      if (!validSnowflake(String(item.discordChannelId || ''))) return null;
      const id = String(item.id || '');
      if (!/^[A-Za-z0-9-]{16,80}$/.test(id)) return null;
      const bridge = {
        id,
        telegramChatId: chatId,
        title: String(item.title || 'Telegram').slice(0, 180),
        type,
        discordChannelId: String(item.discordChannelId),
        enabled: item.enabled !== false,
        createdAt: cleanTimestamp(item.createdAt) || 0
      };
      const username = String(item.username || '').replace(/^@/, '');
      if (/^[A-Za-z0-9_]{5,32}$/.test(username)) bridge.username = username;
      if (validSnowflake(String(item.roleId || ''))) bridge.roleId = String(item.roleId);
      return bridge;
    }, 100);
    guilds[guildId] = { bridges };
  }
  return { guilds };
}

function cleanNotificationPreferencesStore(native) {
  const guilds = {};
  for (const [guildId, raw] of Object.entries(object(object(native).guilds))) {
    if (!validSnowflake(guildId)) continue;
    const quiet = object(raw).quiet;
    if (!isRecord(quiet)) continue;
    const start = /^([01]\d|2[0-3]):[0-5]\d$/.test(String(quiet.start || '')) ? String(quiet.start) : '23:00';
    const end = /^([01]\d|2[0-3]):[0-5]\d$/.test(String(quiet.end || '')) ? String(quiet.end) : '07:00';
    let timezone = String(quiet.timezone || 'Asia/Kuala_Lumpur').slice(0, 80);
    try {
      new Intl.DateTimeFormat('en-US', { timeZone: timezone }).format(new Date(0));
    } catch {
      timezone = 'Asia/Kuala_Lumpur';
    }
    guilds[guildId] = { quiet: { enabled: Boolean(quiet.enabled), start, end, timezone } };
  }
  return { guilds };
}

function cleanPresencePreferencesStore(native) {
  const normalizeConfig = require('../core/presence').normalizeConfig;
  return { config: normalizeConfig(native) };
}

function applySocialSubscriptionStore(advancedRoot, data) {
  const next = structuredClone(object(advancedRoot));
  next.guilds = { ...object(next.guilds) };
  for (const [guildId, raw] of Object.entries(next.guilds)) {
    next.guilds[guildId] = { ...object(raw), social: [] };
  }
  const clean = cleanSocialSubscriptionStore({ guilds: data.guilds });
  for (const [guildId, raw] of Object.entries(clean.guilds)) {
    next.guilds[guildId] = { ...object(next.guilds[guildId]), social: raw.social };
  }
  return next;
}

function collectStoresFromSnapshots(snapshot, options = {}) {
  const settings = object(snapshot.settings);
  const warnings = object(snapshot.warnings);
  const feature = object(snapshot.features);
  const advanced = object(snapshot.advanced);
  const music = object(snapshot.music);
  const levelingReminders = pickArray(advanced.reminders, item => {
    if (!isRecord(item) || !validSnowflake(String(item.guildId || '')) ||
        !validSnowflake(String(item.userId || '')) ||
        !validSnowflake(String(item.channelId || ''))) return null;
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
    if (!validSnowflake(guildId)) continue;
    botGuilds[guildId] = {
      settings: pick(settings[guildId], BOT_SETTING_FIELDS),
      warnings: cleanWarnings(warnings[guildId])
    };
  }

  const stores = [
    { storeId: 'bot', schemaVersion: 1, required: true, data: { guilds: botGuilds } },
    { storeId: 'community', schemaVersion: 1, required: true, data: cleanCommunityStore(feature, {}) },
    { storeId: 'leveling', schemaVersion: 1, required: true, data: cleanLevelingStore(advanced, levelingReminders) },
    { storeId: 'music', schemaVersion: 1, required: false, data: cleanMusicStore(music) },
    { storeId: 'anime_watchlist', schemaVersion: 1, required: false, data: cleanWatchlistStore(feature) },
    { storeId: 'server_integrations', schemaVersion: 1, required: false, data: cleanServerIntegrationsStore(advanced) },
    { storeId: 'social_subscriptions', schemaVersion: 1, required: false, data: cleanSocialSubscriptionStore(advanced) },
    { storeId: 'telegram_bridges', schemaVersion: 1, required: false, data: cleanTelegramBridgeStore(snapshot.telegram) },
    { storeId: 'notification_preferences', schemaVersion: 1, required: false, data: cleanNotificationPreferencesStore(snapshot.notifications) },
    { storeId: 'presence_preferences', schemaVersion: 1, required: false, data: cleanPresencePreferencesStore(snapshot.presence) }
  ];
  if (!(options.optionalStoreIds instanceof Set)) return stores;
  return stores.filter(store =>
    !WINDOWS_OPTIONAL_STORE_IDS.has(store.storeId) || options.optionalStoreIds.has(store.storeId)
  );
}

function collectStores(dataDir = DATA_DIR) {
  return collectStoresFromSnapshots({
    settings: readJson(dataDir, 'settings.json'),
    warnings: readJson(dataDir, 'warnings.json'),
    features: readJson(dataDir, 'features.json'),
    advanced: readJson(dataDir, 'advanced.json'),
    music: readJson(dataDir, 'music.json'),
    telegram: readJson(dataDir, 'telegram.json'),
    notifications: readJson(dataDir, 'notification-center.json'),
    presence: readJson(dataDir, 'presence.json')
  });
}

function buildBackup(stores, options = {}) {
  const buffer = createKirinBackup({
    sourcePlatform: 'windows',
    scope: { type: 'full', guildId: null },
    appName: 'Kirin Bots',
    appVersion: options.appVersion || require('../../package.json').version,
    createdAtUtc: options.createdAtUtc,
    stores,
    registry,
    readme: options.readme || 'KirinBots.KirinBackup v1. Portable Windows/Android core data plus optional Windows preferences. Credentials, tokens, active sessions, caches, logs and runtime queues are excluded.'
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

function createBackup(options = {}) {
  const dataDir = options.dataDir || DATA_DIR;
  return buildBackup(collectStores(dataDir), options);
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


function decodeLegacyJson(buffer, name) {
  let text;
  try {
    text = new (require('node:util').TextDecoder)('utf-8', { fatal: true }).decode(buffer);
  } catch {
    throw new Error('Fail legacy JSON bukan UTF-8 yang sah: ' + name);
  }
  try {
    const value = JSON.parse(text);
    if (!isRecord(value)) throw new Error('JSON root mesti objek.');
    return value;
  } catch (error) {
    throw new Error('Fail legacy JSON rosak (' + name + '): ' + error.message);
  }
}

function importLegacyWindowsBackup(input, options = {}) {
  if (!Buffer.isBuffer(input) || input.length === 0 || input.length > 64 * 1024 * 1024) {
    throw new Error('Legacy ZIP mesti berupa fail bukan kosong dan tidak melebihi 64 MiB.');
  }
  const files = readZip(input, {
    maxArchiveBytes: 64 * 1024 * 1024,
    maxEntries: 4100,
    maxEntryBytes: 16 * 1024 * 1024,
    maxTotalBytes: 64 * 1024 * 1024,
    maxCompressionRatio: 10000,
    allowLegacyDataPaths: true
  });
  const manifestBytes = files.get('BACKUP-MANIFEST.json');
  if (!manifestBytes) throw new Error('ZIP bukan backup Windows Kirin yang dikenal: manifest tidak dijumpai.');
  const manifest = decodeLegacyJson(manifestBytes, 'BACKUP-MANIFEST.json');
  if (manifest.format !== 'kirin-discord-bot-full-data-backup' || Number(manifest.version) !== 1) {
    throw new Error('Format legacy tidak disokong. Hanya kirin-discord-bot-full-data-backup v1 boleh diimport.');
  }
  const dataFiles = [...files.keys()].filter(name => name.startsWith('data/'));
  if (!Number.isInteger(Number(manifest.dataFiles)) || Number(manifest.dataFiles) !== dataFiles.length) {
    throw new Error('Jumlah fail dalam legacy manifest tidak sepadan dengan kandungan arkib.');
  }
  for (const name of files.keys()) {
    if (name !== 'BACKUP-MANIFEST.json' && name !== 'README.txt' && !name.startsWith('data/')) {
      throw new Error('Arkib legacy mengandungi laluan di luar skop backup: ' + name);
    }
  }

  const snapshots = {
    settings: {}, warnings: {}, features: {}, advanced: {}, music: {},
    telegram: {}, notifications: {}, presence: {}
  };
  let importedJsonFiles = 0;
  for (const filename of LEGACY_JSON_FILES) {
    const archivePath = 'data/' + filename;
    const payload = files.get(archivePath);
    if (!payload) continue;
    snapshots[filename.replace(/\.json$/, '').replace('notification-center', 'notifications')] =
      decodeLegacyJson(payload, archivePath);
    importedJsonFiles++;
  }

  if (!importedJsonFiles) throw new Error('Backup legacy tidak mengandungi mana-mana JSON data yang disokong.');

  const optionalStoreIds = new Set();
  const previewStores = collectStoresFromSnapshots(snapshots);
  const previewById = new Map(previewStores.map(store => [store.storeId, store.data]));

  const integrationGuilds = Object.values(object(previewById.get('server_integrations')?.guilds));
  const hasPortableServerIntegration = integrationGuilds.some(guild =>
    Boolean(guild.aiChannelId || guild.tempCreatorId) ||
    (Array.isArray(guild.feeds) && guild.feeds.length > 0) ||
    Boolean(guild.anime?.channelId || guild.anime?.roleId) ||
    (Array.isArray(guild.anime?.subscriptions) && guild.anime.subscriptions.length > 0) ||
    Object.values(object(guild.anime?.userSubscriptions)).some(items => Array.isArray(items) && items.length > 0) ||
    Boolean(guild.malNews?.channelId || guild.malNews?.roleId) ||
    Boolean(guild.levelRewards?.enabled || guild.levelRewards?.channelId) ||
    Object.keys(object(guild.levelRewards?.roles)).length > 0
  );
  if (hasPortableServerIntegration) optionalStoreIds.add('server_integrations');

  const socialGuilds = Object.values(object(previewById.get('social_subscriptions')?.guilds));
  if (socialGuilds.some(guild => Array.isArray(guild.social) && guild.social.length > 0)) {
    optionalStoreIds.add('social_subscriptions');
  }

  const telegramGuilds = Object.values(object(previewById.get('telegram_bridges')?.guilds));
  if (telegramGuilds.some(guild => Array.isArray(guild.bridges) && guild.bridges.length > 0)) {
    optionalStoreIds.add('telegram_bridges');
  }

  const notificationGuilds = Object.values(object(previewById.get('notification_preferences')?.guilds));
  if (notificationGuilds.some(guild => isRecord(guild.quiet))) {
    optionalStoreIds.add('notification_preferences');
  }

  const legacyPresence = object(snapshots.presence);
  if (['mode', 'manual', 'auto'].some(key => Object.prototype.hasOwnProperty.call(legacyPresence, key))) {
    optionalStoreIds.add('presence_preferences');
  }

  const createdAt = Date.parse(String(manifest.createdAt || ''));
  const legacyStores = collectStoresFromSnapshots(snapshots, { optionalStoreIds });
  const built = buildBackup(legacyStores, {
    appVersion: options.appVersion || require('../../package.json').version,
    createdAtUtc: Number.isFinite(createdAt) ? new Date(createdAt).toISOString() : undefined,
    now: Number.isFinite(createdAt) ? createdAt : undefined,
    readme: 'Converted from Kirin Windows legacy ZIP v1. Only explicitly allowlisted JSON stores were imported. Attachments, logs, caches, temporary files, credentials and runtime queues were excluded.'
  });
  return {
    ...built,
    importedJsonFiles,
    ignoredFiles: dataFiles.length - importedJsonFiles,
    legacyCreatedAt: Number.isFinite(createdAt) ? new Date(createdAt).toISOString() : null
  };
}

function writeImportedBackup(targetPath, buffer, options = {}) {
  if (typeof targetPath !== 'string' || !targetPath.trim() || !path.isAbsolute(targetPath)) {
    throw new Error('Pilih laluan simpan .kbu yang sah dan gunakan laluan mutlak.');
  }
  const output = path.resolve(targetPath);
  if (path.extname(output).toLowerCase() !== '.kbu') {
    throw new Error('Fail hasil import mesti menggunakan sambungan .kbu.');
  }
  const dataDir = path.resolve(options.dataDir || DATA_DIR);
  const relative = path.relative(dataDir, output);
  if (relative === '' || (!relative.startsWith('..' + path.sep) && relative !== '..' && !path.isAbsolute(relative))) {
    throw new Error('Simpan fail .kbu di luar folder data bot.');
  }
  const { isRuntimeActive } = require('../core/runtime-lock');
  if (options.requireStopped !== false && isRuntimeActive(dataDir)) {
    throw new Error('Hentikan bot Windows dahulu sebelum menukar backup legacy.');
  }
  if (!Buffer.isBuffer(buffer) || buffer.length === 0) throw new Error('Arkib hasil import kosong atau tidak sah.');
  if (fs.existsSync(output)) throw new Error('Fail destinasi sudah wujud. Pilih nama fail lain untuk mengelakkan overwrite.');
  const directory = path.dirname(output);
  fs.mkdirSync(directory, { recursive: true });
  const temp = path.join(directory, '.' + path.basename(output) + '.tmp-' + process.pid + '-' + crypto.randomBytes(6).toString('hex'));
  let descriptor = null;
  try {
    descriptor = fs.openSync(temp, 'wx', 0o600);
    fs.writeFileSync(descriptor, buffer);
    fs.fsyncSync(descriptor);
    fs.closeSync(descriptor);
    descriptor = null;
    fs.linkSync(temp, output);
    fs.unlinkSync(temp);
  } catch (error) {
    if (descriptor !== null) {
      try { fs.closeSync(descriptor); } catch {}
    }
    try { fs.unlinkSync(temp); } catch {}
    throw error;
  }
  return { name: path.basename(output), path: output, bytes: buffer.length };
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
  // A full restore replaces the portable reminder queue across all guilds.
  next.reminders = [];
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
    if (Array.isArray(source.rewardRoles)) {
      const roles = {};
      for (const rawRole of source.rewardRoles) {
        const role = object(rawRole);
        const level = Number(role.level);
        if (!Number.isInteger(level) || level < 1 || level > 10000 || !/^\\d{17,20}$/.test(String(role.roleId || ''))) continue;
        roles[String(level)] = String(role.roleId);
      }
      current.levelRewards = {
        ...object(current.levelRewards),
        roles
      };
    }
    delete current.rewardRoles;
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


function applyServerIntegrationsStore(advancedRoot, data) {
  const next = structuredClone(object(advancedRoot));
  next.guilds = { ...object(next.guilds) };
  for (const [guildId, raw] of Object.entries(next.guilds)) {
    next.guilds[guildId] = removeKeys(raw, WINDOWS_INTEGRATION_FIELDS);
  }
  const clean = cleanServerIntegrationsStore({ guilds: data.guilds });
  for (const [guildId, raw] of Object.entries(clean.guilds)) {
    next.guilds[guildId] = mergeObject(next.guilds[guildId], raw);
  }
  return next;
}

function applyTelegramBridgeStore(telegramRoot, data) {
  const next = {
    version: 1,
    ...structuredClone(object(telegramRoot)),
    guilds: { ...object(object(telegramRoot).guilds) }
  };
  for (const [guildId, raw] of Object.entries(next.guilds)) {
    next.guilds[guildId] = { ...object(raw), bridges: [] };
  }
  const clean = cleanTelegramBridgeStore({ guilds: data.guilds });
  for (const [guildId, raw] of Object.entries(clean.guilds)) {
    next.guilds[guildId] = { ...object(next.guilds[guildId]), bridges: raw.bridges };
  }
  return next;
}

function applyNotificationPreferencesStore(notificationRoot, data) {
  const next = {
    version: 1,
    ...structuredClone(object(notificationRoot)),
    guilds: { ...object(object(notificationRoot).guilds) }
  };
  for (const [guildId, raw] of Object.entries(next.guilds)) {
    next.guilds[guildId] = removeKeys(raw, ['quiet']);
  }
  const clean = cleanNotificationPreferencesStore({ guilds: data.guilds });
  for (const [guildId, raw] of Object.entries(clean.guilds)) {
    next.guilds[guildId] = mergeObject(next.guilds[guildId], raw);
  }
  return next;
}

function applyPresencePreferencesStore(data) {
  return cleanPresencePreferencesStore(object(data).config).config;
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
    const { isRuntimeActive } = require('../core/runtime-lock');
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
  if (stores.has('server_integrations') || stores.has('social_subscriptions') || stores.has('leveling')) {
    let advanced = read('advanced.json');
    if (stores.has('server_integrations')) {
      advanced = applyServerIntegrationsStore(advanced, stores.get('server_integrations'));
    }
    if (stores.has('social_subscriptions')) {
      advanced = applySocialSubscriptionStore(advanced, stores.get('social_subscriptions'));
    }
    if (stores.has('leveling')) {
      advanced = applyLevelingStore(advanced, stores.get('leveling'));
    }
    plan.set('advanced.json', Buffer.from(JSON.stringify(advanced, null, 2) + '\n'));
  }
  if (stores.has('telegram_bridges')) {
    plan.set('telegram.json', Buffer.from(JSON.stringify(
      applyTelegramBridgeStore(read('telegram.json'), stores.get('telegram_bridges')), null, 2
    ) + '\n'));
  }
  if (stores.has('notification_preferences')) {
    plan.set('notification-center.json', Buffer.from(JSON.stringify(
      applyNotificationPreferencesStore(read('notification-center.json'), stores.get('notification_preferences')), null, 2
    ) + '\n'));
  }
  if (stores.has('presence_preferences')) {
    plan.set('presence.json', Buffer.from(JSON.stringify(
      applyPresencePreferencesStore(stores.get('presence_preferences')), null, 2
    ) + '\n'));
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
  const { isRuntimeActive } = require('../core/runtime-lock');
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
  writeImportedBackup,
  importLegacyWindowsBackup,
  inspectBackup,
  restoreBackup,
  collectStores,
  collectStoresFromSnapshots
};
