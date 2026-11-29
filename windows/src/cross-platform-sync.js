const fs = require('node:fs');
const path = require('node:path');
const { randomUUID } = require('node:crypto');
const ROOT = path.join(__dirname, '..');
const DATA = path.join(ROOT, 'data');
const META = 'cross-platform-sync.json';
const NAMESPACE = 'guild-state';
const OWNER = 'windows-' + randomUUID();

const arr = x => Array.isArray(x) ? x : [];
const obj = x => x && typeof x === 'object' && !Array.isArray(x) ? x : {};
const clone = x => x == null ? x : JSON.parse(JSON.stringify(x));

function read(name, fallback = {}) {
  try { return JSON.parse(fs.readFileSync(path.join(DATA, name), 'utf8')); } catch { return fallback; }
}
function write(name, value) {
  fs.mkdirSync(DATA, { recursive: true });
  const file = path.join(DATA, name);
  const temp = file + '.sync-tmp';
  fs.writeFileSync(temp, JSON.stringify(value, null, 2));
  fs.renameSync(temp, file);
}
function stable(x) {
  if (Array.isArray(x)) return x.map(stable);
  if (x && typeof x === 'object') {
    const out = {};
    Object.keys(x).filter(k => k !== 'createdAt' && k !== 'exportedAt' && k !== 'sourcePlatform').sort().forEach(k => { out[k] = stable(x[k]); });
    return out;
  }
  return x;
}
function same(a, b) { return JSON.stringify(stable(a)) === JSON.stringify(stable(b)); }

function merge(local, remote, base, preferLocal, field = '') {
  if (same(local, remote)) return clone(local);
  if (base !== undefined) {
    if (same(local, base)) return clone(remote);
    if (same(remote, base)) return clone(local);
  }

  if (Array.isArray(local) || Array.isArray(remote) || Array.isArray(base)) {
    if (field === 'queue' || field === 'tracks') return clone(preferLocal ? local : remote);
    const keyOf = value => {
      if (!value || typeof value !== 'object') return String(value);
      if (value.playedAt != null) return 'playedAt:' + value.playedAt + ':' + (value.url || '');
      if (value.playedAt != null) return 'playedAt:' + value.playedAt + ':' + (value.url || '');
      if (value.level != null) return 'level:' + value.level;
      return value.id || value.url || value.guid || value.messageId || value.chatId ||
        (value.guildId && value.userId && value.roleId
          ? [value.guildId, value.userId, value.roleId, value.expiresAt].join(':')
          : JSON.stringify(stable(value)));
    };
    const left = new Map(arr(local).map(item => [keyOf(item), item]));
    const right = new Map(arr(remote).map(item => [keyOf(item), item]));
    const original = new Map(arr(base).map(item => [keyOf(item), item]));
    const keys = new Set([...original.keys(), ...left.keys(), ...right.keys()]);
    const result = [];
    for (const key of keys) {
      const hasLeft = left.has(key), hasRight = right.has(key), hasBase = original.has(key);
      if (hasBase && (!hasLeft || !hasRight)) {
        const keepPreferred = preferLocal ? hasLeft : hasRight;
        if (keepPreferred) result.push(clone(preferLocal ? left.get(key) : right.get(key)));
        continue;
      }
      if (hasLeft && hasRight) {
        result.push(merge(left.get(key), right.get(key), hasBase ? original.get(key) : undefined, preferLocal, field));
      } else if (hasLeft || hasRight) {
        result.push(clone(hasLeft ? left.get(key) : right.get(key)));
      }
    }
    return result;
  }

  if ((local && typeof local === 'object') || (remote && typeof remote === 'object') ||
      (base && typeof base === 'object')) {
    const left = obj(local), right = obj(remote), original = obj(base);
    const keys = new Set([...Object.keys(original), ...Object.keys(right), ...Object.keys(left)]);
    const result = {};
    for (const key of keys) {
      const hasLeft = Object.hasOwn(left, key);
      const hasRight = Object.hasOwn(right, key);
      const hasBase = Object.hasOwn(original, key);
      if (hasBase && (!hasLeft || !hasRight)) {
        const keepPreferred = preferLocal ? hasLeft : hasRight;
        if (keepPreferred) result[key] = clone(preferLocal ? left[key] : right[key]);
        continue;
      }
      if (hasLeft && hasRight) {
        result[key] = merge(left[key], right[key], hasBase ? original[key] : undefined, preferLocal, key);
      } else if (hasLeft || hasRight) {
        result[key] = clone(hasLeft ? left[key] : right[key]);
      }
    }
    return result;
  }

  if (typeof local === 'number' && typeof remote === 'number') {
    if (['volume', 'idleMinutes', 'bass', 'mid', 'treble'].includes(field)) {
      return preferLocal ? local : remote;
    }
    return Math.max(local, remote);
  }
  return clone(preferLocal ? local : remote);
}

function credentials() {
  const url = String(process.env.KIRIN_SYNC_URL || '').trim().replace(/\/+$/, '');
  const token = String(process.env.KIRIN_SYNC_TOKEN || '').trim();
  if (!url && !token) return null;
  if (!url || !token || token.length < 32) throw new Error('KIRIN_SYNC_URL dan KIRIN_SYNC_TOKEN mesti diisi bersama (token minimum 32 aksara).');
  return { url, token };
}
async function request(pathname, method, body) {
  const cfg = credentials();
  const response = await fetch(cfg.url + pathname, {
    method: method || 'GET',
    headers: { authorization: 'Bearer ' + cfg.token, accept: 'application/json',
      ...(body ? { 'content-type': 'application/json' } : {}) },
    body: body ? JSON.stringify(body) : undefined,
    signal: AbortSignal.timeout(12000)
  });
  const data = await response.json().catch(() => ({}));
  if (response.status === 409) return { conflict: true, revision: Number(data.revision || 0) };
  if (!response.ok || data.ok === false) throw new Error(data.error || ('Cloud Sync HTTP ' + response.status));
  return data;
}

function trackForAndroid(track) {
  if (!track || typeof track !== 'object') return track;
  return {
    ...track,
    duration: Number(track.duration || track.durationSeconds || 0),
    requesterId: track.requesterId || track.requester || null
  };
}

function tracksForAndroid(items) {
  return arr(items).map(trackForAndroid);
}

function playlistTracksForAndroid(playlists) {
  const output = {};
  for (const [key, value] of Object.entries(obj(playlists))) {
    output[key] = { ...value, tracks: tracksForAndroid(value?.tracks) };
  }
  return output;
}

function sessionForAndroid(session) {
  if (!session || typeof session !== 'object') return session || null;
  return {
    ...session,
    current: trackForAndroid(session.current),
    queue: tracksForAndroid(session.queue)
  };
}

function trackForWindows(track) {
  if (!track || typeof track !== 'object') return track;
  return {
    ...track,
    duration: Number(track.duration || track.durationSeconds || 0),
    requester: track.requester || track.requesterId || null
  };
}

function tracksForWindows(items) {
  return arr(items).map(trackForWindows);
}

function playlistTracksForWindows(playlists) {
  const output = {};
  for (const [key, value] of Object.entries(obj(playlists))) {
    output[key] = { ...value, tracks: tracksForWindows(value?.tracks) };
  }
  return output;
}

function sessionForWindows(session) {
  if (!session || typeof session !== 'object') return session || null;
  return {
    ...session,
    current: trackForWindows(session.current),
    queue: tracksForWindows(session.queue)
  };
}

function exportGuild(gid) {
  const settings = read('settings.json');
  const warnings = read('warnings.json');
  const adStore = require('./advanced-store');
  const ftStore = require('./feature-store');
  const muStore = require('./music-store');
  const aRoot = adStore.read(), fRoot = ftStore.read(), mRoot = muStore.read();
  const a = clone(aRoot.guilds?.[gid] || {});
  const f = clone(fRoot.guilds?.[gid] || {});
  const m = clone(mRoot.guilds?.[gid] || {});
  const fsx = obj(f.settings);
  const users = {};
  for (const [id, u] of Object.entries(obj(a.users))) users[id] = {
    xp: Number(u.xp || 0), chatXp: Number(u.chatXp || 0),
    voiceXp: Number(u.voiceXp || 0), lastChatAt: Number(u.lastChatAt || u.lastChat || 0)
  };
  const voice = {};
  for (const [key, value] of Object.entries(obj(aRoot.voiceSessions))) {
    if (key.startsWith(gid + ':')) voice[key.slice(gid.length + 1)] = clone(value);
  }
  const reminders = arr(aRoot.reminders).filter(x => x.guildId === gid).map(x => ({
    id: Number(x.id || x.at || 0), channelId: x.channelId, userId: x.userId,
    text: x.text || '', dueAt: Number(x.dueAt || x.at || 0)
  }));
  const musicSettings = clone(obj(m.settings));
  const eq = obj(musicSettings.equalizer);
  delete musicSettings.equalizer;
  musicSettings.bass = Number(musicSettings.bass ?? eq.bass ?? 0);
  musicSettings.mid = Number(musicSettings.mid ?? eq.mid ?? 0);
  musicSettings.treble = Number(musicSettings.treble ?? eq.treble ?? 0);
  const tg = read('telegram.json', {});
  const notify = read('notification-center.json', {});
  const bridge = obj(tg.guilds?.[gid]);
  const quiet = obj(notify.guilds?.[gid]?.quiet);
  const sources = arr(a.social).map((x, i) => ({
    id: String(x.id || x.url || x.source || i + 1), type: x.type || 'youtube',
    source: x.source || x.url || '', url: x.url || x.source || '',
    channelId: x.channelId || '', roleId: x.roleId || null,
    lastKey: x.lastKey || null, lastSeenAt: x.lastSeenAt || null,
    lastCheckedAt: x.lastCheckedAt || null, lastError: x.lastError || null
  }));
  const rss = arr(a.feeds).map((x, i) => ({
    id: String(x.id || i + 1), type: x.type || 'rss',
    source: x.source || x.url || '', url: x.url || x.source || '',
    channelId: x.channelId || '', roleId: x.roleId || null,
    lastKey: x.lastKey || null, lastSeenAt: x.lastSeenAt || null,
    lastCheckedAt: x.lastCheckedAt || null
  }));
  const cases = Object.values(obj(f.cases?.items)).map(clone);
  const roleMenus = {};
  for (const [messageId, menu] of Object.entries(obj(f.roleMenus))) {
    roleMenus[messageId] = arr(menu.roles).slice(0, 5);
  }
  const features = {
    automod: { spam:false, duplicates:false, mentions:false, invites:false, caps:false, ...obj(fsx.automod) },
    communitySettings: { suggestionChannelId: fsx.suggestionChannelId || null, ticketCategoryId: fsx.ticketCategoryId || null },
    suggestions: clone(f.suggestions || { counter:0, items:{} }),
    tickets: clone(f.tickets || { counter:0, channels:{}, users:{} })
  };
  const music = {
    settings: musicSettings,
    history: tracksForAndroid(m.history),
    playlists: playlistTracksForAndroid(m.playlists),
    stats: obj(m.stats),
    session: sessionForAndroid(m.session),
    lastSession: sessionForAndroid(m.lastSession)
  };
  const telegram = {
    bridges: arr(bridge.bridges).map(x => ({
      id: x.id, chatId: x.chatId || x.telegramChatId, title: x.title,
      username: x.username || null, chatType: x.chatType || x.type || 'channel',
      discordChannelId: x.discordChannelId || x.channelId, roleId: x.roleId || null,
      enabled: x.enabled !== false, lastError: x.lastError || null
    }))
  };
  const sections = {
    'bot-data.json': {
      settings: clone(settings[gid] || {}),
      warnings: clone(warnings[gid] || {}),
      cases,
      caseCounter: Number(f.cases?.counter || 0),
      roleMenus,
      channelLocks: clone(a.androidChannelLocks || {})
    },
    'community-data.json': features,
    'leveling-data.json': {
      users: Object.fromEntries(Object.entries(users).map(([id, value]) => [id, {
        ...value, levelReward: clone(a.users?.[id]?.levelReward || null)
      }])),
      voiceSessions: voice,
      rewardRoles: Object.entries(obj(a.levelRewards?.roles)).map(([level, roleId]) => ({
        level: Number(level), roleId: String(roleId), roleName: ''
      })).filter(x => x.level > 0 && x.roleId),
      levelRewardsEnabled: Boolean(a.levelRewards?.enabled),
      levelRewardsChannelId: a.levelRewards?.channelId || null,
      retiredRoleIds: arr(a.levelRewards?.retiredRoleIds),
      reminders
    },
    'music-data.json': music,
    'advanced-data.json': {
      ...obj(a.androidAdvancedData),
      aiChannelId: a.aiChannelId || null,
      tempCreatorId: a.tempCreatorId || null,
      tempChannels: arr(a.tempChannels),
      prefix: a.prefix || '~',
      stats: obj(a.stats)
    },
    'anilist-data.json': clone(obj(a.anime)),
    'social-data.json': { sources },
    'rss-feed-data.json': { sources: rss },
    'telegram-bridge-data.json': telegram,
    'notification-data.json': { enabled: Boolean(quiet.enabled), start: quiet.start || '23:00', end: quiet.end || '07:00', timeZone: quiet.timezone || 'Asia/Kuala_Lumpur' }
  };
  const extras = {
    'community-data.json': {
      temporaryRoles: arr(fRoot.tempRoles).filter(x => x.guildId === gid),
      pendingDeletes: arr(fRoot.pendingDeletes).filter(x => x.guildId === gid)
    },
    'notification-data.json': {
      pending: arr(notify.pending).filter(x => x.guildId === gid &&
        !arr(x.payload?.files).length && !arr(x.payload?.embeds).length && !arr(x.payload?.components).length &&
        typeof x.payload?.content === 'string' && x.payload.content.length > 0)
        .map(x => ({ id:x.id, guildId:x.guildId, channelId:x.channelId, source:x.source,
          content:typeof x.payload?.content === 'string' ? x.payload.content : '',
          createdAt:Number(x.createdAt || 0), expiresAt:Number(x.expiresAt || 0),
          attempts:Number(x.attempts || 0), lastError:x.lastError || null,
          allowedRoleIds:arr(x.payload?.allowedMentions?.roles), allowedUserIds:arr(x.payload?.allowedMentions?.users) }))
        .filter(x => x.content)
    }
  };
  return { format:'kirin-bot-config', version:2, sourcePlatform:'Kirin-Bots Windows', guildId:gid, sections, extras };
}

function importGuild(gid, payload) {
  const sections = obj(payload.sections), extras = obj(payload.extras);
  const bot = obj(sections['bot-data.json']);
  const community = obj(sections['community-data.json']);
  const leveling = obj(sections['leveling-data.json']);
  const music = obj(sections['music-data.json']);
  const advancedData = obj(sections['advanced-data.json']);
  const anime = obj(sections['anilist-data.json']);
  const social = obj(sections['social-data.json']);
  const rss = obj(sections['rss-feed-data.json']);
  const telegram = obj(sections['telegram-bridge-data.json']);
  const notification = obj(sections['notification-data.json']);

  const settings = read('settings.json');
  settings[gid] = { ...(settings[gid] || {}), ...obj(bot.settings) };
  write('settings.json', settings);
  const warnings = read('warnings.json');
  warnings[gid] = obj(bot.warnings);
  write('warnings.json', warnings);

  const ft = require('./feature-store'), fRoot = ft.read();
  const f = fRoot.guilds[gid] ||= {};
  if (Array.isArray(bot.cases)) {
    f.cases = {
      counter: Math.max(Number(bot.caseCounter || 0), ...bot.cases.map(x => Number(x?.id || 0))),
      items: Object.fromEntries(bot.cases.filter(x => x && x.id != null).map(x => [String(x.id), clone(x)]))
    };
  }
  if (bot.roleMenus && typeof bot.roleMenus === 'object') {
    f.roleMenus = Object.fromEntries(Object.entries(bot.roleMenus).map(([messageId, roles]) => [
      messageId, { roles: arr(roles).slice(0, 5), createdAt: 0 }
    ]));
  }
  const cs = obj(community.communitySettings);
  f.settings ||= {};
  if (Object.hasOwn(cs, 'suggestionChannelId')) f.settings.suggestionChannelId = cs.suggestionChannelId;
  if (Object.hasOwn(cs, 'ticketCategoryId')) f.settings.ticketCategoryId = cs.ticketCategoryId;
  f.settings.automod = { spam:false, duplicates:false, mentions:false, invites:false, caps:false,
    ...(f.settings.automod || {}), ...obj(community.automod) };
  for (const key of ['suggestions','tickets']) if (community[key]) f[key] = clone(community[key]);
  const fe = obj(extras['community-data.json']);
  for (const field of ['temporaryRoles','pendingDeletes']) if (Array.isArray(fe[field])) {
    fRoot[field] = [...arr(fRoot[field]).filter(x => x.guildId !== gid), ...fe[field].filter(x => x.guildId === gid)];
  }
  ft.write();

  const ad = require('./advanced-store'), aRoot = ad.read();
  const a = aRoot.guilds[gid] ||= {};
  a.users ||= {};
  if (bot.channelLocks && typeof bot.channelLocks === 'object') a.androidChannelLocks = clone(bot.channelLocks);
  for (const [uid, u] of Object.entries(obj(leveling.users))) {
    const old = obj(a.users[uid]);
    a.users[uid] = { ...old, xp:Math.max(Number(old.xp||0),Number(u.xp||0)),
      chatXp:Math.max(Number(old.chatXp||0),Number(u.chatXp||0)),
      voiceXp:Math.max(Number(old.voiceXp||0),Number(u.voiceXp||0)),
      lastChat:Math.max(Number(old.lastChat||0),Number(u.lastChatAt||u.lastChat||0)) };
  }
  if (leveling.stats) a.stats = { ...(a.stats||{}), ...clone(leveling.stats) };
  if (leveling.levelRewardsEnabled !== undefined || leveling.levelRewardsChannelId !== undefined || Array.isArray(leveling.rewardRoles)) {
    const oldRewards = obj(a.levelRewards);
    a.levelRewards = {
      ...oldRewards,
      enabled: Boolean(leveling.levelRewardsEnabled ?? oldRewards.enabled),
      channelId: leveling.levelRewardsChannelId ?? oldRewards.channelId ?? null,
      roles: Object.fromEntries(arr(leveling.rewardRoles).map(x => [String(x.level), String(x.roleId)]).filter(([level, roleId]) => level !== 'undefined' && roleId !== 'undefined')),
      retiredRoleIds: arr(leveling.retiredRoleIds)
    };
  }
  for (const [uid, user] of Object.entries(obj(leveling.users))) {
    if (user?.levelReward) {
      a.users[uid] ||= {};
      a.users[uid].levelReward = clone(user.levelReward);
    }
  }
  aRoot.voiceSessions ||= {};
  for (const key of Object.keys(aRoot.voiceSessions)) {
    if (key.startsWith(gid + ':')) delete aRoot.voiceSessions[key];
  }
  for (const [uid, session] of Object.entries(obj(leveling.voiceSessions))) {
    aRoot.voiceSessions[gid + ':' + uid] = clone(session);
  }
  if (Array.isArray(leveling.reminders)) aRoot.reminders = [
    ...arr(aRoot.reminders).filter(x => x.guildId !== gid),
    ...leveling.reminders.map(x => ({ guildId:gid, ...x, at:x.dueAt || x.at }))
  ];
  a.androidAdvancedData = clone(advancedData);
  a.aiChannelId = advancedData.aiChannelId || a.aiChannelId || null;
  a.tempCreatorId = advancedData.tempCreatorId || a.tempCreatorId || null;
  if (Array.isArray(advancedData.tempChannels)) a.tempChannels = clone(advancedData.tempChannels);
  if (typeof advancedData.prefix === 'string' && advancedData.prefix.length <= 3) a.prefix = advancedData.prefix;
  if (advancedData.stats) a.stats = { ...(a.stats||{}), ...clone(advancedData.stats) };
  if (Object.keys(anime).length) a.anime = clone(anime);
  if (Array.isArray(social.sources)) a.social = clone(social.sources);
  if (Array.isArray(rss.sources)) a.feeds = rss.sources.map((x, index) => ({
    ...x,
    id: x.id || index + 1,
    type: x.type || 'rss',
    source: x.source || x.url || '',
    url: x.url || x.source || '',
    channelId: x.channelId || '',
    roleId: x.roleId || null
  }));
  ad.write();

  const mu = require('./music-store'), mRoot = mu.read(), m = mRoot.guilds[gid] ||= {};
  if (music.settings) {
    const settings = clone(music.settings);
    settings.equalizer = { bass:Number(settings.bass||0),mid:Number(settings.mid||0),treble:Number(settings.treble||0) };
    mRoot.guilds[gid] = { ...m, settings:{ ...(m.settings||{}), ...settings },
      history:tracksForWindows(music.history), playlists:playlistTracksForWindows(music.playlists), stats:obj(music.stats),
      session:sessionForWindows(music.session), lastSession:sessionForWindows(music.lastSession || music.session) };
  }
  mu.write();

  const tg = read('telegram.json', {guilds:{},pending:[]}); tg.guilds ||= {};
  if (Array.isArray(telegram.bridges)) tg.guilds[gid] = { ...(tg.guilds[gid]||{}), bridges:telegram.bridges.map(x => ({...x,telegramChatId:x.chatId})) };
  const tExtra = obj(extras['telegram-bridge-data.json']);
  if (Array.isArray(tExtra.pending)) tg.pending = [...arr(tg.pending).filter(x => x.guildId !== gid), ...tExtra.pending.filter(x => x.guildId === gid)];
  write('telegram.json',tg);
  require('./telegram-bridge').reload();

  const notify = read('notification-center.json', {guilds:{},pending:[]}); notify.guilds ||= {}; notify.guilds[gid] ||= {};
  notify.guilds[gid].quiet = {enabled:Boolean(notification.enabled),start:notification.start||'23:00',end:notification.end||'07:00',timezone:notification.timeZone||'Asia/Kuala_Lumpur'};
  const nExtra = obj(extras['notification-data.json']);
  if (Array.isArray(nExtra.pending)) {
    const localOnly = arr(notify.pending).filter(x => x.guildId === gid && (
      arr(x.payload?.files).length > 0 || arr(x.payload?.embeds).length > 0 ||
      arr(x.payload?.components).length > 0 || typeof x.payload?.content !== 'string' ||
      x.payload.content.length === 0
    ));
    const keepOtherGuilds = arr(notify.pending).filter(x => x.guildId !== gid);
    const remoteText = nExtra.pending.map(x => ({
      ...x,
      payload: { content:x.content, allowedMentions:{ roles:arr(x.allowedRoleIds), users:arr(x.allowedUserIds) } }
    }));
    notify.pending = [...keepOtherGuilds, ...remoteText, ...localOnly];
  }
  write('notification-center.json',notify);
  require('./notification-center').reload();
  ft.reload(); mu.reload();
}

function metadata() { const x = read(META, {guilds:{}}); x.guilds ||= {}; return x; }
function telegramMessageMedia(message) {
  if (Array.isArray(message.photo) && message.photo.length) {
    const item = message.photo[message.photo.length - 1];
    return { fileId:item.file_id, fileName:'telegram-' + message.message_id + '.jpg', mimeType:'image/jpeg', fileSize:item.file_size || null, label:'Photo' };
  }
  const choices = [
    ['video','Video','.mp4'], ['animation','Animation','.mp4'], ['document','Document','.bin'],
    ['audio','Audio','.mp3'], ['voice','Voice','.ogg'], ['video_note','Video note','.mp4'], ['sticker','Sticker','.webp']
  ];
  for (const [field,label,extension] of choices) {
    const item = message[field];
    if (!item?.file_id) continue;
    return {
      fileId:item.file_id,
      fileName:item.file_name || ('telegram-' + message.message_id + extension),
      mimeType:item.mime_type || null,
      fileSize:item.file_size || null,
      label
    };
  }
  return null;
}

function telegramPendingForShared(item) {
  const message = obj(item.message);
  const chat = obj(message.chat);
  return {
    id:item.id, guildId:item.guildId, bridgeId:item.bridgeId,
    updateId:Number(item.updateId || 0), messageId:Number(message.message_id || 0),
    chatId:String(chat.id || item.telegramChatId || ''),
    title:String(chat.title || chat.username || 'Telegram'),
    text:String(message.text || message.caption || ''),
    publishedAt:Number(message.date || 0) * 1000,
    publicUrl:chat.username && message.message_id ? 'https://t.me/' + chat.username + '/' + message.message_id : null,
    expiresAt:Number(item.expiresAt || 0), attempts:Number(item.attempts || 0),
    lastError:item.lastError || null, media:telegramMessageMedia(message)
  };
}

function telegramPendingForWindows(item) {
  const media = obj(item.media);
  const message = {
    message_id:Number(item.messageId || 0),
    date:Math.floor(Number(item.publishedAt || 0) / 1000),
    chat:{ id:String(item.chatId || ''), title:item.title || 'Telegram' },
    text:item.text || ''
  };
  const publicMatch = String(item.publicUrl || '').match(/^https:\/\/t\.me\/([^/]+)\/(\d+)$/);
  if (publicMatch) {
    message.chat.username = publicMatch[1];
    if (!message.message_id) message.message_id = Number(publicMatch[2]);
  }
  if (media.fileId) {
    const record = {
      file_id:media.fileId, file_name:media.fileName,
      mime_type:media.mimeType || undefined, file_size:media.fileSize || undefined
    };
    const type = String(media.label || '').toLowerCase();
    if (type === 'photo') message.photo = [record];
    else if (type === 'video') message.video = record;
    else if (type === 'animation') message.animation = record;
    else if (type === 'document') message.document = record;
    else if (type === 'audio') message.audio = record;
    else if (type === 'voice') message.voice = record;
    else if (type === 'video note') message.video_note = record;
    else if (type === 'sticker') message.sticker = record;
  }
  return {
    id:item.id, guildId:item.guildId, bridgeId:item.bridgeId,
    updateId:Number(item.updateId || 0), telegramChatId:String(item.chatId || ''),
    message, queuedAt:Number(item.publishedAt || Date.now()),
    expiresAt:Number(item.expiresAt || 0), attempts:Number(item.attempts || 0),
    lastError:item.lastError || null
  };
}

function exportGlobal() {
  const music = read('music.json', {});
  const features = read('features.json', {});
  const telegram = read('telegram.json', {});
  const musicUsers = {};
  for (const [userId, user] of Object.entries(obj(music.users))) {
    musicUsers[userId] = { favorites: tracksForAndroid(user.favorites) };
  }
  const watchlists = {};
  for (const [userId, user] of Object.entries(obj(features.users))) {
    const raw = user.watchlist;
    watchlists[userId] = Array.isArray(raw) ? raw : Object.values(obj(raw));
  }
  return {
    format: 'kirin-bot-global-state',
    version: 1,
    musicUsers,
    watchlists,
    nextReminderId: Number(telegram.nextReminderId || 0),
    telegram: {
      lastUpdateId: telegram.lastUpdateId == null ? null : Number(telegram.lastUpdateId),
      seenChats: arr(telegram.seenChats).map(x => ({ chatId:String(x.id || x.chatId || ''), title:x.title || '', username:x.username || null, chatType:x.type || x.chatType || 'channel', lastSeenAt:Number(x.lastSeenAt || 0), lastUpdateId:x.lastUpdateId ?? null })),
      pending: arr(telegram.pending).map(telegramPendingForShared).filter(x => x.id && x.guildId && x.chatId)
    }
  };
}

function importGlobal(payload) {
  const musicRoot = read('music.json', { guilds: {}, users: {} });
  const existingMusicUsers = obj(musicRoot.users);
  const musicUsers = {};
  for (const [userId, incoming] of Object.entries(obj(payload.musicUsers))) {
    const user = { ...obj(existingMusicUsers[userId]) };
    if (Array.isArray(incoming.favorites)) user.favorites = tracksForWindows(incoming.favorites);
    musicUsers[userId] = user;
  }
  musicRoot.users = musicUsers;
  write('music.json', musicRoot);

  const featureRoot = read('features.json', { guilds: {}, users: {} });
  const existingFeatureUsers = obj(featureRoot.users);
  const featureUsers = {};
  for (const [userId, incoming] of Object.entries(obj(payload.watchlists))) {
    const items = arr(incoming);
    featureUsers[userId] = {
      ...obj(existingFeatureUsers[userId]),
      watchlist: Object.fromEntries(items.filter(x => x && x.id != null).map(x => [String(x.id), clone(x)]))
    };
  }
  featureRoot.users = featureUsers;
  write('features.json', featureRoot);

  const telegramRoot = read('telegram.json', { guilds: {}, pending: [], seenChats: [] });
  telegramRoot.nextReminderId = Math.max(Number(telegramRoot.nextReminderId || 0), Number(payload.nextReminderId || 0));
  const tg = obj(payload.telegram);
  if (tg.lastUpdateId != null && Number(tg.lastUpdateId) >= 0) {
    telegramRoot.lastUpdateId = Math.max(Number(telegramRoot.lastUpdateId || 0), Number(tg.lastUpdateId));
  }
  telegramRoot.seenChats = arr(tg.seenChats).map(x => ({ id:String(x.chatId || x.id || ''), title:x.title || '', username:x.username || null, type:x.chatType || x.type || 'channel', lastSeenAt:Number(x.lastSeenAt || 0), lastUpdateId:x.lastUpdateId ?? null }));
  telegramRoot.pending = arr(tg.pending).map(telegramPendingForWindows);
  write('telegram.json', telegramRoot);
  require('./telegram-bridge').reload();
  require('./music-store').reload();
  require('./feature-store').reload();
}

async function syncGlobal() {
  const meta = metadata();
  const base = meta.global?.base || null;
  const local = exportGlobal();
  const route = '/v1/sync/global-state/root';
  for (let attempt = 0; attempt < 4; attempt++) {
    const remote = await request(route);
    if (!remote.record) {
      const put = await request(route, 'PUT', { payload: local, expectedRevision: 0 });
      if (put.conflict) continue;
      meta.global = { base: local, revision: put.revision || 1 };
      write(META, meta);
      return 'uploaded';
    }
    const value = remote.record.payload || {};
    const known = base && typeof base === 'object';
    const localChanged = known && !same(local, base);
    const remoteChanged = known && !same(value, base);
    let next;
    if (!known) next = merge(local, value, undefined, false);
    else if (localChanged && !remoteChanged) next = local;
    else if (!localChanged && remoteChanged) next = value;
    else if (!localChanged && !remoteChanged) next = value;
    else next = merge(local, value, base, true);
    if (!same(next, value)) {
      const put = await request(route, 'PUT', { payload: next, expectedRevision: Number(remote.record.revision || 0) });
      if (put.conflict) continue;
      meta.global = { base: next, revision: Number(put.revision || 0) };
    } else {
      meta.global = { base: next, revision: Number(remote.record.revision || 0) };
    }
    if (!same(next, local)) importGlobal(next);
    write(META, meta);
    return localChanged ? 'merged' : 'downloaded';
  }
  throw new Error('Global Cloud Sync record changed repeatedly.');
}

async function syncGuild(gid) {
  const meta = metadata(), base = meta.guilds[gid]?.base || null, local = exportGuild(gid);
  const route = '/v1/sync/guild-state/' + encodeURIComponent(gid);
  for (let attempt=0; attempt<4; attempt++) {
    const remote = await request(route);
    if (!remote.record) {
      const put = await request(route,'PUT',{payload:local,expectedRevision:0});
      if (put.conflict) continue;
      meta.guilds[gid]={base:local,revision:put.revision||1}; write(META,meta);
      return 'uploaded';
    }
    const value = remote.record.payload;
    const known = base && typeof base === 'object';
    const localChanged = known && !same(local,base);
    const remoteChanged = known && !same(value,base);
    let next;
    if (!known) next = merge(local,value,undefined,false);
    else if (localChanged && !remoteChanged) next = local;
    else if (!localChanged && remoteChanged) next = value;
    else if (!localChanged && !remoteChanged) next = value;
    else next = merge(local,value,base,true);
    if (!same(next,value)) {
      const put = await request(route,'PUT',{payload:next,expectedRevision:Number(remote.record.revision||0)});
      if (put.conflict) continue;
    }
    if (!same(next,local)) importGuild(gid,next);
    meta.guilds[gid]={base:next,revision:Number(remote.record.revision||0)+(same(next,value)?0:1)};
    write(META,meta);
    return localChanged ? 'merged' : 'downloaded';
  }
  throw new Error('Cloud record changed repeatedly for server ' + gid);
}

async function syncAll(client) {
  if (!credentials()) return { configured:false, synced:0, errors:[] };
  const ids = new Set([...client.guilds.cache.keys(), ...Object.keys(read('settings.json')),
    ...Object.keys(require('./advanced-store').read().guilds || {})]);
  let synced=0; const errors=[];
  for (const gid of ids) {
    if (!/^\d{17,20}$/.test(gid)) continue;
    try { await syncGuild(gid); synced++; } catch (e) { errors.push(gid + ': ' + e.message); }
  }
  try { await syncGlobal(); } catch (e) { errors.push('global: ' + e.message); }
  return { configured:true, synced, errors };
}
module.exports = { syncAll, syncGuild, exportGuild, importGuild, exportGlobal, importGlobal, syncGlobal, mergeSnapshots: merge };
