const fs = require('fs');
const path = require('path');
const crypto = require('crypto');
const { EmbedBuilder, MessageFlags } = require('discord.js');
const advancedStore = require('../storage/advanced-store');
const feeds = require('../feeds');
const { getSettings } = require('../core/settings-store');
const fullBackup = require('../backup/full-backup');
const kirinBackup = require('../backup/kirin-backup');

const DATA_DIR = path.join(__dirname, '..', '..', 'data');
const DATA_FILE = path.join(DATA_DIR, 'notification-center.json');
const FILE_DIR = path.join(DATA_DIR, 'notification-pending');
// Retention for notifications already stored in Kirin's local Quiet Hours queue.
const LOCAL_RETENTION_MS = 7 * 24 * 60 * 60 * 1000;
const DEFAULT_TIMEZONE = process.env.BOT_TIMEZONE || 'Asia/Kuala_Lumpur';
const MAX_QUEUE_SEND_PER_FLUSH = 30;
const MAX_LOG = 200;

function defaults() {
  return {
    version: 1,
    guilds: {},
    pending: [],
    deliveryLog: [],
    runtime: {
      lastHeartbeatAt: null,
      lastStartupAt: null,
      lastOfflineMs: null,
      lastExpiredOnStartup: 0
    }
  };
}

function ensureFiles() {
  fs.mkdirSync(DATA_DIR, { recursive: true });
  fs.mkdirSync(FILE_DIR, { recursive: true });
  if (!fs.existsSync(DATA_FILE)) fs.writeFileSync(DATA_FILE, JSON.stringify(defaults(), null, 2));
}

function readState() {
  ensureFiles();
  try {
    const raw = JSON.parse(fs.readFileSync(DATA_FILE, 'utf8'));
    return {
      ...defaults(),
      ...raw,
      guilds: raw.guilds && typeof raw.guilds === 'object' ? raw.guilds : {},
      pending: Array.isArray(raw.pending) ? raw.pending : [],
      deliveryLog: Array.isArray(raw.deliveryLog) ? raw.deliveryLog : [],
      runtime: { ...defaults().runtime, ...(raw.runtime || {}) }
    };
  } catch {
    return defaults();
  }
}

let state = readState();
let previousHeartbeatAt = state.runtime.lastHeartbeatAt || null;
let flushing = false;

function reload() {
  state = readState();
  previousHeartbeatAt = state.runtime.lastHeartbeatAt || null;
  return state;
}

function write() {
  ensureFiles();
  const temp = `${DATA_FILE}.tmp`;
  fs.writeFileSync(temp, JSON.stringify(state, null, 2));
  fs.renameSync(temp, DATA_FILE);
}

function guildState(guildId) {
  if (!state.guilds[guildId]) {
    state.guilds[guildId] = {
      quiet: { enabled: false, start: '23:00', end: '07:00', timezone: DEFAULT_TIMEZONE }
    };
  }
  const g = state.guilds[guildId];
  g.quiet ||= { enabled: false, start: '23:00', end: '07:00', timezone: DEFAULT_TIMEZONE };
  return g;
}

function validateTime(value) {
  const match = /^(\d{1,2}):(\d{2})$/.exec(String(value || '').trim());
  if (!match) throw new Error('Format masa mesti HH:MM, contoh 23:00 atau 07:30.');
  const hour = Number(match[1]);
  const minute = Number(match[2]);
  if (hour < 0 || hour > 23 || minute < 0 || minute > 59) throw new Error('Masa tidak sah. Gunakan 00:00 hingga 23:59.');
  return `${String(hour).padStart(2, '0')}:${String(minute).padStart(2, '0')}`;
}

function validateTimezone(value) {
  const zone = String(value || '').trim() || DEFAULT_TIMEZONE;
  try { new Intl.DateTimeFormat('en-US', { timeZone: zone }).format(new Date()); }
  catch { throw new Error('Timezone tidak sah. Guna nama IANA seperti Asia/Kuala_Lumpur atau Asia/Tokyo.'); }
  return zone;
}

function minuteOfDayInZone(timeZone, date = new Date()) {
  const parts = new Intl.DateTimeFormat('en-GB', {
    timeZone,
    hour: '2-digit',
    minute: '2-digit',
    hourCycle: 'h23'
  }).formatToParts(date);
  const hour = Number(parts.find(x => x.type === 'hour')?.value || 0);
  const minute = Number(parts.find(x => x.type === 'minute')?.value || 0);
  return hour * 60 + minute;
}

function timeToMinutes(value) {
  const [h, m] = value.split(':').map(Number);
  return h * 60 + m;
}

function isQuiet(guildId, date = new Date()) {
  const quiet = guildState(guildId).quiet;
  if (!quiet.enabled) return false;
  const current = minuteOfDayInZone(quiet.timezone, date);
  const start = timeToMinutes(quiet.start);
  const end = timeToMinutes(quiet.end);
  if (start === end) return true;
  if (start < end) return current >= start && current < end;
  return current >= start || current < end;
}

function normalizeJson(value) {
  if (value === undefined) return undefined;
  if (value === null) return null;
  if (typeof value?.toJSON === 'function') return value.toJSON();
  if (Array.isArray(value)) return value.map(normalizeJson);
  if (typeof value === 'object') {
    const out = {};
    for (const [key, item] of Object.entries(value)) {
      if (typeof item === 'function' || item === undefined) continue;
      out[key] = normalizeJson(item);
    }
    return out;
  }
  return value;
}

function safeFileName(name) {
  return String(name || 'attachment.bin').replace(/[\\/:*?"<>|\x00-\x1F]/g, '_').slice(0, 120) || 'attachment.bin';
}

function persistAttachment(file, queueId, index) {
  const attachment = file?.attachment ?? file;
  const name = safeFileName(file?.name || file?.filename || `attachment-${index}.bin`);
  const diskName = `${queueId}-${index}-${name}`;
  const abs = path.join(FILE_DIR, diskName);

  if (Buffer.isBuffer(attachment)) {
    fs.writeFileSync(abs, attachment);
    return { path: abs, name };
  }
  if (attachment instanceof Uint8Array) {
    fs.writeFileSync(abs, Buffer.from(attachment));
    return { path: abs, name };
  }
  if (typeof attachment === 'string' && fs.existsSync(attachment)) {
    fs.copyFileSync(attachment, abs);
    return { path: abs, name };
  }
  return null;
}

function serializePayload(payload, queueId) {
  const body = typeof payload === 'string' ? { content: payload } : { ...(payload || {}) };
  const files = [];
  for (const [index, file] of (body.files || []).entries()) {
    try {
      const saved = persistAttachment(file, queueId, index);
      if (saved) files.push(saved);
    } catch (error) {
      console.error('Quiet queue attachment:', error.message);
    }
  }
  delete body.files;
  return {
    content: body.content,
    flags: normalizeJson(body.flags),
    embeds: normalizeJson(body.embeds || []),
    components: normalizeJson(body.components || []),
    allowedMentions: normalizeJson(body.allowedMentions),
    files
  };
}

function deserializePayload(payload) {
  const out = {};
  if (payload.content !== undefined) out.content = payload.content;
  if (payload.flags !== undefined) out.flags = payload.flags;
  if (payload.embeds?.length) out.embeds = payload.embeds;
  if (payload.components?.length) out.components = payload.components;
  if (payload.allowedMentions) out.allowedMentions = payload.allowedMentions;
  if (payload.files?.length) {
    out.files = payload.files.filter(file => fs.existsSync(file.path)).map(file => ({ attachment: file.path, name: file.name }));
  }
  return out;
}

function cleanupFiles(item) {
  for (const file of item?.payload?.files || []) {
    try { if (file.path && fs.existsSync(file.path)) fs.unlinkSync(file.path); } catch {}
  }
}

function logDelivery(guildId, source, status, extra = {}) {
  state.deliveryLog.push({ at: Date.now(), guildId, source, status, ...extra });
  if (state.deliveryLog.length > MAX_LOG) state.deliveryLog = state.deliveryLog.slice(-MAX_LOG);
}

function queueNotification(channel, payload, source) {
  const guildId = channel.guildId || channel.guild?.id;
  if (!guildId) return null;
  const id = crypto.randomUUID();
  const createdAt = Date.now();
  const item = {
    id,
    guildId,
    channelId: channel.id,
    source,
    createdAt,
    expiresAt: createdAt + LOCAL_RETENTION_MS,
    payload: serializePayload(payload, id),
    attempts: 0,
    lastError: null
  };
  state.pending.push(item);
  logDelivery(guildId, source, 'queued', { channelId: channel.id });
  write();
  return item;
}

async function sendOrQueue(channel, payload, source = 'Notification') {
  const guildId = channel.guildId || channel.guild?.id;
  if (guildId && isQuiet(guildId)) {
    const item = queueNotification(channel, payload, source);
    return { id: `quiet-${item?.id || 'queued'}`, queued: true };
  }
  try {
    const sent = await channel.send(payload);
    if (guildId) {
      logDelivery(guildId, source, 'sent', { channelId: channel.id, messageId: sent?.id || null });
      write();
    }
    return sent;
  } catch (error) {
    if (guildId) {
      logDelivery(guildId, source, 'failed', { channelId: channel.id, error: String(error.message || error).slice(0, 300) });
      write();
    }
    throw error;
  }
}

function bindValue(target, prop, receiver) {
  const value = Reflect.get(target, prop, receiver);
  return typeof value === 'function' ? value.bind(target) : value;
}

function wrapChannel(channel, source) {
  if (!channel) return channel;
  return new Proxy(channel, {
    get(target, prop, receiver) {
      if (prop === 'send') return payload => sendOrQueue(target, payload, source);
      return bindValue(target, prop, receiver);
    }
  });
}

function wrapChannelManager(manager, source) {
  if (!manager) return manager;
  return new Proxy(manager, {
    get(target, prop, receiver) {
      if (prop === 'cache') {
        return new Proxy(target.cache, {
          get(cache, cacheProp, cacheReceiver) {
            if (cacheProp === 'get') return id => wrapChannel(cache.get(id), source);
            return bindValue(cache, cacheProp, cacheReceiver);
          }
        });
      }
      if (prop === 'fetch') {
        return async (...args) => wrapChannel(await target.fetch(...args), source);
      }
      return bindValue(target, prop, receiver);
    }
  });
}

function wrapGuild(guild, source) {
  if (!guild) return guild;
  return new Proxy(guild, {
    get(target, prop, receiver) {
      if (prop === 'channels') return wrapChannelManager(target.channels, source);
      return bindValue(target, prop, receiver);
    }
  });
}

function wrapClient(client, source = 'Notification') {
  return new Proxy(client, {
    get(target, prop, receiver) {
      if (prop === 'guilds') {
        return new Proxy(target.guilds, {
          get(manager, managerProp, managerReceiver) {
            if (managerProp === 'cache') {
              return new Proxy(manager.cache, {
                get(cache, cacheProp, cacheReceiver) {
                  if (cacheProp === 'get') return id => wrapGuild(cache.get(id), source);
                  return bindValue(cache, cacheProp, cacheReceiver);
                }
              });
            }
            return bindValue(manager, managerProp, managerReceiver);
          }
        });
      }
      if (prop === 'channels') return wrapChannelManager(target.channels, source);
      return bindValue(target, prop, receiver);
    }
  });
}

function cleanupExpired() {
  const now = Date.now();
  let removed = 0;
  state.pending = state.pending.filter(item => {
    if (now <= Number(item.expiresAt || 0)) return true;
    cleanupFiles(item);
    logDelivery(item.guildId, item.source, 'expired', { channelId: item.channelId });
    removed++;
    return false;
  });
  if (removed) write();
  return removed;
}

async function flush(client, { guildId = null, force = false } = {}) {
  if (flushing) return { sent: 0, expired: 0, failed: 0 };
  flushing = true;
  let sent = 0;
  let failed = 0;
  const expired = cleanupExpired();
  try {
    state.pending.sort((a, b) => a.createdAt - b.createdAt);
    for (let index = 0; index < state.pending.length && sent < MAX_QUEUE_SEND_PER_FLUSH;) {
      const item = state.pending[index];
      if (guildId && item.guildId !== guildId) { index++; continue; }
      if (!force && isQuiet(item.guildId)) { index++; continue; }

      const guild = client.guilds.cache.get(item.guildId);
      const channel = guild?.channels.cache.get(item.channelId) || await guild?.channels.fetch(item.channelId).catch(() => null);
      if (!channel?.isTextBased()) {
        item.attempts = Number(item.attempts || 0) + 1;
        item.lastError = 'Discord channel tidak dijumpai.';
        failed++;
        index++;
        continue;
      }

      try {
        const message = await channel.send(deserializePayload(item.payload));
        logDelivery(item.guildId, item.source, 'restored', { channelId: item.channelId, messageId: message?.id || null });
        cleanupFiles(item);
        state.pending.splice(index, 1);
        sent++;
        write();
        await new Promise(resolve => setTimeout(resolve, 350));
      } catch (error) {
        item.attempts = Number(item.attempts || 0) + 1;
        item.lastError = String(error.message || error).slice(0, 300);
        logDelivery(item.guildId, item.source, 'retry-failed', { channelId: item.channelId, error: item.lastError });
        write();
        failed++;
        index++;
      }
    }
  } finally {
    flushing = false;
  }
  return { sent, expired, failed };
}

function heartbeat() {
  state.runtime.lastHeartbeatAt = Date.now();
  write();
}

async function poll(client) {
  heartbeat();
  return flush(client);
}

function humanDuration(ms) {
  if (!Number.isFinite(ms) || ms < 0) return 'tidak diketahui';
  const totalMinutes = Math.floor(ms / 60_000);
  if (totalMinutes < 1) return '<1 minit';
  const days = Math.floor(totalMinutes / 1440);
  const hours = Math.floor((totalMinutes % 1440) / 60);
  const minutes = totalMinutes % 60;
  return [days ? `${days}h` : null, hours ? `${hours}j` : null, minutes ? `${minutes}m` : null].filter(Boolean).join(' ') || '<1 minit';
}

function quietText(guildId) {
  const q = guildState(guildId).quiet;
  if (!q.enabled) return 'OFF';
  return `${q.start} → ${q.end} (${q.timezone})${isQuiet(guildId) ? ' • aktif sekarang' : ''}`;
}

function stats(guildId = null) {
  const pending = guildId ? state.pending.filter(x => x.guildId === guildId) : state.pending;
  const recent = guildId ? state.deliveryLog.filter(x => x.guildId === guildId) : state.deliveryLog;
  return {
    pending: pending.length,
    sent: recent.filter(x => x.status === 'sent').length,
    restored: recent.filter(x => x.status === 'restored').length,
    failed: recent.filter(x => ['failed', 'retry-failed'].includes(x.status)).length,
    expired: recent.filter(x => x.status === 'expired').length,
    quiet: guildId ? quietText(guildId) : null,
    lastOfflineMs: state.runtime.lastOfflineMs,
    lastStartupAt: state.runtime.lastStartupAt
  };
}

async function startup(client, deps = {}) {
  const now = Date.now();
  const expired = cleanupExpired();
  const offlineMs = previousHeartbeatAt ? Math.max(0, now - previousHeartbeatAt) : null;
  state.runtime.lastOfflineMs = offlineMs;
  state.runtime.lastStartupAt = now;
  state.runtime.lastExpiredOnStartup = expired;
  state.runtime.lastHeartbeatAt = now;
  write();

  const restored = await flush(client);
  for (const guild of client.guilds.cache.values()) {
    const cfg = getSettings(guild.id);
    const channelId = cfg.errorLogChannelId || cfg.logChannelId;
    const channel = channelId && guild.channels.cache.get(channelId);
    if (!channel?.isTextBased()) continue;

    const local = stats(guild.id);
    const telegram = deps.telegramBridge?.stats?.(guild.id) || {};
    const health = deps.healthWatch?.lastStatus?.() || {};
    const healthSummary = Object.entries(health).length
      ? Object.entries(health).map(([name, value]) => `${value.ok ? '✅' : '❌'} ${name}`).join(' • ')
      : 'Health check sedang bermula';

    const embed = new EmbedBuilder()
      .setColor(0x57F287)
      .setTitle('🚀 Kirin Bot • Startup Summary')
      .setDescription('Bot hidup semula dan state persistent telah dimuat.')
      .addFields(
        { name: 'Offline', value: offlineMs === null ? 'Startup pertama / tiada checkpoint' : humanDuration(offlineMs), inline: true },
        { name: 'Quiet Queue', value: `${local.pending} pending`, inline: true },
        { name: 'Telegram Pending', value: String(telegram.pending ?? 0), inline: true },
        { name: 'Restore Sekarang', value: `${restored.sent} dihantar • ${expired + restored.expired} expired`, inline: true },
        { name: 'Quiet Hours', value: quietText(guild.id).slice(0, 1024), inline: false },
        { name: 'Service', value: healthSummary.slice(0, 1024), inline: false }
      )
      .setFooter({ text: 'Late queue local: sehingga 7 hari • Telegram server backlog: maksimum 24 jam' })
      .setTimestamp();
    await channel.send({ embeds: [embed] }).catch(() => {});
  }
  return { offlineMs, expired, restored };
}

function shutdown() {
  state.runtime.lastHeartbeatAt = Date.now();
  write();
}

async function isOwner(i) {
  const configured = String(process.env.BOT_OWNER_ID || '').split(',').map(x => x.trim()).filter(Boolean);
  if (configured.length) return configured.includes(i.user.id);
  const owner = i.client.application?.owner;
  if (owner?.id) return owner.id === i.user.id;
  if (owner?.members?.has) return owner.members.has(i.user.id);
  return i.guild?.ownerId === i.user.id;
}

function testPayload(source) {
  const now = new Date();
  const base = new EmbedBuilder().setTimestamp(now).setFooter({ text: 'Kirin Notification Test • TEST sahaja' });
  if (source === 'anilist') return { embeds: [base.setColor(0x4169E1).setAuthor({ name: 'AniList Airing • TEST' }).setTitle('Anime Example — Episode 7').setDescription('Contoh notifikasi airing AniList. Sistem sebenar akan guna anime yang dilanggan.') ] };
  if (source === 'mal') return { embeds: [base.setColor(0x2E51A2).setAuthor({ name: 'MyAnimeList News • TEST' }).setTitle('MAL News Test').setDescription('Contoh kad berita MyAnimeList.') ] };
  if (source === 'social' || source === 'notify') return { embeds: [base.setColor(0x5865F2).setAuthor({ name: 'Notify / Feeds • TEST' }).setTitle('Feed Notification Test').setDescription('Contoh notifikasi feed daripada platform yang didaftarkan melalui /notify add.') ] };
  if (source === 'telegram') return { embeds: [base.setColor(0x229ED9).setAuthor({ name: 'Telegram Bridge • TEST' }).setTitle('Telegram → Discord').setDescription('Contoh bridge Telegram. Test ini tidak memerlukan post Telegram sebenar.') ] };
  return { embeds: [base.setColor(0x5865F2).setAuthor({ name: 'Notify / Feeds • TEST' }).setTitle('Feed Notification Test').setDescription('Contoh notifikasi feed daripada platform yang didaftarkan melalui /notify add.') ] };
}

async function notificationTest(i) {
  const source = i.options.getString('source', true);
  const channel = i.options.getChannel('channel') || i.channel;
  if (!channel?.isTextBased()) throw new Error('Channel test mesti text channel.');
  const sources = source === 'all' ? ['anilist', 'mal', 'telegram', 'notify'] : [source];
  await i.deferReply({ flags: MessageFlags.Ephemeral });
  let sent = 0;
  for (const item of sources) {
    await channel.send(testPayload(item));
    sent++;
  }
  return i.editReply(`✅ ${sent} notification test dihantar ke <#${channel.id}>. Test bypass Quiet Hours supaya terus nampak.`);
}

function relativeTime(timestamp) {
  if (!timestamp) return 'belum';
  return `<t:${Math.floor(timestamp / 1000)}:R>`;
}

async function sourceHealth(i, deps) {
  await i.deferReply({ flags: MessageFlags.Ephemeral });
  const system = await deps.healthWatch?.checkAll?.().catch(() => ({})) || {};
  const tgHealth = await deps.telegramBridge?.health?.().catch(error => ({ ok: false, detail: error.message })) || { ok: false, detail: 'module tidak tersedia' };
  const tgStats = deps.telegramBridge?.stats?.(i.guildId) || {};
  const g = advancedStore.guild(i.guildId);
  if (feeds.migrateLegacySocial(g)) advancedStore.write();
  const configuredFeeds = Array.isArray(g.feeds) ? g.feeds : [];
  const feedErrors = configuredFeeds.filter(feed => feed.lastError).length;
  const feedLast = configuredFeeds
    .map(feed => Number(feed.lastCheckedAt || 0))
    .sort((a, b) => b - a)[0] || null;
  const feedPlatforms = [...new Set(configuredFeeds.map(feed => String(feed.type || 'unknown')))].sort();
  const feedPlatformText = feedPlatforms.length ? feedPlatforms.join(', ') : 'tiada platform';
  const local = stats(i.guildId);

  const row = (ok, name, detail) => `${ok === true ? '✅' : ok === false ? '❌' : '🟡'} **${name}** — ${detail}`;
  const rows = [
    row(system.AniList?.ok, 'AniList', system.AniList?.detail || 'belum diperiksa'),
    row(system['MAL News']?.ok, 'MAL News', system['MAL News']?.detail || 'belum diperiksa'),
    row(tgHealth.ok, 'Telegram', `${tgHealth.detail || 'unknown'} • ${tgStats.bridges || 0} bridge • ${tgStats.pending || 0} pending`),
    row(feedErrors ? false : (configuredFeeds.length ? true : null), 'Notify / Feeds', `${configuredFeeds.length} source • ${feedPlatforms.length} platform (${feedPlatformText}) • error ${feedErrors} • poll ${relativeTime(feedLast)}`),
    row(true, 'Quiet Queue', `${local.pending} pending • ${quietText(i.guildId)}`),
    row(system['yt-dlp']?.ok, 'yt-dlp', system['yt-dlp']?.detail || 'belum diperiksa'),
    row(system.FFmpeg?.ok, 'FFmpeg', system.FFmpeg?.detail || 'belum diperiksa')
  ];

  const embed = new EmbedBuilder()
    .setColor(rows.some(x => x.startsWith('❌')) ? 0xFEE75C : 0x57F287)
    .setTitle('🩺 Source Health Dashboard')
    .setDescription(rows.join('\n').slice(0, 4000))
    .setFooter({ text: 'Real-time check untuk API utama + status source yang dikonfigurasi' })
    .setTimestamp();
  return i.editReply({ embeds: [embed] });
}

async function quietCommand(i) {
  const sub = i.options.getSubcommand();
  const g = guildState(i.guildId);
  if (sub === 'status') {
    return i.reply({ content: `🌙 Quiet Hours: **${quietText(i.guildId)}**\nPending notification: **${stats(i.guildId).pending}**`, flags: MessageFlags.Ephemeral });
  }
  if (sub === 'off') {
    g.quiet.enabled = false;
    write();
    return i.reply({ content: '✅ Quiet Hours dimatikan. Pending notification akan dihantar pada flush seterusnya.', flags: MessageFlags.Ephemeral });
  }
  if (sub === 'flush') {
    await i.deferReply({ flags: MessageFlags.Ephemeral });
    const result = await flush(i.client, { guildId: i.guildId, force: true });
    return i.editReply(`✅ Force flush selesai: ${result.sent} dihantar • ${result.failed} gagal • ${result.expired} expired.`);
  }
  if (sub === 'set') {
    const start = validateTime(i.options.getString('start', true));
    const end = validateTime(i.options.getString('end', true));
    if (start === end) throw new Error('Masa mula dan tamat tak boleh sama.');
    const timezone = validateTimezone(i.options.getString('timezone') || g.quiet.timezone || DEFAULT_TIMEZONE);
    g.quiet = { enabled: true, start, end, timezone };
    write();
    return i.reply({ content: `✅ Quiet Hours **${start} → ${end}** (${timezone}) disimpan. Masa quiet, notif disimpan ke queue dan dihantar semula selepas tamat.`, flags: MessageFlags.Ephemeral });
  }
  return false;
}

async function backupCommand(i) {
  if (!(await isOwner(i))) {
    return i.reply({ content: '❌ Full backup hanya untuk pemilik bot kerana ia mengandungi data persistent semua server.', flags: MessageFlags.Ephemeral });
  }
  await i.deferReply({ flags: MessageFlags.Ephemeral });
  const backup = kirinBackup.createBackup();
  const maxBytes = 24 * 1024 * 1024;
  if (backup.bytes > maxBytes) {
    return i.editReply(`❌ Backup siap tetapi terlalu besar untuk attachment Discord (${(backup.bytes / 1024 / 1024).toFixed(1)} MB). Data tidak dipadam.`);
  }
  return i.editReply({
    content: `✅ KirinBackup universal siap: **${backup.files} stor portable** dalam format `.kbu`. Token, credential dan sesi aktif tidak dimasukkan.`,
    files: [{ attachment: backup.buffer, name: backup.name }]
  });
}

async function ownerDashboard(i, deps) {
  if (!(await isOwner(i))) {
    return i.reply({ content: '❌ Owner dashboard hanya untuk pemilik bot.', flags: MessageFlags.Ephemeral });
  }
  const memory = process.memoryUsage();
  const musicStats = deps.music?.stats?.() || {};
  const tg = deps.telegramBridge?.stats?.() || {};
  const local = stats();
  const health = deps.healthWatch?.lastStatus?.() || {};
  const healthy = Object.values(health).filter(x => x?.ok).length;
  const totalHealth = Object.keys(health).length;
  const members = i.client.guilds.cache.reduce((sum, guild) => sum + (guild.memberCount || 0), 0);
  const dataBytes = fullBackup.dataSize();

  const embed = new EmbedBuilder()
    .setColor(0x5865F2)
    .setTitle('👑 Kirin Bot • Owner Dashboard')
    .addFields(
      { name: 'Uptime', value: humanDuration(process.uptime() * 1000), inline: true },
      { name: 'Last Offline', value: local.lastOfflineMs == null ? 'N/A' : humanDuration(local.lastOfflineMs), inline: true },
      { name: 'Servers / Members', value: `${i.client.guilds.cache.size} / ${members}`, inline: true },
      { name: 'RAM RSS', value: `${Math.round(memory.rss / 1024 / 1024)} MB`, inline: true },
      { name: 'Heap', value: `${Math.round(memory.heapUsed / 1024 / 1024)} MB`, inline: true },
      { name: 'Data', value: `${(dataBytes / 1024 / 1024).toFixed(2)} MB`, inline: true },
      { name: 'Music', value: `${musicStats.playing || 0} playing • ${musicStats.connected || 0} connected`, inline: true },
      { name: 'Notification Queue', value: `${local.pending} local • ${tg.pending || 0} Telegram`, inline: true },
      { name: 'Health', value: totalHealth ? `${healthy}/${totalHealth} service OK` : 'belum check', inline: true },
      { name: 'Node / Discord.js', value: `${process.version} / ${require('discord.js').version}`, inline: false }
    )
    .setFooter({ text: 'Owner-only • data persistent + notification state' })
    .setTimestamp();
  return i.reply({ embeds: [embed], flags: MessageFlags.Ephemeral });
}

async function interaction(i, deps = {}) {
  if (i.commandName === 'notiftest') return notificationTest(i);
  if (i.commandName === 'sources') return sourceHealth(i, deps);
  if (i.commandName === 'quiet') return quietCommand(i);
  if (i.commandName === 'backup') return backupCommand(i);
  if (i.commandName === 'owner') return ownerDashboard(i, deps);
  return false;
}

module.exports = {
  interaction,
  reload,
  wrapClient,
  sendOrQueue,
  flush,
  poll,
  startup,
  shutdown,
  heartbeat,
  isQuiet,
  stats,
  quietText,
  LOCAL_RETENTION_MS
};

