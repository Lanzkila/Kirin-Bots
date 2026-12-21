const {
  ActionRowBuilder, ButtonBuilder, ButtonStyle, ContainerBuilder,
  MessageFlags, SectionBuilder, SeparatorBuilder, StringSelectMenuBuilder,
  TextDisplayBuilder, ThumbnailBuilder, escapeMarkdown
} = require('discord.js');

function text(value, limit = 180) {
  const raw = String(value || '').replace(/\s+/g, ' ').trim();
  return escapeMarkdown(raw.length > limit ? `${raw.slice(0, limit - 1)}…` : raw);
}

function duration(value) {
  if (!Number.isFinite(Number(value)) || Number(value) <= 0) return 'LIVE / Tidak diketahui';
  const seconds = Math.floor(Number(value));
  const h = Math.floor(seconds / 3600);
  const m = Math.floor((seconds % 3600) / 60);
  const s = String(seconds % 60).padStart(2, '0');
  return h ? `${h}:${String(m).padStart(2, '0')}:${s}` : `${m}:${s}`;
}

function webUrl(value) {
  try {
    const url = new URL(value);
    if (!['http:', 'https:'].includes(url.protocol) || url.href.length > 2048) return null;
    return url.href.replaceAll('(', '%28').replaceAll(')', '%29');
  } catch { return null; }
}

function voiceMention(id) {
  return /^\d+$/.test(String(id || '')) ? `<#${id}>` : 'Voice channel';
}

function menu(s, phase) {
  const track = Boolean(s.current);
  const options = [
    ...(track ? [{ label: 'Semak masa semasa', value: 'position', emoji: '🕒', description: 'Semak masa lagu secara peribadi' }] : []),
    { label: 'Volume −10%', value: 'down', emoji: '🔉' },
    { label: 'Volume +10%', value: 'up', emoji: '🔊' },
    ...(s.queue.length > 1 ? [{ label: 'Shuffle queue', value: 'shuffle', emoji: '🔀' }] : []),
    { label: `Loop: ${s.loop ? 'On' : 'Off'}`, value: 'loop', emoji: '🔁' },
    { label: `Autoplay: ${s.autoplay ? 'On' : 'Off'}`, value: 'autoplay', emoji: '♾️' },
    { label: 'History', value: 'history', emoji: '🕘' },
    ...(track ? [{ label: 'Lirik lagu', value: 'lyrics', emoji: '🎤', description: 'Buka panel lirik semasa' }] : []),
    ...(track ? [{ label: 'Maklumat lagu & audio', value: 'details', emoji: 'ℹ️' }] : []),
    { label: 'Stop muzik', value: 'stop', emoji: '⏹️' }
  ];
  return new ActionRowBuilder().addComponents(
    new StringSelectMenuBuilder().setCustomId('music_controls')
      .setPlaceholder('Kawalan lain…')
      .setMinValues(1).setMaxValues(1).addOptions(options)
  );
}

function idleMenuPayload(s, userId, { twentyFourSeven = false, resumeSession = null } = {}) {
  const options = [
    { label: 'Tambah lagu', value: 'add', emoji: '➕', description: 'Cari lagu atau masukkan pautan audio' },
    ...(!s.current && !s.queue.length && resumeSession
      ? [{ label: 'Resume sesi terakhir', value: 'resumeSession', emoji: '♻️', description: 'Sambung lagu, posisi dan queue yang disimpan' }] : []),
    ...(!s.current && !s.queue.length && (s.lastEnded || s.replayTrack)
      ? [{ label: 'Main semula lagu terakhir', value: 'replay', emoji: '▶️', description: 'Mainkan sekali lagi lagu yang sudah selesai' }] : []),
    { label: 'History', value: 'history', emoji: '🕘', description: 'Pilih lagu daripada sejarah server' },
    { label: 'Favourite saya', value: 'favorites', emoji: '❤️', description: 'Lihat dan mainkan lagu kegemaran sendiri' },
    { label: 'Playlist saya', value: 'playlists', emoji: '💾', description: 'Lihat playlist yang kau sudah simpan' },
    { label: 'Tamatkan sesi', value: 'stop', emoji: '⏹️', description: twentyFourSeven ? 'Tutup sesi; bot kekal dalam voice mengikut mod 24/7' : 'Tutup sesi dan putuskan sambungan voice' }
  ];
  const lastTrack = resumeSession?.current || resumeSession?.queue?.[0];
  const savedPosition = Number(resumeSession?.position || 0);
  const at = Number.isFinite(savedPosition) && savedPosition > 0 ? duration(savedPosition) : '0:00';
  const summary = lastTrack
    ? `\n\n♻️ **${text(lastTrack.title, 100)}**\n${at} / ${duration(lastTrack.duration)} • ${resumeSession.queue?.length || 0} lagu dalam queue`
    : '';
  return {
    content: `**Menu muzik • ${s.stopped ? 'Sesi tamat' : 'Queue kosong'}**\nPilih tindakan untuk sambung mendengar atau tamatkan sesi.${summary}`,
    components: [new ActionRowBuilder().addComponents(new StringSelectMenuBuilder()
      .setCustomId(`music_idle_controls:${s.message.id}:${userId}`).setPlaceholder('Pilih tindakan…')
      .setMinValues(1).setMaxValues(1).addOptions(options))]
  };
}


function queueRequester(id) {
  const value = String(id || '');
  return /^[0-9]{17,20}$/.test(value) ? '<@' + value + '>' : 'Tidak diketahui';
}

function queuePayload(s, { page = 0, pageSize = 10, color = 0x5865F2, historyCount = 0 } = {}) {
  const queue = Array.isArray(s?.queue) ? s.queue.filter(Boolean) : [];
  const requestedSize = Number(pageSize);
  const limit = Math.max(1, Math.min(10, Number.isFinite(requestedSize) ? Math.floor(requestedSize) : 10));
  const requestedPage = Number(page);
  const totalPages = Math.max(1, Math.ceil(queue.length / limit));
  const selectedPage = Math.max(0, Math.min(totalPages - 1,
    Number.isFinite(requestedPage) ? Math.floor(requestedPage) : 0));
  const start = selectedPage * limit;
  const tracks = queue.slice(start, start + limit);
  const knownDurations = queue.map(track => Number(track.duration))
    .filter(value => Number.isFinite(value) && value > 0);
  const unknownDurations = queue.length - knownDurations.length;
  const knownTotal = knownDurations.reduce((total, value) => total + Math.floor(value), 0);
  const waitTime = knownDurations.length
    ? duration(knownTotal) + (unknownDurations ? ' + ' + unknownDurations + ' tidak diketahui' : '')
    : queue.length ? 'Tidak diketahui' : '0:00';
  const accentColor = Number.isFinite(Number(color))
    ? Math.max(0, Math.min(0xFFFFFF, Math.round(Number(color))))
    : 0x5865F2;
  const historyTotal = Math.max(0, Math.floor(Number(historyCount) || 0));
  const container = new ContainerBuilder().setAccentColor(accentColor);
  const addText = content => container.addTextDisplayComponents(new TextDisplayBuilder().setContent(content));

  addText('-# 🎵 KIRIN MUSIC • PLAYBACK QUEUE\n## Music Queue\n**' + queue.length
    + '** lagu menunggu • Anggaran masa: **' + waitTime + '**');
  container.addSeparatorComponents(new SeparatorBuilder());

  const current = s?.current || null;
  if (current) {
    const currentTitle = text(current.title || 'Tidak diketahui', 100);
    const currentUrl = webUrl(current.url);
    const linkedTitle = currentUrl ? '[' + currentTitle + '](' + currentUrl + ')' : '**' + currentTitle + '**';
    const currentContent = '-# SEDANG DIMAINKAN\n### ' + linkedTitle + '\n'
      + text(current.author || 'Tidak diketahui', 100) + '\n-# '
      + duration(current.duration) + ' • Diminta oleh ' + queueRequester(current.requester);
    const currentDisplay = new TextDisplayBuilder().setContent(currentContent);
    const thumbnail = webUrl(current.thumbnail);
    if (thumbnail) {
      container.addSectionComponents(new SectionBuilder()
        .addTextDisplayComponents(currentDisplay)
        .setThumbnailAccessory(new ThumbnailBuilder()
          .setURL(thumbnail)
          .setDescription('Cover ' + String(current.title || 'lagu').slice(0, 100))));
    } else {
      container.addTextDisplayComponents(currentDisplay);
    }
    container.addSeparatorComponents(new SeparatorBuilder());
  }

  if (tracks.length) {
    addText('### Seterusnya');
    const rows = tracks.map((track, index) => {
      const trackTitle = text(track.title || 'Tidak diketahui', 100);
      const trackUrl = webUrl(track.url);
      const linkedTitle = trackUrl ? '[' + trackTitle + '](' + trackUrl + ')' : '**' + trackTitle + '**';
      const number = String(start + index + 1).padStart(2, '0');
      return '**' + number + ' · ' + linkedTitle + '**\n-# '
        + text(track.author || 'Tidak diketahui', 70) + ' • ' + duration(track.duration)
        + ' • Diminta oleh ' + queueRequester(track.requester);
    });
    addText(rows.join('\n\n'));
  } else if (current) {
    addText('### Queue kosong\nTiada lagu seterusnya. Tambahkan lagu untuk sambung selepas lagu semasa.');
  } else {
    addText('### Queue kosong\nGunakan /play untuk masukkan lagu ke dalam queue.');
  }

  container.addSeparatorComponents(new SeparatorBuilder());
  const range = queue.length ? (start + 1) + '–' + Math.min(start + limit, queue.length) : '0';
  addText('-# Menunjukkan ' + range + ' daripada ' + queue.length + ' lagu • Halaman '
    + (selectedPage + 1) + '/' + totalPages + ' • ' + historyTotal + ' dalam history');

  container.addActionRowComponents(new ActionRowBuilder().addComponents(
    new ButtonBuilder()
      .setCustomId('music_queue_page:' + (selectedPage - 1))
      .setLabel('Sebelum')
      .setEmoji('◀️')
      .setStyle(ButtonStyle.Secondary)
      .setDisabled(selectedPage <= 0),
    new ButtonBuilder()
      .setCustomId('music_queue_refresh:' + selectedPage)
      .setLabel('Muat semula')
      .setEmoji('🔄')
      .setStyle(ButtonStyle.Secondary),
    new ButtonBuilder()
      .setCustomId('music_queue_page:' + (selectedPage + 1))
      .setLabel('Seterusnya')
      .setEmoji('▶️')
      .setStyle(ButtonStyle.Secondary)
      .setDisabled(selectedPage >= totalPages - 1)
  ));

  return {
    flags: MessageFlags.IsComponentsV2,
    components: [container.toJSON()],
    allowedMentions: { parse: [] }
  };
}


function queueReceiptPayload(track, {
  status = 'queued',
  position = 0,
  playlist = null,
  color = 0x5865F2,
  controls = []
} = {}) {
  const cancelled = status === 'cancelled';
  const playing = status === 'playing';
  const accent = Number.isFinite(Number(color))
    ? Math.max(0, Math.min(0xFFFFFF, Math.round(Number(color))))
    : 0x5865F2;
  const container = new ContainerBuilder().setAccentColor(accent);
  const addText = content => container.addTextDisplayComponents(new TextDisplayBuilder().setContent(content));

  addText(playing && !playlist
    ? '-# 🎵 KIRIN MUSIC\n-# NOW PLAYING • 🟢 PLAYING'
    : '-# 🎵 KIRIN MUSIC • REQUEST');
  const heading = playlist
    ? '📃 Playlist Added to Queue'
    : cancelled
      ? '❌ Request Dibatalkan'
      : playing ? '▶️ Sedang Dimainkan' : '✅ Added to Queue';
  if (!playing || playlist) addText('## ' + heading);

  const sourceTitle = playlist?.title || track?.title || 'Tidak diketahui';
  const title = text(sourceTitle, 120);
  const targetUrl = webUrl(playlist?.url || track?.url);
  const linkedTitle = targetUrl ? '[' + title + '](' + targetUrl + ')' : '**' + title + '**';
  const coverUrl = webUrl(playlist?.thumbnail || track?.thumbnail);
  const artist = playlist
    ? Math.max(0, Math.floor(Number(playlist.count) || 0)) + ' lagu dalam playlist'
    : text(track?.author || 'Tidak diketahui', 100);
  const metadata = playlist
    ? '-# Bermula dengan: ' + text(track?.title || 'Tidak diketahui', 100)
    : '-# ' + duration(track?.duration) + ' • ' + text(track?.source || 'Music', 40);
  const trackInfo = new TextDisplayBuilder().setContent('### ' + linkedTitle + '\n' + artist + '\n' + metadata);

  // The Now Playing receipt has its own layout; queued and cancelled receipts stay unchanged.
  if (playing && !playlist) {
    const nowPlayingMeta = new TextDisplayBuilder().setContent(
      '### ' + linkedTitle + '\n' + artist + '\n-# 🕒 ' + duration(track?.duration)
        + ' • ' + text(track?.source || 'Music', 40)
        + (targetUrl ? '\n[↗ Buka lagu asal](' + targetUrl + ')' : '')
    );

    if (coverUrl) {
      container.addSectionComponents(new SectionBuilder()
        .addTextDisplayComponents(nowPlayingMeta)
        .setThumbnailAccessory(new ThumbnailBuilder()
          .setURL(coverUrl)
          .setDescription('Cover ' + String(sourceTitle).slice(0, 100))));
    } else {
      container.addTextDisplayComponents(nowPlayingMeta);
    }

    container.addSeparatorComponents(new SeparatorBuilder());
    addText('-# REQUESTED BY\n**' + queueRequester(track?.requester) + '**');
    container.addSeparatorComponents(new SeparatorBuilder());
    addText('-# KIRIN MUSIC PLAYER • ▶️ Sedang Dimainkan');

    if (controls.length) container.addActionRowComponents(...controls);
    return {
      flags: MessageFlags.IsComponentsV2,
      components: [container.toJSON()],
      allowedMentions: { parse: [] }
    };
  }

  if (coverUrl) {
    container.addSectionComponents(new SectionBuilder()
      .addTextDisplayComponents(trackInfo)
      .setThumbnailAccessory(new ThumbnailBuilder()
        .setURL(coverUrl)
        .setDescription('Cover ' + String(sourceTitle).slice(0, 100))));
  } else {
    container.addTextDisplayComponents(trackInfo);
  }

  container.addSeparatorComponents(new SeparatorBuilder());
  if (playlist) {
    const count = Math.max(0, Math.floor(Number(playlist.count) || 0));
    addText('**' + count + ' lagu** telah dimasukkan mengikut susunan asal playlist.');
  } else {
    const queuePosition = Number(position);
    const positionText = cancelled
      ? 'Dibatalkan'
      : playing ? 'Sedang dimainkan'
        : Number.isInteger(queuePosition) && queuePosition > 0
          ? '#' + String(queuePosition).padStart(2, '0')
          : 'Dalam queue';
    const requester = queueRequester(track?.requester);
    addText('-# QUEUE POSITION\n**' + positionText + '**\n-# REQUESTED BY\n' + requester);
    if (controls.length) container.addActionRowComponents(...controls);
  }

  return {
    flags: MessageFlags.IsComponentsV2,
    components: [container.toJSON()],
    allowedMentions: { parse: [] }
  };
}

function playerMenuRow() {
  return new ActionRowBuilder().addComponents(
    new ButtonBuilder().setCustomId('music_idle_menu').setLabel('Menu').setEmoji('📖').setStyle(ButtonStyle.Secondary),
    new ButtonBuilder().setCustomId('music_idle_info').setLabel('More Info').setEmoji('ℹ️').setStyle(ButtonStyle.Secondary)
  );
}

function panelPayload(s, { phase, color = 0x5865F2, voteSkip = false, twentyFourSeven = false, resumeAvailable = false }) {
  const container = new ContainerBuilder().setAccentColor(phase === 'reconnecting' || phase === 'disconnected' ? 0xE9BE70 : color);
  const addText = content => container.addTextDisplayComponents(new TextDisplayBuilder().setContent(content));
  const labels = {
    playing: 'Sedang dimainkan', paused: 'Dijeda', loading: 'Loading',
    reconnecting: 'Reconnecting', disconnected: 'Sambungan terputus',
    empty: 'Menunggu lagu', stopped: 'Sesi tamat'
  };
  addText(`-# 🎵 Kirin Music • ${labels[phase] || labels.empty}`);

  if (phase === 'stopped') {
    addText('### Sesi muzik tamat\nPlayer dihentikan dan queue dikosongkan.');
    addText(s.connection
      ? `🔈 ${voiceMention(s.voiceChannelId)} • ${twentyFourSeven ? '24/7' : 'Bersambung'}`
      : `-# Terputus dari ${voiceMention(s.lastVoiceChannelId)}`);
    if (s.replayTrack) container.addActionRowComponents(new ActionRowBuilder().addComponents(
      new ButtonBuilder().setCustomId('music_replay').setLabel('Main semula').setEmoji('▶️').setStyle(ButtonStyle.Primary)
    ));
    if (resumeAvailable) addText('-# ♻️ Buka **Menu → Resume sesi terakhir** untuk sambung sesi yang disimpan.');
    container.addActionRowComponents(playerMenuRow());
  } else {
    const track = s.current;
    if (track) {
      const url = webUrl(track.url);
      const title = text(track.title || 'Tidak diketahui');
      const requester = /^\d+$/.test(String(track.requester || '')) ? `<@${track.requester}>` : 'Tidak diketahui';
      const info = new TextDisplayBuilder().setContent(
        `### ${url ? `[${title}](${url})` : title}\n${text(track.author || 'Tidak diketahui', 100)}\n-# Diminta oleh ${requester}`
      );
      const thumbnail = webUrl(track.thumbnail);
      if (thumbnail) container.addSectionComponents(new SectionBuilder()
        .addTextDisplayComponents(info)
        .setThumbnailAccessory(new ThumbnailBuilder().setURL(thumbnail).setDescription(`Cover ${String(track.title || 'lagu').slice(0, 100)}`)));
      else container.addTextDisplayComponents(info);
      addText(`-# [🕒](https://discord.com/assets/741452e67010d534.svg) Tempoh lagu: **${duration(track.duration)}** • [🔊](https://discord.com/assets/6446faea65f88f9b.svg) ${s.volume}% • [📜](https://discord.com/assets/9b50a2e1be3cd515.svg) ${s.queue.length} lagu • ${text(track.source || 'Music', 40)}`);
      const modes = [s.loop && '🔁 Loop lagu', s.autoplay && '♾️ Autoplay'].filter(Boolean);
      if (modes.length) addText(`-# ${modes.join(' • ')}`);
    }

    const voiceStatus = phase === 'reconnecting' ? 'Menyambung semula'
      : !s.connection ? 'Terputus' : s.connection.state?.status === 'ready' ? 'Bersambung' : 'Menyambung';
    addText(`[🔈](https://discord.com/assets/3da910354aae5c93.svg) **${voiceMention(s.voiceChannelId || s.lastVoiceChannelId)}** • ${voiceStatus}`);

    if (!track && phase === 'empty') addText(`### Queue kosong\n${s.lastEnded ? 'Lagu sudah selesai. ' : ''}Buka **Menu** untuk tambah lagu atau pilih lagu tersimpan.`);
    if (!track && resumeAvailable) addText('-# ♻️ Sesi terakhir tersedia dalam **Menu → Resume sesi terakhir**.');
    if (phase === 'loading') addText('⌛ **Memuatkan audio…**\n-# Lagu akan dimainkan apabila audio tersedia.');
    if (phase === 'reconnecting') addText('📡 **Menyambung semula…**\n-# Lagu dan queue dikekalkan.');
    if (phase === 'disconnected') addText('⚠️ **Sambungan terputus**\n-# Lagu dan queue dikekalkan. Masuk voice channel dan gunakan `/join` untuk sambung semula.');

    container.addSeparatorComponents(new SeparatorBuilder());
    if (track) {
      const busy = ['loading', 'reconnecting', 'disconnected'].includes(phase);
      container.addActionRowComponents(new ActionRowBuilder().addComponents(
        new ButtonBuilder().setCustomId('music_back').setEmoji('⏮️').setStyle(ButtonStyle.Secondary).setDisabled(busy || !s.history.length),
        new ButtonBuilder().setCustomId('music_toggle').setLabel(phase === 'paused' ? 'Resume' : 'Pause').setEmoji(phase === 'paused' ? '▶️' : '⏸️').setStyle(ButtonStyle.Primary).setDisabled(busy),
        new ButtonBuilder().setCustomId('music_skip').setEmoji(voteSkip ? '🗳️' : '⏭️').setStyle(ButtonStyle.Secondary).setDisabled(busy),
        new ButtonBuilder().setCustomId('music_playlist').setLabel('Queue').setEmoji('📜').setStyle(ButtonStyle.Secondary),
        new ButtonBuilder().setCustomId('music_favorite').setEmoji('❤️').setStyle(ButtonStyle.Secondary)
      ));
    }
    if (track) container.addActionRowComponents(menu(s, phase));
    else container.addActionRowComponents(playerMenuRow());
    if (track && s.queue[0]) addText(`-# Seterusnya: **${text(s.queue[0].title, 90)}** • ${duration(s.queue[0].duration)}`);
    else if (track) addText('-# Seterusnya: Queue kosong');
  }
  return { flags: MessageFlags.IsComponentsV2, components: [container.toJSON()], allowedMentions: { parse: [] } };
}

// Normalize API IDs, defaults, media metadata and object key order before comparing.
function panelKey(components) {
  function normalize(value, parentKey) {
    if (Array.isArray(value)) return value.map(item => normalize(item));
    if (!value || typeof value !== 'object') return value;
    if (parentKey === 'media') return { url: value.url };
    const copy = { ...value };
    if (typeof copy.type === 'number') delete copy.id;
    if ([2, 3].includes(copy.type)) copy.disabled = Boolean(copy.disabled);
    if ([11, 17].includes(copy.type)) copy.spoiler = Boolean(copy.spoiler);
    if (copy.type === 14) { copy.divider ??= true; copy.spacing ??= 1; }
    if (!copy.type && 'value' in copy && 'label' in copy) copy.default = Boolean(copy.default);
    if (parentKey === 'emoji') copy.animated = Boolean(copy.animated);
    return Object.fromEntries(Object.keys(copy).sort().filter(key => copy[key] !== undefined)
      .map(key => [key, normalize(copy[key], key)]));
  }
  return JSON.stringify(normalize(components));
}

module.exports = { panelPayload, panelKey, idleMenuPayload, queuePayload, queueReceiptPayload };
