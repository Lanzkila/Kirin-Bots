const {
  ActionRowBuilder, ButtonBuilder, ButtonStyle, ContainerBuilder, TextDisplayBuilder,
  EmbedBuilder, MessageFlags, PermissionFlagsBits, escapeMarkdown
} = require('discord.js');
const db = require('../storage/advanced-store');

// Numeric levels keep using advanced-store's XP formula. Only role rewards end here.
const TIERS = Object.freeze([
  [5, 'Rank E'], [10, 'Rank D'], [20, 'Rank C'], [50, 'Rank B'],
  [100, 'Rank A'], [200, 'Rank S'], [350, 'Rank SS'], [500, 'Rank SSS'],
  [750, 'Mythic'], [1000, 'Immortal'], [1500, 'Ascendant'], [2000, 'Celestial'],
  [3000, 'Cosmic'], [4000, 'Eternal'], [5000, 'Divine'], [6000, 'Transcendent'],
  [7000, 'Primordial'], [8000, 'Sovereign'], [9000, 'Omniversal'], [10000, 'Absolute']
].map(([level, name], index) => Object.freeze({ level, name: index < 8 ? name : `Kirin ${name}`, reuseExisting: index < 8 })));
const LEGACY_NAMES = { 5: 'Kirin Rookie', 10: 'Kirin Regular', 20: 'Kirin Veteran', 50: 'Kirin Elite',
  100: 'Kirin Champion', 200: 'Kirin Master', 350: 'Kirin Grandmaster', 500: 'Kirin Legend' };
const PAGE_SIZE = 5;
const RETRY_MS = 5 * 60_000;
const RECHECK_MS = 6 * 60 * 60_000;
const running = new Map(), installing = new Set(), sweeping = new Set(), cursors = new Map();
const fmt = n => Math.max(0, Number(n) || 0).toLocaleString('en-US');
const safe = value => escapeMarkdown(String(value || '').replace(/@/g, '@\u200b').replace(/[\u0000-\u001f]/g, ' ').slice(0, 240));

function config(gid) {
  const c = db.guild(gid).levelRewards ||= { enabled: false, roles: {}, channelId: null };
  c.roles ||= {};
  return c;
}

function tierFor(xp) {
  const level = db.level(Math.max(0, Number(xp) || 0));
  return TIERS.findLast(t => t.level <= level) || null;
}

function nameFor(guild, tier) {
  if (!tier) return 'Belum ada';
  const id = config(guild.id).roles[tier.level];
  return guild.roles?.cache.get(id)?.name || tier.name;
}

function stateFor(gid, uid) {
  return db.user(gid, uid).levelReward ||= { notifiedLevel: 0, assignedLevel: 0, roleId: null };
}

function isAdmin(i) {
  return !!i.memberPermissions?.has(PermissionFlagsBits.ManageGuild)
    && !!i.memberPermissions?.has(PermissionFlagsBits.ManageRoles);
}

function fail(gid, state, error) {
  const text = String(error?.message || error).slice(0, 350);
  state.error = text;
  state.retryAt = Date.now() + RETRY_MS;
  config(gid).lastError = text;
  db.write();
  return { ok: false, error: text };
}

async function botMember(guild) {
  const me = guild.members.me || await guild.members.fetchMe();
  if (!me.permissions.has(PermissionFlagsBits.ManageRoles)) throw new Error('Bot perlukan Manage Roles.');
  return me;
}

function checkRole(role, me) {
  if (!role || role.managed || role.id === role.guild.id || me.roles.highest.comparePositionTo(role) <= 0) {
    throw new Error('Letakkan role bot di atas semua role ganjaran; kemudian cuba setup semula.');
  }
}

async function notificationChannel(guild, channelId) {
  const channel = guild.channels.cache.get(channelId) || await guild.channels.fetch(channelId).catch(() => null);
  const me = guild.members.me || await guild.members.fetchMe();
  const perms = channel?.permissionsFor(me);
  const send = channel?.isThread?.() ? PermissionFlagsBits.SendMessagesInThreads : PermissionFlagsBits.SendMessages;
  if (!channel?.isTextBased() || typeof channel.send !== 'function'
    || !perms?.has([PermissionFlagsBits.ViewChannel, send, PermissionFlagsBits.EmbedLinks])) {
    throw new Error('Channel notis perlukan View Channel, Send Messages dan Embed Links untuk bot.');
  }
  return channel;
}

async function announce(member, tier, state, notify) {
  if (Number(state.notifiedLevel || 0) >= tier.level) return;
  // Reserve before sending: a restart or failed send must never replay old notices.
  state.notifiedLevel = tier.level;
  db.write();
  const c = config(member.guild.id);
  if (!notify || !c.channelId) return;
  try {
    const channel = await notificationChannel(member.guild, c.channelId);
    await channel.send({
      embeds: [new EmbedBuilder().setColor(0xb294ff).setTitle('🏆 Ganjaran Level')
        .setDescription(`<@${member.id}> membuka ganjaran **Level ${fmt(tier.level)}**!\nGanjaran: **${safe(nameFor(member.guild, tier))}**${tier.level === 10000 ? '\n👑 Tier terakhir dicapai. Level terus naik selepas ini.' : ''}`)],
      allowedMentions: { parse: [] }
    });
    delete state.noticeError;
  } catch (error) {
    state.noticeError = String(error.message || error).slice(0, 350);
    c.lastError = `Notis: ${state.noticeError}`;
  }
  db.write();
}

async function apply(member, { notify = true, force = false } = {}) {
  if (!member?.guild || member.user?.bot) return { ok: true, skipped: true };
  const gid = member.guild.id, c = config(gid);
  if (!c.enabled || installing.has(gid)) return { ok: true, skipped: true };
  const state = stateFor(gid, member.id);
  if (!force && Number(state.retryAt || 0) > Date.now()) return { ok: false, retry: true };
  try {
    // Compute inside the per-member queue so overlapping chat/voice awards see latest XP.
    const tier = tierFor(db.user(gid, member.id).xp);
    const roleId = tier && c.roles[tier.level];
    if (tier && !roleId) throw new Error(`Role ${tier.name} belum disediakan. Buka Tetapan ganjaran → Sediakan & aktifkan.`);
    const rewardIds = new Set([...Object.values(c.roles), ...(c.retiredRoleIds || [])]);
    const needsChange = m => (roleId && !m.roles.cache.has(roleId))
      || [...m.roles.cache.keys()].some(id => rewardIds.has(id) && id !== roleId);
    if (needsChange(member)) {
      const me = await botMember(member.guild);
      // A single-role PUT/DELETE preserves unrelated roles, even while other bots edit them.
      // Fetch fresh before a mutation because discord.js returns clones from add/remove.
      member = await member.guild.members.fetch({ user: member.id, force: true });
      if (roleId && !member.roles.cache.has(roleId)) {
        const role = member.guild.roles.cache.get(roleId) || await member.guild.roles.fetch(roleId);
        checkRole(role, me);
        member = await member.roles.add(roleId, `Kirin ganjaran Level ${tier.level}`);
      }
      for (const id of [...member.roles.cache.keys()]) {
        if (!rewardIds.has(id) || id === roleId) continue;
        const role = member.guild.roles.cache.get(id) || await member.guild.roles.fetch(id);
        checkRole(role, me);
        member = await member.roles.remove(id, 'Kirin: kekalkan tier ganjaran tertinggi sahaja');
      }
    }
    state.assignedLevel = tier?.level || 0;
    state.roleId = roleId || null;
    state.checkedAt = Date.now();
    delete state.retryAt;
    delete state.error;
    db.write();
    if (tier) await announce(member, tier, state, notify);
    return { ok: true, level: state.assignedLevel };
  } catch (error) { return fail(gid, state, error); }
}

function sync(member, options) {
  if (!member?.guild || member.user?.bot) return Promise.resolve({ ok: true, skipped: true });
  const key = `${member.guild.id}:${member.id}`;
  const previous = running.get(key) || Promise.resolve();
  const task = previous.catch(() => {}).then(() => apply(member, options));
  running.set(key, task);
  const clear = () => { if (running.get(key) === task) running.delete(key); };
  task.then(clear, clear);
  return task;
}

async function setup(guild, channelId) {
  if (installing.has(guild.id)) throw new Error('Setup sedang berjalan. Tunggu sebentar.');
  installing.add(guild.id);
  const c = config(guild.id);
  try {
    const me = await botMember(guild);
    const roles = await guild.roles.fetch();
    if (!c.channelId && channelId) await notificationChannel(guild, channelId);
    c.enabled = false;
    db.write();
    // Only the eight letter ranks explicitly requested by the owner may be adopted
    // by name. Once bound, IDs stay authoritative even after an admin renames a role.
    const plan = TIERS.map(tier => {
      const bound = roles.get(c.roles[tier.level]);
      let role = bound;
      if (tier.reuseExisting && (!bound || Number(c.schemaVersion || 0) < 2)) {
        const matches = [...roles.values()].filter(r => r.name === tier.name);
        if (matches.length > 1) throw new Error(`Nama ${tier.name} berganda. Namakan semula role pendua dahulu.`);
        role = matches[0] || bound;
      }
      if (role) {
        checkRole(role, me);
        if (role.id !== bound?.id && role.permissions.bitfield !== 0n) {
          throw new Error(`${tier.name} sedia ada mempunyai permissions. Kosongkan permissions khas role ganjaran itu dahulu.`);
        }
      }
      return { tier, role, bound };
    });
    c.retiredRoleIds ||= [];
    for (const item of plan) {
      const { tier, bound } = item;
      let { role } = item;
      if (!role) role = await guild.roles.create({
          name: tier.name, permissions: [], mentionable: false, hoist: false,
          colors: { primaryColor: tier.level === 10000 ? 0xf1c75b : 0xa78bfa },
          reason: 'Kirin: setup 20 tier ganjaran level'
        });
      if (tier.reuseExisting && role.name === LEGACY_NAMES[tier.level] && role.permissions.bitfield === 0n) {
        role = await role.setName(tier.name, 'Kirin: gunakan nama rank huruf');
      }
      checkRole(role, me);
      if (bound && bound.id !== role.id) c.retiredRoleIds.push(bound.id);
      c.roles[tier.level] = role.id;
      const activeIds = new Set(Object.values(c.roles));
      c.retiredRoleIds = [...new Set(c.retiredRoleIds)].filter(id => id !== guild.id && !activeIds.has(id));
      db.write(); // Partial setup can resume safely after a crash or permission failure.
    }
    // Existing XP receives the right role quietly, without a backlog of level-up notices.
    for (const [uid, u] of Object.entries(db.guild(guild.id).users)) {
      const state = stateFor(guild.id, uid);
      state.notifiedLevel = Math.max(Number(state.notifiedLevel || 0), tierFor(u.xp)?.level || 0);
      state.checkedAt = 0;
      delete state.retryAt;
    }
    if (!c.initialized) c.channelId = channelId || null;
    c.initialized = true;
    c.schemaVersion = 2;
    c.enabled = true;
    delete c.lastError;
    db.write();
  } catch (error) {
    c.lastError = String(error.message || error).slice(0, 350);
    db.write();
    throw error;
  } finally { installing.delete(guild.id); }
}

// Bounded recovery covers restarts, inactive users and failed role operations.
// No timers edit a public card, and no whole-server member fetch is needed.
async function sweep(client, options = {}) {
  for (const guild of client.guilds.cache.values()) {
    if (!config(guild.id).enabled || sweeping.has(guild.id)) continue;
    sweeping.add(guild.id);
    try {
      const users = db.guild(guild.id).users;
      const ids = Object.keys(users).filter(uid => tierFor(users[uid].xp) || users[uid].levelReward?.roleId);
      let cursor = (cursors.get(guild.id) || 0) % Math.max(1, ids.length), scanned = 0, fetched = 0;
      while (scanned++ < ids.length && fetched < 10) {
        const uid = ids[cursor]; cursor = (cursor + 1) % ids.length;
        const state = users[uid].levelReward, tier = tierFor(users[uid].xp), c = config(guild.id);
        if (Number(state?.retryAt || 0) > Date.now()) continue;
        if (state && !state.error && Date.now() - Number(state.checkedAt || 0) < RECHECK_MS
          && (state.absent || (state.roleId === c.roles[tier?.level] && Number(state.notifiedLevel || 0) >= (tier?.level || 0)))) continue;
        fetched++;
        let member;
        try { member = await guild.members.fetch({ user: uid, force: true }); }
        catch (error) {
          const pending = stateFor(guild.id, uid);
          if (Number(error.code) === 10007) { pending.absent = true; pending.checkedAt = Date.now(); db.write(); }
          else fail(guild.id, pending, error);
          continue;
        }
        delete stateFor(guild.id, uid).absent;
        await sync(member, options);
      }
      cursors.set(guild.id, cursor);
    } finally { sweeping.delete(guild.id); }
  }
}

function idsIn(message) {
  const ids = [];
  const walk = x => { if (x.toJSON) x = x.toJSON(); if (x.custom_id) ids.push(x.custom_id); for (const child of x.components || []) walk(child); };
  for (const x of message?.components || []) walk(x);
  return ids;
}

function payload(lines, rows) {
  const container = new ContainerBuilder().setAccentColor(0xa78bfa)
    .addTextDisplayComponents(new TextDisplayBuilder().setContent(lines.join('\n')));
  for (const row of rows) container.addActionRowComponents(row);
  return { flags: MessageFlags.IsComponentsV2, components: [container.toJSON()], allowedMentions: { parse: [] } };
}

function rewardsPayload(i, target, member, page = 0) {
  const xp = Math.max(0, Number(db.user(i.guildId, target).xp) || 0), level = db.level(xp);
  const current = tierFor(xp), next = TIERS.find(t => t.level > level), c = config(i.guildId);
  const pages = Math.ceil(TIERS.length / PAGE_SIZE);
  const active = [...TIERS].reverse().find(t => member?.roles?.cache.has(c.roles[t.level]));
  const lines = [
    '### 🏆 Ganjaran Level', `**${safe(member?.displayName || `User ${target}`)}** · Level **${fmt(level)}**`,
    `Role aktif: **${safe(nameFor(i.guild, active))}**`,
    c.enabled ? 'Satu role ganjaran tertinggi pada satu masa.' : '⏸️ Ganjaran belum diaktifkan. Admin: Menu Rank → Tetapan ganjaran.', ''
  ];
  for (const tier of TIERS.slice(page * PAGE_SIZE, (page + 1) * PAGE_SIZE)) {
    const isActive = tier.level === active?.level;
    const reached = level >= tier.level;
    const status = isActive ? 'Role aktif' : reached ? (tier === current ? 'Menunggu penyelarasan role' : 'Dicapai') : tier === next ? 'Seterusnya' : 'Terkunci';
    lines.push(`${isActive ? '👑' : reached ? '✅' : tier === next ? '🎯' : '🔒'} **Lv.${fmt(tier.level)} · ${safe(nameFor(i.guild, tier))}**\n${status}`);
  }
  lines.push('', next ? `🎯 **${safe(nameFor(i.guild, next))}** · baki **${fmt(next.level * next.level * 100 - xp)} XP**`
    : `👑 **${safe(nameFor(i.guild, current))} kekal.** Selepas Level 10,000, XP dan nombor level terus naik tanpa ganjaran tier baharu.`,
  `-# ${TIERS.length} tier · Halaman ${page + 1}/${pages} · Notis hanya ketika menerima tier baharu.`);
  const row = new ActionRowBuilder().addComponents(
    new ButtonBuilder().setCustomId(`rank_panel:rewards:${i.user.id}:${target}:${Math.max(0, page - 1)}`).setLabel('Sebelum').setEmoji('◀️').setStyle(ButtonStyle.Secondary).setDisabled(page === 0),
    new ButtonBuilder().setCustomId(`rank_panel:rewards:${i.user.id}:${target}:${Math.min(pages - 1, page + 1)}`).setLabel('Seterusnya').setEmoji('▶️').setStyle(ButtonStyle.Secondary).setDisabled(page === pages - 1)
  );
  return payload(lines, [row]);
}

function adminPayload(i, result = '') {
  const c = config(i.guildId), count = TIERS.filter(t => c.roles[t.level]).length;
  const button = (action, label, style = ButtonStyle.Secondary) => new ButtonBuilder()
    .setCustomId(`rank_panel:reward_admin:${i.user.id}:${action}`).setLabel(label).setStyle(style);
  return payload([
    '### ⚙️ Tetapan ganjaran level', `Status: **${c.enabled ? 'Aktif' : 'Dijeda / belum disediakan'}** · Role dipautkan: **${count}/20**`,
    `Notis tier baharu: ${c.channelId ? `<#${c.channelId}>` : '**Disenyapkan**'}`,
    '', 'Sediakan 20 role kosmetik hingga **Lv.10,000 · Kirin Absolute**. XP dan nombor level terus meningkat selepas itu.',
    'Paut automatik role sedia ada **Rank E, D, C, B, A, S, SS, SSS**. Role huruf yang belum ada akan dicipta.',
    'Ambang huruf: **5 · 10 · 20 · 50 · 100 · 200 · 350 · 500**. Level diambil terus daripada XP kad rank.',
    'Role lama diganti dengan tier tertinggi sahaja. Role lain ahli dikekalkan.',
    'Bot perlukan **Manage Roles** dan role bot mesti di atas semua role ganjaran.',
    'XP sedia ada diselaraskan berperingkat tanpa notis sejarah. Setup semula boleh membaiki role yang terpadam.',
    '-# Untuk pindahkan notis, buka /rank di channel tujuan → Tetapan ganjaran → Notis di sini.',
    ...(result ? ['', safe(result)] : []), ...(c.lastError ? ['', `⚠️ Terakhir: ${safe(c.lastError)}`] : [])
  ], [new ActionRowBuilder().addComponents(
    button('setup', 'Sediakan & aktifkan', ButtonStyle.Success), button('channel', 'Notis di sini'),
    button('silent', 'Senyapkan notis'), button('pause', 'Jeda ganjaran')
  )]);
}

async function open(i, target, admin = false) {
  if (admin && !isAdmin(i)) return i.reply({ content: '❌ Perlukan Manage Server dan Manage Roles.', flags: MessageFlags.Ephemeral });
  await i.deferReply({ flags: MessageFlags.Ephemeral });
  if (admin) return i.editReply(adminPayload(i));
  const member = await i.guild.members.fetch(target).catch(() => null);
  return i.editReply(rewardsPayload(i, target, member));
}

async function component(i) {
  if (!/^rank_panel:(rewards|reward_admin):/.test(i.customId || '')) return false;
  const reject = text => i.reply({ content: `❌ ${text}`, flags: MessageFlags.Ephemeral, allowedMentions: { parse: [] } });
  const rewards = /^rank_panel:rewards:(\d{17,20}):(\d{17,20}):([0-3])$/.exec(i.customId);
  const admin = /^rank_panel:reward_admin:(\d{17,20}):(setup|channel|silent|pause)$/.exec(i.customId);
  const owner = rewards?.[1] || admin?.[1];
  if (!i.isButton() || !i.guildId || i.message?.author?.id !== i.client.user.id || !idsIn(i.message).includes(i.customId)) {
    await reject('Panel ini tidak sah.'); return true;
  }
  if (owner !== i.user.id) { await reject('Buka /rank sendiri untuk menu ini.'); return true; }
  if (admin && !isAdmin(i)) { await reject('Perlukan Manage Server dan Manage Roles.'); return true; }
  await i.deferUpdate();
  if (rewards) {
    const member = await i.guild.members.fetch(rewards[2]).catch(() => null);
    await i.editReply(rewardsPayload(i, rewards[2], member, Number(rewards[3])));
    return true;
  }
  let result = '';
  try {
    if (installing.has(i.guildId)) throw new Error('Setup sedang berjalan. Tunggu sebentar.');
    const c = config(i.guildId);
    if (admin[2] === 'setup') {
      await setup(i.guild, i.channelId);
      result = '✅ Ganjaran aktif. Penyelarasan ahli berjalan berperingkat.';
    } else if (admin[2] === 'channel') {
      await notificationChannel(i.guild, i.channelId);
      c.channelId = i.channelId; db.write(); result = '✅ Notis tier baharu dihantar di channel ini.';
    } else if (admin[2] === 'silent') {
      c.channelId = null; db.write(); result = '✅ Notis disenyapkan. Role ganjaran masih berjalan.';
    } else {
      c.enabled = false; db.write(); result = '⏸️ Ganjaran dijeda. XP dan level masih meningkat; role semasa kekal.';
    }
  } catch (error) { result = `❌ ${error.message || error}`; }
  await i.editReply(adminPayload(i, result));
  return true;
}

module.exports = { TIERS, tierFor, nameFor, isAdmin, sync, setup, sweep, open, component };
