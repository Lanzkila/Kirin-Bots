'use strict';

const fs = require('node:fs');
const path = require('node:path');

const ACTIVITY_TYPES = Object.freeze({
  playing: 0,
  listening: 2,
  watching: 3,
  competing: 5
});

const AUTO_ACTIVITIES = Object.freeze([
  Object.freeze({ type: 'playing', text: '/play • /help' }),
  Object.freeze({ type: 'watching', text: 'Kirin Bots' }),
  Object.freeze({ type: 'listening', text: 'Music Commands' })
]);

const DEFAULT_INTERVAL_SECONDS = 45;
const MIN_INTERVAL_SECONDS = 30;
const MAX_INTERVAL_SECONDS = 3600;
const MAX_ACTIVITY_LENGTH = 128;
const CHAT_ACTIVITY_DURATION_MS = Object.freeze({ typing: 8_000, message: 6_000, music_request: 15_000 });

function cloneActivity(activity) {
  return { type: activity.type, text: activity.text };
}

function normalizeActivity(type, value) {
  const normalizedType = String(type || '').trim().toLowerCase();
  if (!Object.prototype.hasOwnProperty.call(ACTIVITY_TYPES, normalizedType)) {
    throw new Error('Jenis Activity tidak sah. Pilih Playing, Listening, Watching atau Competing.');
  }

  const text = String(value ?? '').replace(/[\r\n\t]+/g, ' ').replace(/\s{2,}/g, ' ').trim();
  if (!text) throw new Error('Teks Activity tidak boleh kosong.');
  if (/[\u0000-\u0008\u000B\u000C\u000E-\u001F\u007F]/u.test(text)) {
    throw new Error('Teks Activity mengandungi aksara kawalan yang tidak dibenarkan.');
  }
  if ([...text].length > MAX_ACTIVITY_LENGTH) {
    throw new Error('Teks Activity maksimum ' + MAX_ACTIVITY_LENGTH + ' aksara.');
  }

  return { type: normalizedType, text };
}

function normalizeInterval(value, fallback = DEFAULT_INTERVAL_SECONDS) {
  if (value == null) return fallback;
  const number = Number(value);
  if (!Number.isInteger(number) || number < MIN_INTERVAL_SECONDS || number > MAX_INTERVAL_SECONDS) {
    throw new Error('Interval Auto mesti antara ' + MIN_INTERVAL_SECONDS + ' hingga ' + MAX_INTERVAL_SECONDS + ' saat.');
  }
  return number;
}

function createDefaultConfig() {
  return {
    version: 1,
    mode: 'manual',
    manual: { type: 'playing', text: '/help' },
    auto: { intervalSeconds: DEFAULT_INTERVAL_SECONDS }
  };
}

function normalizeConfig(raw) {
  const defaults = createDefaultConfig();
  if (!raw || typeof raw !== 'object' || Array.isArray(raw)) return defaults;

  let manual = defaults.manual;
  try {
    manual = normalizeActivity(raw.manual?.type, raw.manual?.text);
  } catch {
    // Invalid stored preferences safely fall back to the known default.
  }

  let intervalSeconds = defaults.auto.intervalSeconds;
  try {
    intervalSeconds = normalizeInterval(raw.auto?.intervalSeconds, defaults.auto.intervalSeconds);
  } catch {
    // Invalid stored preferences safely fall back to the known default.
  }

  return {
    version: 1,
    mode: raw.mode === 'auto' ? 'auto' : 'manual',
    manual,
    auto: { intervalSeconds }
  };
}

function readConfig(filePath, logger = console) {
  try {
    return normalizeConfig(JSON.parse(fs.readFileSync(filePath, 'utf8')));
  } catch (error) {
    if (error.code !== 'ENOENT') {
      logger.warn?.('[Presence] Config tidak dapat dibaca; tetapan default digunakan: ' + error.message);
    }
    return createDefaultConfig();
  }
}

function createPresenceManager(options = {}) {
  const filePath = path.resolve(options.filePath || path.join(__dirname, '..', '..', 'data', 'presence.json'));
  const logger = options.logger || console;

  let config = readConfig(filePath, logger);
  let client = null;
  let getMusicSnapshot = () => ({ state: 'idle' });
  let rotationIndex = 0;
  let rotationTimer = null;
  let chatActivity = null;
  let chatActivityTimer = null;
  let stopped = true;
  let lastAppliedKey = null;
  let applyQueue = Promise.resolve();

  function persist() {
    fs.mkdirSync(path.dirname(filePath), { recursive: true });
    const temporaryPath = filePath + '.' + process.pid + '.tmp';
    try {
      fs.writeFileSync(temporaryPath, JSON.stringify(config, null, 2) + '\n', {
        encoding: 'utf8',
        mode: 0o600
      });
      fs.renameSync(temporaryPath, filePath);
    } catch (error) {
      try { fs.rmSync(temporaryPath, { force: true }); } catch {}
      throw new Error('Presence config gagal disimpan: ' + error.message);
    }
  }

  function musicState() {
    try {
      const snapshot = getMusicSnapshot?.();
      const state = String(snapshot?.state || 'idle').toLowerCase();
      if (['reconnecting', 'playing', 'paused', 'buffering'].includes(state)) {
        return { state, title: String(snapshot?.title || '').trim() };
      }
    } catch (error) {
      logger.warn?.('[Presence] Tidak dapat membaca Music state: ' + error.message);
    }
    return { state: 'idle', title: '' };
  }


  function clearChatActivity() {
    if (chatActivityTimer) clearTimeout(chatActivityTimer);
    chatActivityTimer = null;
    chatActivity = null;
  }

  function notifyChatActivity(kind, value = '', durationMs) {
    if (stopped || config.mode !== 'auto') return false;

    let activity;
    if (kind === 'typing') {
      activity = { kind, type: 'watching', text: 'Discord Chat' };
    } else if (kind === 'message') {
      activity = { kind, type: 'playing', text: 'Discord Chat' };
    } else if (kind === 'music_request') {
      let title = String(value || '').replace(/[\r\n\t]+/g, ' ').replace(/\s{2,}/g, ' ').trim();
      if (!title) return false;

      if (/^https?:\/\//i.test(title)) {
        title = /[?&]list=/i.test(title) ? 'YouTube Playlist' : 'YouTube Music';
      }
      const chars = [...title];
      if (chars.length > MAX_ACTIVITY_LENGTH) {
        title = chars.slice(0, MAX_ACTIVITY_LENGTH - 1).join('') + '…';
      }
      activity = { kind, type: 'listening', text: title };
    } else {
      return false;
    }

    clearChatActivity();
    chatActivity = activity;
    const requestedDuration = Number(durationMs);
    const duration = Number.isFinite(requestedDuration)
      ? Math.max(50, Math.min(60_000, Math.floor(requestedDuration)))
      : CHAT_ACTIVITY_DURATION_MS[kind];

    chatActivityTimer = setTimeout(() => {
      if (chatActivity !== activity) return;
      chatActivityTimer = null;
      chatActivity = null;
      apply(false).catch(error => {
        logger.error?.('[Presence] Chat activity timeout gagal: ' + (error.message || error));
      });
    }, duration);
    chatActivityTimer.unref?.();

    return apply(false);
  }

  function currentActivity() {
    if (config.mode !== 'auto') {
      return { ...cloneActivity(config.manual), source: 'manual', state: 'manual' };
    }

    const runtime = musicState();
    if (runtime.state === 'reconnecting') {
      return { type: 'watching', text: 'Voice Connection', source: 'runtime', state: runtime.state };
    }
    if (chatActivity?.kind === 'music_request') {
      return { type: chatActivity.type, text: chatActivity.text, source: 'chat', state: chatActivity.kind };
    }
    if (runtime.state === 'playing') {
      const title = runtime.title || 'Music';
      const chars = [...title];
      const text = chars.length > MAX_ACTIVITY_LENGTH
        ? chars.slice(0, MAX_ACTIVITY_LENGTH - 1).join('') + '…'
        : title;
      return { type: 'listening', text, source: 'runtime', state: runtime.state };
    }
    if (runtime.state === 'paused') {
      return { type: 'playing', text: 'Music • Paused', source: 'runtime', state: runtime.state };
    }
    if (runtime.state === 'buffering') {
      return { type: 'playing', text: 'Music • Loading', source: 'runtime', state: runtime.state };
    }
    if (chatActivity) {
      return { type: chatActivity.type, text: chatActivity.text, source: 'chat', state: chatActivity.kind };
    }

    const idle = AUTO_ACTIVITIES[rotationIndex % AUTO_ACTIVITIES.length];
    return { ...cloneActivity(idle), source: 'auto', state: 'idle' };
  }

  function apply(force = false) {
    const task = applyQueue.then(async () => {
      if (stopped || !client?.user?.setActivity) return false;
      const activity = currentActivity();
      const key = activity.type + '\u0000' + activity.text;
      if (!force && key === lastAppliedKey) return false;

      await client.user.setActivity(activity.text, { type: ACTIVITY_TYPES[activity.type] });
      lastAppliedKey = key;
      return true;
    });

    applyQueue = task.catch(error => {
      logger.error?.('[Presence] Gagal mengemas kini Discord Activity: ' + (error.message || error));
    });
    return task;
  }

  function clearRotationTimer() {
    if (rotationTimer) clearTimeout(rotationTimer);
    rotationTimer = null;
  }

  function scheduleRotation() {
    clearRotationTimer();
    if (stopped || config.mode !== 'auto') return;

    rotationTimer = setTimeout(async () => {
      rotationTimer = null;
      if (stopped || config.mode !== 'auto') return;

      if (musicState().state === 'idle' && !chatActivity) {
        rotationIndex = (rotationIndex + 1) % AUTO_ACTIVITIES.length;
      }

      try {
        await apply(false);
      } catch (error) {
        logger.error?.('[Presence] Auto rotation gagal: ' + (error.message || error));
      } finally {
        scheduleRotation();
      }
    }, config.auto.intervalSeconds * 1000);
    rotationTimer.unref?.();
  }

  function start(nextClient, snapshotProvider) {
    if (!nextClient?.user?.setActivity) throw new Error('Discord client belum bersedia untuk Presence.');
    clearRotationTimer();
    client = nextClient;
    if (typeof snapshotProvider === 'function') getMusicSnapshot = snapshotProvider;
    config = readConfig(filePath, logger);
    rotationIndex = 0;
    clearChatActivity();
    lastAppliedKey = null;
    stopped = false;
    scheduleRotation();
    return apply(true);
  }

  function setManual(type, text) {
    config.manual = normalizeActivity(type, text);
    config.mode = 'manual';
    rotationIndex = 0;
    clearChatActivity();
    persist();
    scheduleRotation();
    return apply(true);
  }

  function setAuto(enabled, intervalSeconds) {
    if (typeof enabled !== 'boolean') throw new Error('Keadaan Auto mesti ON atau OFF.');
    config.auto.intervalSeconds = normalizeInterval(intervalSeconds, config.auto.intervalSeconds);
    config.mode = enabled ? 'auto' : 'manual';
    rotationIndex = 0;
    clearChatActivity();
    persist();
    scheduleRotation();
    return apply(true);
  }

  function reset() {
    config = createDefaultConfig();
    rotationIndex = 0;
    clearChatActivity();
    persist();
    scheduleRotation();
    return apply(true);
  }

  function refresh(force = false) {
    return apply(Boolean(force));
  }

  async function tick() {
    if (stopped || config.mode !== 'auto') return false;
    if (musicState().state === 'idle' && !chatActivity) {
      rotationIndex = (rotationIndex + 1) % AUTO_ACTIVITIES.length;
    }
    return apply(false);
  }

  function status() {
    const effective = currentActivity();
    return {
      mode: config.mode,
      manual: cloneActivity(config.manual),
      intervalSeconds: config.auto.intervalSeconds,
      autoEnabled: config.mode === 'auto',
      effective: cloneActivity(effective),
      source: effective.source,
      runtimeState: effective.state,
      running: Boolean(client && !stopped),
      rotationEntries: AUTO_ACTIVITIES.map(cloneActivity)
    };
  }

  function stop() {
    stopped = true;
    clearRotationTimer();
    clearChatActivity();
    client = null;
    lastAppliedKey = null;
  }

  return { start, setManual, setAuto, reset, refresh, notifyChatActivity, tick, status, stop };
}

const ownerCache = new WeakMap();

async function isBotOwner(userId, client, env = process.env) {
  const configured = String(env.BOT_OWNER_ID || '')
    .split(/[\s,;]+/)
    .map(value => value.trim())
    .filter(Boolean);
  if (configured.length) return configured.includes(String(userId));

  const application = client?.application;
  if (!application || typeof application !== 'object') return false;

  let owner = ownerCache.get(application);
  if (owner === undefined) {
    owner = application.owner || null;
    if (!owner && typeof application.fetch === 'function') {
      try {
        const fetched = await application.fetch();
        owner = fetched?.owner || application.owner || null;
      } catch {
        owner = null;
      }
    }
    if (owner) ownerCache.set(application, owner);
  }

  if (owner?.members?.has) return owner.members.has(String(userId));
  if (owner?.id) return owner.id === String(userId);
  return false;
}

async function handleInteraction(interaction, client, manager) {
  const { MessageFlags } = require('discord.js');
  const ephemeral = { flags: MessageFlags.Ephemeral, allowedMentions: { parse: [] } };

  if (!interaction.inGuild?.()) {
    await interaction.reply({ ...ephemeral, content: '❌ Command Presence hanya boleh digunakan dalam server Discord.' });
    return true;
  }

  if (!(await isBotOwner(interaction.user.id, client))) {
    await interaction.reply({ ...ephemeral, content: '❌ Command Presence hanya boleh digunakan oleh pemilik bot.' });
    return true;
  }

  const subcommand = interaction.options.getSubcommand();
  if (subcommand === 'set') {
    const type = interaction.options.getString('type', true);
    const text = interaction.options.getString('text', true);
    await manager.setManual(type, text);
    await interaction.reply({
      ...ephemeral,
      content: '✅ Presence manual ditetapkan: **' + type[0].toUpperCase() + type.slice(1) + '** · ' + String.fromCharCode(96) + text.replaceAll(String.fromCharCode(96), "'") + String.fromCharCode(96) + '. Auto rotation dimatikan. Tetapan ini digunakan untuk bot di semua server.'
    });
    return true;
  }

  if (subcommand === 'auto') {
    const enabled = interaction.options.getString('state', true) === 'on';
    const interval = interaction.options.getInteger('interval');
    await manager.setAuto(enabled, interval);
    const active = manager.status();
    await interaction.reply({
      ...ephemeral,
      content: enabled
        ? '✅ Auto Presence **ON**. Activity idle bertukar setiap **' + active.intervalSeconds + ' saat**. Semasa muzik, Voice reconnect atau aktiviti chat, activity mengikut keadaan sebenar. Tetapan ini global untuk bot di semua server.'
        : '✅ Auto Presence **OFF**. Bot kembali menggunakan Activity manual yang terakhir disimpan.'
    });
    return true;
  }

  if (subcommand === 'status') {
    const current = manager.status();
    const label = current.mode === 'manual'
      ? 'Manual'
      : current.source === 'runtime' ? 'Auto • ' + current.runtimeState
        : current.source === 'chat' ? 'Auto • Chat • ' + current.runtimeState
          : 'Auto • Idle rotation';
    const typeName = current.effective.type[0].toUpperCase() + current.effective.type.slice(1);
    const modeInfo = current.autoEnabled ? 'Auto rotation: ' + current.intervalSeconds + ' saat' : 'Auto rotation: OFF';
    const rotation = current.rotationEntries.map(item =>
      String.fromCharCode(96) + item.type + ': ' + item.text + String.fromCharCode(96)
    ).join(' → ');
    await interaction.reply({
      ...ephemeral,
      content: '**Discord Presence • Global Bot**\nMode: **' + label + '**\nActivity semasa: **' + typeName + '** · '
        + String.fromCharCode(96) + current.effective.text.replaceAll(String.fromCharCode(96), "'") + String.fromCharCode(96)
        + '\n' + modeInfo + '\nManual tersimpan: **' + current.manual.type + '** · '
        + String.fromCharCode(96) + current.manual.text.replaceAll(String.fromCharCode(96), "'") + String.fromCharCode(96)
        + '\nRotation idle: ' + rotation
    });
    return true;
  }

  if (subcommand === 'reset') {
    await manager.reset();
    await interaction.reply({
      ...ephemeral,
      content: '✅ Presence direset kepada **Playing /help**. Auto rotation dimatikan.'
    });
    return true;
  }

  await interaction.reply({ ...ephemeral, content: '❌ Subcommand Presence tidak dikenali.' });
  return true;
}

module.exports = {
  ACTIVITY_TYPES,
  AUTO_ACTIVITIES,
  createDefaultConfig,
  normalizeActivity,
  normalizeInterval,
  normalizeConfig,
  createPresenceManager,
  isBotOwner,
  handleInteraction
};
