const { spawn } = require('node:child_process');
const {
  EmbedBuilder,
  ActionRowBuilder,
  ButtonBuilder,
  ButtonStyle,
  MessageFlags,
  PermissionFlagsBits,
  StringSelectMenuBuilder
} = require('discord.js');
const {
  joinVoiceChannel,
  createAudioPlayer,
  createAudioResource,
  AudioPlayerStatus,
  StreamType,
  NoSubscriberBehavior
} = require('@discordjs/voice');
const prefixManager = require('./prefix');
const musicStore = require('./music-store');
const errorLog = require('./error-log');

const states = new Map();
const pending = new Map();
const ffmpeg = () => process.env.FFMPEG_PATH || 'ffmpeg';
const ytdlp = () => process.env.YTDLP_PATH || 'yt-dlp';


const AUDIO_FILTERS = {
  off: null,
  bass: 'bass=g=8:f=110:w=0.6',
  nightcore: 'asetrate=48000*1.15,aresample=48000,atempo=0.869565',
  vaporwave: 'asetrate=48000*0.85,aresample=48000,atempo=1.17647',
  karaoke: 'pan=stereo|c0=c0-c1|c1=c1-c0'
};

const DEFAULT_PLAYER_COLOR = '#5865F2';
const EQ_PRESETS = {
  flat: { bass: 0, mid: 0, treble: 0 },
  bass: { bass: 6, mid: 0, treble: -1 },
  vocal: { bass: -2, mid: 5, treble: 1 },
  bright: { bass: -1, mid: 1, treble: 5 },
  vshape: { bass: 5, mid: -2, treble: 5 }
};


function normalizeHexColor(value) {
  const raw = String(value || '').trim();
  if (!raw || /^default$/i.test(raw)) return DEFAULT_PLAYER_COLOR;
  const match = /^#?([0-9a-f]{6})$/i.exec(raw);
  if (!match) throw new Error('Warna mesti HEX 6 digit, contoh #7C5CFF. Gunakan `default` untuk reset.');
  return `#${match[1].toUpperCase()}`;
}

function playerColor(gid) {
  const hex = normalizeHexColor(musicSettings(gid).playerColor || DEFAULT_PLAYER_COLOR);
  return Number.parseInt(hex.slice(1), 16);
}

function clampDb(value) {
  const number = Number(value || 0);
  if (!Number.isFinite(number)) return 0;
  return Math.max(-12, Math.min(12, Math.round(number)));
}

function equalizerSettings(gid) {
  const eq = musicSettings(gid).equalizer || {};
  return { bass: clampDb(eq.bass), mid: clampDb(eq.mid), treble: clampDb(eq.treble) };
}

function formatDb(value) {
  const n = clampDb(value);
  return `${n > 0 ? '+' : ''}${n} dB`;
}

function equalizerText(gid) {
  const eq = equalizerSettings(gid);
  return `Bass ${formatDb(eq.bass)} • Mid ${formatDb(eq.mid)} • Treble ${formatDb(eq.treble)}`;
}

function setEqualizer(gid, preset, custom = {}) {
  const key = String(preset || 'flat').toLowerCase();
  let eq;
  if (key === 'custom') {
    const current = equalizerSettings(gid);
    eq = {
      bass: custom.bass == null ? current.bass : clampDb(custom.bass),
      mid: custom.mid == null ? current.mid : clampDb(custom.mid),
      treble: custom.treble == null ? current.treble : clampDb(custom.treble)
    };
  } else {
    if (!EQ_PRESETS[key]) throw new Error('Preset equalizer tidak dikenali.');
    eq = { ...EQ_PRESETS[key] };
  }
  updateMusicSettings(gid, { equalizer: eq });
  return eq;
}

function setPlayerColor(gid, value) {
  const hex = normalizeHexColor(value);
  updateMusicSettings(gid, { playerColor: hex });
  return hex;
}

function setKaraokeMode(gid, enabled) {
  updateMusicSettings(gid, { karaokeMode: Boolean(enabled) });
  return Boolean(enabled);
}

function audioFilterChain(gid) {
  const cfg = musicSettings(gid);
  const filters = [];
  const legacyKaraoke = cfg.filter === 'karaoke';
  const base = legacyKaraoke ? null : AUDIO_FILTERS[cfg.filter || 'off'];
  if (base) filters.push(base);

  const eq = equalizerSettings(gid);
  if (eq.bass) filters.push(`equalizer=f=100:t=o:w=2:g=${eq.bass}`);
  if (eq.mid) filters.push(`equalizer=f=1000:t=o:w=2:g=${eq.mid}`);
  if (eq.treble) filters.push(`equalizer=f=10000:t=o:w=2:g=${eq.treble}`);

  if (cfg.karaokeMode || legacyKaraoke) filters.push(AUDIO_FILTERS.karaoke);
  return filters.filter(Boolean).join(',');
}

function musicSettings(gid) {
  return musicStore.settings(gid);
}

function assertRequestChannel(context) {
  const gid = context.guildId || context.guild?.id;
  const channelId = context.channelId || context.channel?.id;
  const required = musicSettings(gid).requestChannelId;
  if (required && channelId && channelId !== required) {
    throw new Error(`Request muzik hanya dibenarkan di <#${required}>.`);
  }
}

function persistSession(gid) {
  const s = states.get(gid);
  if (!s) return;
  if (!s.voiceChannelId || (!s.current && !s.queue.length)) {
    musicStore.clearSession(gid);
    return;
  }
  musicStore.saveSession(gid, {
    voiceChannelId: s.voiceChannelId,
    textChannelId: s.textChannelId || s.message?.channelId || null,
    current: musicStore.cleanTrack(s.current),
    queue: s.queue.map(musicStore.cleanTrack).filter(Boolean),
    volume: s.volume,
    loop: s.loop,
    autoplay: s.autoplay,
    savedAt: Date.now()
  });
}

function privileged(member, gid) {
  if (member?.permissions?.has?.(PermissionFlagsBits.ManageGuild) || member?.permissions?.has?.(PermissionFlagsBits.ManageMessages)) return true;
  const cfg = musicSettings(gid);
  return Boolean(cfg.djRoleId && member?.roles?.cache?.has?.(cfg.djRoleId));
}

function createState(gid) {
  const player = createAudioPlayer({
    behaviors: { noSubscriber: NoSubscriberBehavior.Pause }
  });

  const s = {
    gid,
    player,
    connection: null,
    voiceChannelId: null,
    textChannelId: null,
    queue: [],
    history: musicStore.history(gid).slice(-30),
    current: null,
    lastEnded: null,
    loop: false,
    autoplay: false,
    volume: 70,
    resource: null,
    proc: [],
    message: null,
    panelTimer: null,
    startedAt: 0,
    pausedAt: 0,
    requestCount: 0,
    skipHistory: false,
    stopping: false,
    advancing: false,
    playbackToken: null,
    cancelCurrent: false,
    idleTimer: null,
    votes: new Set(),
    voiceEmpty: false
  };

  player.on(AudioPlayerStatus.Idle, async () => {
    cleanupProcesses(s);

    if (s.stopping) {
      s.stopping = false;
      s.current = null;
      s.resource = null;
      return;
    }

    const ended = s.current;
    s.playbackToken = null;

    if (s.cancelCurrent) {
      s.cancelCurrent = false;
    } else if (s.loop && ended) {
      s.queue.unshift(ended);
    } else if (ended && !s.skipHistory) {
      s.history.push(ended);
      if (s.history.length > 30) s.history.shift();
      musicStore.addHistory(gid, ended);
    }

    if (ended && !s.skipHistory) {
      musicStore.recordPlayed(gid, ended.requester, ended, Math.min(ended.duration || Infinity, position(s)));
    }
    s.votes.clear();
    s.skipHistory = false;
    s.current = null;
    s.resource = null;
    s.lastEnded = ended;

    if (!s.queue.length && s.autoplay && ended) {
      try {
        const track = await metadata(`${ended.title} ${ended.author || ''} audio`, ended.requester);
        track.queueNumber = ++s.requestCount;
        s.queue.push(track);
      } catch (error) {
        console.error('Autoplay:', error.message);
      }
    }

    await next(gid).catch(error => console.error('Music next:', error));
  });

  player.on(AudioPlayerStatus.Paused, () => refresh(gid));
  player.on(AudioPlayerStatus.AutoPaused, () => refresh(gid));
  player.on(AudioPlayerStatus.Playing, () => refresh(gid));

  player.on('error', error => {
    console.error('Music player:', error.message || error);
    sendPlaybackError(gid, 'Discord Audio Player', error).catch(() => {});
    cleanupProcesses(s);
    s.skipHistory = true;
    s.resource = null;
    s.player.stop(true);
  });

  return s;
}

function state(gid) {
  if (!states.has(gid)) states.set(gid, createState(gid));
  return states.get(gid);
}

function cleanupProcesses(s) {
  for (const proc of s.proc) {
    if (!proc || proc.killed) continue;
    try { proc.kill(); } catch {}
  }
  s.proc = [];
}

function normalizeSearchText(value) {
  return String(value || '')
    .toLowerCase()
    .replace(/[\[\](){}]/g, ' ')
    .replace(/[^a-z0-9\u00c0-\u024f\u3040-\u30ff\u3400-\u9fff]+/gi, ' ')
    .replace(/\s+/g, ' ')
    .trim();
}

function videoLikeTitle(item) {
  const text = normalizeSearchText(`${item?.title || ''} ${item?.description || ''}`);
  if (!text) return false;

  return /\b(lyrics?|lyric video|music video|official video|mv|m v|live|concert|performance|cover|karaoke|reaction|amv|visualizer|teaser|trailer|shorts?|dance practice|behind the scenes|making of|sped up|slowed|reverb|nightcore)\b/i.test(text);
}

function topicUpload(item) {
  const channel = String(item?.uploader || item?.channel || item?.channel_url || '').trim();
  return /\s-\sTopic$/i.test(channel) || /\bTopic$/i.test(channel);
}

function audioOnlyCandidate(item) {
  if (!item || videoLikeTitle(item)) return false;
  if (topicUpload(item)) return true;

  const title = String(item.title || '');
  const hasTrackMetadata = Boolean(item.track && item.artist);
  const saysAudio = /\b(official\s+audio|audio\s+only|audio)\b/i.test(title);
  return hasTrackMetadata || saysAudio;
}

function searchScore(item, query) {
  let score = 0;
  if (topicUpload(item)) score += 1000;
  if (item?.track && item?.artist) score += 500;
  if (/\bofficial\s+audio\b/i.test(String(item?.title || ''))) score += 300;
  else if (/\baudio\b/i.test(String(item?.title || ''))) score += 150;

  const wanted = new Set(normalizeSearchText(query).split(' ').filter(x => x.length > 1));
  const got = new Set(normalizeSearchText(`${item?.title || ''} ${item?.artist || ''} ${item?.uploader || ''}`).split(' '));
  for (const word of wanted) if (got.has(word)) score += 10;

  const duration = Number(item?.duration || 0);
  if (duration > 0 && duration < 30) score -= 25;
  if (duration > 60 * 20) score -= 50;
  return score;
}

function rawMetadata(source) {
  return new Promise((resolve, reject) => {
    let settled = false;
    let out = '';
    let err = '';

    const finishReject = error => {
      if (settled) return;
      settled = true;
      reject(error instanceof Error ? error : new Error(String(error)));
    };

    let proc;
    try {
      proc = spawn(
        ytdlp(),
        ['--js-runtimes', 'node', '--dump-single-json', '--no-playlist', source],
        { windowsHide: true }
      );
    } catch (error) {
      finishReject(error);
      return;
    }

    proc.stdout?.on('data', data => { out += data; });
    proc.stderr?.on('data', data => { err += data; });
    proc.on('error', error => finishReject(new Error(`yt-dlp tidak dapat dijalankan: ${error.message}`)));
    proc.on('close', code => {
      if (settled) return;
      if (code) return finishReject(new Error(err.trim() || `yt-dlp gagal dengan kod ${code}.`));
      try {
        settled = true;
        resolve(JSON.parse(out));
      } catch (error) {
        finishReject(error);
      }
    });
  });
}

function toTrack(item, requester, direct = false) {
  if (!item?.webpage_url && !item?.original_url && !item?.url) return null;
  return {
    url: item.webpage_url || item.original_url || item.url,
    title: item.track || item.title || 'Unknown',
    duration: item.duration || 0,
    thumbnail: item.thumbnail || item.thumbnails?.at(-1)?.url,
    author: item.artist || item.uploader || item.channel || 'Tidak diketahui',
    source: direct ? 'Direct Link' : topicUpload(item) ? 'YouTube Topic' : 'Audio Only',
    album: item.album || null,
    year: item.release_year || item.release_date?.slice?.(0, 4) || item.upload_date?.slice?.(0, 4) || null,
    bitrate: item.abr ? Math.round(item.abr) : null,
    requester
  };
}

async function searchCandidates(query, requester, limit = 5) {
  const direct = /^https?:\/\//i.test(query);
  const json = await rawMetadata(direct ? query : `ytsearch15:${query}`);

  if (direct) {
    const item = json.entries?.[0] || json;
    const track = toTrack(item, requester, true);
    if (!track) throw new Error('Lagu tidak dijumpai daripada link itu.');
    return [track];
  }

  const entries = (json.entries || []).filter(audioOnlyCandidate);
  entries.sort((a, b) => searchScore(b, query) - searchScore(a, query));
  const tracks = entries.map(item => toTrack(item, requester, false)).filter(Boolean).slice(0, limit);
  if (!tracks.length) {
    throw new Error('Lagu music-only tidak dijumpai. Cuba nama artis + tajuk yang lebih tepat, atau gunakan link lagu terus.');
  }
  return tracks;
}

async function metadata(query, requester) {
  return (await searchCandidates(query, requester, 1))[0];
}

function time(seconds) {
  const sec = Math.max(0, Math.floor(seconds || 0));
  const hours = Math.floor(sec / 3600);
  const minutes = Math.floor((sec % 3600) / 60);
  const secs = String(sec % 60).padStart(2, '0');
  if (hours) return `${hours}:${String(minutes).padStart(2, '0')}:${secs}`;
  return `${minutes}:${secs}`;
}

function isPaused(s) {
  return s.player.state.status === AudioPlayerStatus.Paused
    || s.player.state.status === AudioPlayerStatus.AutoPaused;
}

function position(s) {
  if (!s.current) return 0;

  const playbackMs = Number(s.resource?.playbackDuration || 0);
  if (playbackMs > 0) return Math.max(0, Math.floor(playbackMs / 1000));

  if (isPaused(s)) return s.pausedAt;
  return Math.max(0, Math.floor((Date.now() - s.startedAt) / 1000));
}

function progress(s) {
  const total = s.current?.duration || 0;
  const pos = Math.min(position(s), total || Infinity);
  if (!total) return `🔴 LIVE / Unknown • ${time(pos)}`;

  const size = 15;
  const done = Math.min(size, Math.max(0, Math.round((pos / total) * size)));
  const left = '▬'.repeat(Math.max(0, done));
  const right = '▬'.repeat(Math.max(0, size - done));
  return `${left}🔘${right}\n\`${time(pos)} / ${time(total)}\``;
}

function panelButtons(s) {
  const paused = isPaused(s);

  const row1 = new ActionRowBuilder().addComponents(
    new ButtonBuilder()
      .setCustomId('music_back')
      .setEmoji('⏮️')
      .setLabel('Back')
      .setStyle(ButtonStyle.Secondary),
    new ButtonBuilder()
      .setCustomId('music_toggle')
      .setEmoji(paused ? '▶️' : '⏸️')
      .setLabel(paused ? 'Resume' : 'Pause')
      .setStyle(ButtonStyle.Primary),
    new ButtonBuilder()
      .setCustomId('music_skip')
      .setEmoji('⏭️')
      .setLabel(musicSettings(s.gid).voteSkip ? 'Skip / Vote' : 'Skip')
      .setStyle(ButtonStyle.Secondary),
    new ButtonBuilder()
      .setCustomId('music_loop')
      .setEmoji('🔁')
      .setLabel('Loop')
      .setStyle(s.loop ? ButtonStyle.Success : ButtonStyle.Secondary),
    new ButtonBuilder()
      .setCustomId('music_stop')
      .setEmoji('⏹️')
      .setLabel('Stop')
      .setStyle(ButtonStyle.Danger)
  );

  const row2 = new ActionRowBuilder().addComponents(
    new ButtonBuilder()
      .setCustomId('music_shuffle')
      .setEmoji('🔀')
      .setLabel('Shuffle')
      .setStyle(ButtonStyle.Secondary),
    new ButtonBuilder()
      .setCustomId('music_autoplay')
      .setEmoji('♾️')
      .setLabel('AutoPlay')
      .setStyle(s.autoplay ? ButtonStyle.Success : ButtonStyle.Secondary),
    new ButtonBuilder()
      .setCustomId('music_down')
      .setEmoji('🔉')
      .setLabel('Vol -')
      .setStyle(ButtonStyle.Secondary),
    new ButtonBuilder()
      .setCustomId('music_up')
      .setEmoji('🔊')
      .setLabel('Vol +')
      .setStyle(ButtonStyle.Secondary),
    new ButtonBuilder()
      .setCustomId('music_playlist')
      .setEmoji('📜')
      .setLabel('Queue')
      .setStyle(ButtonStyle.Secondary)
  );

  const row3 = new ActionRowBuilder().addComponents(
    new ButtonBuilder()
      .setCustomId('music_favorite')
      .setEmoji('❤️')
      .setLabel('Favourite')
      .setStyle(ButtonStyle.Secondary),
    new ButtonBuilder()
      .setCustomId('music_history')
      .setEmoji('🕘')
      .setLabel('History')
      .setStyle(ButtonStyle.Secondary)
  );

  return [row1, row2, row3];
}

function view(gid) {
  const s = state(gid);
  const track = s.current;

  if (!track) {
    return {
      content: 'Queue kosong.',
      embeds: [],
      components: []
    };
  }

  const paused = isPaused(s);
  const embed = new EmbedBuilder()
    .setColor(playerColor(gid))
    .setAuthor({ name: paused ? '⏸️ Kirin Music • Paused' : '🎵 Kirin Music • Now Playing' })
    .setTitle(track.title.slice(0, 256))
    .setURL(track.url)
    .setDescription(progress(s))
    .addFields(
      { name: 'Requested By', value: track.requester ? `<@${track.requester}>` : 'Tidak diketahui', inline: true },
      { name: 'Author', value: String(track.author || 'Tidak diketahui').slice(0, 1024), inline: true },
      { name: 'Duration', value: track.duration ? time(track.duration) : 'LIVE / Unknown', inline: true },
      { name: 'Volume', value: `${s.volume}%`, inline: true },
      { name: 'Queue', value: `${s.queue.length} lagu`, inline: true },
      { name: 'Mode', value: `${s.loop ? '🔁 Loop' : 'Loop OFF'} • ${s.autoplay ? '♾️ AutoPlay' : 'AutoPlay OFF'}`, inline: true },
      { name: 'Source', value: String(track.source || 'Unknown').slice(0, 1024), inline: true },
      { name: 'Album', value: String(track.album || 'Tidak diketahui').slice(0, 1024), inline: true },
      { name: 'Quality', value: track.bitrate ? `~${track.bitrate} kbps` : 'Auto / bestaudio', inline: true },
      { name: 'Filter', value: String(musicSettings(gid).filter || 'off').toUpperCase(), inline: true },
      { name: 'Equalizer', value: equalizerText(gid), inline: false },
      { name: 'Karaoke', value: musicSettings(gid).karaokeMode || musicSettings(gid).filter === 'karaoke' ? '🎤 ON' : 'OFF', inline: true },
      { name: 'Voice Mode', value: musicSettings(gid).twentyFourSeven ? '♾️ 24/7' : 'Idle disconnect', inline: true }
    )
    .setFooter({ text: 'Gunakan button di bawah untuk kawal muzik' });

  if (track.thumbnail) embed.setThumbnail(track.thumbnail);
  return { embeds: [embed], components: panelButtons(s) };
}

function requestButtons(track, disabled = false) {
  if (!track?.requestId || !track?.requester) return [];

  return [
    new ActionRowBuilder().addComponents(
      new ButtonBuilder()
        .setCustomId(`music_req_cancel_${track.requestId}_${track.requester}`)
        .setEmoji('🚫')
        .setLabel(disabled ? 'Dibatalkan' : 'Batal')
        .setStyle(ButtonStyle.Secondary)
        .setDisabled(disabled),
      new ButtonBuilder()
        .setCustomId(`music_req_delete_${track.requestId}_${track.requester}`)
        .setEmoji('🗑️')
        .setLabel('Padam')
        .setStyle(ButtonStyle.Danger)
    )
  ];
}

function queueCard(track, gid, options = {}) {
  const s = gid ? state(gid) : null;
  const positionInQueue = s ? s.queue.findIndex(item => item === track) + 1 : 0;
  const nowPlaying = s?.current === track;
  const cancelled = options.status === 'cancelled';

  const embed = new EmbedBuilder()
    .setColor(cancelled ? 0xED4245 : 0x5865F2)
    .setAuthor({
      name: cancelled
        ? '❌ Request Dibatalkan'
        : nowPlaying ? '▶️ Now Playing' : '✅ Added to Queue'
    })
    .setTitle(track.title.slice(0, 256))
    .setURL(track.url)
    .setDescription(
      `${track.author || 'Tidak diketahui'} • ${track.duration ? time(track.duration) : 'LIVE / Unknown'}`
      + (!cancelled && !nowPlaying && positionInQueue ? `\nPosisi queue: **#${positionInQueue}**` : '')
    );

  if (track.thumbnail) embed.setThumbnail(track.thumbnail);

  return {
    embeds: [embed],
    components: options.requestControls ? requestButtons(track, cancelled) : []
  };
}

function queueView(gid) {
  const s = state(gid);
  const rows = [];

  if (s.current) {
    rows.push(`▶️ **Now:** [${short(s.current.title, 80)}](${s.current.url}) • ${time(s.current.duration)}`);
  }

  s.queue.slice(0, 15).forEach((track, index) => {
    rows.push(`**${index + 1}.** [${short(track.title, 76)}](${track.url}) • ${time(track.duration)}`);
  });

  const more = Math.max(0, s.queue.length - 15);
  if (more) rows.push(`\n…and **${more}** lagu lagi.`);

  return {
    embeds: [
      new EmbedBuilder()
        .setColor(0x5865F2)
        .setTitle('📜 Music Queue')
        .setDescription(rows.join('\n') || 'Queue kosong.')
        .setFooter({ text: `${s.queue.length} menunggu • ${s.history.length} dalam history` })
    ]
  };
}

function short(value, max) {
  const text = String(value || 'Unknown').replace(/\s+/g, ' ').trim();
  return text.length > max ? `${text.slice(0, max - 1)}…` : text;
}

async function refresh(gid) {
  const s = state(gid);
  if (!s.message || !s.current) return;
  await s.message.edit(view(gid)).catch(() => {});
}

async function freshPanel(gid) {
  const s = state(gid);
  if (!s.current) return null;

  const old = s.message;
  const channel = old?.channel;
  if (!channel?.isTextBased?.()) {
    await refresh(gid);
    return old || null;
  }

  const panel = await channel.send(view(gid)).catch(() => null);
  if (!panel) {
    await refresh(gid);
    return old || null;
  }

  attach(gid, panel);
  return panel;
}

async function retirePanel(gid, ended) {
  const s = state(gid);
  const message = s.message;

  if (s.panelTimer) clearInterval(s.panelTimer);
  s.panelTimer = null;
  s.message = null;
  s.requestCount = 0;
  scheduleIdle(gid, 'queue');
  persistSession(gid);

  // Bila queue habis, jangan tinggalkan card/player lama dalam chat.
  // Player untuk satu lagu memang tamat bersama lagu terakhir itu.
  if (message) await message.delete().catch(() => {});
}

function friendlyPlaybackError(label, error) {
  const raw = String(error?.message || error || 'Unknown error');
  const lower = raw.toLowerCase();
  if (lower.includes('private') || lower.includes('unavailable')) return 'Source unavailable atau video/private audio tidak boleh diakses.';
  if (lower.includes('age') || lower.includes('sign in')) return 'Source memerlukan login/age verification.';
  if (lower.includes('copyright') || lower.includes('blocked')) return 'Source disekat atau tidak tersedia untuk region/account ini.';
  if (lower.includes('enoent') || lower.includes('tidak dapat dijalankan')) return `${label} tidak dijumpai atau gagal dijalankan.`;
  return `${label} gagal semasa menyediakan audio.`;
}

async function sendPlaybackError(gid, label, error) {
  const s = state(gid);
  const track = s.current;
  const channel = s.message?.channel;
  const embed = new EmbedBuilder()
    .setColor(0xED4245)
    .setTitle('⚠️ Music Playback Error')
    .setDescription(friendlyPlaybackError(label, error))
    .addFields(
      { name: 'Lagu', value: track?.title ? short(track.title, 100) : 'Tidak diketahui' },
      { name: 'Source', value: String(track?.source || 'Unknown'), inline: true },
      { name: 'Detail', value: short(error?.message || error || 'Unknown', 900) }
    )
    .setFooter({ text: 'Bot akan cuba lagu seterusnya dalam queue.' });
  if (channel?.isTextBased?.()) await channel.send({ embeds: [embed] }).catch(() => {});
  errorLog.report(gid, 'Music playback', error, track?.title || label).catch(() => {});
}

function playbackFailure(gid, token, label, error) {
  const s = state(gid);
  if (s.stopping || s.playbackToken !== token) return;

  console.error(`${label}:`, error?.message || error);
  sendPlaybackError(gid, label, error).catch(() => {});
  s.skipHistory = true;
  s.playbackToken = null;
  cleanupProcesses(s);

  const stopped = s.player.stop(true);
  if (!stopped) {
    s.current = null;
    s.resource = null;
    s.skipHistory = false;
    next(gid).catch(nextError => console.error('Music recovery:', nextError));
  }
}

async function next(gid) {
  const s = state(gid);
  if (s.current || s.advancing) return;

  if (!s.queue.length) {
    await retirePanel(gid, s.lastEnded);
    return;
  }

  s.advancing = true;
  try {
    const track = s.queue.shift();
    s.current = track;
    s.lastEnded = null;
    s.startedAt = Date.now();
    s.pausedAt = 0;
    s.votes.clear();

    const token = Symbol('playback');
    s.playbackToken = token;

    let yd;
    let ff;
    try {
      yd = spawn(
        ytdlp(),
        ['--js-runtimes', 'node', '-f', 'bestaudio/best', '--no-playlist', '-o', '-', track.url],
        { windowsHide: true, stdio: ['ignore', 'pipe', 'pipe'] }
      );
      const ffArgs = ['-hide_banner', '-loglevel', 'error', '-i', 'pipe:0'];
      const filter = audioFilterChain(gid);
      if (filter) ffArgs.push('-af', filter);
      ffArgs.push('-f', 's16le', '-ar', '48000', '-ac', '2', 'pipe:1');
      ff = spawn(
        ffmpeg(),
        ffArgs,
        { windowsHide: true, stdio: ['pipe', 'pipe', 'pipe'] }
      );
    } catch (error) {
      playbackFailure(gid, token, 'Music spawn', error);
      return;
    }

    s.proc = [yd, ff];

    yd.on('error', error => playbackFailure(gid, token, 'yt-dlp', new Error(`Tidak dapat dijalankan: ${error.message}`)));
    ff.on('error', error => playbackFailure(gid, token, 'ffmpeg', new Error(`Tidak dapat dijalankan: ${error.message}`)));

    yd.stderr?.on('data', data => {
      const text = String(data).trim();
      if (text) console.error('yt-dlp:', text);
    });
    ff.stderr?.on('data', data => {
      const text = String(data).trim();
      if (text) console.error('ffmpeg:', text);
    });

    yd.on('close', code => {
      if (code && !yd.killed) playbackFailure(gid, token, 'yt-dlp', new Error(`Playback keluar dengan kod ${code}.`));
    });
    ff.on('close', code => {
      if (code && !ff.killed) playbackFailure(gid, token, 'ffmpeg', new Error(`Playback keluar dengan kod ${code}.`));
    });

    ff.stdin?.on('error', error => {
      if (error.code !== 'EPIPE') console.error('ffmpeg stdin:', error.message);
    });
    yd.stdout?.on('error', error => console.error('yt-dlp stdout:', error.message));
    ff.stdout?.on('error', error => console.error('ffmpeg stdout:', error.message));

    yd.stdout.pipe(ff.stdin);

    s.resource = createAudioResource(ff.stdout, {
      inputType: StreamType.Raw,
      inlineVolume: true,
      metadata: track
    });
    s.resource.volume.setVolume(s.volume / 100);
    s.player.play(s.resource);
    persistSession(gid);

    // Satu player message untuk satu lagu. Bila track bertukar,
    // player lama dibuang dan player baru dibuat di channel yang sama.
    if (s.message) await freshPanel(gid);
  } finally {
    s.advancing = false;
  }
}

function join(context) {
  const voice = context.member?.voice?.channel;
  if (!voice) throw new Error('Masuk voice channel dahulu.');

  const gid = context.guildId || context.guild.id;
  const s = state(gid);
  cancelIdle(s);

  if (!s.connection) {
    s.connection = joinVoiceChannel({
      channelId: voice.id,
      guildId: gid,
      adapterCreator: context.guild.voiceAdapterCreator,
      selfDeaf: true
    });
  } else if (s.voiceChannelId !== voice.id) {
    s.connection.rejoin({ channelId: voice.id, selfDeaf: true });
  }

  s.voiceChannelId = voice.id;
  s.textChannelId = context.channelId || context.channel?.id || s.textChannelId;
  s.connection.subscribe(s.player);
  if (!s.current && !s.queue.length) scheduleIdle(gid, 'queue');
  return voice;
}

async function enqueueTrack(context, track) {
  assertRequestChannel(context);
  const voice = context.member?.voice?.channel;
  if (!voice) throw new Error('Masuk voice channel dahulu.');

  const gid = context.guildId || context.guild.id;
  const s = state(gid);
  join(context);
  cancelIdle(s);

  const requester = (context.user || context.author).id;
  const queued = { ...track, requester };
  queued.queueNumber = ++s.requestCount;
  queued.requestId = `${Date.now().toString(36)}${Math.random().toString(36).slice(2, 8)}`;
  s.queue.push(queued);
  s.textChannelId = context.channelId || context.channel?.id || s.textChannelId;
  musicStore.recordRequest(gid, requester, queued);
  persistSession(gid);

  await next(gid);
  return queued;
}

async function play(context, query) {
  const result = await request(context, query);
  if (result.kind === 'select') throw new Error('Carian ini mempunyai beberapa pilihan. Gunakan request handler biasa.');
  return result.track;
}

function command(gid, name, value) {
  const s = state(gid);

  if (name === 'pause') {
    if (!s.current || isPaused(s)) return false;
    s.pausedAt = position(s);
    return s.player.pause();
  }

  if (name === 'resume') {
    if (!s.current || !isPaused(s)) return false;
    s.startedAt = Date.now() - s.pausedAt * 1000;
    return s.player.unpause();
  }

  if (name === 'toggle') {
    return command(gid, isPaused(s) ? 'resume' : 'pause');
  }

  if (name === 'skip') {
    if (!s.current) return false;
    persistSession(gid);
    return s.player.stop(true);
  }

  if (name === 'back') {
    if (!s.history.length) return false;
    const previous = s.history.pop();
    if (s.current) s.queue.unshift(s.current);
    s.queue.unshift(previous);
    s.skipHistory = true;
    persistSession(gid);
    return s.player.stop(true);
  }

  if (name === 'down' || name === 'up') {
    const nextVolume = s.volume + (name === 'up' ? 10 : -10);
    return command(gid, 'volume', nextVolume);
  }

  if (name === 'volume') {
    const amount = Number(value);
    if (!Number.isFinite(amount)) return false;
    s.volume = Math.max(10, Math.min(150, Math.round(amount)));
    s.resource?.volume?.setVolume(s.volume / 100);
    refresh(gid);
    persistSession(gid);
    return s.volume;
  }

  if (name === 'shuffle') {
    for (let index = s.queue.length - 1; index > 0; index--) {
      const random = Math.floor(Math.random() * (index + 1));
      [s.queue[index], s.queue[random]] = [s.queue[random], s.queue[index]];
    }
    refresh(gid);
    persistSession(gid);
    return s.queue.length;
  }

  if (name === 'autoplay') {
    s.autoplay = !s.autoplay;
    refresh(gid);
    persistSession(gid);
    return s.autoplay;
  }

  if (name === 'loop') {
    s.loop = !s.loop;
    refresh(gid);
    persistSession(gid);
    return s.loop;
  }

  if (name === 'stop') {
    cancelIdle(s);
    s.stopping = true;
    s.queue = [];
    s.history = [];
    s.loop = false;
    s.autoplay = false;
    s.skipHistory = false;
    s.playbackToken = null;
    s.player.stop(true);
    cleanupProcesses(s);

    const keepVoice = Boolean(musicSettings(gid).twentyFourSeven && s.connection);
    if (!keepVoice) {
      try { s.connection?.destroy(); } catch {}
      s.connection = null;
      s.voiceChannelId = null;
    }
    s.current = null;
    s.lastEnded = null;
    s.resource = null;
    s.requestCount = 0;

    if (s.panelTimer) clearInterval(s.panelTimer);
    s.panelTimer = null;

    const message = s.message;
    s.message = null;
    if (message) message.delete().catch(() => {});
    s.votes.clear();
    musicStore.clearSession(gid);
    s.stopping = false;
    return true;
  }

  return false;
}

function attach(gid, message) {
  const s = state(gid);
  const old = s.message;

  s.message = message;

  // Jangan kongsi/recycle player message lama. Setiap request/track
  // menggunakan message player baru dan panel sebelumnya dipadam.
  if (old && old.id !== message?.id) {
    old.delete().catch(() => {});
  }

  if (!s.panelTimer) {
    s.panelTimer = setInterval(() => refresh(gid), 5_000);
  }
  refresh(gid);
}


function requestOwnerAllowed(i, requesterId) {
  if (i.user.id === requesterId) return true;
  return Boolean(i.member?.permissions?.has?.(PermissionFlagsBits.ManageMessages));
}

function findRequestTrack(s, requestId) {
  if (s.current?.requestId === requestId) {
    return { track: s.current, current: true, index: -1 };
  }

  const index = s.queue.findIndex(track => track.requestId === requestId);
  if (index >= 0) return { track: s.queue[index], current: false, index };
  return null;
}

async function requestButton(i) {
  const match = /^music_req_(cancel|delete)_([^_]+)_(\d+)$/.exec(i.customId);
  if (!match) return false;

  const [, action, requestId, requesterId] = match;
  if (!requestOwnerAllowed(i, requesterId)) {
    await i.reply({
      content: '❌ Hanya orang yang request lagu ini atau moderator boleh guna butang ini.',
      flags: MessageFlags.Ephemeral
    });
    return true;
  }

  if (action === 'delete') {
    await i.deferUpdate().catch(() => {});
    await i.message.delete().catch(() => {});
    return true;
  }

  const s = state(i.guildId);
  const found = findRequestTrack(s, requestId);

  if (!found) {
    await i.reply({
      content: 'ℹ️ Lagu ini sudah tidak berada dalam queue atau sudah selesai dimainkan.',
      flags: MessageFlags.Ephemeral
    });
    return true;
  }

  if (found.current) {
    s.cancelCurrent = true;
    s.skipHistory = true;
    s.player.stop(true);
  } else {
    s.queue.splice(found.index, 1);
    persistSession(i.guildId);
    refresh(i.guildId);
  }

  await i.update(queueCard(found.track, i.guildId, {
    requestControls: true,
    status: 'cancelled'
  })).catch(async () => {
    await i.reply({
      content: '✅ Request lagu dibatalkan.',
      flags: MessageFlags.Ephemeral
    }).catch(() => {});
  });

  return true;
}


function token() {
  return `${Date.now().toString(36)}${Math.random().toString(36).slice(2, 7)}`;
}

function remember(data) {
  const id = token();
  pending.set(id, { ...data, expiresAt: Date.now() + 5 * 60_000 });
  const timer = setTimeout(() => pending.delete(id), 5 * 60_000);
  timer.unref?.();
  return id;
}

function selectPayload(title, description, tracks, userId, type, extra = {}) {
  const id = remember({ type, tracks, userId, ...extra });
  const menu = new StringSelectMenuBuilder()
    .setCustomId(`music_select_${id}`)
    .setPlaceholder(type === 'search' ? 'Pilih lagu yang betul' : type === 'history' ? 'Play Again • pilih lagu' : 'Main favourite • pilih lagu')
    .addOptions(tracks.slice(0, 25).map((track, index) => ({
      label: short(track.title, 95),
      description: short(`${track.author || 'Unknown'} • ${track.duration ? time(track.duration) : 'Unknown'} • ${track.source || 'Music'}`, 95),
      value: String(index)
    })));

  return {
    embeds: [new EmbedBuilder()
      .setColor(0x5865F2)
      .setTitle(title)
      .setDescription(description)
      .setFooter({ text: 'Pilihan tamat dalam 5 minit.' })],
    components: [new ActionRowBuilder().addComponents(menu)]
  };
}

async function request(context, query, options = {}) {
  assertRequestChannel(context);
  if (/^https?:\/\//i.test(query)) {
    const requester = (context.user || context.author).id;
    const gid = context.guildId || context.guild.id;

    // Resolve direct link dahulu. Kalau link rosak, player semasa tidak disentuh.
    const tracks = [await metadata(query, requester)];

    // Direct-link request mesti ikut cleanup yang sama seperti =p:
    // panel lama dipadam dahulu, kemudian caller akan bina satu panel baru.
    const s = state(gid);
    const oldPanel = s.message;
    s.message = null;
    if (oldPanel) await oldPanel.delete().catch(() => {});

    const queued = [];
    for (const track of tracks) queued.push(await enqueueTrack(context, track));
    return { kind: 'played', track: queued[0] };
  }

  const requester = (context.user || context.author).id;
  const gid = context.guildId || context.guild.id;
  const tracks = await searchCandidates(query, requester, 5);
  if (tracks.length === 1) return { kind: 'played', track: await enqueueTrack(context, tracks[0]) };

  return {
    kind: 'select',
    payload: selectPayload(
      '🔎 Music Search • Pilih Lagu',
      tracks.map((track, index) => `**${index + 1}.** ${short(track.title, 70)} — ${short(track.author, 45)}`).join('\n'),
      tracks,
      requester,
      'search',
      { gid, requestControls: Boolean(options.requestControls) }
    )
  };
}

function historyView(gid, userId) {
  const tracks = musicStore.history(gid).slice(-10).reverse();
  if (!tracks.length) {
    return { embeds: [new EmbedBuilder().setColor(0x5865F2).setTitle('🕘 Music History').setDescription('Belum ada history muzik.')] };
  }
  return selectPayload(
    '🕘 Music History',
    tracks.map((track, index) => `**${index + 1}.** [${short(track.title, 70)}](${track.url})${track.playedAt ? ` • <t:${Math.floor(track.playedAt / 1000)}:R>` : ''}`).join('\n'),
    tracks,
    userId,
    'history',
    { gid }
  );
}

function favoritesView(gid, userId) {
  const tracks = musicStore.favorites(userId).slice(0, 25);
  if (!tracks.length) {
    return { embeds: [new EmbedBuilder().setColor(0xED4245).setTitle('❤️ Favourite Music').setDescription('Belum ada lagu favourite. Tekan ❤️ pada player untuk menyimpan lagu.')] };
  }
  return selectPayload(
    '❤️ Favourite Music',
    tracks.slice(0, 10).map((track, index) => `**${index + 1}.** [${short(track.title, 70)}](${track.url}) — ${short(track.author, 40)}`).join('\n'),
    tracks,
    userId,
    'favorites',
    { gid }
  );
}

async function select(i) {
  const match = /^music_select_([^_]+)$/.exec(i.customId);
  if (!match) return false;
  const item = pending.get(match[1]);
  if (!item || item.expiresAt < Date.now()) {
    pending.delete(match[1]);
    await i.reply({ content: '❌ Pilihan ini sudah tamat. Jalankan command semula.', flags: MessageFlags.Ephemeral });
    return true;
  }
  if (i.user.id !== item.userId) {
    await i.reply({ content: '❌ Menu ini milik pengguna lain.', flags: MessageFlags.Ephemeral });
    return true;
  }

  const index = Number(i.values?.[0]);
  const track = item.tracks[index];
  if (!track) {
    await i.reply({ content: '❌ Lagu pilihan tidak dijumpai.', flags: MessageFlags.Ephemeral });
    return true;
  }

  pending.delete(match[1]);
  try {
    const queued = await enqueueTrack(i, track);
    await i.update(queueCard(queued, i.guildId, { requestControls: Boolean(item.requestControls) }));
    const panel = await i.followUp({ ...view(i.guildId), fetchReply: true });
    attach(i.guildId, panel);
  } catch (error) {
    await i.update({ content: `❌ ${error.message}`, embeds: [], components: [] }).catch(() => {});
  }
  return true;
}

function playlistTracks(gid) {
  const s = state(gid);
  return [s.current, ...s.queue].filter(Boolean);
}

function savePlaylist(gid, userId, name) {
  return musicStore.savePlaylist(gid, userId, name, playlistTracks(gid));
}

async function loadPlaylist(context, name) {
  assertRequestChannel(context);
  const gid = context.guildId || context.guild.id;
  const userId = (context.user || context.author).id;
  const saved = musicStore.getPlaylist(gid, userId, name);
  if (!saved) throw new Error('Playlist itu tidak dijumpai.');
  if (!context.member?.voice?.channel) throw new Error('Masuk voice channel dahulu.');

  const s = state(gid);
  join(context);
  cancelIdle(s);
  for (const item of saved.tracks) {
    const track = { ...item, requester: userId };
    track.queueNumber = ++s.requestCount;
    track.requestId = `${Date.now().toString(36)}${Math.random().toString(36).slice(2, 8)}`;
    s.queue.push(track);
    musicStore.recordRequest(gid, userId, track);
  }
  s.textChannelId = context.channelId || context.channel?.id || s.textChannelId;
  persistSession(gid);
  await next(gid);
  return { playlist: saved, count: saved.tracks.length };
}

function deletePlaylist(gid, userId, name) {
  return musicStore.deletePlaylist(gid, userId, name);
}

function playlistListView(gid, userId) {
  const lists = musicStore.listPlaylists(gid, userId);
  return {
    embeds: [new EmbedBuilder()
      .setColor(0x5865F2)
      .setTitle('💾 Playlist Tersimpan')
      .setDescription(lists.map((list, index) => `**${index + 1}. ${list.name}** — ${list.tracks.length} lagu`).join('\n') || 'Belum ada playlist tersimpan.')]
  };
}

function djSettings(gid) {
  return musicStore.settings(gid);
}

function canControl(member, gid) {
  const cfg = djSettings(gid);
  if (!cfg.djMode) return true;
  if (member?.permissions?.has?.(PermissionFlagsBits.ManageGuild) || member?.permissions?.has?.(PermissionFlagsBits.ManageMessages)) return true;
  return Boolean(cfg.djRoleId && member?.roles?.cache?.has?.(cfg.djRoleId));
}

function updateDj(gid, patch) {
  return musicStore.updateSettings(gid, patch);
}

function djStatusView(gid) {
  const cfg = djSettings(gid);
  return {
    embeds: [new EmbedBuilder()
      .setColor(0x5865F2)
      .setTitle('🎚️ DJ Settings')
      .addFields(
        { name: 'DJ Mode', value: cfg.djMode ? 'ON' : 'OFF', inline: true },
        { name: 'DJ Role', value: cfg.djRoleId ? `<@&${cfg.djRoleId}>` : 'Belum ditetapkan', inline: true },
        { name: 'Idle Disconnect', value: cfg.idleMinutes ? `${cfg.idleMinutes} minit` : 'OFF', inline: true },
        { name: 'Request Channel', value: cfg.requestChannelId ? `<#${cfg.requestChannelId}>` : 'Semua channel', inline: true },
        { name: '24/7 Voice', value: cfg.twentyFourSeven ? 'ON' : 'OFF', inline: true },
        { name: 'Vote Skip', value: cfg.voteSkip ? 'ON' : 'OFF', inline: true },
        { name: 'Filter', value: String(cfg.filter || 'off').toUpperCase(), inline: true },
        { name: 'Karaoke', value: cfg.karaokeMode || cfg.filter === 'karaoke' ? 'ON' : 'OFF', inline: true },
        { name: 'Skin', value: normalizeHexColor(cfg.playerColor || DEFAULT_PLAYER_COLOR), inline: true }
      )]
  };
}


function updateMusicSettings(gid, patch) {
  const cfg = musicStore.updateSettings(gid, patch);
  const s = states.get(gid);
  if (s) {
    if (cfg.twentyFourSeven) cancelIdle(s);
    else if (!s.current && !s.queue.length) scheduleIdle(gid, 'queue');
    refresh(gid);
  }
  return cfg;
}

function musicConfigView(gid) {
  const cfg = musicSettings(gid);
  return {
    embeds: [new EmbedBuilder()
      .setColor(0x5865F2)
      .setTitle('⚙️ Music Configuration')
      .addFields(
        { name: 'Request Channel', value: cfg.requestChannelId ? `<#${cfg.requestChannelId}>` : 'Semua channel', inline: true },
        { name: '24/7 Voice', value: cfg.twentyFourSeven ? '✅ ON' : '❌ OFF', inline: true },
        { name: 'Vote Skip', value: cfg.voteSkip ? '✅ ON' : '❌ OFF', inline: true },
        { name: 'Audio Filter', value: String(cfg.filter || 'off').toUpperCase(), inline: true },
        { name: 'Equalizer', value: equalizerText(gid), inline: false },
        { name: 'Karaoke Mode', value: cfg.karaokeMode || cfg.filter === 'karaoke' ? '🎤 ON' : 'OFF', inline: true },
        { name: 'Player Skin', value: normalizeHexColor(cfg.playerColor || DEFAULT_PLAYER_COLOR), inline: true },
        { name: 'Idle Disconnect', value: cfg.twentyFourSeven ? 'Diabaikan semasa 24/7 ON' : (cfg.idleMinutes ? `${cfg.idleMinutes} minit` : 'OFF'), inline: true },
        { name: 'Previous Session', value: musicStore.getSession(gid) ? 'Ada sesi boleh dipulihkan' : 'Tiada', inline: true }
      )]
  };
}

function requiresVoteSkip(member, gid) {
  return Boolean(musicSettings(gid).voteSkip && !privileged(member, gid));
}

function voteSkip(context) {
  const gid = context.guildId || context.guild?.id;
  const s = state(gid);
  const cfg = musicSettings(gid);
  if (!cfg.voteSkip) return { enabled: false, skipped: false, votes: 0, needed: 0 };
  if (!s.current) throw new Error('Tiada lagu sedang dimainkan.');
  const memberChannelId = context.member?.voice?.channelId || context.member?.voice?.channel?.id;
  if (!memberChannelId || memberChannelId !== s.voiceChannelId) throw new Error('Masuk voice channel yang sama dengan bot untuk vote skip.');
  const uid = (context.user || context.author).id;
  const voice = context.guild?.channels?.cache?.get(s.voiceChannelId);
  const humans = voice?.members?.filter(member => !member.user.bot).size || 1;
  const needed = Math.max(1, Math.ceil(humans * 0.5));
  s.votes.add(uid);
  const votes = s.votes.size;
  if (votes >= needed) {
    s.votes.clear();
    command(gid, 'skip');
    return { enabled: true, skipped: true, votes, needed };
  }
  refresh(gid);
  return { enabled: true, skipped: false, votes, needed };
}

function humanTime(seconds) {
  const total = Math.max(0, Math.round(Number(seconds || 0)));
  const hours = Math.floor(total / 3600);
  const mins = Math.floor((total % 3600) / 60);
  if (hours) return `${hours}j ${mins}m`;
  return `${mins}m`;
}

function userStatsView(gid, user) {
  const data = musicStore.userStats(gid, user.id);
  const server = musicStore.serverStats(gid);
  return {
    embeds: [new EmbedBuilder()
      .setColor(0x5865F2)
      .setTitle(`🎧 Music Stats • ${user.username || user.tag || user.id}`)
      .setThumbnail(user.displayAvatarURL?.() || null)
      .addFields(
        { name: 'Requests', value: String(data.requests || 0), inline: true },
        { name: 'Lagu dimainkan', value: String(data.played || 0), inline: true },
        { name: 'Listening Time', value: humanTime(data.seconds || 0), inline: true },
        { name: 'Top Track', value: data.topTrack ? `${short(data.topTrack[0], 80)} ×${data.topTrack[1]}` : 'Belum ada data' },
        { name: 'Top Artist', value: data.topArtist ? `${short(data.topArtist[0], 80)} ×${data.topArtist[1]}` : 'Belum ada data' },
        { name: 'Server Top Requester', value: server.topRequester ? `<@${server.topRequester[0]}> • ${server.topRequester[1].requests || 0} request` : 'Belum ada data' }
      )]
  };
}

function serverStatsView(gid) {
  const data = musicStore.serverStats(gid);
  const users = Object.entries(musicStore.read().guilds?.[gid]?.stats?.users || {});
  const totalRequests = users.reduce((sum, [, item]) => sum + Number(item.requests || 0), 0);
  const totalPlayed = users.reduce((sum, [, item]) => sum + Number(item.played || 0), 0);
  const totalSeconds = users.reduce((sum, [, item]) => sum + Number(item.seconds || 0), 0);
  return {
    embeds: [new EmbedBuilder()
      .setColor(0x57F287)
      .setTitle('📊 Server Music Stats')
      .addFields(
        { name: 'Total Requests', value: String(totalRequests), inline: true },
        { name: 'Lagu dimainkan', value: String(totalPlayed), inline: true },
        { name: 'Listening Time', value: humanTime(totalSeconds), inline: true },
        { name: 'Top Requester', value: data.topRequester ? `<@${data.topRequester[0]}> • ${data.topRequester[1].requests || 0} request` : 'Belum ada data' },
        { name: 'Top Track', value: data.topTrack ? `${short(data.topTrack[0], 90)} ×${data.topTrack[1]}` : 'Belum ada data' },
        { name: 'Top Artist', value: data.topArtist ? `${short(data.topArtist[0], 90)} ×${data.topArtist[1]}` : 'Belum ada data' }
      )]
  };
}

async function resumeSession(context) {
  const gid = context.guildId || context.guild?.id;
  const saved = musicStore.getSession(gid);
  if (!saved?.voiceChannelId || (!saved.current && !saved.queue?.length)) throw new Error('Tiada sesi muzik lama untuk dipulihkan.');
  const guild = context.guild;
  const voice = guild?.channels?.cache?.get(saved.voiceChannelId);
  if (!voice?.isVoiceBased?.()) throw new Error('Voice channel sesi lama sudah tidak wujud.');
  const memberChannelId = context.member?.voice?.channelId || context.member?.voice?.channel?.id;
  if (!privileged(context.member, gid) && memberChannelId !== saved.voiceChannelId) {
    throw new Error(`Masuk ${voice} dahulu untuk pulihkan sesi.`);
  }

  const s = state(gid);
  cancelIdle(s);
  cleanupProcesses(s);
  if (s.current) s.player.stop(true);
  if (!s.connection) {
    s.connection = joinVoiceChannel({ channelId: voice.id, guildId: gid, adapterCreator: guild.voiceAdapterCreator, selfDeaf: true });
  } else if (s.voiceChannelId !== voice.id) {
    s.connection.rejoin({ channelId: voice.id, selfDeaf: true });
  }
  s.voiceChannelId = voice.id;
  s.textChannelId = context.channelId || saved.textChannelId || s.textChannelId;
  s.connection.subscribe(s.player);
  s.current = null;
  s.queue = [saved.current, ...(saved.queue || [])].filter(Boolean).map(track => ({
    ...track,
    queueNumber: ++s.requestCount,
    requestId: `${Date.now().toString(36)}${Math.random().toString(36).slice(2, 8)}`
  }));
  s.volume = Math.max(10, Math.min(150, Number(saved.volume || 70)));
  s.loop = Boolean(saved.loop);
  s.autoplay = Boolean(saved.autoplay);
  await next(gid);
  persistSession(gid);
  return s;
}

async function offerResume(client) {
  for (const [gid, saved] of musicStore.sessions()) {
    const guild = client.guilds.cache.get(gid);
    const channel = guild?.channels?.cache?.get(saved.textChannelId);
    if (!guild || !channel?.isTextBased?.()) continue;
    const title = saved.current?.title || saved.queue?.[0]?.title || 'Previous session';

    // Mode 24/7 memang dimaksudkan untuk kembali sendiri selepas bot/PC restart.
    // Session biasa kekal meminta user tekan Resume supaya muzik tidak autoplay tanpa izin.
    if (musicSettings(gid).twentyFourSeven) {
      try {
        await resumeSession({
          guildId: gid,
          guild,
          channelId: saved.textChannelId,
          member: { voice: { channelId: saved.voiceChannelId } }
        });
        const panel = await channel.send({ ...view(gid), content: '♻️ **24/7 session dipulihkan selepas restart.**' });
        attach(gid, panel);
      } catch (error) {
        await channel.send(`❌ Gagal auto-restore 24/7 session: ${short(error.message || String(error), 250)}`).catch(() => {});
      }
      continue;
    }

    await channel.send({
      embeds: [new EmbedBuilder().setColor(0xFEE75C).setTitle('♻️ Previous Music Session').setDescription(`Bot restart ketika sesi muzik masih aktif.\nLagu terakhir: **${short(title, 100)}**\nTekan button untuk pulihkan queue.`)],
      components: [new ActionRowBuilder().addComponents(new ButtonBuilder().setCustomId('music_resume_session').setLabel('Resume Session').setEmoji('♻️').setStyle(ButtonStyle.Success))]
    }).catch(() => {});
  }
}

function cancelIdle(s) {
  if (s?.idleTimer) clearTimeout(s.idleTimer);
  if (s) s.idleTimer = null;
}

function scheduleIdle(gid, reason = 'queue') {
  const s = states.get(gid);
  if (!s?.connection) return;
  cancelIdle(s);
  if (musicSettings(gid).twentyFourSeven) return;
  const minutes = Number(djSettings(gid).idleMinutes ?? 5);
  if (!minutes) return;
  s.idleTimer = setTimeout(() => {
    s.idleTimer = null;
    if (reason === 'queue' && (s.current || s.queue.length)) return;
    if (reason === 'voice' && !s.voiceEmpty) return;
    command(gid, 'stop');
  }, minutes * 60_000);
  s.idleTimer.unref?.();
}

function voiceStateUpdate(oldState, newState) {
  const gid = newState.guild?.id || oldState.guild?.id;
  const s = states.get(gid);
  if (!s?.connection || !s.voiceChannelId) return;
  if (![oldState.channelId, newState.channelId].includes(s.voiceChannelId)) return;
  const channel = newState.guild?.channels?.cache?.get(s.voiceChannelId) || oldState.guild?.channels?.cache?.get(s.voiceChannelId);
  if (!channel?.members) return;
  const humans = channel.members.filter(member => !member.user.bot).size;
  s.voiceEmpty = humans === 0;
  if (s.voiceEmpty) scheduleIdle(gid, 'voice');
  else if (!s.current && !s.queue.length) scheduleIdle(gid, 'queue');
  else cancelIdle(s);
}

function stats() {
  let playing = 0;
  let connected = 0;
  for (const s of states.values()) {
    if (s.current) playing++;
    if (s.connection) connected++;
  }
  return { guilds: states.size, playing, connected };
}

function sameVoice(i, s) {
  const memberChannel = i.member?.voice?.channelId;
  return Boolean(memberChannel && (!s.voiceChannelId || memberChannel === s.voiceChannelId));
}

async function button(i) {
  if (i.customId.startsWith('music_req_')) {
    return requestButton(i);
  }

  if (i.customId === 'music_resume_session') {
    try {
      await i.deferUpdate();
      await resumeSession(i);
      const panel = await i.followUp({ ...view(i.guildId), fetchReply: true });
      attach(i.guildId, panel);
      await i.message.delete().catch(() => {});
    } catch (error) {
      await i.followUp({ content: `❌ ${error.message}`, flags: MessageFlags.Ephemeral }).catch(() => {});
    }
    return true;
  }

  const s = state(i.guildId);

  if (i.customId === 'music_favorite') {
    if (!s.current) {
      await i.reply({ content: '❌ Tiada lagu sedang dimainkan.', flags: MessageFlags.Ephemeral });
      return true;
    }
    const result = musicStore.toggleFavorite(i.user.id, s.current);
    await i.reply({
      content: result.added ? `❤️ **${short(s.current.title, 90)}** disimpan ke favourite.` : `💔 **${short(s.current.title, 90)}** dibuang dari favourite.`,
      flags: MessageFlags.Ephemeral
    });
    return true;
  }

  if (i.customId === 'music_history') {
    await i.reply({ ...historyView(i.guildId, i.user.id), flags: MessageFlags.Ephemeral });
    return true;
  }

  if (i.customId === 'music_playlist') {
    await i.reply({ ...queueView(i.guildId), flags: MessageFlags.Ephemeral });
    return true;
  }

  if (!sameVoice(i, s)) {
    await i.reply({
      content: '❌ Masuk voice channel yang sama dengan bot untuk kawal player.',
      flags: MessageFlags.Ephemeral
    });
    return true;
  }

  if (i.customId === 'music_skip' && requiresVoteSkip(i.member, i.guildId)) {
    try {
      const result = voteSkip(i);
      await i.reply({ content: result.skipped ? `✅ Vote cukup (${result.votes}/${result.needed}). Lagu dilangkau.` : `🗳️ Vote skip diterima (${result.votes}/${result.needed}).`, flags: MessageFlags.Ephemeral });
    } catch (error) {
      await i.reply({ content: `❌ ${error.message}`, flags: MessageFlags.Ephemeral });
    }
    return true;
  }

  if (!canControl(i.member, i.guildId)) {
    await i.reply({
      content: '❌ DJ Mode aktif. Hanya DJ role atau moderator boleh kawal playback.',
      flags: MessageFlags.Ephemeral
    });
    return true;
  }

  let action = null;
  if (i.customId === 'music_toggle') action = 'toggle';
  else if (i.customId === 'music_skip') action = 'skip';
  else if (i.customId === 'music_back') action = 'back';
  else if (i.customId === 'music_down') action = 'down';
  else if (i.customId === 'music_up') action = 'up';
  else if (i.customId === 'music_shuffle') action = 'shuffle';
  else if (i.customId === 'music_loop') action = 'loop';
  else if (i.customId === 'music_autoplay') action = 'autoplay';
  else if (i.customId === 'music_stop') {
    await i.deferUpdate();
    command(i.guildId, 'stop');
    return true;
  } else {
    return false;
  }

  command(i.guildId, action);
  await i.update(view(i.guildId)).catch(async () => {
    await refresh(i.guildId);
  });
  return true;
}

module.exports = {
  join,
  play,
  request,
  select,
  command,
  state,
  view,
  queueCard,
  queueView,
  historyView,
  favoritesView,
  savePlaylist,
  loadPlaylist,
  deletePlaylist,
  playlistListView,
  djSettings,
  updateDj,
  djStatusView,
  musicSettings,
  updateMusicSettings,
  musicConfigView,
  setEqualizer,
  equalizerSettings,
  equalizerText,
  setPlayerColor,
  setKaraokeMode,
  requiresVoteSkip,
  voteSkip,
  userStatsView,
  serverStatsView,
  resumeSession,
  offerResume,
  canControl,
  voiceStateUpdate,
  stats,
  attach,
  button,
  refresh
};
