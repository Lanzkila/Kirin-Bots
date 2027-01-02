const fs = require('fs');
const path = require('path');
const crypto = require('crypto');
const notificationFeed = require('../storage/notification-feed');
const {
  EmbedBuilder,
  ActionRowBuilder,
  ButtonBuilder,
  ButtonStyle,
  AttachmentBuilder,
  MessageFlags
} = require('discord.js');

const DATA_DIR = path.join(__dirname, '..', '..', 'data');
const DATA_FILE = path.join(DATA_DIR, 'telegram.json');
// Retention applies after Telegram updates have been fetched and stored locally.
// Updates not yet fetched remain subject to Telegram's 24-hour upstream limit.
const CATCHUP_WINDOW_MS = 7 * 24 * 60 * 60 * 1000;
const TELEGRAM_UPSTREAM_WINDOW_MS = 24 * 60 * 60 * 1000;
const MAX_DOWNLOAD_BYTES = 20 * 1024 * 1024;
const MAX_DELIVERIES_PER_POLL = 20;
const TELEGRAM_COLOR = 0x229ED9;

let polling = false;
let lastPollAt = null;
let lastError = null;
let meCache = { value: null, until: 0 };

function defaults() {
  return {
    version: 1,
    lastUpdateId: null,
    seenChats: [],
    pending: [],
    guilds: {}
  };
}

function ensureDataFile() {
  fs.mkdirSync(DATA_DIR, { recursive: true });
  if (!fs.existsSync(DATA_FILE)) {
    fs.writeFileSync(DATA_FILE, JSON.stringify(defaults(), null, 2));
  }
}

function read() {
  ensureDataFile();
  try {
    const raw = JSON.parse(fs.readFileSync(DATA_FILE, 'utf8'));
    return {
      ...defaults(),
      ...raw,
      seenChats: Array.isArray(raw.seenChats) ? raw.seenChats : [],
      pending: Array.isArray(raw.pending) ? raw.pending : [],
      guilds: raw.guilds && typeof raw.guilds === 'object' ? raw.guilds : {}
    };
  } catch {
    return defaults();
  }
}

let state = read();

function reload() {
  state = read();
  return state;
}

function write() {
  ensureDataFile();
  const temp = `${DATA_FILE}.tmp`;
  fs.writeFileSync(temp, JSON.stringify(state, null, 2));
  fs.renameSync(temp, DATA_FILE);
}

function guildState(guildId) {
  if (!state.guilds[guildId]) state.guilds[guildId] = { bridges: [] };
  if (!Array.isArray(state.guilds[guildId].bridges)) state.guilds[guildId].bridges = [];
  return state.guilds[guildId];
}

function token() {
  return String(process.env.TELEGRAM_BOT_TOKEN || '').trim();
}

async function telegramApi(method, params = {}) {
  const botToken = token();
  if (!botToken) throw new Error('TELEGRAM_BOT_TOKEN belum diisi dalam .env.');

  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), 30_000);
  try {
    const response = await fetch(`https://api.telegram.org/bot${botToken}/${method}`, {
      method: 'POST',
      headers: { 'content-type': 'application/json' },
      body: JSON.stringify(params),
      signal: controller.signal
    });
    const body = await response.json().catch(() => null);
    if (!response.ok || !body?.ok) {
      const description = body?.description || `Telegram API ${response.status}`;
      throw new Error(description);
    }
    return body.result;
  } finally {
    clearTimeout(timer);
  }
}

async function botInfo() {
  if (meCache.value && Date.now() < meCache.until) return meCache.value;
  const value = await telegramApi('getMe');
  meCache = { value, until: Date.now() + 10 * 60_000 };
  return value;
}

function normalizeSource(input) {
  const raw = String(input || '').trim();
  if (!raw) throw new Error('Masukkan @username Telegram atau Chat ID.');
  if (/^-?\d+$/.test(raw)) return raw;

  let value = raw;
  try {
    if (/^https?:\/\//i.test(raw)) {
      const url = new URL(raw);
      if (!/(^|\.)t\.me$/i.test(url.hostname) && !/(^|\.)telegram\.me$/i.test(url.hostname)) {
        throw new Error('Link itu bukan link Telegram.');
      }
      const part = url.pathname.split('/').filter(Boolean)[0];
      if (!part || part.startsWith('+') || part === 'joinchat') {
        throw new Error('Invite link private tak boleh dijadikan source terus. Guna /telegram discover untuk dapat Chat ID.');
      }
      value = part;
    }
  } catch (error) {
    if (error.message.includes('Telegram') || error.message.includes('Invite')) throw error;
  }

  value = value.replace(/^@/, '').split('/')[0].trim();
  if (!/^[A-Za-z0-9_]{5,}$/.test(value)) {
    throw new Error('Source Telegram tak sah. Guna @username atau Chat ID seperti -1001234567890.');
  }
  return `@${value}`;
}

async function resolveSource(input) {
  const source = normalizeSource(input);
  const chat = await telegramApi('getChat', { chat_id: source });
  if (!['channel', 'supergroup', 'group'].includes(chat.type)) {
    throw new Error('Bridge hanya menyokong Telegram channel/group/supergroup, bukan private chat.');
  }
  return chat;
}

function rememberChat(chat, updateId) {
  if (!chat?.id || !['channel', 'supergroup', 'group'].includes(chat.type)) return;
  const id = String(chat.id);
  const existing = state.seenChats.find(x => x.chatId === id);
  const item = {
    chatId: id,
    title: chat.title || existing?.title || 'Telegram',
    username: chat.username || existing?.username || null,
    type: chat.type,
    lastSeenAt: Date.now(),
    lastUpdateId: updateId ?? existing?.lastUpdateId ?? null
  };
  if (existing) Object.assign(existing, item);
  else state.seenChats.unshift(item);
  state.seenChats = state.seenChats
    .sort((a, b) => (b.lastSeenAt || 0) - (a.lastSeenAt || 0))
    .slice(0, 30);
}

function allBridgesForChat(chatId) {
  const id = String(chatId);
  const result = [];
  for (const [guildId, guild] of Object.entries(state.guilds)) {
    for (const bridge of guild.bridges || []) {
      if (bridge.enabled !== false && String(bridge.telegramChatId) === id) {
        result.push({ guildId, bridge });
      }
    }
  }
  return result;
}

function telegramMessage(update) {
  return update?.channel_post || update?.message || null;
}

function messageTime(message) {
  const timestamp = Number(message?.date) * 1000;
  return Number.isFinite(timestamp) && timestamp > 0 ? timestamp : Date.now();
}

function enqueueUpdate(update) {
  const message = telegramMessage(update);
  if (!message?.chat?.id || !message.message_id) return;

  rememberChat(message.chat, update.update_id);
  const createdAt = messageTime(message);
  if (Date.now() - createdAt > CATCHUP_WINDOW_MS) return;

  for (const { guildId, bridge } of allBridgesForChat(message.chat.id)) {
    const queueId = `${guildId}:${bridge.id}:${update.update_id}`;
    const delivered = Number(bridge.lastDeliveredUpdateId || 0) >= Number(update.update_id || 0);
    if (delivered || state.pending.some(x => x.id === queueId)) continue;
    state.pending.push({
      id: queueId,
      guildId,
      bridgeId: bridge.id,
      updateId: update.update_id,
      telegramChatId: String(message.chat.id),
      message,
      queuedAt: Date.now(),
      expiresAt: createdAt + CATCHUP_WINDOW_MS
    });
  }
}

function publicPostUrl(message) {
  const username = message?.chat?.username;
  if (!username || !message?.message_id) return null;
  return `https://t.me/${username}/${message.message_id}`;
}

function safeFilename(name, fallback) {
  const cleaned = String(name || fallback || 'telegram-file')
    .replace(/[\\/:*?"<>|\x00-\x1F]/g, '_')
    .replace(/\s+/g, ' ')
    .trim()
    .slice(0, 100);
  return cleaned || fallback || 'telegram-file';
}

function mediaCandidate(message) {
  if (Array.isArray(message.photo) && message.photo.length) {
    const item = message.photo[message.photo.length - 1];
    return { ...item, fileName: `telegram-${message.message_id}.jpg`, image: true, label: 'Photo' };
  }
  if (message.video) return { ...message.video, fileName: message.video.file_name || `telegram-${message.message_id}.mp4`, label: 'Video' };
  if (message.animation) return { ...message.animation, fileName: message.animation.file_name || `telegram-${message.message_id}.mp4`, label: 'Animation' };
  if (message.document) return { ...message.document, fileName: message.document.file_name || `telegram-${message.message_id}.bin`, label: 'Document' };
  if (message.audio) return { ...message.audio, fileName: message.audio.file_name || `telegram-${message.message_id}.mp3`, label: 'Audio' };
  if (message.voice) return { ...message.voice, fileName: `telegram-${message.message_id}.ogg`, label: 'Voice' };
  if (message.video_note) return { ...message.video_note, fileName: `telegram-${message.message_id}.mp4`, label: 'Video note' };
  if (message.sticker) {
    const ext = message.sticker.is_animated ? 'tgs' : message.sticker.is_video ? 'webm' : 'webp';
    return { ...message.sticker, fileName: `telegram-${message.message_id}.${ext}`, image: !message.sticker.is_animated && !message.sticker.is_video, label: 'Sticker' };
  }
  return null;
}

async function downloadMedia(message) {
  const media = mediaCandidate(message);
  if (!media?.file_id) return { attachment: null, imageName: null, note: null };
  if (media.file_size && media.file_size > MAX_DOWNLOAD_BYTES) {
    return { attachment: null, imageName: null, note: `${media.label} melebihi had download Telegram Bot API 20 MB.` };
  }

  try {
    const file = await telegramApi('getFile', { file_id: media.file_id });
    if (!file?.file_path) throw new Error('Telegram tidak memberi file_path.');
    const botToken = token();
    const response = await fetch(`https://api.telegram.org/file/bot${botToken}/${file.file_path}`);
    if (!response.ok) throw new Error(`download HTTP ${response.status}`);
    const arrayBuffer = await response.arrayBuffer();
    if (arrayBuffer.byteLength > MAX_DOWNLOAD_BYTES) throw new Error('fail terlalu besar (>20 MB)');
    const fileName = safeFilename(media.fileName, `telegram-${message.message_id}.bin`);
    return {
      attachment: new AttachmentBuilder(Buffer.from(arrayBuffer), { name: fileName }),
      imageName: media.image ? fileName : null,
      note: null
    };
  } catch (error) {
    return { attachment: null, imageName: null, note: `${media.label} tidak dapat dimuat turun: ${error.message}` };
  }
}

function humanDelay(ms) {
  const seconds = Math.max(0, Math.floor(ms / 1000));
  if (seconds < 60) return `${seconds}s`;
  const minutes = Math.floor(seconds / 60);
  if (minutes < 60) return `${minutes}m`;
  const hours = Math.floor(minutes / 60);
  const mins = minutes % 60;
  return mins ? `${hours}j ${mins}m` : `${hours}j`;
}

function messageText(message) {
  const text = String(message.text || message.caption || '').trim();
  if (text) return text;
  if (message.photo) return '📷 Photo daripada Telegram';
  if (message.video) return '🎬 Video daripada Telegram';
  if (message.animation) return '🎞️ Animation daripada Telegram';
  if (message.document) return `📎 ${message.document.file_name || 'Document daripada Telegram'}`;
  if (message.audio) return `🎵 ${message.audio.title || message.audio.file_name || 'Audio daripada Telegram'}`;
  if (message.voice) return '🎙️ Voice message daripada Telegram';
  if (message.sticker) return '🧩 Sticker daripada Telegram';
  return 'Kemas kini baru daripada Telegram.';
}

async function buildDiscordPayload(bridge, message) {
  const createdAt = messageTime(message);
  const delay = Date.now() - createdAt;
  const late = delay >= 60_000;
  const postUrl = publicPostUrl(message);
  const media = await downloadMedia(message);
  const title = message.chat?.title || bridge.title || 'Telegram';
  const description = messageText(message).slice(0, 3900);

  const embed = new EmbedBuilder()
    .setColor(TELEGRAM_COLOR)
    .setAuthor({ name: `Telegram • ${title}` })
    .setDescription(description)
    .setTimestamp(new Date(createdAt))
    .setFooter({ text: late ? `Late notification • lewat ${humanDelay(delay)}` : 'Telegram Bridge • Live' });

  if (media.note) embed.addFields({ name: 'Media', value: media.note.slice(0, 1024) });
  if (media.imageName) embed.setImage(`attachment://${media.imageName}`);

  const payload = {
    content: bridge.roleId ? `<@&${bridge.roleId}>` : undefined,
    embeds: [embed]
  };
  if (media.attachment) payload.files = [media.attachment];
  if (postUrl) {
    payload.components = [new ActionRowBuilder().addComponents(
      new ButtonBuilder().setStyle(ButtonStyle.Link).setLabel('Buka di Telegram').setURL(postUrl)
    )];
  }
  return payload;
}

function findBridge(guildId, bridgeId) {
  return guildState(guildId).bridges.find(x => x.id === bridgeId) || null;
}

async function deliverPending(client) {
  let deliveredCount = 0;
  state.pending.sort((a, b) => messageTime(a.message) - messageTime(b.message));

  for (let index = 0; index < state.pending.length && deliveredCount < MAX_DELIVERIES_PER_POLL;) {
    const item = state.pending[index];
    if (Date.now() > Number(item.expiresAt || 0)) {
      state.pending.splice(index, 1);
      write();
      continue;
    }

    const bridge = findBridge(item.guildId, item.bridgeId);
    if (!bridge || bridge.enabled === false) {
      state.pending.splice(index, 1);
      write();
      continue;
    }

    try {
      const guild = client.guilds.cache.get(item.guildId);
      const channel = guild?.channels.cache.get(bridge.discordChannelId)
        || await guild?.channels.fetch(bridge.discordChannelId).catch(() => null);
      if (!channel?.isTextBased()) {
        bridge.lastError = 'Discord channel tujuan tidak dijumpai / bukan text channel.';
        bridge.lastErrorAt = Date.now();
        state.pending.splice(index, 1);
        write();
        continue;
      }

      const delivery = await channel.send(await buildDiscordPayload(bridge, item.message));
      try {
        notificationFeed.record({
          platform: 'telegram',
          title: item.message?.chat?.title || bridge.title || 'Telegram',
          body: messageText(item.message),
          source: item.message?.chat?.title || bridge.title || String(item.message?.chat?.id || item.updateId),
          url: publicPostUrl(item.message),
          key: String(item.message?.chat?.id || item.updateId) + ':' + String(item.message?.message_id || item.updateId),
          publishedAt: messageTime(item.message),
          guildId: item.guildId,
          channelId: bridge.discordChannelId,
          status: delivery?.queued ? 'queued' : 'sent'
        });
      } catch (feedError) {
        console.error('Telegram notification history could not be saved:', feedError.message);
      }
      bridge.lastDeliveredUpdateId = item.updateId;
      bridge.lastDeliveredMessageId = item.message?.message_id || null;
      bridge.lastSentAt = Date.now();
      bridge.lastError = null;
      bridge.lastErrorAt = null;
      state.pending.splice(index, 1);
      write();
      deliveredCount++;
      await new Promise(resolve => setTimeout(resolve, 500));
    } catch (error) {
      bridge.lastError = String(error.message || error).slice(0, 300);
      bridge.lastErrorAt = Date.now();
      write();
      index++;
    }
  }
}

async function fetchUpdates({ baseline = false } = {}) {
  const offset = Number(state.lastUpdateId || 0) + 1;
  const updates = await telegramApi('getUpdates', {
    offset,
    limit: 100,
    timeout: 0,
    allowed_updates: ['message', 'channel_post']
  });
  if (!Array.isArray(updates) || !updates.length) return 0;

  for (const update of updates) {
    const message = telegramMessage(update);
    if (message?.chat) rememberChat(message.chat, update.update_id);
    if (!baseline) enqueueUpdate(update);
    state.lastUpdateId = update.update_id;
    write();
  }
  return updates.length;
}

async function poll(client) {
  if (polling) return;
  polling = true;
  lastPollAt = Date.now();
  try {
    if (!token()) return;

    // Fresh install: consume existing pending Telegram updates as a baseline.
    // This prevents posts from before the bridge was configured from flooding Discord.
    if (state.lastUpdateId === null) {
      await fetchUpdates({ baseline: true });
      if (state.lastUpdateId === null) {
        state.lastUpdateId = 0;
        write();
      }
    } else {
      await fetchUpdates();
    }

    await deliverPending(client);
    lastError = null;
  } catch (error) {
    lastError = String(error.message || error).slice(0, 500);
    console.error('Telegram bridge:', lastError);
  } finally {
    polling = false;
  }
}

function bridgeRows(guildId) {
  return guildState(guildId).bridges;
}

async function testBridge(i, bridge) {
  const channel = i.guild.channels.cache.get(bridge.discordChannelId)
    || await i.guild.channels.fetch(bridge.discordChannelId).catch(() => null);
  if (!channel?.isTextBased()) throw new Error('Discord channel tujuan tidak dijumpai.');
  const embed = new EmbedBuilder()
    .setColor(TELEGRAM_COLOR)
    .setAuthor({ name: `Telegram • ${bridge.title || bridge.username || bridge.telegramChatId}` })
    .setTitle('Bridge Test')
    .setDescription('✅ Sambungan Telegram → Discord untuk source ini aktif.')
    .addFields(
      { name: 'Telegram Chat ID', value: String(bridge.telegramChatId), inline: true },
      { name: 'Late Notification', value: 'Telegram upstream 24j • local queue 7 hari', inline: true }
    )
    .setTimestamp();
  await channel.send({ content: bridge.roleId ? `<@&${bridge.roleId}>` : undefined, embeds: [embed] });
}

async function interaction(i) {
  const sub = i.options.getSubcommand();
  const reply = content => i.reply({ content, flags: MessageFlags.Ephemeral });
  const bridges = bridgeRows(i.guildId);

  if (sub === 'list') {
    const rows = bridges.map((bridge, index) => {
      const source = bridge.username ? `@${bridge.username}` : bridge.telegramChatId;
      const status = bridge.lastError ? ' ⚠️' : '';
      return `${index + 1}. **${bridge.title || source}** (${source}) → <#${bridge.discordChannelId}>${bridge.roleId ? ` • <@&${bridge.roleId}>` : ''}${status}`;
    });
    return reply(rows.join('\n').slice(0, 1900) || 'Tiada Telegram bridge lagi.');
  }

  if (sub === 'discover') {
    if (!state.seenChats.length) {
      return reply('Belum ada Telegram channel/group dikesan. Tambah Telegram bot ke channel/group, hantar satu post, kemudian cuba lagi.');
    }
    const rows = state.seenChats.slice(0, 15).map((chat, index) =>
      `${index + 1}. **${chat.title}**${chat.username ? ` (@${chat.username})` : ''}\n   ID: \`${chat.chatId}\` • ${chat.type}`
    );
    return reply(rows.join('\n').slice(0, 1900));
  }

  if (sub === 'status') {
    if (!token()) return reply('❌ `TELEGRAM_BOT_TOKEN` belum diisi dalam `.env`.');
    await i.deferReply({ flags: MessageFlags.Ephemeral });
    try {
      const me = await botInfo();
      const pending = state.pending.filter(x => x.guildId === i.guildId).length;
      const text = [
        `✅ Telegram bot: **@${me.username || me.first_name}**`,
        `Bridge server ini: **${bridges.length}**`,
        `Pending notification: **${pending}**`,
        `Telegram backlog: **maksimum 24 jam** (had Telegram)`,
        `Local retry/quiet queue: **hingga 7 hari**`,
        `Last poll: ${lastPollAt ? `<t:${Math.floor(lastPollAt / 1000)}:R>` : 'belum'}`,
        lastError ? `⚠️ Last error: ${lastError}` : 'Status poll: **OK**'
      ];
      return i.editReply(text.join('\n').slice(0, 1900));
    } catch (error) {
      return i.editReply(`❌ Telegram API gagal: ${error.message}`);
    }
  }

  if (sub === 'remove' || sub === 'test') {
    const index = i.options.getInteger('id', true) - 1;
    const bridge = bridges[index];
    if (!bridge) return reply('❌ ID bridge tidak dijumpai.');
    if (sub === 'remove') {
      state.pending = state.pending.filter(x => !(x.guildId === i.guildId && x.bridgeId === bridge.id));
      bridges.splice(index, 1);
      write();
      return reply('✅ Telegram bridge dibuang.');
    }
    await i.deferReply({ flags: MessageFlags.Ephemeral });
    try {
      await testBridge(i, bridge);
      return i.editReply('✅ Test bridge dihantar ke Discord channel tujuan.');
    } catch (error) {
      return i.editReply(`❌ Test gagal: ${error.message}`);
    }
  }

  if (sub === 'add') {
    if (!token()) return reply('❌ Isi `TELEGRAM_BOT_TOKEN` dalam `.env` dahulu.');
    await i.deferReply({ flags: MessageFlags.Ephemeral });
    try {
      const chat = await resolveSource(i.options.getString('source', true));
      const discordChannel = i.options.getChannel('channel', true);
      const role = i.options.getRole('role');
      const duplicate = bridges.some(x => String(x.telegramChatId) === String(chat.id) && x.discordChannelId === discordChannel.id);
      if (duplicate) return i.editReply('❌ Source Telegram itu sudah disambungkan ke Discord channel tersebut.');

      const bridge = {
        id: crypto.randomUUID(),
        telegramChatId: String(chat.id),
        title: chat.title || chat.username || String(chat.id),
        username: chat.username || null,
        type: chat.type,
        discordChannelId: discordChannel.id,
        roleId: role?.id || null,
        enabled: true,
        createdAt: Date.now(),
        lastDeliveredUpdateId: Number(state.lastUpdateId || 0),
        lastDeliveredMessageId: null,
        lastSentAt: null,
        lastError: null,
        lastErrorAt: null
      };
      bridges.push(bridge);
      rememberChat(chat, state.lastUpdateId);
      write();

      const me = await botInfo().catch(() => null);
      return i.editReply([
        `✅ **${bridge.title}** → <#${discordChannel.id}> berjaya ditambah.`,
        `Telegram Chat ID: \`${bridge.telegramChatId}\``,
        `Late notification Telegram: **hingga 24 jam** bila bot/PC offline (had Telegram).`,
        `Jika update sudah sempat diterima Kirin, local retry/quiet queue disimpan **hingga 7 hari**.`,
        me?.username ? `Pastikan **@${me.username}** berada dalam Telegram channel/group itu supaya post baru masuk ke bridge.` : 'Pastikan Telegram bot berada dalam channel/group itu.'
      ].join('\n'));
    } catch (error) {
      return i.editReply(`❌ Gagal tambah bridge: ${error.message}`);
    }
  }
}

async function health() {
  if (!token()) return { ok: false, detail: 'TELEGRAM_BOT_TOKEN belum diisi' };
  try {
    const me = await botInfo();
    return { ok: true, detail: `@${me.username || me.first_name}` };
  } catch (error) {
    return { ok: false, detail: String(error.message || error).slice(0, 160) };
  }
}

function stats(guildId = null) {
  const bridges = guildId
    ? guildState(guildId).bridges
    : Object.values(state.guilds).flatMap(g => Array.isArray(g.bridges) ? g.bridges : []);
  const pending = guildId ? state.pending.filter(x => x.guildId === guildId) : state.pending;
  return {
    bridges: bridges.length,
    pending: pending.length,
    lastPollAt,
    lastError,
    botConfigured: Boolean(token()),
    upstreamHours: TELEGRAM_UPSTREAM_WINDOW_MS / 3600000,
    localRetentionHours: CATCHUP_WINDOW_MS / 3600000
  };
}

module.exports = {
  interaction,
  reload,
  poll,
  resolveSource,
  health,
  stats,
  CATCHUP_WINDOW_MS,
  TELEGRAM_UPSTREAM_WINDOW_MS
};
