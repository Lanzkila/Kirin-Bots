const {
  ActionRowBuilder,
  ButtonBuilder,
  ButtonStyle,
  ChannelType,
  EmbedBuilder,
  MessageFlags,
  PermissionFlagsBits
} = require('discord.js');
const featureStore = require('../storage/feature-store');
const musicStore = require('../storage/music-store');
const advancedStore = require('../storage/advanced-store');
const { getSettings, updateSettings } = require('../core/settings-store');

const automodMemory = new Map();
const COLORS = { pending: 0xFEE75C, accepted: 0x57F287, rejected: 0xED4245 };

function short(value, max = 100) {
  const text = String(value || '').replace(/\s+/g, ' ').trim();
  return text.length > max ? `${text.slice(0, max - 1)}…` : text;
}

function suggestionEmbed(item) {
  const status = String(item.status || 'pending').toUpperCase();
  return new EmbedBuilder()
    .setColor(COLORS[item.status] || COLORS.pending)
    .setTitle(`💡 Suggestion #${item.id}`)
    .setDescription(item.text)
    .addFields(
      { name: 'Status', value: status, inline: true },
      { name: '👍', value: String(item.up?.length || 0), inline: true },
      { name: '👎', value: String(item.down?.length || 0), inline: true }
    )
    .setFooter({ text: `Daripada ${item.authorTag || item.authorId}` })
    .setTimestamp(item.createdAt || Date.now());
}

function suggestionComponents(item) {
  const locked = item.status !== 'pending';
  return [new ActionRowBuilder().addComponents(
    new ButtonBuilder().setCustomId(`suggest_vote_up:${item.id}`).setLabel(`👍 ${item.up?.length || 0}`).setStyle(ButtonStyle.Success).setDisabled(locked),
    new ButtonBuilder().setCustomId(`suggest_vote_down:${item.id}`).setLabel(`👎 ${item.down?.length || 0}`).setStyle(ButtonStyle.Danger).setDisabled(locked)
  )];
}

function ticketPanel() {
  return {
    embeds: [new EmbedBuilder()
      .setColor(0x5865F2)
      .setTitle('🎫 Support Ticket')
      .setDescription('Tekan **Open Ticket** untuk membuka channel bantuan peribadi.')],
    components: [new ActionRowBuilder().addComponents(
      new ButtonBuilder().setCustomId('ticket_open').setLabel('Open Ticket').setEmoji('🎫').setStyle(ButtonStyle.Primary)
    )]
  };
}

function closeTicketButton() {
  return [new ActionRowBuilder().addComponents(
    new ButtonBuilder().setCustomId('ticket_close').setLabel('Close Ticket').setEmoji('🔒').setStyle(ButtonStyle.Danger)
  )];
}

async function openTicket(i) {
  const existing = featureStore.ticketByUser(i.guildId, i.user.id);
  if (existing) {
    const channel = i.guild.channels.cache.get(existing.channelId);
    if (channel) {
      await i.reply({ content: `ℹ️ Kau sudah ada ticket: ${channel}`, flags: MessageFlags.Ephemeral });
      return true;
    }
    featureStore.closeTicket(i.guildId, existing.channelId);
  }

  const cfg = featureStore.settings(i.guildId);
  const botId = i.client.user.id;
  const overwrites = [
    { id: i.guild.roles.everyone.id, deny: [PermissionFlagsBits.ViewChannel] },
    { id: i.user.id, allow: [PermissionFlagsBits.ViewChannel, PermissionFlagsBits.SendMessages, PermissionFlagsBits.ReadMessageHistory, PermissionFlagsBits.AttachFiles] },
    { id: botId, allow: [PermissionFlagsBits.ViewChannel, PermissionFlagsBits.SendMessages, PermissionFlagsBits.ManageChannels, PermissionFlagsBits.ReadMessageHistory] }
  ];
  for (const role of i.guild.roles.cache.values()) {
    if (role.id === i.guild.roles.everyone.id || role.managed) continue;
    if (role.permissions.has(PermissionFlagsBits.Administrator) || role.permissions.has(PermissionFlagsBits.ManageMessages)) {
      overwrites.push({ id: role.id, allow: [PermissionFlagsBits.ViewChannel, PermissionFlagsBits.SendMessages, PermissionFlagsBits.ReadMessageHistory] });
    }
  }

  const channel = await i.guild.channels.create({
    name: `ticket-${short(i.user.username, 18).toLowerCase().replace(/[^a-z0-9-]/g, '-') || i.user.id}`,
    type: ChannelType.GuildText,
    parent: cfg.ticketCategoryId || undefined,
    permissionOverwrites: overwrites,
    reason: `Ticket opened by ${i.user.tag}`
  });
  const item = featureStore.openTicket(i.guildId, i.user.id, channel.id);
  await channel.send({
    content: `${i.user}`,
    embeds: [new EmbedBuilder().setColor(0x57F287).setTitle(`Ticket #${item.id}`).setDescription('Terangkan masalah atau pertanyaan kau di sini. Moderator boleh menutup ticket bila selesai.')],
    components: closeTicketButton()
  });
  await i.reply({ content: `✅ Ticket dibuat: ${channel}`, flags: MessageFlags.Ephemeral });
  return true;
}

async function closeTicket(i) {
  const ticket = featureStore.ticketByChannel(i.guildId, i.channelId);
  if (!ticket) {
    await i.reply({ content: '❌ Channel ini bukan ticket aktif.', flags: MessageFlags.Ephemeral });
    return true;
  }
  const allowed = i.user.id === ticket.uid || i.member.permissions.has(PermissionFlagsBits.ManageMessages);
  if (!allowed) {
    await i.reply({ content: '❌ Hanya pemilik ticket atau moderator boleh menutup ticket.', flags: MessageFlags.Ephemeral });
    return true;
  }
  featureStore.closeTicket(i.guildId, i.channelId);
  const pendingDelete = featureStore.addPendingDelete({
    guildId: i.guildId,
    channelId: i.channelId,
    at: Date.now() + 3000,
    reason: `Ticket closed by ${i.user.tag}`
  });
  await i.reply('🔒 Ticket akan ditutup dalam 3 saat.');
  setTimeout(async () => {
    await i.channel.delete(pendingDelete.reason).catch(() => {});
    featureStore.removePendingDelete(pendingDelete);
  }, 3000).unref?.();
  return true;
}

function caseEmbed(item) {
  return new EmbedBuilder()
    .setColor(0xED4245)
    .setTitle(`Moderation Case #${item.id}`)
    .addFields(
      { name: 'Action', value: String(item.type || 'Unknown'), inline: true },
      { name: 'User', value: item.targetId ? `<@${item.targetId}> (\`${item.targetId}\`)` : 'N/A', inline: true },
      { name: 'Moderator', value: item.moderatorId ? `<@${item.moderatorId}>` : 'System', inline: true },
      { name: 'Reason', value: String(item.reason || 'Tiada sebab').slice(0, 1024) },
      { name: 'Time', value: `<t:${Math.floor((item.at || Date.now()) / 1000)}:F>` }
    );
}

function recordCase(gid, type, targetId, moderatorId, reason, meta = {}) {
  return featureStore.recordCase(gid, { type, targetId, moderatorId, reason, meta });
}

function automodStatus(gid) {
  const a = featureStore.settings(gid).automod;
  const label = v => v ? '✅ ON' : '❌ OFF';
  return { embeds: [new EmbedBuilder().setColor(0x5865F2).setTitle('🛡️ AutoMod Kirin').addFields(
    { name: 'Spam', value: label(a.spam), inline: true },
    { name: 'Duplicates', value: label(a.duplicates), inline: true },
    { name: 'Mention Spam', value: label(a.mentions), inline: true },
    { name: 'Discord Invites', value: label(a.invites), inline: true },
    { name: 'Excessive Caps', value: label(a.caps), inline: true }
  )] };
}

async function warnAutomod(message, reason) {
  await message.delete().catch(() => {});
  const notice = await message.channel.send(`🛡️ ${message.author}, mesej dibuang: **${reason}**.`).catch(() => null);
  if (notice) setTimeout(() => notice.delete().catch(() => {}), 5000).unref?.();
  recordCase(message.guildId, 'AUTOMOD', message.author.id, message.client.user.id, reason);
}

async function onMessage(message) {
  if (!message.guild || message.author.bot) return false;
  if (message.member?.permissions?.has(PermissionFlagsBits.ManageMessages)) return false;
  const cfg = featureStore.settings(message.guildId).automod;
  if (!Object.values(cfg).some(Boolean)) return false;

  const text = message.content || '';
  const key = `${message.guildId}:${message.author.id}`;
  const now = Date.now();
  const m = automodMemory.get(key) || { times: [], lastText: '', dupCount: 0, lastAt: 0 };
  m.times = m.times.filter(t => now - t < 6000);
  m.times.push(now);
  const norm = text.toLowerCase().replace(/\s+/g, ' ').trim();
  if (norm && norm === m.lastText && now - m.lastAt < 30_000) m.dupCount += 1;
  else m.dupCount = 1;
  m.lastText = norm;
  m.lastAt = now;
  automodMemory.set(key, m);

  let reason = null;
  if (cfg.spam && m.times.length >= 7) reason = 'spam terlalu cepat';
  else if (cfg.duplicates && m.dupCount >= 3 && norm.length >= 4) reason = 'mesej duplicate berulang';
  else if (cfg.mentions && (message.mentions.users.size + message.mentions.roles.size) >= 6) reason = 'terlalu banyak mention';
  else if (cfg.invites && /(?:discord\.gg|discord(?:app)?\.com\/invite)\/[A-Za-z0-9-]+/i.test(text)) reason = 'Discord invite tidak dibenarkan';
  else if (cfg.caps) {
    const letters = [...text].filter(ch => /[A-Za-z]/.test(ch));
    const upper = letters.filter(ch => /[A-Z]/.test(ch)).length;
    if (letters.length >= 15 && upper / letters.length >= 0.8) reason = 'terlalu banyak huruf besar';
  }
  if (!reason) return false;
  await warnAutomod(message, reason);
  return true;
}

async function toggleRole(i) {
  const match = /^role_menu:(\d+)$/.exec(i.customId);
  if (!match) return false;
  const roleId = match[1];
  const menu = featureStore.roleMenu(i.guildId, i.message.id);
  if (!menu || !menu.roles.includes(roleId)) {
    await i.reply({ content: '❌ Role menu ini sudah tidak aktif.', flags: MessageFlags.Ephemeral });
    return true;
  }
  const role = i.guild.roles.cache.get(roleId);
  if (!role) {
    await i.reply({ content: '❌ Role itu sudah tiada.', flags: MessageFlags.Ephemeral });
    return true;
  }
  if (!role.editable) {
    await i.reply({ content: '❌ Role bot mesti berada lebih tinggi daripada role ini.', flags: MessageFlags.Ephemeral });
    return true;
  }
  const has = i.member.roles.cache.has(roleId);
  if (has) await i.member.roles.remove(role, 'Self role menu');
  else await i.member.roles.add(role, 'Self role menu');
  await i.reply({ content: has ? `➖ Role **${role.name}** dibuang.` : `✅ Role **${role.name}** ditambah.`, flags: MessageFlags.Ephemeral });
  return true;
}

async function button(i) {
  if (i.customId.startsWith('suggest_vote_')) {
    const match = /^suggest_vote_(up|down):(\d+)$/.exec(i.customId);
    if (!match) return false;
    const item = featureStore.voteSuggestion(i.guildId, Number(match[2]), i.user.id, match[1]);
    if (!item) {
      await i.reply({ content: '❌ Suggestion tidak dijumpai.', flags: MessageFlags.Ephemeral });
      return true;
    }
    await i.update({ embeds: [suggestionEmbed(item)], components: suggestionComponents(item) });
    return true;
  }
  if (i.customId === 'ticket_open') return openTicket(i);
  if (i.customId === 'ticket_close') return closeTicket(i);
  if (i.customId.startsWith('role_menu:')) return toggleRole(i);
  return false;
}

async function exportConfig(i) {
  const advanced = advancedStore.guild(i.guildId);
  const payload = {
    format: 'kirin-bot-config',
    version: 1,
    guildId: i.guildId,
    exportedAt: new Date().toISOString(),
    core: getSettings(i.guildId),
    music: musicStore.settings(i.guildId),
    features: featureStore.exportGuild(i.guildId),
    advanced: {
      aiChannelId: advanced.aiChannelId || null,
      tempCreatorId: advanced.tempCreatorId || null,
      feeds: advanced.feeds || [],
      anime: advanced.anime || null,
      malNews: advanced.malNews || null,
      social: advanced.social || []
    }
  };
  const attachment = Buffer.from(JSON.stringify(payload, null, 2));
  await i.reply({ content: '✅ Config server diexport. Fail ini tidak mengandungi token/password.', files: [{ attachment, name: `kirin-config-${i.guildId}.json` }], flags: MessageFlags.Ephemeral });
}

async function importConfig(i) {
  const attachment = i.options.getAttachment('file', true);
  if (!attachment.name?.toLowerCase().endsWith('.json')) throw new Error('Gunakan fail JSON daripada `/config export`.');
  const response = await fetch(attachment.url);
  if (!response.ok) throw new Error(`Fail config tidak dapat dimuat turun (${response.status}).`);
  const body = await response.json();
  if (body.format !== 'kirin-bot-config') throw new Error('Format config bukan Kirin Bot config.');
  if (body.core) updateSettings(i.guildId, body.core);
  if (body.music) musicStore.updateSettings(i.guildId, body.music);
  if (body.features) featureStore.importGuild(i.guildId, body.features);
  if (body.advanced) {
    const g = advancedStore.guild(i.guildId);
    for (const key of ['aiChannelId', 'tempCreatorId', 'feeds', 'anime', 'malNews', 'social']) {
      if (Object.prototype.hasOwnProperty.call(body.advanced, key)) g[key] = body.advanced[key];
    }
    advancedStore.write();
  }
  await i.reply({ content: '✅ Config berjaya diimport. Restart bot hanya diperlukan jika kau mahu memastikan semua cache lama dibersihkan.', flags: MessageFlags.Ephemeral });
}

function changelogPayload() {
  return { embeds: [new EmbedBuilder()
    .setColor(0x5865F2)
    .setTitle('📝 Kirin Bot • Changelog')
    .setDescription([
      '**Music** — request channel, 24/7 voice, vote skip, FFmpeg presets, resume session, user stats.',
      '**Anime** — character, seiyuu, random anime, local watchlist, release countdown.',
      '**Community** — suggestions, ticket/support, self role menu, temporary roles.',
      '**Moderation** — case IDs + AutoMod toggles.',
      '**System** — config export/import, owner console, health watch.',
      '**MAL** — command carian MAL kekal dibuang; MAL News sahaja dikekalkan.'
    ].join('\n'))
    .setFooter({ text: 'Kirin Discord Bot • feature batch' })] };
}

async function isOwner(i) {
  const configured = String(process.env.BOT_OWNER_ID || '').split(',').map(x => x.trim()).filter(Boolean);
  if (configured.length) return configured.includes(i.user.id);
  const owner = i.client.application?.owner;
  if (owner?.id) return owner.id === i.user.id;
  if (owner?.members?.has) return owner.members.has(i.user.id);
  return i.user.id === i.guild.ownerId;
}

async function ownerConsole(i, deps) {
  if (!(await isOwner(i))) {
    await i.reply({ content: '❌ Owner console hanya untuk pemilik bot.', flags: MessageFlags.Ephemeral });
    return true;
  }
  const sub = i.options.getSubcommand();
  if (sub === 'cleanup') {
    const removed = featureStore.cleanup();
    await i.reply({ content: `✅ Cleanup selesai. ${removed} rekod lama dibuang.`, flags: MessageFlags.Ephemeral });
    return true;
  }
  if (sub === 'reload') {
    featureStore.reload();
    musicStore.reload?.();
    await i.reply({ content: '✅ Config store dimuat semula. Ini bukan hot-reload source code.', flags: MessageFlags.Ephemeral });
    return true;
  }
  if (sub === 'cache') {
    const memory = process.memoryUsage();
    const musicStats = deps.music?.stats?.() || {};
    await i.reply({ embeds: [new EmbedBuilder().setColor(0x5865F2).setTitle('🧠 Cache / Memory').addFields(
      { name: 'RSS', value: `${Math.round(memory.rss / 1024 / 1024)} MB`, inline: true },
      { name: 'Heap', value: `${Math.round(memory.heapUsed / 1024 / 1024)} MB`, inline: true },
      { name: 'Music States', value: String(musicStats.guilds || 0), inline: true },
      { name: 'Playing', value: String(musicStats.playing || 0), inline: true },
      { name: 'Connected', value: String(musicStats.connected || 0), inline: true }
    )], flags: MessageFlags.Ephemeral });
    return true;
  }
  if (sub === 'diagnostics') {
    const health = deps.healthWatch?.lastStatus?.() || {};
    const rows = Object.entries(health).map(([k, v]) => `${v.ok ? '✅' : '❌'} **${k}** — ${v.detail || (v.ok ? 'OK' : 'Fail')}`);
    await i.reply({ embeds: [new EmbedBuilder().setColor(0x5865F2).setTitle('🩺 Owner Diagnostics').setDescription(rows.join('\n') || 'Health check belum berjalan.').addFields(
      { name: 'Node', value: process.version, inline: true },
      { name: 'discord.js', value: require('discord.js').version, inline: true }
    )], flags: MessageFlags.Ephemeral });
    return true;
  }
  return false;
}

async function interaction(i, deps = {}) {
  const name = i.commandName;
  if (name === 'suggestconfig') {
    const sub = i.options.getSubcommand();
    const channelId = sub === 'setchannel' ? i.options.getChannel('channel', true).id : null;
    featureStore.updateSettings(i.guildId, { suggestionChannelId: channelId });
    await i.reply({ content: channelId ? `✅ Suggestion channel ditetapkan ke <#${channelId}>.` : '✅ Suggestion channel dibuang.', flags: MessageFlags.Ephemeral });
    return true;
  }
  if (name === 'suggest') {
    const cfg = featureStore.settings(i.guildId);
    const channel = cfg.suggestionChannelId ? i.guild.channels.cache.get(cfg.suggestionChannelId) : i.channel;
    if (!channel?.isTextBased()) throw new Error('Suggestion channel belum ditetapkan atau tidak sah.');
    const item = featureStore.createSuggestion(i.guildId, { authorId: i.user.id, authorTag: i.user.tag, text: i.options.getString('text', true), channelId: channel.id });
    const message = await channel.send({ embeds: [suggestionEmbed(item)], components: suggestionComponents(item) });
    item.messageId = message.id;
    featureStore.write();
    await i.reply({ content: `✅ Suggestion #${item.id} dihantar ke ${channel}.`, flags: MessageFlags.Ephemeral });
    return true;
  }
  if (name === 'suggeststatus') {
    const item = featureStore.setSuggestionStatus(i.guildId, i.options.getInteger('id', true), i.options.getString('status', true));
    if (!item) throw new Error('Suggestion ID tidak dijumpai.');
    const channel = i.guild.channels.cache.get(item.channelId);
    const message = channel?.isTextBased() ? await channel.messages.fetch(item.messageId).catch(() => null) : null;
    if (message) await message.edit({ embeds: [suggestionEmbed(item)], components: suggestionComponents(item) }).catch(() => {});
    await i.reply({ content: `✅ Suggestion #${item.id} → **${item.status.toUpperCase()}**.`, flags: MessageFlags.Ephemeral });
    return true;
  }
  if (name === 'ticket') {
    const sub = i.options.getSubcommand();
    if (sub === 'panel') {
      if (!i.member.permissions.has(PermissionFlagsBits.ManageGuild)) throw new Error('Manage Server diperlukan untuk buat ticket panel.');
      const channel = i.options.getChannel('channel') || i.channel;
      const category = i.options.getChannel('category');
      if (category) featureStore.updateSettings(i.guildId, { ticketCategoryId: category.id });
      await channel.send(ticketPanel());
      await i.reply({ content: `✅ Ticket panel dibuat di ${channel}.${category ? ` Category: **${category.name}**.` : ''}`, flags: MessageFlags.Ephemeral });
      return true;
    }
    if (sub === 'close') return closeTicket(i);
  }
  if (name === 'case') {
    const item = featureStore.getCase(i.guildId, i.options.getInteger('id', true));
    if (!item) throw new Error('Case ID tidak dijumpai.');
    await i.reply({ embeds: [caseEmbed(item)], flags: MessageFlags.Ephemeral });
    return true;
  }
  if (name === 'cases') {
    const user = i.options.getUser('user', true);
    const items = featureStore.casesFor(i.guildId, user.id);
    const lines = items.map(x => `**#${x.id}** • ${x.type} • <t:${Math.floor(x.at / 1000)}:R> • ${short(x.reason, 80)}`).join('\n') || 'Tiada case.';
    await i.reply({ embeds: [new EmbedBuilder().setColor(0xED4245).setTitle(`Cases • ${user.tag}`).setDescription(lines)], flags: MessageFlags.Ephemeral });
    return true;
  }
  if (name === 'caseadmin') {
    const ok = featureStore.deleteCase(i.guildId, i.options.getInteger('id', true));
    await i.reply({ content: ok ? '✅ Case dipadam.' : '❌ Case tidak dijumpai.', flags: MessageFlags.Ephemeral });
    return true;
  }
  if (name === 'automod') {
    const sub = i.options.getSubcommand();
    if (sub === 'status') {
      await i.reply({ ...automodStatus(i.guildId), flags: MessageFlags.Ephemeral });
      return true;
    }
    const enabled = i.options.getString('state', true) === 'on';
    featureStore.updateSettings(i.guildId, { automod: { [sub]: enabled } });
    await i.reply({ content: `✅ AutoMod **${sub}** ${enabled ? 'ON' : 'OFF'}.`, flags: MessageFlags.Ephemeral });
    return true;
  }
  if (name === 'temprole') {
    const user = i.options.getUser('user', true);
    const role = i.options.getRole('role', true);
    const minutes = i.options.getInteger('minutes', true);
    const member = await i.guild.members.fetch(user.id);
    if (!role.editable || role.managed) throw new Error('Role bot mesti berada lebih tinggi dan role tidak boleh managed/integration role.');
    await member.roles.add(role, `Temporary role by ${i.user.tag}`);
    featureStore.addTempRole({ guildId: i.guildId, userId: user.id, roleId: role.id, expiresAt: Date.now() + minutes * 60_000 });
    await i.reply({ content: `✅ ${user} mendapat **${role.name}** selama ${minutes} minit.`, flags: MessageFlags.Ephemeral });
    return true;
  }
  if (name === 'rolemenu') {
    const title = i.options.getString('title', true);
    const roles = ['role1', 'role2', 'role3', 'role4', 'role5'].map(k => i.options.getRole(k)).filter(Boolean);
    if (roles.some(r => !r.editable || r.managed)) throw new Error('Semua role mesti berada di bawah role bot dan bukan managed role.');
    const buttons = roles.map(role => new ButtonBuilder().setCustomId(`role_menu:${role.id}`).setLabel(short(role.name, 75)).setStyle(ButtonStyle.Secondary));
    const msg = await i.channel.send({ embeds: [new EmbedBuilder().setColor(0x5865F2).setTitle(title).setDescription('Tekan button untuk tambah/buang role sendiri.')], components: [new ActionRowBuilder().addComponents(...buttons)] });
    featureStore.setRoleMenu(i.guildId, msg.id, roles.map(r => r.id));
    await i.reply({ content: '✅ Role menu dibuat.', flags: MessageFlags.Ephemeral });
    return true;
  }
  if (name === 'config') {
    const sub = i.options.getSubcommand();
    if (sub === 'export') return exportConfig(i), true;
    if (sub === 'import') return importConfig(i), true;
  }
  if (name === 'changelog') {
    await i.reply(changelogPayload());
    return true;
  }
  if (name === 'bot') return ownerConsole(i, deps);
  return false;
}

async function restore(client) {
  let changed = false;
  const root = featureStore.read();

  // Ticket metadata memang persistent. Masa startup kita reconcile dengan Discord
  // supaya channel yang sudah dipadam ketika bot offline tidak mengunci user.
  for (const [gid, data] of Object.entries(root.guilds || {})) {
    const guild = client.guilds.cache.get(gid);
    if (!guild) continue;
    const tickets = data.tickets;
    if (!tickets?.channels) continue;

    tickets.users ||= {};
    for (const [channelId, item] of Object.entries(tickets.channels)) {
      const channel = guild.channels.cache.get(channelId) || await guild.channels.fetch(channelId).catch(() => null);
      if (channel) continue;
      delete tickets.channels[channelId];
      if (item?.uid && tickets.users[item.uid] === channelId) delete tickets.users[item.uid];
      changed = true;
    }
  }

  if (changed) featureStore.write();
  await poll(client);
}

async function poll(client) {
  for (const item of featureStore.dueTempRoles()) {
    try {
      const guild = client.guilds.cache.get(item.guildId) || await client.guilds.fetch(item.guildId).catch(() => null);
      const member = guild ? await guild.members.fetch(item.userId).catch(() => null) : null;
      if (member?.roles.cache.has(item.roleId)) await member.roles.remove(item.roleId, 'Temporary role expired').catch(() => {});
    } finally {
      featureStore.removeTempRole(item);
    }
  }

  for (const item of featureStore.duePendingDeletes()) {
    try {
      const guild = client.guilds.cache.get(item.guildId) || await client.guilds.fetch(item.guildId).catch(() => null);
      const channel = guild ? guild.channels.cache.get(item.channelId) || await guild.channels.fetch(item.channelId).catch(() => null) : null;
      if (channel) await channel.delete(item.reason || 'Kirin restore: pending channel delete').catch(() => {});
    } finally {
      featureStore.removePendingDelete(item);
    }
  }
}

module.exports = {
  interaction,
  button,
  onMessage,
  poll,
  restore,
  recordCase,
  changelogPayload,
  automodStatus
};
