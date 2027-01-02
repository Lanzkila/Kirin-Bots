const fs = require('node:fs');
const path = require('node:path');

const file = path.join(__dirname, '..', '..', 'data', 'features.json');
let cache = null;

const DEFAULT_AUTOMOD = {
  spam: false,
  duplicates: false,
  mentions: false,
  invites: false,
  caps: false
};

function fresh() {
  return { guilds: {}, users: {}, tempRoles: [], pendingDeletes: [] };
}

function read() {
  if (cache) return cache;
  try { cache = JSON.parse(fs.readFileSync(file, 'utf8')); }
  catch { cache = fresh(); }
  cache.guilds ||= {};
  cache.users ||= {};
  cache.tempRoles ||= [];
  cache.pendingDeletes ||= [];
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

function guild(gid) {
  const g = read().guilds[gid] ||= {};
  g.settings ||= {
    suggestionChannelId: null,
    ticketCategoryId: null,
    automod: { ...DEFAULT_AUTOMOD }
  };
  g.settings.automod = { ...DEFAULT_AUTOMOD, ...(g.settings.automod || {}) };
  g.suggestions ||= { counter: 0, items: {} };
  g.tickets ||= { counter: 0, channels: {}, users: {} };
  g.cases ||= { counter: 0, items: {} };
  g.roleMenus ||= {};
  return g;
}

function user(uid) {
  const u = read().users[uid] ||= {};
  u.watchlist ||= {};
  return u;
}

function settings(gid) {
  return guild(gid).settings;
}

function updateSettings(gid, patch) {
  const s = settings(gid);
  if (patch.automod) s.automod = { ...s.automod, ...patch.automod };
  const rest = { ...patch };
  delete rest.automod;
  Object.assign(s, rest);
  write();
  return s;
}

function addWatch(uid, item) {
  user(uid).watchlist[String(item.id)] = { ...item, savedAt: Date.now() };
  write();
  return user(uid).watchlist[String(item.id)];
}

function removeWatch(uid, id) {
  const bucket = user(uid).watchlist;
  const key = String(id);
  if (!bucket[key]) return false;
  delete bucket[key];
  write();
  return true;
}

function updateWatch(uid, id, patch) {
  const item = user(uid).watchlist[String(id)];
  if (!item) return null;
  Object.assign(item, patch, { updatedAt: Date.now() });
  write();
  return item;
}

function watchlist(uid) {
  return Object.values(user(uid).watchlist).sort((a, b) => (b.savedAt || 0) - (a.savedAt || 0));
}

function createSuggestion(gid, data) {
  const bucket = guild(gid).suggestions;
  const id = ++bucket.counter;
  bucket.items[id] = {
    id,
    status: 'pending',
    up: [],
    down: [],
    createdAt: Date.now(),
    ...data
  };
  write();
  return bucket.items[id];
}

function suggestion(gid, id) {
  return guild(gid).suggestions.items[String(id)] || null;
}

function voteSuggestion(gid, id, uid, direction) {
  const item = suggestion(gid, id);
  if (!item) return null;
  item.up = (item.up || []).filter(x => x !== uid);
  item.down = (item.down || []).filter(x => x !== uid);
  if (direction === 'up') item.up.push(uid);
  if (direction === 'down') item.down.push(uid);
  write();
  return item;
}

function setSuggestionStatus(gid, id, status) {
  const item = suggestion(gid, id);
  if (!item) return null;
  item.status = status;
  item.updatedAt = Date.now();
  write();
  return item;
}

function openTicket(gid, uid, channelId) {
  const t = guild(gid).tickets;
  const id = ++t.counter;
  const item = { id, uid, channelId, openedAt: Date.now(), status: 'open' };
  t.channels[channelId] = item;
  t.users[uid] = channelId;
  write();
  return item;
}

function ticketByChannel(gid, channelId) {
  return guild(gid).tickets.channels[channelId] || null;
}

function ticketByUser(gid, uid) {
  const t = guild(gid).tickets;
  const channelId = t.users[uid];
  return channelId ? t.channels[channelId] || null : null;
}

function closeTicket(gid, channelId) {
  const t = guild(gid).tickets;
  const item = t.channels[channelId];
  if (!item) return null;
  item.status = 'closed';
  item.closedAt = Date.now();
  delete t.users[item.uid];
  delete t.channels[channelId];
  write();
  return item;
}

function recordCase(gid, data) {
  const c = guild(gid).cases;
  const id = ++c.counter;
  c.items[id] = { id, at: Date.now(), ...data };
  write();
  return c.items[id];
}

function getCase(gid, id) {
  return guild(gid).cases.items[String(id)] || null;
}

function casesFor(gid, uid, limit = 20) {
  return Object.values(guild(gid).cases.items)
    .filter(item => item.targetId === uid)
    .sort((a, b) => b.id - a.id)
    .slice(0, limit);
}

function deleteCase(gid, id) {
  const items = guild(gid).cases.items;
  if (!items[String(id)]) return false;
  delete items[String(id)];
  write();
  return true;
}

function setRoleMenu(gid, messageId, roles) {
  guild(gid).roleMenus[messageId] = { roles, createdAt: Date.now() };
  write();
}

function roleMenu(gid, messageId) {
  return guild(gid).roleMenus[messageId] || null;
}

function addTempRole(item) {
  read().tempRoles.push(item);
  write();
  return item;
}

function dueTempRoles(now = Date.now()) {
  return read().tempRoles.filter(item => item.expiresAt <= now);
}

function removeTempRole(item) {
  const list = read().tempRoles;
  const index = list.findIndex(x => x.guildId === item.guildId && x.userId === item.userId && x.roleId === item.roleId && x.expiresAt === item.expiresAt);
  if (index >= 0) list.splice(index, 1);
  write();
}


function addPendingDelete(item) {
  read().pendingDeletes.push(item);
  write();
  return item;
}

function duePendingDeletes(now = Date.now()) {
  return read().pendingDeletes.filter(item => Number(item.at || 0) <= now);
}

function removePendingDelete(item) {
  const list = read().pendingDeletes;
  const index = list.findIndex(x => x.guildId === item.guildId && x.channelId === item.channelId && Number(x.at || 0) === Number(item.at || 0));
  if (index >= 0) list.splice(index, 1);
  write();
}

function exportGuild(gid) {
  const g = guild(gid);
  return {
    settings: JSON.parse(JSON.stringify(g.settings)),
    roleMenus: JSON.parse(JSON.stringify(g.roleMenus || {}))
  };
}

function importGuild(gid, data = {}) {
  const g = guild(gid);
  if (data.settings) g.settings = {
    ...g.settings,
    ...data.settings,
    automod: { ...DEFAULT_AUTOMOD, ...(g.settings.automod || {}), ...(data.settings.automod || {}) }
  };
  if (data.roleMenus && typeof data.roleMenus === 'object') g.roleMenus = data.roleMenus;
  write();
  return g;
}

function cleanup() {
  const now = Date.now();
  let removed = 0;
  for (const g of Object.values(read().guilds)) {
    const items = g.suggestions?.items || {};
    for (const [id, item] of Object.entries(items)) {
      if ((item.createdAt || 0) < now - 180 * 24 * 60 * 60_000) {
        delete items[id];
        removed++;
      }
    }
  }
  write();
  return removed;
}

module.exports = {
  read, reload, write, guild, user, settings, updateSettings,
  addWatch, removeWatch, updateWatch, watchlist,
  createSuggestion, suggestion, voteSuggestion, setSuggestionStatus,
  openTicket, ticketByChannel, ticketByUser, closeTicket,
  recordCase, getCase, casesFor, deleteCase,
  setRoleMenu, roleMenu,
  addTempRole, dueTempRoles, removeTempRole,
  addPendingDelete, duePendingDeletes, removePendingDelete,
  exportGuild, importGuild, cleanup
};
