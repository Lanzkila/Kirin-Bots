const { GoogleGenAI } = require('@google/genai');
const Parser = require('rss-parser');
const { EmbedBuilder, ChannelType, ActionRowBuilder, ButtonBuilder, ButtonStyle, AttachmentBuilder } = require('discord.js');
const db = require('./advanced-store');
const music = require('./music');
const rankCards = require('./rank-card');

const parser = new Parser();
const CATCHUP_WINDOW_MS = 24 * 60 * 60_000;

async function askAI(prompt, user) {
  if (!process.env.GEMINI_API_KEY) throw new Error('GEMINI_API_KEY belum diisi.');
  const ai = new GoogleGenAI({ apiKey: process.env.GEMINI_API_KEY });
  const r = await ai.models.generateContent({
    model: 'gemini-2.5-flash',
    contents: `Jawab ringkas dan sesuai untuk Discord. Pengguna ${user}: ${prompt}`
  });
  return (r.text || 'Tiada jawapan.').slice(0, 1900);
}

function onMessage(client, message) {
  if (message.author.bot || !message.guild) return;
  const g = db.guild(message.guild.id);
  const now = Date.now();
  const u = db.user(message.guild.id, message.author.id);
  if (now - u.lastChat > 60000) {
    u.lastChat = now;
    db.addXp(message.guild.id, message.author.id, 15 + Math.floor(Math.random() * 11), 'chat');
  }
  const mentioned = message.mentions.has(client.user);
  const aiChannel = g.aiChannelId === message.channel.id;
  if (mentioned || aiChannel) {
    const p = message.content.replace(new RegExp(`<@!?${client.user.id}>`, 'g'), '').trim();
    if (p) message.channel.sendTyping().then(() => askAI(p, message.author.tag)).then(x => message.reply(x)).catch(e => message.reply(`❌ ${e.message}`));
  }
}

async function onVoice(oldS, newS) {
  const m = newS.member || oldS.member;
  if (!m || m.user.bot) return;
  const gid = m.guild.id;
  const uid = m.id;
  const now = Date.now();

  // Voice XP kini dicheckpoint ke data/advanced.json, jadi restart/crash
  // tidak lagi membuang keseluruhan sesi yang sedang berjalan.
  if (!oldS.channelId && newS.channelId) {
    db.startVoiceSession(gid, uid, newS.channelId, now);
  } else if (oldS.channelId && newS.channelId && oldS.channelId !== newS.channelId) {
    db.updateVoiceSession(gid, uid, newS.channelId, now);
  } else if (oldS.channelId && !newS.channelId) {
    db.endVoiceSession(gid, uid, now);
  }

  const g = db.guild(gid);
  if (newS.channelId === g.tempCreatorId) {
    const c = await m.guild.channels.create({
      name: `🔊 ${m.displayName}`,
      type: ChannelType.GuildVoice,
      parent: newS.channel.parentId,
      permissionOverwrites: [{ id: m.id, allow: ['ManageChannels', 'MoveMembers', 'Connect', 'Speak'] }]
    });
    await m.voice.setChannel(c);
    g.tempChannels ||= [];
    g.tempChannels.push(c.id);
    db.write();
  }
  if (oldS.channel && g.tempChannels?.includes(oldS.channel.id) && oldS.channel.members.size === 0) {
    g.tempChannels = g.tempChannels.filter(x => x !== oldS.channel.id);
    db.write();
    await oldS.channel.delete().catch(() => {});
  }
}

async function checkpointVoice(client) {
  const now = Date.now();
  const active = new Set();

  for (const guild of client.guilds.cache.values()) {
    for (const state of guild.voiceStates.cache.values()) {
      const member = state.member;
      if (!state.channelId || !member || member.user?.bot) continue;
      const key = `${guild.id}:${member.id}`;
      active.add(key);
      const session = db.getVoiceSession(guild.id, member.id);
      if (!session) db.startVoiceSession(guild.id, member.id, state.channelId, now);
      else {
        if (session.channelId !== state.channelId) db.updateVoiceSession(guild.id, member.id, state.channelId, now);
        else db.checkpointVoiceSession(guild.id, member.id, now);
      }
    }
  }

  // Sesi yang masih tersimpan tetapi user sudah tidak berada dalam voice
  // dibuang tanpa mengira masa bot offline. XP online sudah disimpan melalui checkpoint.
  for (const session of db.voiceSessions()) {
    const key = `${session.guildId}:${session.userId}`;
    if (!active.has(key)) db.clearVoiceSession(session.guildId, session.userId);
  }
}

async function restore(client) {
  // Jangan kredit masa ketika bot offline kerana kita tidak boleh tahu user
  // benar-benar kekal dalam voice sepanjang tempoh itu. Sebaliknya, XP online
  // sudah dicheckpoint setiap minit dan sesi aktif disambung dari masa bot hidup.
  const now = Date.now();
  const active = new Set();

  for (const guild of client.guilds.cache.values()) {
    const g = db.guild(guild.id);

    // Bersihkan temporary voice channel lama yang tertinggal ketika bot/PC mati.
    if (Array.isArray(g.tempChannels) && g.tempChannels.length) {
      const keep = [];
      for (const channelId of g.tempChannels) {
        const channel = guild.channels.cache.get(channelId) || await guild.channels.fetch(channelId).catch(() => null);
        if (!channel) continue;
        if (channel.isVoiceBased?.() && channel.members?.size === 0) {
          await channel.delete('Kirin restore: empty temporary voice channel').catch(() => {});
        } else {
          keep.push(channelId);
        }
      }
      if (keep.length !== g.tempChannels.length) {
        g.tempChannels = keep;
        db.write();
      }
    }

    for (const state of guild.voiceStates.cache.values()) {
      const member = state.member;
      if (!state.channelId || !member || member.user?.bot) continue;
      const key = `${guild.id}:${member.id}`;
      active.add(key);
      // Restart bermula checkpoint baru; masa offline tidak diberi XP palsu.
      const old = db.getVoiceSession(guild.id, member.id);
      if (old) db.clearVoiceSession(guild.id, member.id);
      db.startVoiceSession(guild.id, member.id, state.channelId, now);
    }
  }

  for (const session of db.voiceSessions()) {
    const key = `${session.guildId}:${session.userId}`;
    if (!active.has(key)) db.clearVoiceSession(session.guildId, session.userId);
  }
}

async function anilist(hours = 24) {
  const now = Math.floor(Date.now() / 1000);
  const end = now + hours * 3600;
  const query = `query($a:Int,$b:Int){Page(page:1,perPage:15){airingSchedules(airingAt_greater:$a,airingAt_lesser:$b,sort:TIME){airingAt episode media{title{romaji english}siteUrl coverImage{medium}}}}}`;
  const r = await fetch('https://graphql.anilist.co', {
    method: 'POST',
    headers: { 'content-type': 'application/json' },
    body: JSON.stringify({ query, variables: { a: now, b: end } })
  });
  if (!r.ok) throw new Error('AniList API gagal');
  return (await r.json()).data.Page.airingSchedules;
}

function levelDetails(xp = 0) {
  const safeXp = Math.max(0, Number(xp) || 0);
  const level = db.level(safeXp);
  const levelStart = level * level * 100;
  const nextLevelXp = (level + 1) * (level + 1) * 100;
  const needed = Math.max(1, nextLevelXp - levelStart);
  const current = Math.max(0, safeXp - levelStart);
  const percent = Math.max(0, Math.min(100, Math.floor((current / needed) * 100)));
  return { level, levelStart, nextLevelXp, needed, current, percent };
}

function xpBar(percent, size = 14) {
  const filled = Math.max(0, Math.min(size, Math.round((percent / 100) * size)));
  return `${'▰'.repeat(filled)}${'▱'.repeat(size - filled)}`;
}

function sortedLevelUsers(g) {
  return Object.entries(g.users || {}).sort((a, b) => {
    const xpDiff = (Number(b[1]?.xp) || 0) - (Number(a[1]?.xp) || 0);
    if (xpDiff) return xpDiff;
    const voiceDiff = (Number(b[1]?.voiceXp) || 0) - (Number(a[1]?.voiceXp) || 0);
    if (voiceDiff) return voiceDiff;
    return String(a[0]).localeCompare(String(b[0]));
  });
}

function serverRankOf(g, userId) {
  const list = sortedLevelUsers(g);
  const index = list.findIndex(([id]) => id === userId);
  return index === -1 ? null : index + 1;
}

function rankEmbed(i, user, member, data, rank) {
  const info = levelDetails(data.xp);
  const displayName = member?.displayName || user.globalName || user.username;
  const color = member?.displayColor || 0x5865f2;
  const avatar = user.displayAvatarURL({ size: 256 });
  const nextLabel = info.level + 1;

  return new EmbedBuilder()
    .setColor(color || 0x5865f2)
    .setAuthor({ name: `${displayName} • Server Rank`, iconURL: avatar })
    .setThumbnail(avatar)
    .setTitle(`Level ${info.level}`)
    .setDescription([
      `### #${rank || '—'}  •  ${Number(data.xp || 0).toLocaleString()} XP`,
      `**Progress ke Level ${nextLabel}**`,
      `${xpBar(info.percent)}  **${info.percent}%**`,
      `\`${info.current.toLocaleString()} / ${info.needed.toLocaleString()} XP\``
    ].join('\n'))
    .addFields(
      { name: '💬 Chat XP', value: `**${Number(data.chatXp || 0).toLocaleString()}**`, inline: true },
      { name: '🔊 Voice XP', value: `**${Number(data.voiceXp || 0).toLocaleString()}**`, inline: true },
      { name: '⭐ Next Level', value: `**${info.nextLevelXp.toLocaleString()} XP**`, inline: true }
    )
    .setFooter({ text: `Kirin Leveling • ${i.guild.name}` });
}

function leaderboardRow(entry, absoluteIndex) {
  const [userId, data] = entry;
  const info = levelDetails(data.xp);
  const medal = absoluteIndex === 0 ? '🥇' : absoluteIndex === 1 ? '🥈' : absoluteIndex === 2 ? '🥉' : `**${absoluteIndex + 1}.**`;
  return [
    `${medal} <@${userId}>  •  **Lv.${info.level}**`,
    `╰ **${Number(data.xp || 0).toLocaleString()} XP**  •  💬 ${Number(data.chatXp || 0).toLocaleString()}  •  🔊 ${Number(data.voiceXp || 0).toLocaleString()}`
  ].join('\n');
}

function leaderboardEmbed(i, g, entries, page, pageSize) {
  const totalPages = Math.max(1, Math.ceil(entries.length / pageSize));
  const start = page * pageSize;
  const rows = entries.slice(start, start + pageSize).map((entry, index) => leaderboardRow(entry, start + index));
  const ownRank = entries.findIndex(([id]) => id === i.user.id);
  const own = ownRank >= 0 ? entries[ownRank][1] : null;

  const embed = new EmbedBuilder()
    .setColor(page === 0 ? 0xfee75c : 0x5865f2)
    .setAuthor({
      name: `${i.guild.name} • Level Leaderboard`,
      iconURL: i.guild.iconURL({ size: 128 }) || i.client.user.displayAvatarURL({ size: 128 })
    })
    .setDescription(rows.join('\n\n') || 'Belum ada data level dalam server ini.')
    .setFooter({
      text: own
        ? `Halaman ${page + 1}/${totalPages} • Rank anda #${ownRank + 1} • ${Number(own.xp || 0).toLocaleString()} XP`
        : `Halaman ${page + 1}/${totalPages} • ${entries.length} pemain`
    });

  if (i.guild.iconURL()) embed.setThumbnail(i.guild.iconURL({ size: 256 }));
  return embed;
}

function leaderboardButtons(page, totalPages, disabled = false) {
  return new ActionRowBuilder().addComponents(
    new ButtonBuilder()
      .setCustomId('level_lb_prev')
      .setLabel('Prev')
      .setEmoji('◀️')
      .setStyle(ButtonStyle.Secondary)
      .setDisabled(disabled || page <= 0),
    new ButtonBuilder()
      .setCustomId('level_lb_page')
      .setLabel(`${page + 1}/${totalPages}`)
      .setStyle(ButtonStyle.Primary)
      .setDisabled(true),
    new ButtonBuilder()
      .setCustomId('level_lb_next')
      .setLabel('Next')
      .setEmoji('▶️')
      .setStyle(ButtonStyle.Secondary)
      .setDisabled(disabled || page >= totalPages - 1)
  );
}

async function interaction(i) {
  const n = i.commandName;
  const g = db.guild(i.guildId);
  if (n === 'ai') return i.reply(await askAI(i.options.getString('prompt', true), i.user.tag));
  if (n === 'setaichannel') {
    g.aiChannelId = i.options.getChannel('channel', true).id;
    db.write();
    return i.reply({ content: '✅ Channel AI disimpan.', ephemeral: true });
  }
  if (n === 'settempvoice') {
    g.tempCreatorId = i.options.getChannel('channel', true).id;
    db.write();
    return i.reply({ content: '✅ Voice pencipta temp disimpan.', ephemeral: true });
  }
  if (n === 'rank') {
    const u = i.options.getUser('user') || i.user;
    const d = db.user(i.guildId, u.id);
    const member = await i.guild.members.fetch(u.id).catch(() => i.guild.members.cache.get(u.id) || null);
    const rank = serverRankOf(g, u.id);
    const info = levelDetails(d.xp);

    await i.deferReply();
    try {
      const png = await rankCards.renderRankCard({
        user: u,
        member,
        guildName: i.guild.name,
        rank,
        data: d,
        info
      });
      const file = new AttachmentBuilder(png, { name: `rank-${u.id}.png` });
      return i.editReply({ embeds: [], files: [file] });
    } catch (error) {
      console.error('Rank card:', error);
      return i.editReply({
        content: '⚠️ Kad grafik gagal dirender, jadi aku tunjuk versi embed sementara.',
        embeds: [rankEmbed(i, u, member, d, rank)]
      });
    }
  }
  if (n === 'leaderboard') {
    const entries = sortedLevelUsers(g);
    const pageSize = 10;
    const totalPages = Math.max(1, Math.ceil(entries.length / pageSize));
    let page = 0;

    await i.deferReply();

    const renderPage = async currentPage => {
      try {
        const png = await rankCards.renderLeaderboardCard({
          client: i.client,
          guild: i.guild,
          entries,
          page: currentPage,
          pageSize,
          requesterId: i.user.id,
          levelDetails
        });
        return {
          embeds: [],
          files: [new AttachmentBuilder(png, { name: `leaderboard-${currentPage + 1}.png` })],
          components: totalPages > 1 ? [leaderboardButtons(currentPage, totalPages)] : []
        };
      } catch (error) {
        console.error('Leaderboard card:', error);
        return {
          content: '⚠️ Kad grafik gagal dirender, jadi aku tunjuk versi embed sementara.',
          embeds: [leaderboardEmbed(i, g, entries, currentPage, pageSize)],
          components: totalPages > 1 ? [leaderboardButtons(currentPage, totalPages)] : []
        };
      }
    };

    await i.editReply(await renderPage(page));

    if (totalPages <= 1) return;
    const message = await i.fetchReply();
    const collector = message.createMessageComponentCollector({ time: 120_000 });

    collector.on('collect', async button => {
      if (button.user.id !== i.user.id) {
        return button.reply({ content: '❌ Hanya orang yang membuka leaderboard ini boleh menukar halaman.', ephemeral: true }).catch(() => {});
      }

      await button.deferUpdate().catch(() => {});
      if (button.customId === 'level_lb_prev') page = Math.max(0, page - 1);
      if (button.customId === 'level_lb_next') page = Math.min(totalPages - 1, page + 1);

      const payload = await renderPage(page);
      return button.editReply({ attachments: [], content: null, ...payload }).catch(() => {});
    });

    collector.on('end', () => {
      message.edit({ components: [leaderboardButtons(page, totalPages, true)] }).catch(() => {});
    });
    return;
  }
  if (n === 'reminder') {
    const mins = i.options.getInteger('minutes', true);
    const text = i.options.getString('text', true);
    db.read().reminders.push({ guildId: i.guildId, channelId: i.channelId, userId: i.user.id, text, at: Date.now() + mins * 60000 });
    db.write();
    return i.reply({ content: `✅ Aku ingatkan dalam ${mins} minit.`, ephemeral: true });
  }
  if (n === 'serverstats') {
    return i.reply({ embeds: [new EmbedBuilder().setColor(0x57f287).setTitle(`Statistik ${i.guild.name}`).addFields(
      { name: 'Ahli', value: String(i.guild.memberCount), inline: true },
      { name: 'Mesej direkod', value: String(g.stats.messages), inline: true },
      { name: 'Minit voice', value: String(g.stats.voiceMinutes), inline: true },
      { name: 'Sumber notifikasi', value: String(g.feeds.length), inline: true }
    )] });
  }
  if (n === 'animeairing') {
    await i.deferReply();
    const a = await anilist(i.options.getInteger('hours') || 24);
    return i.editReply({ embeds: [new EmbedBuilder().setColor(0x02a9ff).setTitle('Anime Akan Airing').setDescription(a.map(x => `<t:${x.airingAt}:R> • Ep ${x.episode} — [${x.media.title.english || x.media.title.romaji}](${x.media.siteUrl})`).join('\n') || 'Tiada jadual.')] });
  }
  if (n === 'play') {
    await i.deferReply();
    const t = await music.play(i, i.options.getString('query', true));
    return i.editReply(`🎵 ${t.title} ${music.state(i.guildId).current === t ? 'sedang dimainkan' : 'ditambah ke queue'}.`);
  }
  if (['pause', 'resume', 'skip', 'stop', 'loop'].includes(n)) {
    const r = music.command(i.guildId, n);
    return i.reply(`✅ ${n === 'loop' ? `Loop ${r ? 'ON' : 'OFF'}` : `Command ${n} dijalankan`}.`);
  }
  if (n === 'queue') {
    const s = music.state(i.guildId);
    const rows = [s.current && `▶️ ${s.current.title}`, ...s.queue.map((x, k) => `${k + 1}. ${x.title}`)].filter(Boolean);
    return i.reply(rows.join('\n').slice(0, 1900) || 'Queue kosong.');
  }
  if (n === 'notify') return notify(i, g);
  return false;
}

async function notify(i, g) {
  const sub = i.options.getSubcommand();
  if (sub === 'list') return i.reply({ content: g.feeds.map((x, k) => `${k + 1}. ${x.type}: ${x.source} → <#${x.channelId}>`).join('\n') || 'Tiada sumber.', ephemeral: true });
  if (sub === 'remove') {
    const id = i.options.getInteger('id', true) - 1;
    if (!g.feeds[id]) return i.reply({ content: '❌ ID tidak dijumpai.', ephemeral: true });
    g.feeds.splice(id, 1);
    db.write();
    return i.reply({ content: '✅ Sumber dibuang.', ephemeral: true });
  }
  g.feeds.push({
    type: i.options.getString('type', true),
    source: i.options.getString('source', true),
    channelId: i.options.getChannel('channel', true).id,
    lastKey: null,
    lastSeenAt: Date.now(),
    createdAt: Date.now(),
    lastCheckedAt: Date.now()
  });
  db.write();
  return i.reply({ content: '✅ Sumber notifikasi ditambah.', ephemeral: true });
}

function feedUrl(f) {
  if (f.type === 'youtube') return `https://www.youtube.com/feeds/videos.xml?channel_id=${encodeURIComponent(f.source)}`;
  if (f.type === 'github') return `https://github.com/${f.source}/releases.atom`;
  return f.source;
}

function feedItem(item) {
  return {
    key: item.guid || item.id || item.link,
    title: item.title,
    link: item.link,
    date: item.pubDate || item.isoDate
  };
}

function itemTime(item) {
  const value = Date.parse(item?.date);
  return Number.isFinite(value) ? value : null;
}

function migrateFeedState(g, index, feed) {
  let changed = false;
  if (feed.lastKey === undefined) {
    const prefix = `${index}:`;
    const legacy = Object.entries(g.seen || {})
      .filter(([key]) => key.startsWith(prefix))
      .sort((a, b) => Number(b[1]) - Number(a[1]))[0];
    if (legacy) {
      feed.lastKey = feed.type === 'twitch' ? 'legacy-live' : legacy[0].slice(prefix.length);
      if (!feed.lastSeenAt) feed.lastSeenAt = Number(legacy[1]) || null;
    } else {
      feed.lastKey = null;
    }
    changed = true;
  }
  if (feed.lastSeenAt === undefined) {
    feed.lastSeenAt = feed.createdAt || null;
    changed = true;
  }
  if (feed.lastCheckedAt === undefined) {
    feed.lastCheckedAt = feed.lastSeenAt || feed.createdAt || null;
    changed = true;
  }
  return changed;
}

function unseenFeedItems(feed, items) {
  const cutoff = Date.now() - CATCHUP_WINDOW_MS;
  if (!items.length) return [];
  const position = feed.lastKey ? items.findIndex(item => item.key === feed.lastKey) : -1;
  let candidates;
  if (position >= 0) candidates = items.slice(0, position);
  else if (feed.lastSeenAt) candidates = items.filter(item => {
    const time = itemTime(item);
    return time !== null && time > feed.lastSeenAt;
  });
  else candidates = [];
  const checkedRecently = Boolean(feed.lastCheckedAt && feed.lastCheckedAt >= cutoff);
  return candidates.filter(item => {
    const time = itemTime(item);
    if (time !== null) return time >= cutoff;
    // Feed tanpa tarikh masih boleh dihantar jika checkpoint lama masih ada dalam feed
    // dan poll terakhir berlaku dalam 24 jam. Selepas downtime >24 jam, ia diabaikan.
    return position >= 0 && checkedRecently;
  }).reverse();
}

let twitchToken = { value: null, until: 0 };
async function twitch(login) {
  if (!process.env.TWITCH_CLIENT_ID || !process.env.TWITCH_CLIENT_SECRET) throw new Error('Twitch credentials belum diisi');
  if (Date.now() > twitchToken.until) {
    const u = new URL('https://id.twitch.tv/oauth2/token');
    u.search = new URLSearchParams({
      client_id: process.env.TWITCH_CLIENT_ID,
      client_secret: process.env.TWITCH_CLIENT_SECRET,
      grant_type: 'client_credentials'
    });
    const x = await fetch(u, { method: 'POST' });
    const j = await x.json();
    if (!x.ok) throw new Error(j.message || 'Twitch token gagal');
    twitchToken = { value: j.access_token, until: Date.now() + (j.expires_in - 60) * 1000 };
  }
  const x = await fetch(`https://api.twitch.tv/helix/streams?user_login=${encodeURIComponent(login)}`, {
    headers: { 'Client-Id': process.env.TWITCH_CLIENT_ID, Authorization: `Bearer ${twitchToken.value}` }
  });
  if (!x.ok) throw new Error('Twitch API gagal');
  return (await x.json()).data?.[0];
}

async function poll(client) {
  for (const [gid, g] of Object.entries(db.read().guilds)) {
    for (let k = 0; k < g.feeds.length; k++) {
      const f = g.feeds[k];
      try {
        if (migrateFeedState(g, k, f)) db.write();
        const channel = client.guilds.cache.get(gid)?.channels.cache.get(f.channelId);
        if (!channel?.isTextBased()) continue;

        if (f.type === 'twitch') {
          const live = await twitch(f.source);
          if (!live) {
            f.lastKey = 'offline';
            f.lastSeenAt = Date.now();
            f.lastCheckedAt = Date.now();
            db.write();
            continue;
          }
          const started = Date.parse(live.started_at);
          const cutoff = Date.now() - CATCHUP_WINDOW_MS;
          if (f.lastKey === live.id) continue;
          if (!Number.isFinite(started) || started < cutoff || (f.lastSeenAt && started <= f.lastSeenAt)) {
            f.lastKey = live.id;
            f.lastSeenAt = Number.isFinite(started) ? started : Date.now();
            f.lastCheckedAt = Date.now();
            db.write();
            continue;
          }
          await channel.send(`🔔 **${live.user_name} sedang LIVE: ${live.title}**\nhttps://twitch.tv/${f.source}`);
          f.lastKey = live.id;
          f.lastSeenAt = started;
          f.lastCheckedAt = Date.now();
          db.write();
          continue;
        }

        const r = await parser.parseURL(feedUrl(f));
        const items = (r.items || []).map(feedItem).filter(item => item.key);
        items.sort((a, b) => (itemTime(b) || 0) - (itemTime(a) || 0));
        if (!items.length) continue;
        const newest = items[0];

        if (!f.lastKey && !f.lastSeenAt) {
          f.lastKey = newest.key;
          f.lastSeenAt = itemTime(newest) || Date.now();
          f.lastCheckedAt = Date.now();
          db.write();
          continue;
        }

        const unseen = unseenFeedItems(f, items);
        for (const item of unseen) {
          await channel.send(`🔔 **${item.title || 'Kemas kini baru'}**\n${item.link || ''}`);
          f.lastKey = item.key;
          f.lastSeenAt = itemTime(item) || Date.now();
          db.write();
        }

        f.lastCheckedAt = Date.now();
        if (!unseen.length && f.lastKey !== newest.key) {
          // Item tertunggak lebih daripada 24 jam tidak dihantar lagi.
          f.lastKey = newest.key;
          f.lastSeenAt = itemTime(newest) || Date.now();
        }
        db.write();
      } catch (e) {
        console.error('Feed:', f.source, e.message);
      }
    }
  }

  const now = Date.now();
  const cutoff = now - CATCHUP_WINDOW_MS;
  const due = db.read().reminders.filter(x => x.at <= now);
  db.read().reminders = db.read().reminders.filter(x => x.at > now);
  if (due.length) db.write();
  for (const r of due) {
    if (r.at < cutoff) continue;
    const c = client.channels.cache.get(r.channelId);
    if (c?.isTextBased()) await c.send(`⏰ <@${r.userId}> ${r.text}`).catch(() => {});
  }
}

module.exports = { onMessage, onVoice, interaction, poll, restore, checkpointVoice };
