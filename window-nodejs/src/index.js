require('dotenv').config();
const { acquireRuntimeLock } = require('./core/runtime-lock');
const releaseRuntimeLock = acquireRuntimeLock(require('node:path').join(__dirname, '..', 'data'));
process.once('exit', releaseRuntimeLock);
const {
  Client, GatewayIntentBits, Partials, EmbedBuilder,
  PermissionFlagsBits, Events, MessageFlags
} = require('discord.js');
const { getSettings, updateSettings, addWarning, getWarnings, clearWarnings } = require('./core/settings-store');
const commandRegistry = require('./commands/registry');
const advanced = require('./features/advanced');
const music = require('./music/player');
const radio = require('./radio/service');
const utility = require('./utility/utility');
const anilist = require('./anime/anilist');
const malNews = require('./feeds/mal-news');
const social = require('./feeds/social');
const feeds = require('./feeds');
const telegramBridge = require('./integrations/telegram-bridge');
const video = require('./media/video');
const youtube = require('./media/youtube');
const prefixManager = require('./commands/prefix');
const system = require('./core/system');
const help = require('./commands/help');
const animeCompare = require('./anime/compare');
const errorLog = require('./core/error-log');
const animeTools = require('./anime/tools');
const community = require('./community/community');
const healthWatch = require('./core/health-watch');
const notificationCenter = require('./notifications/center');
const l4d2 = require('./l4d2/publisher');
const adultPublisher = require('./adult/publisher');
const autoLinkPublisher = require('./publishers/auto-link');
const presence = require('./core/presence');
const kirinBackup = require('./backup/kirin-backup');
const presenceManager = presence.createPresenceManager();
process.once('exit', () => radio.shutdown());

if (process.env.KIRIN_DESKTOP_CONTROL_PORT) {
  Object.defineProperty(globalThis, '__KIRIN_DESKTOP_PRESENCE_CONTROL__', {
    configurable: false,
    enumerable: false,
    writable: false,
    value: Object.freeze({
      status: () => presenceManager.status(),
      setManual: async (activityType, text) => {
        await presenceManager.setManual(activityType, text);
        return presenceManager.status();
      },
      setAuto: async (enabled, intervalSeconds) => {
        await presenceManager.setAuto(enabled, intervalSeconds);
        return presenceManager.status();
      },
      reset: async () => {
        await presenceManager.reset();
        return presenceManager.status();
      }
    })
  });

  Object.defineProperty(globalThis, '__KIRIN_DESKTOP_BACKUP_CONTROL__', {
    configurable: false,
    enumerable: false,
    writable: false,
    value: Object.freeze({
      create: targetPath => kirinBackup.writeBackup(targetPath)
    })
  });
}

music.setPresenceListener(() => presenceManager.refresh());

if (!process.env.DISCORD_TOKEN) throw new Error('DISCORD_TOKEN belum diisi dalam .env');

const client = new Client({
  intents: [GatewayIntentBits.Guilds, GatewayIntentBits.GuildMembers, GatewayIntentBits.GuildMessages, GatewayIntentBits.GuildMessageTyping, GatewayIntentBits.MessageContent, GatewayIntentBits.GuildVoiceStates],
  partials: [Partials.GuildMember]
});

const color = 0x5865F2;
const RADIO_LOCKED_PREFIX_COMMANDS = new Set([
  'join', 'playdirect', 'playselect', 'pause', 'resume', 'skip', 'stop',
  'queue', 'nowplaying', 'back', 'shuffle', 'autoplay', 'volume', 'playlist'
]);
const RADIO_LOCKED_SLASH_COMMANDS = new Set([
  'join', 'play', 'pause', 'resume', 'skip', 'stop', 'queue', 'nowplaying',
  'loop', 'back', 'shuffle', 'autoplay', 'volume', 'playlist'
]);
const ok = text => ({ content: `✅ ${text}`, flags: MessageFlags.Ephemeral });
const fail = text => ({ content: `❌ ${text}`, flags: MessageFlags.Ephemeral });

function musicJoinEmbed(voice, requester) {
  const requesterName = requester?.tag || requester?.username || 'Pengguna';
  return new EmbedBuilder()
    .setColor(0x57F287)
    .setTitle('🎧 Bot Masuk Music Channel')
    .setDescription(`Bot berjaya masuk ke **${voice.name}**.`)
    .addFields(
      { name: 'Voice Channel', value: `<#${voice.id}>`, inline: true },
      { name: 'Status', value: '✅ Connected', inline: true }
    )
    .setFooter({ text: `Diminta oleh ${requesterName}` })
    .setTimestamp();
}

function pingTestEmbed(responseMs, websocketPing) {
  const websocketValue = Number.isFinite(websocketPing) && websocketPing >= 0
    ? `${websocketPing} ms`
    : 'Tidak tersedia';

  return new EmbedBuilder()
    .setColor(0x57F287)
    .setTitle('🏓 Ping Test')
    .setDescription('Pong! Kirin Bot aktif dan berjaya membalas permintaan.')
    .addFields(
      { name: 'Respons Bot', value: `${responseMs} ms`, inline: true },
      { name: 'Discord WebSocket', value: websocketValue, inline: true }
    )
    .setFooter({ text: 'Kirin-Bots • Connection Diagnostics' })
    .setTimestamp();
}

async function sendLog(guild, title, fields, logColor = color) {
  const id = getSettings(guild.id).logChannelId;
  const channel = id && guild.channels.cache.get(id);
  if (!channel?.isTextBased()) return;
  await channel.send({ embeds: [new EmbedBuilder().setColor(logColor).setTitle(title).addFields(fields).setTimestamp()] }).catch(() => {});
}

async function resolveMember(interaction) {
  const user = interaction.options.getUser('user', true);
  const member = await interaction.guild.members.fetch(user.id).catch(() => null);
  return { user, member };
}

function hierarchyError(interaction, member) {
  if (!member) return 'Pengguna itu tidak berada dalam server.';
  if (member.id === interaction.user.id) return 'Kau tidak boleh menjalankan tindakan ini pada diri sendiri.';
  if (member.id === interaction.guild.ownerId) return 'Pemilik server tidak boleh dimoderasi.';
  const actor = interaction.member;
  if (interaction.guild.ownerId !== actor.id && actor.roles.highest.comparePositionTo(member.roles.highest) <= 0) return 'Role pengguna itu sama atau lebih tinggi daripada role kau.';
  if (!member.manageable) return 'Role bot mesti berada lebih tinggi daripada role pengguna itu.';
  return null;
}

client.once(Events.ClientReady, ready => {
  console.log(`Bot aktif sebagai ${ready.user.tag}`);
  errorLog.setClient(client);
  presenceManager.start(client, music.presenceSnapshot).catch(error => {
    console.error('Discord Presence:', error.message || error);
  });
  const notifyClient = source => notificationCenter.wrapClient(client, source);
  advanced.restore(client).catch(console.error);
  notificationCenter.startup(client, { music, healthWatch, telegramBridge }).catch(console.error);
  advanced.poll(notifyClient('Notify / Reminder')).catch(console.error);
  feeds.poll(notifyClient('Feeds')).catch(console.error);
  anilist.poll(notifyClient('AniList')).catch(console.error);
  malNews.poll(notifyClient('MAL News')).catch(console.error);
  telegramBridge.poll(notifyClient('Telegram')).catch(console.error);
  community.restore(client).catch(console.error);
  healthWatch.poll(client).catch(console.error);
  music.offerResume(client).catch(console.error);
  setInterval(() => advanced.checkpointVoice(client).catch(console.error), 60_000);
  setInterval(() => notificationCenter.poll(client).catch(console.error), 60_000);
  setInterval(() => advanced.poll(notifyClient('Notify / Reminder')).catch(console.error), 5 * 60_000);
  setInterval(() => feeds.poll(notifyClient('Feeds')).catch(console.error), 5 * 60_000);
  setInterval(() => anilist.poll(notifyClient('AniList')).catch(console.error), 5 * 60_000);
  setInterval(() => malNews.poll(notifyClient('MAL News')).catch(console.error), 60_000);
  setInterval(() => telegramBridge.poll(notifyClient('Telegram')).catch(console.error), 15_000);
  setInterval(() => community.poll(client).catch(console.error), 60_000);
  setInterval(() => healthWatch.poll(client).catch(console.error), 10 * 60_000);
});

client.on(Events.ShardReady, () => {
  presenceManager.refresh(true).catch(error => console.error('Presence shard ready:', error.message || error));
});
client.on(Events.ShardResume, () => {
  presenceManager.refresh(true).catch(error => console.error('Presence shard resume:', error.message || error));
});

client.on(Events.TypingStart, typing => {
  if (typing.user?.bot || !(typing.guild || typing.channel?.guild)) return;
  presenceManager.notifyChatActivity('typing').catch(error => {
    console.error('Presence chat typing:', error.message || error);
  });
});

client.on(Events.MessageCreate, async message => {
  if (message.author.bot || !message.guild) return;
  presenceManager.notifyChatActivity('message').catch(error => {
    console.error('Presence chat message:', error.message || error);
  });
  try {
    if (await community.onMessage(message)) return;
  } catch (error) {
    console.error('AutoMod:', error);
    errorLog.report(message.guildId, 'AutoMod', error).catch(() => {});
  }
  try {
    if (await autoLinkPublisher.onMessage(message)) return;
  } catch (error) {
    console.error('Auto link publisher:', error);
    errorLog.report(message.guildId, 'Auto link publisher', error, message.content.slice(0, 500)).catch(() => {});
  }
  if (await prefixManager.message(message)) return;
  const prefix = prefixManager.get(message.guildId);
  const match = prefixManager.match(message.content, prefix);
  if (!match) return advanced.onMessage(client, message);

  const aliases = {
    j:'join', join:'join', p:'playdirect', play:'playselect', ps:'playselect', pl:'playlist', u:'pause', pause:'pause', r:'resume', resume:'resume',
    k:'skip', skip:'skip', s:'stop', stop:'stop', q:'queue', queue:'queue', l:'loop', loop:'loop',
    n:'nowplaying', nowplaying:'nowplaying', b:'back', back:'back', shuffle:'shuffle', autoplay:'autoplay',
    v:'volume', volume:'volume', video:'video', vid:'video', yt:'youtube', youtube:'youtube', history:'history', hist:'history',
    fav:'favorites', favorite:'favorites', favorites:'favorites', playlist:'playlist', dj:'dj',
    status:'status', animecompare:'animecompare', compare:'animecompare', help:'help',
    voteskip:'voteskip', mystats:'mystats', musicstats:'musicstats', mstats:'musicstats', character:'character', char:'character', seiyuu:'seiyuu',
    animerandom:'animerandom', randomanime:'animerandom', countdown:'countdown', changelog:'changelog',
    equalizer:'equalizer', eq:'equalizer', skin:'skin', playercolor:'skin', color:'skin', karaoke:'karaoke',
    lyrics:'lyrics', lyric:'lyrics', lirik:'lyrics', radio:'radio',
    calc:'utility_calc', currency:'utility_currency', unit:'utility_unit', percent:'utility_percent',
    time:'utility_time', bmi:'utility_bmi', random:'utility_random'
  };
  const name = aliases[match[1].toLowerCase()];
  if (!name) return;

  try {
    if (name === 'radio') {
      await radio.handlePrefix(message, match[2], music.state(message.guildId));
      return;
    }
    if (name.startsWith('utility_')) {
      await utility.handlePrefix(message, name.slice('utility_'.length), match[2]);
      return;
    }
    if (radio.isActive(message.guildId) && RADIO_LOCKED_PREFIX_COMMANDS.has(name)) {
      await message.reply('Radio sedang LIVE. Hentikan radio dahulu dengan ' + prefix + 'radio stop sebelum menggunakan Music Player.');
      return;
    }
    if (name === 'help') {
      await message.reply(help.payload(message.guildId, message.author.id));
      return;
    }

    if (name === 'mystats') {
      await message.reply(music.userStatsView(message.guildId, message.author));
      return;
    }

    if (name === 'musicstats') {
      await message.reply(music.serverStatsView(message.guildId));
      return;
    }

    if (name === 'voteskip') {
      const result = music.voteSkip(message);
      await message.reply(result.skipped ? `✅ Vote cukup (${result.votes}/${result.needed}). Lagu dilangkau.` : result.enabled ? `🗳️ Vote skip diterima (${result.votes}/${result.needed}).` : '❌ Vote skip belum diaktifkan oleh admin.');
      return;
    }

    if (name === 'character') {
      if (!match[2]) return message.reply(`❌ Gunakan \`${prefix}character nama\`.`);
      await message.channel.sendTyping().catch(() => {});
      await message.reply(await animeTools.character(match[2]));
      return;
    }

    if (name === 'seiyuu') {
      if (!match[2]) return message.reply(`❌ Gunakan \`${prefix}seiyuu nama\`.`);
      await message.channel.sendTyping().catch(() => {});
      await message.reply(await animeTools.seiyuu(match[2]));
      return;
    }

    if (name === 'animerandom') {
      await message.channel.sendTyping().catch(() => {});
      await message.reply(await animeTools.randomAnime({ genre: match[2] || null }));
      return;
    }

    if (name === 'countdown') {
      if (!match[2]) return message.reply(`❌ Gunakan \`${prefix}countdown nama anime\`.`);
      await message.channel.sendTyping().catch(() => {});
      await message.reply(await animeTools.countdown(match[2]));
      return;
    }

    if (name === 'changelog') {
      await message.reply(community.changelogPayload());
      return;
    }

    if (name === 'status') {
      const waiting = await message.reply('⏳ Semak status bot…');
      await waiting.edit(await system.status(client, music));
      return;
    }

    if (name === 'animecompare') {
      if (!match[2]) return message.reply(`❌ Gunakan \`${prefix}compare nama anime\`.`);
      await message.channel.sendTyping().catch(() => {});
      await message.reply(await animeCompare.compare(match[2]));
      return;
    }

    if (name === 'equalizer') {
      if (!music.canControl(message.member, message.guildId)) return message.reply('❌ DJ Mode aktif. Hanya DJ role atau moderator boleh ubah equalizer.');
      const parts = String(match[2] || '').trim().split(/\s+/).filter(Boolean);
      if (!parts.length) return message.reply(`🎚️ Equalizer semasa: **${music.equalizerText(message.guildId)}**`);
      const preset = parts[0].toLowerCase();
      const custom = preset === 'custom' ? { bass: parts[1], mid: parts[2], treble: parts[3] } : {};
      music.setEqualizer(message.guildId, preset, custom);
      await music.refresh(message.guildId);
      await message.reply(`✅ Equalizer → **${music.equalizerText(message.guildId)}**. Digunakan bermula lagu seterusnya.`);
      return;
    }

    if (name === 'skin') {
      if (!message.member.permissions.has(PermissionFlagsBits.ManageGuild)) return message.reply('❌ Player skin memerlukan permission Manage Server.');
      if (!match[2]) return message.reply(`🎨 Player skin semasa: **${music.playerSkin(message.guildId)}**`);
      const hex = music.setPlayerColor(message.guildId, match[2].trim());
      await music.refresh(message.guildId);
      await message.reply(`✅ Player skin → **${hex}**.`);
      return;
    }

    if (name === 'karaoke') {
      if (!music.canControl(message.member, message.guildId)) return message.reply('❌ DJ Mode aktif. Hanya DJ role atau moderator boleh ubah Karaoke Mode.');
      const value = String(match[2] || '').trim().toLowerCase();
      if (!['on','off'].includes(value)) return message.reply(`❌ Gunakan \`${prefix}karaoke on\` atau \`${prefix}karaoke off\`.`);
      const enabled = music.setKaraokeMode(message.guildId, value === 'on');
      await music.refresh(message.guildId);
      await message.reply(`✅ Karaoke Mode **${enabled ? 'ON' : 'OFF'}**. Digunakan bermula lagu seterusnya.`);
      return;
    }

    if (name === 'join') {
      const voice = music.join(message);
      await message.reply({
        embeds: [musicJoinEmbed(voice, message.author)],
        allowedMentions: { parse: [] }
      });
      return;
    }

    if (name === 'playdirect') {
      if (!match[2]) return message.reply(`❌ Masukkan nama lagu atau link selepas ${prefix}p.`);
      presenceManager.notifyChatActivity('music_request', match[2]).catch(error => console.error('Presence music request:', error.message || error));
      const track = await music.play(message, match[2]);
      await message.reply(music.queueCard(track, message.guildId, { requestControls: true }));
      const panel = await message.reply(music.view(message.guildId));
      music.attach(message.guildId, panel);
      return;
    }

    if (name === 'playselect') {
      if (!match[2]) return message.reply(`❌ Masukkan nama lagu atau link selepas ${prefix}ps.`);
      presenceManager.notifyChatActivity('music_request', match[2]).catch(error => console.error('Presence music request:', error.message || error));
      const result = await music.request(message, match[2], { requestControls: true });
      if (result.kind === 'select') {
        await message.reply(result.payload);
        return;
      }
      const track = result.track;
      await message.reply(music.queueCard(track, message.guildId, { requestControls: true }));
      const panel = await message.reply(music.view(message.guildId));
      music.attach(message.guildId, panel);
      return;
    }

    if (name === 'youtube') {
      const link = String(match[2] || '').trim();
      if (!link) {
        return message.reply(`❌ Gunakan \`${prefix}yt <URL_YOUTUBE>\`.`);
      }
      const result = await youtube.sendPlayerToChannel(message.channel, link);
      await message.reply(youtube.formatPlayerResult(result));
      return;
    }

    if (name === 'video') {
      if (!match[2]) return message.reply(`❌ Masukkan link video selepas ${prefix}video.`);
      const result = await video.fromLink(match[2]);
      await message.reply(result.payload);
      return;
    }

    if (name === 'history') {
      await message.reply(music.historyView(message.guildId, message.author.id));
      return;
    }

    if (name === 'favorites') {
      await message.reply(music.favoritesView(message.guildId, message.author.id));
      return;
    }

    if (name === 'playlist') {
      const [subRaw = 'list', ...rest] = String(match[2] || '').trim().split(/\s+/).filter(Boolean);
      const sub = subRaw.toLowerCase();
      const playlistName = rest.join(' ').trim();
      if (sub === 'list') return message.reply(music.playlistListView(message.guildId, message.author.id));
      if (!['save','load','delete','remove'].includes(sub) || !playlistName) {
        return message.reply(`❌ Gunakan \`${prefix}playlist save|load|delete <nama>\` atau \`${prefix}playlist list\`.`);
      }
      if (sub === 'save') {
        const saved = music.savePlaylist(message.guildId, message.author.id, playlistName);
        return message.reply(`✅ Playlist **${saved.name}** disimpan (${saved.tracks.length} lagu).`);
      }
      if (sub === 'delete' || sub === 'remove') {
        const removed = music.deletePlaylist(message.guildId, message.author.id, playlistName);
        return message.reply(removed ? `✅ Playlist **${playlistName}** dipadam.` : '❌ Playlist itu tidak dijumpai.');
      }
      const loaded = await music.loadPlaylist(message, playlistName);
      await message.reply(`✅ Playlist **${loaded.playlist.name}** ditambah ke queue (${loaded.count} lagu).`);
      const panel = await message.reply(music.view(message.guildId));
      music.attach(message.guildId, panel);
      return;
    }

    if (name === 'dj') {
      if (!message.member.permissions.has(PermissionFlagsBits.ManageGuild)) {
        return message.reply('❌ DJ settings memerlukan permission Manage Server.');
      }
      const [subRaw = 'status', valueRaw] = String(match[2] || '').trim().split(/\s+/);
      const sub = subRaw.toLowerCase();
      if (sub === 'status') return message.reply(music.djStatusView(message.guildId));
      if (sub === 'on' || sub === 'off') {
        music.updateDj(message.guildId, { djMode: sub === 'on' });
        return message.reply(`✅ DJ Mode **${sub.toUpperCase()}**.`);
      }
      if (sub === 'role') {
        const role = message.mentions.roles.first();
        if (!role) return message.reply(`❌ Gunakan \`${prefix}dj role @Role\`.`);
        music.updateDj(message.guildId, { djRoleId: role.id });
        return message.reply(`✅ DJ Role ditetapkan kepada ${role}.`);
      }
      if (sub === 'removerole') {
        music.updateDj(message.guildId, { djRoleId: null });
        return message.reply('✅ DJ Role dibuang.');
      }
      if (sub === 'idle') {
        const minutes = Number(valueRaw);
        if (!Number.isInteger(minutes) || minutes < 0 || minutes > 30) return message.reply('❌ Idle mesti 0–30 minit.');
        music.updateDj(message.guildId, { idleMinutes: minutes });
        return message.reply(`✅ Idle disconnect ${minutes ? `ditetapkan ${minutes} minit` : 'dimatikan'}.`);
      }
      return message.reply(`❌ Gunakan \`${prefix}dj status|on|off|role|removerole|idle\`.`);
    }

    if (name === 'lyrics') {
      await music.sendLyrics(message, match[2]);
      return;
    }

    if (name === 'nowplaying') {
      const existing = music.state(message.guildId).message;
      if (existing) {
        await music.refresh(message.guildId);
        await message.reply(`✅ Player sudah ada: ${existing.url}`);
      } else {
        const panel = await message.reply(music.view(message.guildId));
        music.attach(message.guildId, panel);
      }
      return;
    }

    if (name === 'queue') {
      await message.reply(music.queueView(message.guildId));
      return;
    }

    if (name === 'skip' && music.requiresVoteSkip(message.member, message.guildId)) {
      const vote = music.voteSkip(message);
      await message.reply(vote.skipped ? `✅ Vote cukup (${vote.votes}/${vote.needed}). Lagu dilangkau.` : `🗳️ Vote skip diterima (${vote.votes}/${vote.needed}).`);
      return;
    }

    if (['pause','resume','skip','stop','loop','back','shuffle','autoplay','volume'].includes(name)
      && !music.canControl(message.member, message.guildId)) {
      return message.reply('❌ DJ Mode aktif. Hanya DJ role atau moderator boleh kawal playback.');
    }

    if (name === 'volume') {
      if (!music.canControl(message.member, message.guildId)) {
        return message.reply('❌ DJ Mode aktif. Hanya DJ role atau moderator boleh kawal playback.');
      }
      const amount = Number(match[2]);
      if (!Number.isInteger(amount) || amount < 10 || amount > 150) {
        return message.reply(`❌ Gunakan \`${prefix}v 10-150\`.`);
      }
      music.command(message.guildId, 'volume', amount);
      await message.react('✅');
      return;
    }

    const result = music.command(message.guildId, name);
    if (name === 'back' && !result) return message.reply('❌ Tiada lagu sebelumnya dalam history.');
    await music.refresh(message.guildId);
    await message.react('✅');
  } catch (error) {
    console.error(error);
    errorLog.report(message.guildId, `Prefix command: ${name || match[1]}`, error, message.content.slice(0, 500)).catch(() => {});
    await message.reply(`❌ ${error.message}`).catch(() => {});
  }
});
client.on(Events.VoiceStateUpdate, (oldState, newState) => {
  music.voiceStateUpdate(oldState, newState);
  advanced.onVoice(oldState, newState).catch(console.error);
});

client.on(Events.GuildMemberAdd, async member => {
  const settings = getSettings(member.guild.id);
  if (settings.autoRoleId) await member.roles.add(settings.autoRoleId, 'Auto role').catch(() => {});
  const channel = settings.welcomeChannelId && member.guild.channels.cache.get(settings.welcomeChannelId);
  if (channel?.isTextBased()) {
    const embed = new EmbedBuilder().setColor(0x57F287).setTitle('Selamat datang!').setDescription(`Hai ${member}, selamat datang ke **${member.guild.name}**!`).setThumbnail(member.user.displayAvatarURL()).setFooter({ text: `Ahli ke-${member.guild.memberCount}` }).setTimestamp();
    await channel.send({ content: `${member}`, embeds: [embed] }).catch(() => {});
  }
});

client.on(Events.GuildMemberRemove, async member => {
  const id = getSettings(member.guild.id).leaveChannelId;
  const channel = id && member.guild.channels.cache.get(id);
  if (channel?.isTextBased()) {
    const embed = new EmbedBuilder().setColor(0xED4245).setTitle('Ahli keluar').setDescription(`**${member.user.tag}** telah meninggalkan server.`).setThumbnail(member.user.displayAvatarURL()).setTimestamp();
    await channel.send({ embeds: [embed] }).catch(() => {});
  }
});

client.on(Events.InteractionCreate, async interaction => {
  if (interaction.inGuild() && radio.isActive(interaction.guildId) &&
      (interaction.isButton() || interaction.isModalSubmit() || interaction.isStringSelectMenu()) &&
      String(interaction.customId || '').startsWith('music_')) {
    await interaction.reply({
      content: 'Radio sedang LIVE. Hentikan radio dahulu dengan /radio stop sebelum menggunakan kawalan Music Player.',
      flags: MessageFlags.Ephemeral,
      allowedMentions: { parse: [] }
    }).catch(() => {});
    return;
  }
  if (interaction.inGuild() && interaction.isButton() && interaction.customId.startsWith('kirin_radio:')) {
    await radio.component(interaction).catch(async error => {
      console.error(error);
      errorLog.report(interaction.guildId, 'Kirin Radio panel', error).catch(() => {});
      const payload = {
        content: 'Kawalan panel radio gagal. Cuba semula.',
        flags: MessageFlags.Ephemeral,
        allowedMentions: { parse: [] }
      };
      if (!interaction.replied && !interaction.deferred) await interaction.reply(payload).catch(() => {});
      else await interaction.followUp(payload).catch(() => {});
    });
    return;
  }
  if (interaction.inGuild() && (interaction.isButton() || interaction.isModalSubmit())
      && /^(rank_panel|social_info):/.test(interaction.customId)) {
    const handler = interaction.customId.startsWith('rank_panel:') ? advanced : social;
    await handler.component(interaction).catch(async error => {
      console.error(error);
      errorLog.report(interaction.guildId, 'Rank / Social interaction', error).catch(() => {});
      const payload = { content: '❌ Panel belum dapat dibuka. Cuba semula.', flags: MessageFlags.Ephemeral, allowedMentions: { parse: [] } };
      if (!interaction.replied && !interaction.deferred) await interaction.reply(payload).catch(() => {});
      else await interaction.followUp(payload).catch(() => {});
    });
    return;
  }
  if (interaction.inGuild() && interaction.isModalSubmit() && (interaction.customId.startsWith('music_add:') || interaction.customId.startsWith('music_playlist_'))) {
    if (interaction.customId.startsWith('music_add:')) {
      try {
        presenceManager.notifyChatActivity('music_request', interaction.fields.getTextInputValue('music_query'))
          .catch(error => console.error('Presence music modal:', error.message || error));
      } catch {}
    }
    await music.modal(interaction).catch(async error => {
      console.error(error);
      errorLog.report(interaction.guildId, 'Music add modal', error).catch(() => {});
      const payload = { content: '❌ Lagu belum dapat ditambah. Cuba semula.', flags: MessageFlags.Ephemeral, allowedMentions: { parse: [] } };
      if (!interaction.replied && !interaction.deferred) await interaction.reply(payload).catch(() => {});
      else await interaction.editReply(payload).catch(() => {});
    });
    return;
  }
  if (interaction.inGuild() && (interaction.isButton() || interaction.isModalSubmit())
      && interaction.customId.startsWith('help_panel:')) {
    await help.component(interaction).catch(async error => {
      console.error(error);
      errorLog.report(interaction.guildId, 'Help panel interaction', error).catch(() => {});
      const payload = { content: '❌ Panel help belum dapat dibuka. Cuba semula.', flags: MessageFlags.Ephemeral, allowedMentions: { parse: [] } };
      if (!interaction.replied && !interaction.deferred) await interaction.reply(payload).catch(() => {});
      else await interaction.followUp(payload).catch(() => {});
    });
    return;
  }
  if (interaction.inGuild() && (interaction.isButton() || interaction.isModalSubmit())
      && /^(kirin_video|mal_news):/.test(interaction.customId)) {
    const handler = interaction.customId.startsWith('kirin_video:') ? video : malNews;
    await handler.component(interaction).catch(async error => {
      console.error(error);
      errorLog.report(interaction.guildId, 'Video / MAL News info', error).catch(() => {});
      const payload = { content: '❌ Maklumat belum dapat dibuka. Cuba semula.', flags: MessageFlags.Ephemeral, allowedMentions: { parse: [] } };
      if (!interaction.replied && !interaction.deferred) await interaction.reply(payload).catch(() => {});
      else await interaction.followUp(payload).catch(() => {});
    });
    return;
  }
  if (interaction.inGuild() && (interaction.isButton() || interaction.isModalSubmit())
      && /^(anime_tools|anime_compare):/.test(interaction.customId)) {
    const handler = interaction.customId.startsWith('anime_tools:') ? animeTools : animeCompare;
    await handler.component(interaction).catch(async error => {
      console.error(error);
      errorLog.report(interaction.guildId, 'Anime info interaction', error).catch(() => {});
      const payload = { content: '❌ Maklumat anime belum dapat dibuka. Cuba semula.', flags: MessageFlags.Ephemeral, allowedMentions: { parse: [] } };
      if (!interaction.replied && !interaction.deferred) await interaction.reply(payload).catch(() => {});
      else await interaction.followUp(payload).catch(() => {});
    });
    return;
  }
  if (interaction.inGuild() && (interaction.isButton() || interaction.isModalSubmit()) && interaction.customId.startsWith('anilist_feed:')) {
    await anilist.component(interaction).catch(async error => {
      console.error(error);
      errorLog.report(interaction.guildId, 'AniList feed interaction', error).catch(() => {});
      const payload = { content: '❌ Kawalan AniList gagal. Cuba semula.', flags: MessageFlags.Ephemeral, allowedMentions: { parse: [] } };
      if (!interaction.replied && !interaction.deferred) await interaction.reply(payload).catch(() => {});
      else await interaction.followUp(payload).catch(() => {});
    });
    return;
  }
  if (interaction.inGuild() && interaction.isStringSelectMenu()) {
    if (interaction.customId === 'music_controls' || interaction.customId.startsWith('music_idle_controls:')) {
      await music.controls(interaction).catch(async error => {
        console.error(error);
        errorLog.report(interaction.guildId, 'Music controls', error).catch(() => {});
        if (!interaction.replied && !interaction.deferred) {
          await interaction.reply({ content: 'Kawalan muzik gagal. Cuba semula.', flags: MessageFlags.Ephemeral }).catch(() => {});
        }
      });
      return;
    }
    if (interaction.customId.startsWith('music_select_')) {
      await music.select(interaction).catch(error => {
        console.error(error);
        errorLog.report(interaction.guildId, 'Music select menu', error).catch(() => {});
      });
      return;
    }
    if (interaction.customId.startsWith('help_category_')) {
      await help.component(interaction).catch(console.error);
      return;
    }
  }
  if (interaction.isButton() && interaction.inGuild() &&
      interaction.customId.startsWith('kirin:ytvideo:refresh:')) {
    try {
      const result = await youtube.refreshYouTubeVideoPanel(interaction);
      if (result.status !== 'VIDEO_PANEL_REFRESHED') {
        const payload = {
          content: '❌ Panel YouTube Video tidak dapat dikemas kini: ' + (result.reason || 'metadata tidak tersedia.'),
          flags: MessageFlags.Ephemeral,
          allowedMentions: { parse: [] }
        };
        if (interaction.deferred || interaction.replied) await interaction.followUp(payload);
        else await interaction.reply(payload);
      }
    } catch (error) {
      console.error(error);
      errorLog.report(interaction.guildId, 'YouTube Video panel refresh', error).catch(() => {});
      const payload = {
        content: '❌ Refresh YouTube Video gagal. Cuba semula.',
        flags: MessageFlags.Ephemeral,
        allowedMentions: { parse: [] }
      };
      if (interaction.deferred || interaction.replied) await interaction.followUp(payload).catch(() => {});
      else await interaction.reply(payload).catch(() => {});
    }
    return;
  }
  // Disabled by request: stop handling REFRESH buttons from the separate KIRIN LIVE PLAYER panel.
  // Keep the existing handler below as comments so it can be restored without recreating it:
  // if (interaction.isButton() && interaction.inGuild() &&
  //     interaction.customId.startsWith('kirin:ytlive:refresh:')) {
  //   try {
  //     const result = await youtube.refreshLivePanel(interaction);
  //     if (result.status !== 'LIVE_PANEL_REFRESHED') {
  //       const payload = {
  //         content: '❌ Panel YouTube Live tidak dapat dikemas kini: ' + (result.reason || 'panel tidak sah.'),
  //         flags: MessageFlags.Ephemeral,
  //         allowedMentions: { parse: [] }
  //       };
  //       if (interaction.deferred || interaction.replied) await interaction.followUp(payload);
  //       else await interaction.reply(payload);
  //     }
  //   } catch (error) {
  //     console.error(error);
  //     errorLog.report(interaction.guildId, 'YouTube Live panel refresh', error).catch(() => {});
  //     const payload = {
  //       content: '❌ Refresh YouTube Live gagal. Cuba semula.',
  //       flags: MessageFlags.Ephemeral,
  //       allowedMentions: { parse: [] }
  //     };
  //     if (interaction.deferred || interaction.replied) await interaction.followUp(payload).catch(() => {});
  //     else await interaction.reply(payload).catch(() => {});
  //   }
  //   return;
  // }
  if (interaction.isButton() && interaction.inGuild() && interaction.customId.startsWith('music_')) {
    await music.button(interaction).catch(error => {
      console.error(error);
      errorLog.report(interaction.guildId, 'Music button', error).catch(() => {});
    });
    return;
  }
  if (interaction.isButton() && interaction.inGuild()) {
    const handled = await community.button(interaction).catch(error => {
      console.error(error);
      errorLog.report(interaction.guildId, 'Community button', error).catch(() => {});
      return false;
    });
    if (handled) return;
  }
  if (!interaction.isChatInputCommand() || !interaction.inGuild()) return;
  presenceManager.notifyChatActivity('message').catch(error => {
    console.error('Presence slash command:', error.message || error);
  });
  try {
    const route = commandRegistry.resolveRoute(interaction);
    const requiredPermission = route.permission ? BigInt(route.permission) : null;
    if (requiredPermission !== null && !interaction.memberPermissions?.has(requiredPermission)) {
      await interaction.reply({
        content: '❌ Command ini memerlukan permission server yang sesuai.',
        flags: MessageFlags.Ephemeral
      });
      return;
    }
    interaction = commandRegistry.adaptInteraction(interaction, route);
    const slashAliases = { j:'join', p:'play', u:'pause', r:'resume', k:'skip', s:'stop', q:'queue', l:'loop', n:'nowplaying' };
    const name = slashAliases[interaction.commandName] || interaction.commandName;
    if (name === 'radio') {
      await radio.handleInteraction(interaction, music.state(interaction.guildId));
      return;
    }
    if (name === 'utility') {
      await interaction.deferReply({ flags: MessageFlags.Ephemeral });
      const payload = await utility.handleInteraction(interaction);
      await interaction.editReply(payload);
      return;
    }
    if (radio.isActive(interaction.guildId) && RADIO_LOCKED_SLASH_COMMANDS.has(name)) {
      await interaction.reply({
        content: 'Radio sedang LIVE. Hentikan radio dahulu dengan /radio stop sebelum menggunakan Music Player.',
        flags: MessageFlags.Ephemeral,
        allowedMentions: { parse: [] }
      });
      return;
    }
    if (name === 'presence') {
      await presence.handleInteraction(interaction, client, presenceManager);
      return;
    }
    if (name === 'join') {
      const voice = music.join(interaction);
      await interaction.reply({
        embeds: [musicJoinEmbed(voice, interaction.user)],
        flags: MessageFlags.Ephemeral,
        allowedMentions: { parse: [] }
      });
      return;
    }
    if (name === 'play') {
      const query = interaction.options.getString('query', true);
      presenceManager.notifyChatActivity('music_request', query).catch(error => console.error('Presence music request:', error.message || error));
      await interaction.deferReply();
      const result = await music.request(interaction, query);
      if (result.kind === 'select') {
        await interaction.editReply(result.payload);
        return;
      }
      const track = result.track;
      await interaction.editReply(music.queueCard(track, interaction.guildId, { playlist: result.playlist }));
      const panel = await interaction.followUp({ ...music.view(interaction.guildId), fetchReply: true });
      music.attach(interaction.guildId, panel);
      return;
    }
    if (name === 'yt') {
      await interaction.deferReply({ flags: MessageFlags.Ephemeral });
      const result = await youtube.sendPlayerToChannel(
        interaction.channel,
        interaction.options.getString('link', true)
      );
      await interaction.editReply(youtube.formatPlayerResult(result));
      return;
    }

    if (name === 'video') {
      await interaction.deferReply();
      const result = await video.fromLink(interaction.options.getString('link', true));
      await interaction.editReply(result.payload);
      return;
    }
    if (name === 'lyrics') {
      await music.showLyrics(interaction, interaction.options.getString('query'));
      return;
    }
    if (name === 'nowplaying') {
      const existingPanel = music.state(interaction.guildId).message;
      if (existingPanel) {
        await music.refresh(interaction.guildId);
        await interaction.reply({ content: `✅ Player sudah ada: ${existingPanel.url}`, flags: MessageFlags.Ephemeral });
      } else {
        const message = await interaction.reply({ ...music.view(interaction.guildId), fetchReply: true });
        music.attach(interaction.guildId, message);
      }
      return;
    }
    if (name === 'volume') {
      if (!music.canControl(interaction.member, interaction.guildId)) {
        await interaction.reply({ content: '❌ DJ Mode aktif. Hanya DJ role atau moderator boleh kawal playback.', flags: MessageFlags.Ephemeral });
        return;
      }
      const amount = interaction.options.getInteger('amount', true);
      music.command(interaction.guildId, 'volume', amount);
      await interaction.reply({ content: `✅ Volume ditetapkan kepada **${amount}%**.`, flags: MessageFlags.Ephemeral });
      return;
    }
    if (name === 'skip' && music.requiresVoteSkip(interaction.member, interaction.guildId)) {
      const vote = music.voteSkip(interaction);
      await interaction.reply({ content: vote.skipped ? `✅ Vote cukup (${vote.votes}/${vote.needed}). Lagu dilangkau.` : `🗳️ Vote skip diterima (${vote.votes}/${vote.needed}).`, flags: MessageFlags.Ephemeral });
      return;
    }
    if (['pause','resume','skip','stop','loop','back','shuffle','autoplay'].includes(name)) {
      if (!music.canControl(interaction.member, interaction.guildId)) {
        await interaction.reply({ content: '❌ DJ Mode aktif. Hanya DJ role atau moderator boleh kawal playback.', flags: MessageFlags.Ephemeral });
        return;
      }
      const result = music.command(interaction.guildId, name);
      if (name === 'back' && !result) {
        await interaction.reply({ content: '❌ Tiada lagu sebelumnya dalam history.', flags: MessageFlags.Ephemeral });
        return;
      }
      await music.refresh(interaction.guildId);
      const detail = name === 'loop' ? `Loop ${result ? 'ON' : 'OFF'}`
        : name === 'autoplay' ? `AutoPlay ${result ? 'ON' : 'OFF'}`
        : name === 'shuffle' ? `Queue diacak (${result} lagu)`
        : `Command ${name} dijalankan.`;
      await interaction.reply({ content: `✅ ${detail}`, flags: MessageFlags.Ephemeral });
      return;
    }
    if (name === 'queue') {
      await interaction.reply(music.queueView(interaction.guildId));
      return;
    }
    if (name === 'history') {
      await interaction.reply({ ...music.historyView(interaction.guildId, interaction.user.id), flags: MessageFlags.Ephemeral });
      return;
    }
    if (name === 'favorites') {
      await interaction.reply({ ...music.favoritesView(interaction.guildId, interaction.user.id), flags: MessageFlags.Ephemeral });
      return;
    }
    if (name === 'playlist') {
      const sub = interaction.options.getSubcommand();
      if (sub === 'list') {
        const payload = music.playlistListView(interaction.guildId, interaction.user.id);
        await interaction.reply({ ...payload, flags: (payload.flags || 0) | MessageFlags.Ephemeral });
        return;
      }
      const playlistName = interaction.options.getString('name', true);
      if (sub === 'save') {
        const saved = music.savePlaylist(interaction.guildId, interaction.user.id, playlistName);
        await interaction.reply({ content: `✅ Playlist **${saved.name}** disimpan (${saved.tracks.length} lagu).`, flags: MessageFlags.Ephemeral });
        return;
      }
      if (sub === 'delete') {
        const removed = music.deletePlaylist(interaction.guildId, interaction.user.id, playlistName);
        await interaction.reply({ content: removed ? `✅ Playlist **${playlistName}** dipadam.` : '❌ Playlist itu tidak dijumpai.', flags: MessageFlags.Ephemeral });
        return;
      }
      await interaction.deferReply();
      const loaded = await music.loadPlaylist(interaction, playlistName);
      await interaction.editReply(`✅ Playlist **${loaded.playlist.name}** ditambah ke queue (${loaded.count} lagu).`);
      const panel = await interaction.followUp({ ...music.view(interaction.guildId), fetchReply: true });
      music.attach(interaction.guildId, panel);
      return;
    }
    if (name === 'dj') {
      const sub = interaction.options.getSubcommand();
      if (sub === 'status') {
        await interaction.reply({ ...music.djStatusView(interaction.guildId), flags: MessageFlags.Ephemeral });
        return;
      }
      if (sub === 'mode') {
        const enabled = interaction.options.getString('state', true) === 'on';
        music.updateDj(interaction.guildId, { djMode: enabled });
        await interaction.reply({ content: `✅ DJ Mode **${enabled ? 'ON' : 'OFF'}**.`, flags: MessageFlags.Ephemeral });
        return;
      }
      if (sub === 'role') {
        const role = interaction.options.getRole('role', true);
        music.updateDj(interaction.guildId, { djRoleId: role.id });
        await interaction.reply({ content: `✅ DJ Role ditetapkan kepada ${role}.`, flags: MessageFlags.Ephemeral });
        return;
      }
      if (sub === 'removerole') {
        music.updateDj(interaction.guildId, { djRoleId: null });
        await interaction.reply({ content: '✅ DJ Role dibuang.', flags: MessageFlags.Ephemeral });
        return;
      }
      if (sub === 'idle') {
        const minutes = interaction.options.getInteger('minutes', true);
        music.updateDj(interaction.guildId, { idleMinutes: minutes });
        await interaction.reply({ content: `✅ Idle disconnect ${minutes ? `ditetapkan ${minutes} minit` : 'dimatikan'}.`, flags: MessageFlags.Ephemeral });
        return;
      }
    }
    if (name === 'musicconfig') {
      const sub = interaction.options.getSubcommand();
      if (sub === 'status') {
        await interaction.reply({ ...music.musicConfigView(interaction.guildId), flags: MessageFlags.Ephemeral });
        return;
      }
      if (sub === 'requestchannel') {
        const channel = interaction.options.getChannel('channel', true);
        music.updateMusicSettings(interaction.guildId, { requestChannelId: channel.id });
        await interaction.reply({ content: `✅ Music request channel → ${channel}.`, flags: MessageFlags.Ephemeral });
        return;
      }
      if (sub === 'removechannel') {
        music.updateMusicSettings(interaction.guildId, { requestChannelId: null });
        await interaction.reply({ content: '✅ Music request boleh digunakan di semua channel.', flags: MessageFlags.Ephemeral });
        return;
      }
      if (sub === '247') {
        const enabled = interaction.options.getString('state', true) === 'on';
        music.updateMusicSettings(interaction.guildId, { twentyFourSeven: enabled });
        await interaction.reply({ content: `✅ 24/7 Voice **${enabled ? 'ON' : 'OFF'}**.`, flags: MessageFlags.Ephemeral });
        return;
      }
      if (sub === 'voteskip') {
        const enabled = interaction.options.getString('state', true) === 'on';
        music.updateMusicSettings(interaction.guildId, { voteSkip: enabled });
        await interaction.reply({ content: `✅ Vote Skip **${enabled ? 'ON' : 'OFF'}**.`, flags: MessageFlags.Ephemeral });
        return;
      }
      if (sub === 'filter') {
        const preset = interaction.options.getString('preset', true);
        music.updateMusicSettings(interaction.guildId, { filter: preset });
        await interaction.reply({ content: `✅ Audio filter → **${preset.toUpperCase()}**. Digunakan bermula lagu seterusnya.`, flags: MessageFlags.Ephemeral });
        return;
      }
      if (sub === 'equalizer') {
        const preset = interaction.options.getString('preset', true);
        music.setEqualizer(interaction.guildId, preset, {
          bass: interaction.options.getInteger('bass'),
          mid: interaction.options.getInteger('mid'),
          treble: interaction.options.getInteger('treble')
        });
        await interaction.reply({ content: `✅ Equalizer → **${music.equalizerText(interaction.guildId)}**. Digunakan bermula lagu seterusnya.`, flags: MessageFlags.Ephemeral });
        return;
      }
      if (sub === 'skin') {
        const hex = music.setPlayerColor(interaction.guildId, interaction.options.getString('hex', true));
        await music.refresh(interaction.guildId);
        await interaction.reply({ content: `✅ Player skin → **${hex}**.`, flags: MessageFlags.Ephemeral });
        return;
      }
      if (sub === 'karaoke') {
        const enabled = interaction.options.getString('state', true) === 'on';
        music.setKaraokeMode(interaction.guildId, enabled);
        await interaction.reply({ content: `✅ Karaoke Mode **${enabled ? 'ON' : 'OFF'}**. Digunakan bermula lagu seterusnya.`, flags: MessageFlags.Ephemeral });
        return;
      }
      if (sub === 'resume') {
        await interaction.deferReply({ flags: MessageFlags.Ephemeral });
        await music.resumeSession(interaction);
        await interaction.editReply('✅ Previous music session dipulihkan.');
        const panel = await interaction.followUp({ ...music.view(interaction.guildId), fetchReply: true });
        music.attach(interaction.guildId, panel);
        return;
      }
    }
    if (name === 'voteskip') {
      const vote = music.voteSkip(interaction);
      await interaction.reply({ content: vote.enabled ? (vote.skipped ? `✅ Vote cukup (${vote.votes}/${vote.needed}). Lagu dilangkau.` : `🗳️ Vote skip diterima (${vote.votes}/${vote.needed}).`) : '❌ Vote skip belum diaktifkan oleh admin.', flags: MessageFlags.Ephemeral });
      return;
    }
    if (name === 'mystats') {
      const user = interaction.options.getUser('user') || interaction.user;
      await interaction.reply({ ...music.userStatsView(interaction.guildId, user), flags: MessageFlags.Ephemeral });
      return;
    }
    if (name === 'musicstats') {
      await interaction.reply({ ...music.serverStatsView(interaction.guildId), flags: MessageFlags.Ephemeral });
      return;
    }
    if (['character','seiyuu','animerandom','watchlist','countdown'].includes(name)) {
      await animeTools.interaction(interaction);
      return;
    }
    if (['notiftest','sources','quiet','backup','owner'].includes(name)) {
      await notificationCenter.interaction(interaction, { music, healthWatch, telegramBridge });
      return;
    }
    if (['suggest','suggestconfig','suggeststatus','ticket','case','cases','caseadmin','automod','temprole','rolemenu','config','changelog','bot'].includes(name)) {
      await community.interaction(interaction, { music, healthWatch });
      return;
    }
    if (name === 'status') {
      await interaction.deferReply({ flags: MessageFlags.Ephemeral });
      await interaction.editReply(await system.status(client, music));
      return;
    }
    if (name === 'animecompare') {
      await interaction.deferReply();
      await interaction.editReply(await animeCompare.compare(interaction.options.getString('name', true)));
      return;
    }
    if (name === 'l4d2') {
      await l4d2.interaction(interaction, client);
      return;
    }
    if (name === 'adult') {
      await adultPublisher.interaction(interaction);
      return;
    }
    if (name === 'notify') {
      await feeds.interaction(interaction);
      return;
    }
    if (['ai','setaichannel','rank','leaderboard','settempvoice','reminder','serverstats','animeairing'].includes(name)) {
      await advanced.interaction(interaction);
      return;
    }
    if (name === 'anilist') {
      await anilist.interaction(interaction);
      return;
    }
    if (name === 'malnews') {
      await malNews.interaction(interaction);
      return;
    }
    if (name === 'telegram') {
      await telegramBridge.interaction(interaction);
      return;
    }
    if (name === 'prefix') {
      await prefixManager.interaction(interaction);
      return;
    }
    if (name === 'avatar') {
      const user = interaction.options.getUser('user') || interaction.user;
      const member = interaction.options.getMember('user') || interaction.member;
      const image = member?.displayAvatarURL({ size: 4096 }) || user.displayAvatarURL({ size: 4096 });
      await interaction.reply({ embeds: [new EmbedBuilder().setColor(color).setTitle(`Avatar ${member?.displayName || user.username}`).setURL(image).setImage(image).setFooter({ text: `User ID: ${user.id}` })] });
      return;
    }
    if (name === 'ping') {
      const startedAt = Date.now();
      await interaction.deferReply({ flags: MessageFlags.Ephemeral });
      const responseMs = Date.now() - startedAt;
      return interaction.editReply({ embeds: [pingTestEmbed(responseMs, client.ws.ping)] });
    }
    if (name === 'help') return interaction.reply({ ...help.payload(interaction.guildId, interaction.user.id), flags: MessageFlags.Ephemeral });
    if (name === 'setup') {
      const patch = {};
      const map = [['welcome_channel','welcomeChannelId'],['leave_channel','leaveChannelId'],['log_channel','logChannelId'],['error_log_channel','errorLogChannelId'],['auto_role','autoRoleId']];
      for (const [option, key] of map) { const value = interaction.options.get(option)?.value; if (value) patch[key] = value; }
      if (!Object.keys(patch).length) return interaction.reply(fail('Pilih sekurang-kurangnya satu tetapan.'));
      updateSettings(interaction.guildId, patch);
      return interaction.reply(ok('Tetapan server berjaya disimpan. Jalankan `/setup` lagi bila mahu menukar tetapan lain.'));
    }
    if (name === 'userinfo') {
      const user = interaction.options.getUser('user') || interaction.user;
      const member = await interaction.guild.members.fetch(user.id).catch(() => null);
      return interaction.reply({ embeds: [new EmbedBuilder().setColor(color).setTitle(user.tag).setThumbnail(user.displayAvatarURL()).addFields(
        { name: 'User ID', value: user.id, inline: true },
        { name: 'Akaun dibuat', value: `<t:${Math.floor(user.createdTimestamp / 1000)}:R>`, inline: true },
        { name: 'Masuk server', value: member?.joinedTimestamp ? `<t:${Math.floor(member.joinedTimestamp / 1000)}:R>` : 'Tidak diketahui', inline: true }
      )] });
    }
    if (name === 'serverinfo') return interaction.reply({ embeds: [new EmbedBuilder().setColor(color).setTitle(interaction.guild.name).setThumbnail(interaction.guild.iconURL()).addFields(
      { name: 'Server ID', value: interaction.guild.id, inline: true }, { name: 'Ahli', value: String(interaction.guild.memberCount), inline: true }, { name: 'Dibuat', value: `<t:${Math.floor(interaction.guild.createdTimestamp / 1000)}:R>`, inline: true }
    )] });
    if (name === 'purge') {
      const amount = interaction.options.getInteger('amount', true);
      const deleted = await interaction.channel.bulkDelete(amount, true);
      await interaction.reply(ok(`${deleted.size} mesej dipadam.`));
      return sendLog(interaction.guild, 'Mesej dipadam', [{ name: 'Moderator', value: `${interaction.user}` }, { name: 'Jumlah', value: String(deleted.size) }], 0xFEE75C);
    }
    if (name === 'lock' || name === 'unlock') {
      const locked = name === 'lock';
      await interaction.channel.permissionOverwrites.edit(interaction.guild.roles.everyone, { SendMessages: locked ? false : null });
      return interaction.reply(ok(`Channel ${locked ? 'dikunci' : 'dibuka'}.`));
    }
    if (name === 'slowmode') {
      const seconds = interaction.options.getInteger('seconds', true);
      await interaction.channel.setRateLimitPerUser(seconds, `Diubah oleh ${interaction.user.tag}`);
      return interaction.reply(ok(seconds ? `Slowmode ditetapkan kepada ${seconds} saat.` : 'Slowmode dimatikan.'));
    }
    if (name === 'unban') {
      const id = interaction.options.getString('user_id', true);
      const reason = interaction.options.getString('reason') || 'Tiada sebab diberikan';
      await interaction.guild.members.unban(id, reason);
      await interaction.reply(ok(`Ban untuk ID ${id} dibuka.`));
      community.recordCase(interaction.guildId, 'UNBAN', id, interaction.user.id, reason);
      return sendLog(interaction.guild, 'Ban dibuka', [{ name: 'User ID', value: id }, { name: 'Moderator', value: `${interaction.user}` }, { name: 'Sebab', value: reason }], 0x57F287);
    }

    const { user, member } = await resolveMember(interaction);
    if (name === 'warnings') {
      const warnings = getWarnings(interaction.guildId, user.id);
      const text = warnings.length ? warnings.map((w, i) => `**${i + 1}.** ${w.reason} — <@${w.moderatorId}> <t:${Math.floor(w.at / 1000)}:R>`).join('\n') : 'Tiada amaran.';
      return interaction.reply({ flags: MessageFlags.Ephemeral, embeds: [new EmbedBuilder().setColor(color).setTitle(`Amaran ${user.tag}`).setDescription(text.slice(0, 4000))] });
    }
    if (name === 'clearwarnings') {
      clearWarnings(interaction.guildId, user.id);
      community.recordCase(interaction.guildId, 'CLEAR_WARNINGS', user.id, interaction.user.id, 'Semua warnings dipadam');
      await interaction.reply(ok(`Semua amaran ${user.tag} dipadam.`));
      return sendLog(interaction.guild, 'Amaran dibersihkan', [{ name: 'Pengguna', value: `${user}` }, { name: 'Moderator', value: `${interaction.user}` }]);
    }
    const error = hierarchyError(interaction, member);
    if (error) return interaction.reply(fail(error));
    const reason = interaction.options.getString('reason') || 'Tiada sebab diberikan';
    if (name === 'warn') {
      const warnings = addWarning(interaction.guildId, user.id, { reason, moderatorId: interaction.user.id, at: Date.now() });
      await interaction.reply(ok(`${user.tag} diberi amaran. Jumlah: ${warnings.length}.`));
    } else if (name === 'timeout') {
      const minutes = interaction.options.getInteger('minutes', true);
      if (!member.moderatable) return interaction.reply(fail('Bot tidak dapat memberi timeout kepada pengguna itu.'));
      await member.timeout(minutes * 60_000, reason);
      await interaction.reply(ok(`${user.tag} diberi timeout selama ${minutes} minit.`));
    } else if (name === 'kick') {
      if (!member.kickable) return interaction.reply(fail('Bot tidak dapat mengeluarkan pengguna itu.'));
      await member.kick(reason); await interaction.reply(ok(`${user.tag} telah dikeluarkan.`));
    } else if (name === 'ban') {
      if (!member.bannable) return interaction.reply(fail('Bot tidak dapat ban pengguna itu.'));
      await member.ban({ reason }); await interaction.reply(ok(`${user.tag} telah diban.`));
    }
    if (['warn','timeout','kick','ban'].includes(name)) {
      community.recordCase(interaction.guildId, name.toUpperCase(), user.id, interaction.user.id, reason, { minutes: name === 'timeout' ? interaction.options.getInteger('minutes') : null });
    }
    await sendLog(interaction.guild, `Moderasi: ${name}`, [{ name: 'Pengguna', value: `${user} (${user.id})` }, { name: 'Moderator', value: `${interaction.user}` }, { name: 'Sebab', value: reason }], 0xED4245);
  } catch (error) {
    console.error(error);
    errorLog.report(interaction.guildId, `Slash command: /${interaction.commandName}`, error).catch(() => {});
    const response = fail(`Tindakan gagal: ${error.message?.slice(0, 150) || 'ralat tidak diketahui'}`);
    if (interaction.replied || interaction.deferred) await interaction.followUp(response).catch(() => {}); else await interaction.reply(response).catch(() => {});
  }
});

let shuttingDown = false;
async function gracefulShutdown(signal) {
  if (shuttingDown) return;
  shuttingDown = true;
  try { music.checkpointSessions(); } catch (error) { console.error('Music shutdown checkpoint:', error); }
  try {
    await advanced.checkpointVoice(client);
  } catch (error) {
    console.error(`Shutdown checkpoint (${signal}):`, error);
  }
  try { notificationCenter.shutdown(); } catch (error) { console.error('Notification shutdown checkpoint:', error); }
  try { presenceManager.stop(); } catch {}
  try { client.destroy(); } catch {}
  process.exit(0);
}
process.once('SIGINT', () => gracefulShutdown('SIGINT'));
process.once('SIGTERM', () => gracefulShutdown('SIGTERM'));

client.login(process.env.DISCORD_TOKEN);
