const fs = require('node:fs');
const path = require('node:path');
const file = path.join(__dirname, '..', '..', 'data', 'advanced.json');
let db;

function fresh() {
  return { guilds: {}, reminders: [], voiceSessions: {} };
}

function read() {
  if (db) return db;
  try { db = JSON.parse(fs.readFileSync(file, 'utf8')); }
  catch { db = fresh(); }
  db.guilds ||= {};
  db.reminders ||= [];
  db.voiceSessions ||= {};
  return db;
}

function write() {
  fs.mkdirSync(path.dirname(file), { recursive: true });
  const t = `${file}.tmp`;
  fs.writeFileSync(t, JSON.stringify(read(), null, 2));
  fs.renameSync(t, file);
}

function guild(id) {
  const d = read();
  const g = d.guilds[id] ||= { users: {}, feeds: [], seen: {}, stats: { messages: 0, voiceMinutes: 0 } };
  g.users ||= {};
  g.feeds ||= [];
  g.seen ||= {};
  g.stats ||= { messages: 0, voiceMinutes: 0 };
  g.stats.messages = Number(g.stats.messages || 0);
  g.stats.voiceMinutes = Number(g.stats.voiceMinutes || 0);
  return g;
}

function user(gid, uid) {
  const g = guild(gid);
  return g.users[uid] ||= { xp: 0, chatXp: 0, voiceXp: 0, lastChat: 0 };
}

function addXp(gid, uid, amount, type) {
  const safeAmount = Math.max(0, Number(amount || 0));
  const u = user(gid, uid);
  u.xp += safeAmount;
  u[type === 'voice' ? 'voiceXp' : 'chatXp'] += safeAmount;
  if (type === 'chat') guild(gid).stats.messages++;
  else guild(gid).stats.voiceMinutes += Math.max(0, Math.floor(safeAmount / 5));
  write();
  return u;
}

function addVoiceMinutes(gid, uid, minutes) {
  const mins = Math.max(0, Math.floor(Number(minutes || 0)));
  if (!mins) return user(gid, uid);
  const u = user(gid, uid);
  const xp = mins * 5;
  u.xp += xp;
  u.voiceXp += xp;
  guild(gid).stats.voiceMinutes += mins;
  write();
  return u;
}

function voiceKey(gid, uid) {
  return `${gid}:${uid}`;
}

function startVoiceSession(gid, uid, channelId, at = Date.now()) {
  const key = voiceKey(gid, uid);
  const now = Number(at || Date.now());
  const old = read().voiceSessions[key];
  if (old) {
    old.channelId = channelId || old.channelId || null;
    old.lastSeenAt = now;
    write();
    return old;
  }
  const session = {
    guildId: gid,
    userId: uid,
    channelId: channelId || null,
    startedAt: now,
    checkpointAt: now,
    lastSeenAt: now
  };
  read().voiceSessions[key] = session;
  write();
  return session;
}

function getVoiceSession(gid, uid) {
  return read().voiceSessions[voiceKey(gid, uid)] || null;
}

function checkpointVoiceSession(gid, uid, now = Date.now()) {
  const session = getVoiceSession(gid, uid);
  if (!session) return { minutes: 0, session: null };
  const current = Number(now || Date.now());
  const base = Number(session.checkpointAt || session.startedAt || current);
  const minutes = Math.max(0, Math.floor((current - base) / 60_000));
  if (minutes > 0) {
    const u = user(gid, uid);
    const xp = minutes * 5;
    u.xp += xp;
    u.voiceXp += xp;
    guild(gid).stats.voiceMinutes += minutes;
    session.checkpointAt = base + minutes * 60_000;
  }
  session.lastSeenAt = current;
  write();
  return { minutes, session };
}

function updateVoiceSession(gid, uid, channelId, now = Date.now()) {
  let session = getVoiceSession(gid, uid);
  if (!session) return startVoiceSession(gid, uid, channelId, now);
  checkpointVoiceSession(gid, uid, now);
  session = getVoiceSession(gid, uid);
  session.channelId = channelId || null;
  session.lastSeenAt = Number(now || Date.now());
  write();
  return session;
}

function endVoiceSession(gid, uid, now = Date.now()) {
  const key = voiceKey(gid, uid);
  const result = checkpointVoiceSession(gid, uid, now);
  delete read().voiceSessions[key];
  write();
  return result;
}

function voiceSessions() {
  return Object.values(read().voiceSessions || {}).map(x => ({ ...x }));
}

function clearVoiceSession(gid, uid) {
  const key = voiceKey(gid, uid);
  if (!read().voiceSessions[key]) return false;
  delete read().voiceSessions[key];
  write();
  return true;
}

function level(xp) { return Math.floor(Math.sqrt(xp / 100)); }

module.exports = {
  read, write, guild, user, addXp, addVoiceMinutes, level,
  startVoiceSession, getVoiceSession, checkpointVoiceSession,
  updateVoiceSession, endVoiceSession, voiceSessions, clearVoiceSession
};
