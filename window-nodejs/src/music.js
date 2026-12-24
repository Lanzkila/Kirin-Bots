const { spawn } = require('node:child_process');
const { randomUUID } = require('node:crypto');
const {
  EmbedBuilder,
  AttachmentBuilder,
  ActionRowBuilder,
  ButtonBuilder,
  ButtonStyle,
  MessageFlags,
  PermissionFlagsBits,
  escapeMarkdown,
  StringSelectMenuBuilder,
  ModalBuilder, LabelBuilder, TextInputBuilder, TextInputStyle
} = require('discord.js');
const {
  joinVoiceChannel,
  createAudioPlayer,
  createAudioResource,
  AudioPlayerStatus,
  VoiceConnectionStatus,
  entersState,
  StreamType,
  NoSubscriberBehavior
} = require('@discordjs/voice');
const prefixManager = require('./prefix');
const musicStore = require('./music-store');
const { isPlaylistUrl, playlistTracksFromMetadata } = require('./music-playlist');
const errorLog = require('./error-log');
const { panelPayload, panelKey, idleMenuPayload, queuePayload, queueTrackToken, queueReceiptPayload, playlistLibraryPayload, playlistDetailsPayload, playlistDeleteConfirmPayload } = require('./music-panel');
const { lookupLyrics, lyricsPages, splitPages, parseLyricsSearchQuery, prefetchLyrics } = require('./music-lyrics');
const { translateLyrics, romanizeLyrics, TARGET_LANGUAGES } = require('./music-lyrics-localization');
const { relocateLyricsPanel } = require('./music-lyrics-panel');
const {
  DEFAULT_PLAYER_COLOR,
  RGB_COLORS,
  normalizeHexColor,
  resolvePlayerColor,
  resolveQueueColor
} = require('./music-colors');

const states = new Map();
let presenceListener = null;

function notifyPresence() {
  if (typeof presenceListener !== 'function') return;
  try {
    Promise.resolve(presenceListener()).catch(error => {
      console.error('[Presence] Runtime update:', error.message || error);
    });
  } catch (error) {
    console.error('[Presence] Runtime update:', error.message || error);
  }
}

function setPresenceListener(listener) {
  presenceListener = typeof listener === 'function' ? listener : null;
  notifyPresence();
}

function presenceSnapshot() {
  const active = [...states.values()];
  if (active.some(state => state.reconnecting)) {
    return { state: 'reconnecting' };
  }

  const newest = list => list.sort((a, b) => Number(b.startedAt || 0) - Number(a.startedAt || 0))[0] || null;
  const playing = newest(active.filter(state =>
    state.current && state.player?.state?.status === AudioPlayerStatus.Playing
  ));
  if (playing) return { state: 'playing', title: playing.current.title || '' };

  const paused = newest(active.filter(state =>
    state.current && (state.pauseOnReady
      || state.player?.state?.status === AudioPlayerStatus.Paused
      || state.player?.state?.status === AudioPlayerStatus.AutoPaused)
  ));
  if (paused) return { state: 'paused', title: paused.current.title || '' };

  const buffering = newest(active.filter(state =>
    state.current && (state.advancing || state.player?.state?.status === AudioPlayerStatus.Buffering)
  ));
  if (buffering) return { state: 'buffering', title: buffering.current.title || '' };

  return { state: 'idle' };
}
const pending = new Map();
const lyricsPanels = new Map();
const playlistPanelSessions = new Map();
const downloadProcessTrees = new WeakSet();
const ffmpeg = () => process.env.FFMPEG_PATH || 'ffmpeg';
const ytdlp = () => process.env.YTDLP_PATH || 'yt-dlp';


const AUDIO_FILTERS = {
  off: null,
  bass: 'bass=g=8:f=110:w=0.6',
  nightcore: 'asetrate=48000*1.15,aresample=48000,atempo=0.869565',
  vaporwave: 'asetrate=48000*0.85,aresample=48000,atempo=1.17647',
  karaoke: 'pan=stereo|c0=c0-c1|c1=c1-c0'
};

const SESSION_CHECKPOINT_MS = 30_000;
const EQ_PRESETS = {
  flat: { bass: 0, mid: 0, treble: 0 },
  bass: { bass: 6, mid: 0, treble: -1 },
  vocal: { bass: -2, mid: 5, treble: 1 },
  bright: { bass: -1, mid: 1, treble: 5 },
  vshape: { bass: 5, mid: -2, treble: 5 }
};


function playerSkin(gid) {
  const cfg = musicSettings(gid);
  return cfg.playerColorMode === 'rgb' ? 'RGB' : normalizeHexColor(cfg.playerColor || DEFAULT_PLAYER_COLOR);
}

function playerColor(gid) {
  return resolvePlayerColor(musicSettings(gid), state(gid).accentIndex);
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
  if (!String(value || '').trim() || /^(rgb|default)$/i.test(String(value).trim())) {
    updateMusicSettings(gid, { playerColor: DEFAULT_PLAYER_COLOR, playerColorMode: 'rgb' });
    return 'RGB';
  }
  const hex = normalizeHexColor(value);
  updateMusicSettings(gid, { playerColor: hex, playerColorMode: 'static' });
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

function sessionSnapshot(s, current = s.current) {
  const voiceChannelId = s.voiceChannelId || s.lastVoiceChannelId;
  if (!voiceChannelId || (!current && !s.queue.length)) return null;
  return {
    version: 2,
    voiceChannelId,
    textChannelId: s.textChannelId || s.message?.channelId || null,
    current: musicStore.cleanTrack(current),
    queue: s.queue.map(musicStore.cleanTrack).filter(Boolean),
    position: current === s.current ? position(s) : 0,
    paused: current === s.current && (s.pauseOnReady || isPaused(s)),
    volume: s.volume,
    loop: s.loop,
    autoplay: s.autoplay,
    savedAt: Date.now()
  };
}

function persistSession(gid) {
  const s = states.get(gid);
  if (!s) return;
  const saved = sessionSnapshot(s);
  if (saved) musicStore.saveSession(gid, saved);
  else if (musicStore.getSession(gid)) musicStore.clearSession(gid);
}

function checkpointSession(s) {
  try { persistSession(s.gid); }
  catch (error) { console.error('Music session checkpoint:', error.message || error); }
}

function cancelSessionCheckpoint(s) {
  if (s.sessionTimer) clearTimeout(s.sessionTimer);
  s.sessionTimer = null;
}

function scheduleSessionCheckpoint(s) {
  cancelSessionCheckpoint(s);
  if (!s.current || s.stopped || isPaused(s)) return;
  // Simpan ke cakera sahaja; jangan edit mesej Discord untuk posisi/RGB.
  s.sessionTimer = setTimeout(() => {
    s.sessionTimer = null;
    if (!s.current || s.stopped) return;
    checkpointSession(s);
    scheduleSessionCheckpoint(s);
  }, SESSION_CHECKPOINT_MS);
  s.sessionTimer.unref?.();
}

function checkpointSessions() {
  for (const s of states.values()) {
    cancelSessionCheckpoint(s);
    if (s.current || s.queue.length) checkpointSession(s);
  }
}

function getResumeSession(gid) {
  const saved = musicStore.getLastSession(gid);
  if (!saved?.voiceChannelId) return null;
  saved.queue = Array.isArray(saved.queue) ? saved.queue : [];
  return saved.current?.url || saved.queue.some(track => track?.url) ? saved : null;
}

function resumePosition(saved) {
  const duration = Number(saved.current?.duration);
  const at = Number(saved.position);
  // LIVE dan sesi lama tanpa posisi bermula semula; lagu yang selesai juga dari awal.
  if (!Number.isFinite(duration) || duration <= 0 || !Number.isFinite(at) || at < 0 || at >= duration - 1) return 0;
  return Math.floor(at);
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
    lastVoiceChannelId: null,
    hadVoiceConnection: false,
    reconnecting: false,
    voiceRecovery: null,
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
    panelKey: null,
    panelMessageId: null,
    refreshTask: null,
    refreshRequested: false,
    stopped: false,
    replayTrack: null,
    panelTimer: null,
    sessionTimer: null,
    resumeAttempt: null,
    pendingResumeAt: 0,
    pendingResumePaused: false,
    playbackOffset: 0,
    pauseOnReady: false,
    accentKey: null,
    accentIndex: Math.floor(Math.random() * RGB_COLORS.length),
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
    cancelSessionCheckpoint(s);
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
    notifyPresence();
  });

  for (const status of [AudioPlayerStatus.Buffering, AudioPlayerStatus.Playing, AudioPlayerStatus.Paused, AudioPlayerStatus.AutoPaused]) {
    player.on(status, () => {
      if (status === AudioPlayerStatus.Playing && s.pauseOnReady) {
        s.pauseOnReady = false;
        s.player.pause();
        return;
      }
      checkpointSession(s);
      scheduleSessionCheckpoint(s);
      refresh(gid);
      notifyPresence();
    });
  }

  player.on('error', error => {
    console.error('Music player:', error.message || error);
    sendPlaybackError(gid, 'Discord Audio Player', error).catch(() => {});
    cleanupProcesses(s);
    s.skipHistory = true;
    s.resource = null;
    s.player.stop(true);
    notifyPresence();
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
    // Seek menggunakan FFmpeg di bawah yt-dlp. Hentikan anak proses itu juga.
    if (downloadProcessTrees.has(proc) && Number.isInteger(proc.pid) && proc.pid > 0
        && proc.exitCode == null && proc.signalCode == null) {
      try {
        if (process.platform === 'win32') {
          const killer = spawn('taskkill', ['/PID', String(proc.pid), '/T', '/F'], { windowsHide: true, stdio: 'ignore' });
          killer.on('error', () => { try { proc.kill(); } catch {} });
          killer.on('close', code => { if (code) { try { proc.kill(); } catch {} } });
        } else {
          process.kill(-proc.pid, 'SIGTERM');
        }
        continue;
      } catch {}
    }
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


const PLAYLIST_METADATA_TIMEOUT_MS = 90_000;
const PLAYLIST_METADATA_MAX_BYTES = 32 * 1024 * 1024;

function rawPlaylistMetadata(source) {
  return new Promise((resolve, reject) => {
    let settled = false;
    let output = '';
    let stderr = '';
    let outputBytes = 0;
    let proc;

    const finishReject = error => {
      if (settled) return;
      settled = true;
      clearTimeout(timeout);
      reject(error instanceof Error ? error : new Error(String(error)));
    };

    const timeout = setTimeout(() => {
      finishReject(new Error('Masa membaca playlist tamat. Cuba pautan playlist yang lebih kecil atau cuba lagi.'));
      try { proc?.kill(); } catch {}
    }, PLAYLIST_METADATA_TIMEOUT_MS);
    timeout.unref?.();

    try {
      proc = spawn(
        ytdlp(),
        [
          '--js-runtimes', 'node',
          '--dump-single-json',
          '--flat-playlist',
          '--yes-playlist',
          '--ignore-errors',
          '--no-warnings',
          source
        ],
        { windowsHide: true }
      );
    } catch (error) {
      finishReject(new Error('yt-dlp tidak dapat dijalankan: ' + error.message));
      return;
    }

    proc.stdout?.on('data', data => {
      if (settled) return;
      const chunk = Buffer.isBuffer(data) ? data : Buffer.from(String(data));
      outputBytes += chunk.length;
      if (outputBytes > PLAYLIST_METADATA_MAX_BYTES) {
        finishReject(new Error('Data playlist terlalu besar untuk diproses dengan selamat.'));
        try { proc.kill(); } catch {}
        return;
      }
      output += chunk.toString('utf8');
    });

    proc.stderr?.on('data', data => {
      if (settled || stderr.length >= 8_192) return;
      stderr += String(data).slice(0, 8_192 - stderr.length);
    });

    proc.on('error', error => {
      finishReject(new Error('yt-dlp tidak dapat dijalankan: ' + error.message));
    });

    proc.on('close', code => {
      if (settled) return;
      if (code !== 0) {
        finishReject(new Error(stderr.trim() || 'yt-dlp gagal membaca playlist (kod ' + code + ').'));
        return;
      }

      try {
        const result = JSON.parse(output);
        if (!Array.isArray(result.entries)) {
          finishReject(new Error('Pautan itu tidak mengandungi playlist YouTube yang boleh dibaca.'));
          return;
        }
        settled = true;
        clearTimeout(timeout);
        resolve(result);
      } catch (error) {
        finishReject(new Error('Metadata playlist tidak sah: ' + error.message));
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
  if (s.resource && Number.isFinite(playbackMs)) return Math.max(0, Math.min(s.current.duration || Infinity, s.playbackOffset + Math.floor(playbackMs / 1000)));

  if (isPaused(s)) return s.pausedAt;
  if (panelPhase(s) !== 'playing') return s.pausedAt || 0;
  return Math.max(0, Math.floor((Date.now() - s.startedAt) / 1000));
}

function panelPhase(s) {
  if (s.stopped) return 'stopped';
  if (s.reconnecting && s.connection) return 'reconnecting';
  if (!s.current) return 'empty';
  if (!s.connection) return 'disconnected';
  if (s.connection.state?.status !== VoiceConnectionStatus.Ready
    || !s.resource || [AudioPlayerStatus.Buffering, AudioPlayerStatus.Idle].includes(s.player.state.status)) return 'loading';
  return isPaused(s) ? 'paused' : 'playing';
}

function playerPanelPayload(gid, s = state(gid)) {
  const skin = playerSkin(gid);
  const payload = panelPayload(s, {
    phase: panelPhase(s), color: skin === 'RGB' ? 0x5865F2 : playerColor(gid),
    voteSkip: Boolean(musicSettings(gid).voteSkip),
    twentyFourSeven: Boolean(musicSettings(gid).twentyFourSeven),
    resumeAvailable: !s.current && !s.queue.length && Boolean(getResumeSession(gid))
  });
  if (skin === 'RGB') {
    const key = panelKey(payload.components);
    if (s.accentKey !== key) {
      if (s.accentKey !== null) s.accentIndex = (s.accentIndex + 1) % RGB_COLORS.length;
      s.accentKey = key;
    }
    payload.components[0].accent_color = RGB_COLORS[s.accentIndex];
  }
  return payload;
}

function activePlayerColor(gid, cancelled = false) {
  const cfg = gid ? musicSettings(gid) : {};
  if (cancelled) return resolveQueueColor(cfg, 0, true);
  if (!gid) return resolveQueueColor(cfg, 0);

  const s = state(gid);
  // Resolve the next panel accent for the current player state before coloring queue embeds.
  // This keeps queue receipts and the visible player on the same RGB/HEX accent.
  playerPanelPayload(gid, s);
  return resolveQueueColor(cfg, s.accentIndex);
}

function view(gid) {
  return playerPanelPayload(gid);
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
  const playlist = options.playlist || null;
  const cancelled = options.status === 'cancelled';
  const playing = s?.current === track;
  const controls = !playlist && options.requestControls
    ? requestButtons(track, cancelled)
    : [];

  return queueReceiptPayload(track, {
    status: cancelled ? 'cancelled' : playing ? 'playing' : 'queued',
    position: positionInQueue,
    playlist,
    color: activePlayerColor(gid, cancelled),
    controls
  });
}

const QUEUE_PAGE_SIZE = 10;

function queueView(gid, requestedPage = 0) {
  const s = state(gid);
  return queuePayload(s, {
    page: requestedPage,
    pageSize: QUEUE_PAGE_SIZE,
    color: activePlayerColor(gid),
    historyCount: s.history.length
  });
}

async function queuePageButton(i) {
  const match = /^music_queue_(?:page|refresh):(\d+)$/.exec(i.customId);
  if (!match) return false;

  if (i.message?.author?.id !== i.client.user.id) {
    await i.reply({ content: 'Panel queue ini bukan milik bot.', flags: MessageFlags.Ephemeral });
    return true;
  }

  await i.update({ content: null, embeds: [], ...queueView(i.guildId, Number(match[1])) });
  return true;
}

async function queueTitleButton(i) {
  const match = /^music_queue_title:(\d+):([a-z0-9]+)$/.exec(i.customId);
  if (!match) return false;

  if (i.message?.author?.id !== i.client.user.id) {
    await i.reply({ content: 'Panel queue ini bukan milik bot.', flags: MessageFlags.Ephemeral });
    return true;
  }

  const index = Number(match[1]);
  const s = state(i.guildId);
  const track = Number.isSafeInteger(index) && index >= 0 ? s.queue[index] : null;
  if (!track || queueTrackToken(track, index) !== index + ':' + match[2]) {
    await i.reply({
      content: 'Lagu dalam queue sudah berubah. Muat semula panel queue dan cuba lagi.',
      flags: MessageFlags.Ephemeral
    });
    return true;
  }

  const fullTitle = String(track.title || 'Tidak diketahui').replace(/\s+/g, ' ').trim();
  const titleEmbed = new EmbedBuilder()
    .setColor(0x5865F2)
    .setTitle('Tajuk penuh')
    .setDescription(escapeMarkdown(fullTitle.slice(0, 1800)));
  await i.reply({
    embeds: [titleEmbed],
    flags: MessageFlags.Ephemeral,
    allowedMentions: { parse: [] }
  });
  return true;
}

function short(value, max) {
  const text = String(value || 'Unknown').replace(/\s+/g, ' ').trim();
  return text.length > max ? `${text.slice(0, max - 1)}…` : text;
}

async function refresh(gid) {
  const s = state(gid);
  s.refreshRequested = true;
  if (s.refreshTask) return s.refreshTask;
  s.refreshTask = (async () => {
    while (s.refreshRequested) {
      s.refreshRequested = false;
      const message = s.message;
      if (!message) break;
      const payload = view(gid);
      const key = panelKey(payload.components);
      if (s.panelMessageId === message.id && s.panelKey === key) continue;
      try {
        // Clearing legacy fields is required when upgrading an old embed to V2.
        const legacy = !message.flags?.has?.(MessageFlags.IsComponentsV2);
        await message.edit(legacy ? { content: null, embeds: [], ...payload } : payload);
        if (s.message === message) {
          s.panelMessageId = message.id;
          s.panelKey = key;
        }
      } catch (error) {
        if (error.code === 10008 && s.message === message) s.message = null;
        else console.error('Music panel:', error.message || error);
      }
    }
  })().finally(() => {
    s.refreshTask = null;
    if (s.refreshRequested) refresh(gid);
  });
  return s.refreshTask;
}

async function freshPanel(gid) {
  const s = state(gid);
  await refresh(gid);
  return s.message;
}

async function retirePanel(gid, ended) {
  const s = state(gid);

  if (s.panelTimer) clearInterval(s.panelTimer);
  s.panelTimer = null;
  s.requestCount = 0;
  scheduleIdle(gid, 'queue');
  if (ended) {
    const saved = sessionSnapshot(s, ended);
    if (saved) musicStore.saveLastSession(gid, saved);
  }
  persistSession(gid);

  // One empty-state update; no stale song and no countdown/timer edits.
  await refresh(gid);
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
  cancelSessionCheckpoint(s);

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
    updateFollowingLyrics(gid, track);
    if (s.queue[0]) prefetchLyrics(s.queue[0]).catch(() => {});
    notifyPresence();
    s.lastEnded = null;
    s.playbackOffset = resumePosition({ current: track, position: s.pendingResumeAt });
    s.pendingResumeAt = 0;
    s.pauseOnReady = s.pendingResumePaused;
    s.pendingResumePaused = false;
    s.startedAt = Date.now() - s.playbackOffset * 1000;
    s.pausedAt = s.playbackOffset;
    s.votes.clear();

    const token = Symbol('playback');
    s.playbackToken = token;

    let yd;
    let ff;
    try {
      const ydArgs = ['--js-runtimes', 'node', '-f', 'bestaudio/best', '--no-playlist', '--no-progress'];
      if (s.playbackOffset > 0) {
        ydArgs.push('--download-sections', `*${s.playbackOffset}-inf`);
        if (process.env.FFMPEG_PATH) ydArgs.push('--ffmpeg-location', process.env.FFMPEG_PATH);
      }
      ydArgs.push('-o', '-', track.url);
      yd = spawn(
        ytdlp(),
        ydArgs,
        { windowsHide: true, stdio: ['ignore', 'pipe', 'pipe'], detached: s.playbackOffset > 0 && process.platform !== 'win32' }
      );
      if (s.playbackOffset > 0) downloadProcessTrees.add(yd);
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

    // Track changes refresh the existing panel once; never redraw a clock.
    if (s.message) await freshPanel(gid);
  } finally {
    s.advancing = false;
    notifyPresence();
  }
}

function watchConnection(s, connection) {
  if (s.watchedConnection === connection) return;
  s.watchedConnection = connection;
  s.hadVoiceConnection = connection.state.status === VoiceConnectionStatus.Ready;
  s.reconnecting = false;
  connection.on('stateChange', (_old, nextState) => {
    if (s.connection !== connection) return;
    if (nextState.status === VoiceConnectionStatus.Destroyed) {
      s.connection = null;
      s.reconnecting = false;
    } else if (s.stopping || s.stopped) return;
    else if (nextState.status === VoiceConnectionStatus.Ready) {
      s.hadVoiceConnection = true;
      s.reconnecting = false;
    } else {
      s.reconnecting = s.hadVoiceConnection;
      if (nextState.status === VoiceConnectionStatus.Disconnected) {
        recoverVoice(s, connection, nextState.closeCode);
      }
    }
    refresh(s.gid);
    notifyPresence();
  });
  connection.on('error', error => console.error('Music voice:', error.message || error));
}

function recoverVoice(s, connection, closeCode) {
  if (s.voiceRecovery?.connection === connection) return;
  const recovery = { connection };
  s.voiceRecovery = recovery;
  recovery.task = (async () => {
    try {
      // 4014 can mean a kick/move. Wait for Discord instead of forcing a rejoin.
      if (closeCode === 4014) {
        await entersState(connection, VoiceConnectionStatus.Connecting, 5000);
        await entersState(connection, VoiceConnectionStatus.Ready, 15000);
        return;
      }
      for (let attempt = 0; attempt < 2; attempt++) {
        if (s.connection !== connection || s.stopping || s.stopped) return;
        if (connection.state.status === VoiceConnectionStatus.Disconnected) connection.rejoin();
        try {
          await entersState(connection, VoiceConnectionStatus.Ready, 15000);
          return;
        } catch {
          if (attempt === 0 && s.connection === connection && !s.stopped) connection.rejoin();
        }
      }
    } catch (error) {
      console.error('Music reconnect:', error.message || error);
    }
    if (s.connection === connection && !s.stopped) {
      try { connection.destroy(); } catch {}
      s.connection = null;
      s.reconnecting = false;
      refresh(s.gid);
      notifyPresence();
    }
  })().finally(() => {
    if (s.voiceRecovery === recovery) s.voiceRecovery = null;
    notifyPresence();
  });
}

function join(context) {
  const voice = context.member?.voice?.channel;
  if (!voice) throw new Error('Masuk voice channel dahulu.');

  const gid = context.guildId || context.guild.id;
  const s = state(gid);
  if (s.resumeAttempt) throw new Error('Sesi terakhir sedang dipulihkan. Tunggu sebentar.');
  cancelIdle(s);
  s.stopped = false;
  s.voiceChannelId = voice.id;
  s.lastVoiceChannelId = voice.id;

  if (!s.connection) {
    s.connection = joinVoiceChannel({
      channelId: voice.id,
      guildId: gid,
      adapterCreator: context.guild.voiceAdapterCreator,
      selfDeaf: true
    });
  } else if (s.connection.joinConfig?.channelId !== voice.id) {
    s.connection.rejoin({ channelId: voice.id, selfDeaf: true });
  }

  watchConnection(s, s.connection);
  s.textChannelId = context.channelId || context.channel?.id || s.textChannelId;
  s.connection.subscribe(s.player);
  refresh(gid);
  notifyPresence();
  if (!s.current && !s.queue.length) scheduleIdle(gid, 'queue');
  return voice;
}

async function enqueueTracks(context, tracks) {
  assertRequestChannel(context);
  const voice = context.member?.voice?.channel;
  if (!voice) throw new Error('Masuk voice channel dahulu.');

  const validTracks = Array.isArray(tracks) ? tracks.filter(track => track?.url) : [];
  if (!validTracks.length) throw new Error('Tiada lagu yang sah untuk dimasukkan ke queue.');

  const gid = context.guildId || context.guild.id;
  const s = state(gid);
  join(context);
  cancelIdle(s);

  const requester = (context.user || context.author).id;
  const queued = validTracks.map(track => ({
    ...track,
    requester,
    queueNumber: ++s.requestCount,
    requestId: Date.now().toString(36) + Math.random().toString(36).slice(2, 8)
  }));

  s.queue.push(...queued);
  s.textChannelId = context.channelId || context.channel?.id || s.textChannelId;
  musicStore.recordRequests(gid, requester, queued);
  persistSession(gid);

  await next(gid);
  return queued;
}

async function enqueueTrack(context, track) {
  return (await enqueueTracks(context, [track]))[0];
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
    if (s.current || s.queue.length) checkpointSession(s);
    s.resumeAttempt = null;
    s.pendingResumeAt = 0;
    s.pendingResumePaused = false;
    s.pauseOnReady = false;
    cancelSessionCheckpoint(s);
    cancelIdle(s);
    s.replayTrack = s.current || s.lastEnded || s.history.at(-1) || s.replayTrack;
    s.lastVoiceChannelId = s.voiceChannelId || s.lastVoiceChannelId;
    s.stopped = true;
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

    s.reconnecting = false;
    s.votes.clear();
    musicStore.clearSession(gid);
    s.stopping = false;
    refresh(gid);
    notifyPresence();
    return true;
  }

  return false;
}

function attach(gid, message) {
  const s = state(gid);
  const old = s.message;

  s.message = message;
  s.panelMessageId = message?.id || null;
  s.panelKey = message?.flags?.has?.(MessageFlags.IsComponentsV2)
    ? panelKey((message.components || []).map(component => component.toJSON?.() || component)) : null;

  // Callers can replace the panel for a new request; track advances reuse it.
  // Only the newest attached panel can control the current session.
  if (old && old.id !== message?.id) {
    old.delete().catch(() => {});
    // Keep active lyrics directly below the newly attached player card.
    relocateActiveLyricsPanels(gid, message);
  }

  // Player tidak lagi diedit secara berkala untuk progress masa.
  // Satu track = satu paparan player; refresh hanya berlaku bila ada aksi
  // pengguna/settings yang memang perlu mengubah controls atau maklumat.
  if (s.panelTimer) {
    clearInterval(s.panelTimer);
    s.panelTimer = null;
  }
  // A song may have become ready while Discord was sending the first panel.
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

  await i.update({
    content: null,
    embeds: [],
    ...queueCard(found.track, i.guildId, {
      requestControls: true,
      status: 'cancelled'
    })
  }).catch(async () => {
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
  const requester = (context.user || context.author).id;

  if (/^https?:\/\//i.test(query)) {
    if (isPlaylistUrl(query)) {
      const playlistMetadata = await rawPlaylistMetadata(query);
      const tracks = playlistTracksFromMetadata(playlistMetadata, requester);
      if (!tracks.length) {
        throw new Error('Playlist ini tiada lagu yang boleh dimainkan atau semua entry tidak tersedia.');
      }

      const queued = await enqueueTracks(context, tracks);
      return {
        kind: 'played',
        track: queued[0],
        playlist: {
          title: playlistMetadata.title || playlistMetadata.playlist_title || 'YouTube Music Playlist',
          url: playlistMetadata.webpage_url || query,
          thumbnail: playlistMetadata.thumbnail || null,
          count: queued.length
        }
      };
    }

    // Single-song links retain the existing single-track metadata path.
    const track = await metadata(query, requester);
    return { kind: 'played', track: await enqueueTrack(context, track) };
  }

  const gid = context.guildId || context.guild.id;
  const tracks = await searchCandidates(query, requester, 5);
  if (tracks.length === 1) return { kind: 'played', track: await enqueueTrack(context, tracks[0]) };

  return {
    kind: 'select',
    payload: selectPayload(
      '🔎 Music Search • Pilih Lagu',
      tracks.map((track, index) => '**' + (index + 1) + '.** ' + short(track.title, 70) + ' — ' + short(track.author, 45)).join('\n'),
      tracks,
      requester,
      'search',
      { gid, requestControls: Boolean(options.requestControls), reusePanel: Boolean(options.reusePanel) }
    )
  };
}

function historyView(gid, userId, options = {}) {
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
    { gid, reusePanel: Boolean(options.reusePanel) }
  );
}

function favoritesView(gid, userId, options = {}) {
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
    { gid, reusePanel: Boolean(options.reusePanel) }
  );
}

async function select(i) {
  if (String(i.customId || '').startsWith('music_lyrics_translate_')) {
    return lyricsTranslateSelect(i);
  }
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
    await i.update({ content: null, embeds: [], ...queueCard(queued, i.guildId, { requestControls: Boolean(item.requestControls) }) });
    if (item.reusePanel && state(i.guildId).message) {
      await refresh(i.guildId);
      return true;
    }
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
  const queued = saved.tracks.filter(item => item?.url).map(item => ({
    ...item,
    requester: userId,
    queueNumber: ++s.requestCount,
    requestId: Date.now().toString(36) + Math.random().toString(36).slice(2, 8)
  }));
  s.queue.push(...queued);
  musicStore.recordRequests(gid, userId, queued);
  s.textChannelId = context.channelId || context.channel?.id || s.textChannelId;
  persistSession(gid);

  await next(gid);
  return { playlist: saved, count: saved.tracks.length };
}

async function playPlaylist(context, name) {
  assertRequestChannel(context);
  const gid = context.guildId || context.guild?.id;
  const userId = (context.user || context.author).id;
  const saved = musicStore.getPlaylist(gid, userId, name);
  if (!saved) throw new Error('Playlist itu tidak dijumpai.');
  const voice = context.member?.voice?.channel;
  if (!voice) throw new Error('Masuk voice channel dahulu.');

  const s = state(gid);
  if (s.connection && !sameVoice(context, s)) {
    throw new Error('Masuk voice channel yang sama dengan bot untuk memainkan playlist.');
  }

  const valid = saved.tracks.filter(track => track?.url);
  if (!valid.length) throw new Error('Playlist ini tiada lagu yang boleh dimainkan.');
  join(context);
  cancelIdle(s);

  const queued = valid.map(item => ({
    ...item,
    requester: userId,
    queueNumber: ++s.requestCount,
    requestId: Date.now().toString(36) + Math.random().toString(36).slice(2, 8)
  }));
  s.queue = queued;
  s.textChannelId = context.channelId || context.channel?.id || s.textChannelId;
  musicStore.recordRequests(gid, userId, queued);
  persistSession(gid);

  if (s.current) {
    s.cancelCurrent = true;
    s.skipHistory = true;
    s.player.stop(true);
  } else {
    s.stopped = false;
    await next(gid);
  }
  return { playlist: saved, count: queued.length };
}

function deletePlaylist(gid, userId, name) {
  return musicStore.deletePlaylist(gid, userId, name);
}

function renamePlaylist(gid, userId, oldName, newName) {
  return musicStore.renamePlaylist(gid, userId, oldName, newName);
}

const PLAYLIST_PANEL_SESSION_MS = 15 * 60_000;
const PLAYLIST_LIBRARY_PAGE_SIZE = 4;
const PLAYLIST_DETAILS_PAGE_SIZE = 5;

function createPlaylistPanelSession(data) {
  const token = randomUUID().replaceAll('-', '').slice(0, 16);
  const entry = {
    ...data,
    expiresAt: Date.now() + PLAYLIST_PANEL_SESSION_MS,
    timer: null
  };
  entry.timer = setTimeout(() => {
    if (playlistPanelSessions.get(token) === entry) playlistPanelSessions.delete(token);
  }, PLAYLIST_PANEL_SESSION_MS);
  entry.timer.unref?.();
  playlistPanelSessions.set(token, entry);

  while (playlistPanelSessions.size > 500) {
    const oldest = playlistPanelSessions.keys().next().value;
    const removed = playlistPanelSessions.get(oldest);
    if (removed?.timer) clearTimeout(removed.timer);
    playlistPanelSessions.delete(oldest);
  }
  return token;
}

function getPlaylistPanelSession(i, token, requireSourceMessage = true) {
  const entry = playlistPanelSessions.get(token);
  if (!entry || entry.expiresAt <= Date.now()) {
    if (entry?.timer) clearTimeout(entry.timer);
    playlistPanelSessions.delete(token);
    return null;
  }
  if (entry.guildId !== i.guildId || entry.userId !== i.user?.id
      || (requireSourceMessage && i.message?.author?.id !== i.client?.user?.id)) return null;
  return entry;
}

function playlistListView(gid, userId, requestedPage = 0, notice = null) {
  const lists = musicStore.listPlaylists(gid, userId);
  const totalTracks = lists.reduce((sum, list) => sum + (Array.isArray(list.tracks) ? list.tracks.length : 0), 0);
  const totalPages = Math.max(1, Math.ceil(lists.length / PLAYLIST_LIBRARY_PAGE_SIZE));
  const page = Math.max(0, Math.min(totalPages - 1,
    Number.isFinite(Number(requestedPage)) ? Math.floor(Number(requestedPage)) : 0));
  const visible = lists.slice(page * PLAYLIST_LIBRARY_PAGE_SIZE, (page + 1) * PLAYLIST_LIBRARY_PAGE_SIZE);
  const entries = visible.map(list => {
    const token = createPlaylistPanelSession({
      guildId: gid, userId, screen: 'library', page, playlistName: list.name
    });
    return {
      ...list,
      openId: 'music_playlist:open:' + token,
      loadId: 'music_playlist:load:' + token
    };
  });
  const token = createPlaylistPanelSession({ guildId: gid, userId, screen: 'library', page });
  return playlistLibraryPayload(entries, {
    page,
    pageSize: PLAYLIST_LIBRARY_PAGE_SIZE,
    totalPlaylists: lists.length,
    totalTracks,
    color: playerColor(gid),
    previousId: 'music_playlist:page:' + token + ':' + Math.max(0, page - 1),
    nextId: 'music_playlist:page:' + token + ':' + Math.min(totalPages - 1, page + 1),
    createId: 'music_playlist:create:' + token,
    notice
  });
}

function playlistDetailsView(gid, userId, name, requestedPage = 0, libraryPage = 0) {
  const saved = musicStore.getPlaylist(gid, userId, name);
  if (!saved) throw new Error('Playlist itu tidak dijumpai.');
  const totalPages = Math.max(1, Math.ceil(saved.tracks.length / PLAYLIST_DETAILS_PAGE_SIZE));
  const page = Math.max(0, Math.min(totalPages - 1,
    Number.isFinite(Number(requestedPage)) ? Math.floor(Number(requestedPage)) : 0));
  const token = createPlaylistPanelSession({
    guildId: gid, userId, screen: 'details', page, libraryPage, playlistName: saved.name
  });
  return playlistDetailsPayload(saved, {
    page,
    pageSize: PLAYLIST_DETAILS_PAGE_SIZE,
    color: playerColor(gid),
    playId: 'music_playlist:play:' + token,
    queueId: 'music_playlist:queue:' + token,
    renameId: 'music_playlist:rename:' + token,
    deleteId: 'music_playlist:delete:' + token,
    previousId: 'music_playlist:page:' + token + ':' + Math.max(0, page - 1),
    backId: 'music_playlist:back:' + token,
    nextId: 'music_playlist:page:' + token + ':' + Math.min(totalPages - 1, page + 1)
  });
}

function playlistDeleteConfirmView(gid, userId, name, page = 0, libraryPage = 0) {
  const token = createPlaylistPanelSession({
    guildId: gid, userId, screen: 'confirm', page, libraryPage, playlistName: name
  });
  return playlistDeleteConfirmPayload(name, {
    confirmId: 'music_playlist:confirm-delete:' + token,
    cancelId: 'music_playlist:cancel-delete:' + token,
    color: 0xED4245
  });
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
        { name: 'Skin', value: playerSkin(gid), inline: true }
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
        { name: 'Player Skin', value: playerSkin(gid), inline: true },
        { name: 'Idle Disconnect', value: cfg.twentyFourSeven ? 'Diabaikan semasa 24/7 ON' : (cfg.idleMinutes ? `${cfg.idleMinutes} minit` : 'OFF'), inline: true },
        { name: 'Previous Session', value: getResumeSession(gid) ? 'Menu → Resume sesi terakhir' : 'Tiada', inline: true }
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

async function resumeSession(context, { automatic = false } = {}) {
  const gid = context.guildId || context.guild?.id;
  const s = state(gid);
  if (s.current || s.queue.length || s.advancing || s.resumeAttempt) {
    throw new Error('Sesi muzik sedang aktif. Hentikan sesi semasa sebelum pulihkan sesi terakhir.');
  }
  if (!automatic) {
    assertRequestChannel(context);
    if (!canControl(context.member, gid)) throw new Error('DJ Mode aktif. Hanya DJ role atau moderator boleh pulihkan sesi.');
  }
  const saved = getResumeSession(gid);
  if (!saved) throw new Error('Tiada sesi muzik lama untuk dipulihkan.');
  const guild = context.guild;
  const voice = guild?.channels?.cache?.get(saved.voiceChannelId);
  if (!voice?.isVoiceBased?.()) throw new Error('Voice channel sesi lama sudah tidak wujud.');
  const memberChannelId = context.member?.voice?.channelId || context.member?.voice?.channel?.id;
  if (!privileged(context.member, gid) && memberChannelId !== saved.voiceChannelId) {
    throw new Error(`Masuk ${voice} dahulu untuk pulihkan sesi.`);
  }
  const permissions = guild.members?.me && voice.permissionsFor?.(guild.members.me);
  if (permissions && (!permissions.has(PermissionFlagsBits.Connect) || !permissions.has(PermissionFlagsBits.Speak))) {
    throw new Error('Bot perlukan permission Connect dan Speak dalam voice channel sesi terakhir.');
  }
  const validTrack = track => track?.url && /^https?:\/\//i.test(track.url);
  const tracks = [saved.current, ...(saved.queue || [])].filter(validTrack).map(musicStore.cleanTrack);
  if (!tracks.length) throw new Error('Tiada pautan lagu yang sah dalam sesi terakhir.');

  const attempt = {};
  s.resumeAttempt = attempt;
  const previousVoiceId = s.voiceChannelId;
  let createdConnection = null;
  try {
    cancelIdle(s);
    cancelSessionCheckpoint(s);
    if (!s.connection) {
      createdConnection = joinVoiceChannel({ channelId: voice.id, guildId: gid, adapterCreator: guild.voiceAdapterCreator, selfDeaf: true });
      s.connection = createdConnection;
    } else if (s.connection.joinConfig?.channelId !== voice.id) {
      s.connection.rejoin({ channelId: voice.id, selfDeaf: true });
    }
    watchConnection(s, s.connection);
    // Jangan mulakan downloader sebelum sambungan voice benar-benar tersedia.
    await entersState(s.connection, VoiceConnectionStatus.Ready, 20_000);
    if (s.resumeAttempt !== attempt) throw new Error('Pemulihan sesi dibatalkan.');
    s.stopped = false;
    s.voiceChannelId = voice.id;
    s.lastVoiceChannelId = voice.id;
    s.textChannelId = context.channelId || saved.textChannelId || s.textChannelId;
    s.connection.subscribe(s.player);
    cleanupProcesses(s);
    s.lastEnded = null;
    s.requestCount = 0;
    s.queue = tracks.map(track => ({
      ...track,
      queueNumber: ++s.requestCount,
      requestId: `${Date.now().toString(36)}${Math.random().toString(36).slice(2, 8)}`
    }));
    const volume = Number(saved.volume);
    s.volume = Number.isFinite(volume) ? Math.max(10, Math.min(150, volume)) : 70;
    s.loop = Boolean(saved.loop);
    s.autoplay = Boolean(saved.autoplay);
    s.pendingResumeAt = validTrack(saved.current) ? resumePosition(saved) : 0;
    // Auto-restore 24/7 menghormati Pause lama; klik Resume bermaksud mahu main.
    s.pendingResumePaused = automatic && Boolean(saved.paused);
    await next(gid);
    persistSession(gid);
    return s;
  } catch (error) {
    if (s.resumeAttempt === attempt && !s.current) {
      if (createdConnection && s.connection === createdConnection) {
        try { createdConnection.destroy(); } catch {}
        s.connection = null;
      }
      s.voiceChannelId = previousVoiceId;
      if (s.connection) scheduleIdle(gid, 'queue');
    }
    throw error;
  } finally {
    if (s.resumeAttempt === attempt) s.resumeAttempt = null;
  }
}

async function offerResume(client) {
  for (const [gid, saved] of musicStore.sessions()) {
    const guild = client.guilds.cache.get(gid);
    const channel = guild?.channels?.cache?.get(saved.textChannelId);
    if (!guild || !channel?.isTextBased?.()) continue;
    // Mode 24/7 memang dimaksudkan untuk kembali sendiri selepas bot/PC restart.
    // Session biasa kekal meminta user tekan Resume supaya muzik tidak autoplay tanpa izin.
    if (musicSettings(gid).twentyFourSeven) {
      try {
        await resumeSession({
          guildId: gid,
          guild,
          channelId: saved.textChannelId,
          member: { voice: { channelId: saved.voiceChannelId } }
        }, { automatic: true });
        const panel = await channel.send(view(gid));
        attach(gid, panel);
      } catch (error) {
        await channel.send(`❌ Gagal auto-restore 24/7 session: ${short(error.message || String(error), 250)}`).catch(() => {});
      }
      continue;
    }

    // Player baharu yang sama digunakan untuk tawaran resume selepas restart.
    const panel = await channel.send(view(gid)).catch(() => null);
    if (panel) attach(gid, panel);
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
  if (newState.id && newState.id === newState.client?.user?.id) {
    s.lastVoiceChannelId = newState.channelId || s.voiceChannelId;
    if (!newState.channelId) {
      const connection = s.connection;
      s.connection = null;
      s.voiceChannelId = null;
      s.reconnecting = false;
      try { connection.destroy(); } catch {}
    } else s.voiceChannelId = newState.channelId;
    refresh(gid);
    if (!s.connection) return;
  }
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

function detailsView(gid) {
  const s = state(gid);
  const track = s.current;
  const cfg = musicSettings(gid);
  if (!track) {
    const saved = getResumeSession(gid);
    const last = s.lastEnded || s.replayTrack || saved?.current || saved?.queue?.[0];
    const voiceId = s.voiceChannelId || s.lastVoiceChannelId;
    const connected = Boolean(s.connection);
    const embed = new EmbedBuilder().setColor(playerColor(gid)).setTitle('ℹ️ Sesi Muzik')
      .setDescription(s.stopped ? 'Sesi muzik sudah tamat.' : 'Queue kosong • Menunggu lagu')
      .addFields(
        { name: 'Voice channel', value: voiceId ? `<#${voiceId}>` : 'Belum ditetapkan', inline: true },
        { name: 'Sambungan', value: !connected ? 'Terputus' : s.reconnecting ? 'Menyambung semula' : 'Bersambung', inline: true },
        { name: 'Volume', value: `${s.volume}%`, inline: true },
        { name: 'Mod 24/7', value: cfg.twentyFourSeven ? 'ON' : 'OFF', inline: true },
        { name: 'Idle disconnect', value: cfg.twentyFourSeven ? 'Tidak digunakan semasa 24/7 ON' : djSettings(gid).idleMinutes ? `${djSettings(gid).idleMinutes} minit selepas idle` : 'OFF', inline: true },
        { name: 'Autoplay', value: s.autoplay ? 'ON' : 'OFF', inline: true }
      );
    if (last) embed.addFields({ name: 'Lagu terakhir', value: short(last.title, 250) });
    if (saved) embed.addFields({ name: 'Resume sesi terakhir', value: `${time(resumePosition(saved))} • ${saved.queue?.length || 0} lagu dalam queue\nBuka Menu → Resume sesi terakhir.` });
    return { embeds: [embed] };
  }
  const embed = new EmbedBuilder().setColor(playerColor(gid))
    .setTitle(short(track.title, 256))
    .addFields(
      { name: 'Artis', value: short(track.author, 100), inline: true },
      { name: 'Album', value: short(track.album || 'Tidak diketahui', 100), inline: true },
      { name: 'Tempoh lagu', value: track.duration ? time(track.duration) : 'LIVE / Tidak diketahui', inline: true },
      { name: 'Sumber', value: short(track.source, 80), inline: true },
      { name: 'Kualiti', value: track.bitrate ? `~${track.bitrate} kbps` : 'Auto / bestaudio', inline: true },
      { name: 'Volume', value: `${s.volume}%`, inline: true },
      { name: 'Filter', value: String(cfg.filter || 'off').toUpperCase(), inline: true },
      { name: 'Equalizer', value: equalizerText(gid) },
      { name: 'Karaoke', value: cfg.karaokeMode || cfg.filter === 'karaoke' ? 'ON' : 'OFF', inline: true },
      { name: 'Voice mode', value: cfg.twentyFourSeven ? '24/7' : 'Idle disconnect', inline: true }
    );
  return { embeds: [embed] };
}

function createLyricsSession(gid, userId, track, record, plainPages, options = {}) {
  const now = Date.now();
  for (const [key, session] of lyricsPanels) {
    if (session.expiresAt <= now) lyricsPanels.delete(key);
  }
  while (lyricsPanels.size >= 100) {
    const oldest = lyricsPanels.keys().next().value;
    if (!oldest) break;
    lyricsPanels.delete(oldest);
  }

  const token = randomUUID().replaceAll('-', '').slice(0, 20);
  const session = {
    token,
    guildId: String(gid),
    userId: String(userId),
    track,
    record,
    plainPages,
    translatedPages: null,
    romanizedPages: null,
    displayMode: 'original',
    targetLanguage: 'ms',
    viewNote: '',
    notice: null,
    page: 0,
    followEnabled: Boolean(options.followEnabled),
    followSequence: 0,
    interaction: null,
    interactionReplyReplaced: false,
    panelMessage: null,
    translating: false,
    expiresAt: now + 15 * 60 * 1000
  };
  lyricsPanels.set(token, session);
  return session;
}

function activeLyricsPages(session) {
  if (session.displayMode === 'translated' && session.translatedPages?.length) {
    return session.translatedPages;
  }
  if (session.displayMode === 'romanized' && session.romanizedPages?.length) {
    return session.romanizedPages;
  }
  return session.plainPages || [];
}

function lyricsViewLabel(session) {
  if (session.displayMode === 'translated') {
    return 'Translation: ' + (TARGET_LANGUAGES[session.targetLanguage] || session.targetLanguage);
  }
  if (session.displayMode === 'romanized') return 'Romanized';
  return 'Original';
}

function lyricsPanelPayload(gid, session) {
  const pages = activeLyricsPages(session);
  const pageCount = Math.max(1, pages.length);
  const providerName = session.record?.providerName || 'Kirin Lyrics';
  const artist = String(session.record?.artist || '').trim();
  const album = String(session.record?.album || '').trim();
  const description = session.notice || pages[session.page] || 'Lirik tidak tersedia.';
  const embed = new EmbedBuilder()
    .setColor(activePlayerColor(gid))
    .setTitle('🎤 Lyrics • ' + short(session.record?.title || session.track?.title || 'Unknown', 180))
    .setDescription(String(description).slice(0, 3900))
    .setFooter({
      text: 'Page ' + (session.page + 1) + '/' + pageCount +
        ' • ' + providerName + ' • ' + lyricsViewLabel(session) +
        ' • Follow ' + (session.followEnabled ? 'ON' : 'OFF')
    });
  if (session.record?.sourceUrl) embed.setURL(session.record.sourceUrl);
  if (artist) embed.setAuthor({ name: short(artist, 240) });
  if (album) embed.addFields({ name: 'Album', value: short(album, 240), inline: true });
  if (session.viewNote) embed.addFields({ name: 'Nota', value: short(session.viewNote, 700) });

  const navigation = new ActionRowBuilder().addComponents(
    new ButtonBuilder()
      .setCustomId('music_lyrics_prev_' + session.token)
      .setLabel('Previous')
      .setEmoji('◀️')
      .setStyle(ButtonStyle.Secondary)
      .setDisabled(!pages.length || session.page <= 0),
    new ButtonBuilder()
      .setCustomId('music_lyrics_next_' + session.token)
      .setLabel('Next')
      .setEmoji('▶️')
      .setStyle(ButtonStyle.Secondary)
      .setDisabled(!pages.length || session.page >= pages.length - 1),
    new ButtonBuilder()
      .setCustomId('music_lyrics_romanize_' + session.token)
      .setLabel(session.displayMode === 'romanized' ? 'Restore' : 'Romanize')
      .setEmoji('🔤')
      .setStyle(ButtonStyle.Secondary)
      .setDisabled(!session.plainPages.length),
    new ButtonBuilder()
      .setCustomId('music_lyrics_download_' + session.token)
      .setLabel('Download')
      .setEmoji('📥')
      .setStyle(ButtonStyle.Secondary)
      .setDisabled(!pages.length),
    new ButtonBuilder()
      .setCustomId('music_lyrics_refresh_' + session.token)
      .setLabel('Refresh')
      .setEmoji('🔄')
      .setStyle(ButtonStyle.Secondary)
  );

  const translationMenu = new StringSelectMenuBuilder()
    .setCustomId('music_lyrics_translate_' + session.token)
    .setPlaceholder(session.displayMode === 'translated'
      ? 'Translated: ' + (TARGET_LANGUAGES[session.targetLanguage] || 'Choose language')
      : 'Translate lyrics to…')
    .setMinValues(1)
    .setMaxValues(1)
    .setDisabled(!session.plainPages.length)
    .addOptions([
      {
        label: 'Bahasa Melayu',
        description: 'Hantar lirik ke MyMemory; teks boleh disimpan mengikut terma servis',
        value: 'ms',
        default: session.targetLanguage === 'ms'
      },
      {
        label: 'English',
        description: 'Sends lyrics to MyMemory; submitted text may be retained under its terms',
        value: 'en',
        default: session.targetLanguage === 'en'
      }
    ]);

  const actions = new ActionRowBuilder();
  if (session.displayMode !== 'original') {
    actions.addComponents(
      new ButtonBuilder()
        .setCustomId('music_lyrics_original_' + session.token)
        .setLabel('Original Lyrics')
        .setEmoji('↩️')
        .setStyle(ButtonStyle.Primary)
    );
  }
  actions.addComponents(
    new ButtonBuilder()
      .setCustomId('music_lyrics_follow_' + session.token)
      .setLabel(session.followEnabled ? 'Auto Follow: ON' : 'Auto Follow: OFF')
      .setEmoji('🔁')
      .setStyle(session.followEnabled ? ButtonStyle.Success : ButtonStyle.Secondary)
  );

  return {
    embeds: [embed],
    components: [
      navigation,
      new ActionRowBuilder().addComponents(translationMenu),
      actions
    ],
    allowedMentions: { parse: [] }
  };
}

function relocateActiveLyricsPanels(gid, anchorMessage) {
  const anchorChannel = anchorMessage?.channel;
  const anchorChannelId = String(anchorMessage?.channelId || anchorChannel?.id || '');
  if (!anchorChannel) return;

  for (const session of [...lyricsPanels.values()]) {
    if (session.guildId !== String(gid) ||
        session.expiresAt <= Date.now() ||
        !session.panelMessage) {
      continue;
    }

    const previousMessage = session.panelMessage;
    // showLyrics() stores an interaction only for its private ephemeral reply.
    const isEphemeral = Boolean(session.interaction);
    if (isEphemeral) {
      const interactionChannelId = String(session.interaction?.channelId || '');
      // An ephemeral reply cannot be moved to a different channel.
      if (interactionChannelId && anchorChannelId &&
          interactionChannelId !== anchorChannelId) {
        continue;
      }
      if (typeof session.interaction?.followUp !== 'function') continue;
    } else if (typeof anchorChannel.send !== 'function') {
      continue;
    }

    void relocateLyricsPanel({
      session,
      previousMessage,
      createReplacement: () => {
        const payload = lyricsPanelPayload(gid, session);
        if (isEphemeral) {
          // Keep slash-command lyrics private when creating the replacement.
          return session.interaction.followUp({
            ...payload,
            flags: MessageFlags.Ephemeral,
            fetchReply: true
          });
        }
        return anchorChannel.send(payload);
      },
      isCurrent: () =>
        lyricsPanels.get(session.token) === session &&
        session.expiresAt > Date.now() &&
        state(gid).message?.id === anchorMessage.id
    }).then(async moved => {
      if (!moved) return;
      if (isEphemeral) session.interactionReplyReplaced = true;
      // Reflect any page/translation changes made while Discord created the replacement.
      await editLyricsSession(session);
    }).catch(error => {
      console.error('Lyrics panel relocation:', error.message || error);
    });
  }
}

async function editLyricsSession(session) {
  if (!session || lyricsPanels.get(session.token) !== session) return false;
  const payload = lyricsPanelPayload(session.guildId, session);

  // Edit the currently displayed message first. After an ephemeral panel is
  // relocated, the original interaction reply is intentionally no longer used.
  if (session.panelMessage?.edit) {
    try {
      session.panelMessage = await session.panelMessage.edit(payload);
      return true;
    } catch {
      // Fall back to the original deferred reply only before it is replaced.
    }
  }

  if (!session.interactionReplyReplaced && session.interaction?.editReply) {
    try {
      session.panelMessage = await session.interaction.editReply(payload);
      return true;
    } catch {
      // Remove stale sessions instead of retrying an inaccessible message forever.
    }
  }

  lyricsPanels.delete(session.token);
  return false;
}

function sameLyricsTrack(left, right) {
  if (!left || !right) return false;
  const leftUrl = String(left.url || '').trim();
  const rightUrl = String(right.url || '').trim();
  if (leftUrl && rightUrl) return leftUrl === rightUrl;

  const normalize = value => String(value || '')
    .normalize('NFKC')
    .toLocaleLowerCase('en')
    .replace(/[^\p{L}\p{N}]+/gu, ' ')
    .trim();
  return normalize(left.title) === normalize(right.title) &&
    normalize(left.author) === normalize(right.author);
}

function updateFollowingLyrics(gid, track) {
  if (!track) return;

  for (const session of lyricsPanels.values()) {
    if (session.guildId !== String(gid) || !session.followEnabled ||
        session.expiresAt <= Date.now() || sameLyricsTrack(session.track, track)) {
      continue;
    }

    const revision = session.followSequence + 1;
    session.followSequence = revision;
    session.track = track;
    session.record = {
      title: String(track.title || 'Unknown'),
      artist: String(track.author || ''),
      album: String(track.album || ''),
      providerName: 'Kirin Lyrics'
    };
    session.plainPages = [];
    session.translatedPages = null;
    session.romanizedPages = null;
    session.displayMode = 'original';
    session.viewNote = '';
    session.notice = 'Mencari lirik untuk lagu baharu…';
    session.page = 0;
    session.translating = false;
    session.expiresAt = Date.now() + 15 * 60 * 1000;
    void editLyricsSession(session);

    void (async () => {
      try {
        const result = await lyricsResult(track);
        if (lyricsPanels.get(session.token) !== session ||
            session.followSequence !== revision || !session.followEnabled) return;

        session.record = result.record;
        session.plainPages = result.plainPages;
        session.notice = null;
      } catch (error) {
        if (lyricsPanels.get(session.token) !== session ||
            session.followSequence !== revision || !session.followEnabled) return;

        session.record = {
          title: String(track.title || 'Unknown'),
          artist: String(track.author || ''),
          album: String(track.album || ''),
          providerName: 'Kirin Lyrics'
        };
        session.plainPages = [];
        session.notice = 'Lirik untuk lagu ini tidak dijumpai.' +
          (error?.message ? '\n' + String(error.message).slice(0, 220) : '');
      }

      session.page = 0;
      session.expiresAt = Date.now() + 15 * 60 * 1000;
      await editLyricsSession(session);
    })();
  }
}

async function lyricsResult(track, options = {}) {
  const result = await lookupLyrics(track, options);
  if (!result.record) throw new Error(result.reason || 'Lirik tidak dijumpai.');
  if (result.record.instrumental) throw new Error('Lagu ini ditandakan sebagai instrumental; tiada lirik tersedia.');
  const plainPages = lyricsPages(result.record);
  if (!plainPages.length) {
    throw new Error('Rekod lagu dijumpai, tetapi teks lirik belum tersedia.');
  }
  return { record: result.record, plainPages };
}

async function showLyrics(i, queryValue = null) {
  const s = state(i.guildId);
  const query = String(queryValue ?? i.options?.getString?.('query') ?? '').trim();
  let track = s.current;

  if (query) {
    try {
      track = parseLyricsSearchQuery(query);
    } catch (error) {
      await i.reply({
        content: '❌ ' + error.message,
        flags: MessageFlags.Ephemeral,
        allowedMentions: { parse: [] }
      });
      return true;
    }
  } else if (!track) {
    await i.reply({
      content: 'Tiada lagu sedang dimainkan. Gunakan /lyrics query:Tajuk Lagu - Nama Artis untuk carian manual.',
      flags: MessageFlags.Ephemeral
    });
    return true;
  }

  await i.deferReply({ flags: MessageFlags.Ephemeral });
  try {
    const result = await lyricsResult(track);
    const session = createLyricsSession(
      i.guildId, i.user.id, track, result.record, result.plainPages,
      { followEnabled: !query }
    );
    session.interaction = i;
    session.panelMessage = await i.editReply(lyricsPanelPayload(i.guildId, session));
  } catch (error) {
    await i.editReply({
      content: '❌ ' + (error.message || 'Lirik gagal dimuatkan.'),
      embeds: [], components: [], allowedMentions: { parse: [] }
    });
  }
  return true;
}

async function sendLyrics(message, queryValue = '') {
  const s = state(message.guildId);
  const query = String(queryValue || '').trim();
  let track = s.current;

  if (query) {
    try {
      track = parseLyricsSearchQuery(query);
    } catch (error) {
      await message.reply('❌ ' + error.message);
      return true;
    }
  } else if (!track) {
    await message.reply('Tiada lagu sedang dimainkan. Gunakan ~lyrics Tajuk Lagu - Nama Artis untuk carian manual.');
    return true;
  }

  await message.channel.sendTyping().catch(() => {});
  try {
    const result = await lyricsResult(track);
    const session = createLyricsSession(
      message.guildId, message.author.id, track, result.record, result.plainPages,
      { followEnabled: !query }
    );
    session.panelMessage = await message.reply(lyricsPanelPayload(message.guildId, session));
  } catch (error) {
    await message.reply('❌ ' + (error.message || 'Lirik gagal dimuatkan.'));
  }
  return true;
}

function lyricsDownloadName(session) {
  const name = [session.record?.title || session.track?.title, session.record?.artist || session.track?.author]
    .filter(Boolean)
    .join(' - ')
    .normalize('NFKC')
    .replace(/[^\p{L}\p{N}._-]+/gu, '_')
    .replace(/^[-_.]+|[-_.]+$/g, '')
    .slice(0, 90);
  return (name || 'Kirin-Lyrics') + '.txt';
}

function lyricsDownloadContent(session) {
  const pages = activeLyricsPages(session);
  const view = lyricsViewLabel(session);
  return [
    String(session.record?.title || session.track?.title || 'Unknown'),
    String(session.record?.artist || session.track?.author || ''),
    session.record?.album ? 'Album: ' + session.record.album : '',
    'View: ' + view,
    'Provider: ' + String(session.record?.providerName || 'Kirin Lyrics'),
    '',
    pages.join('\n')
  ].filter((line, index) => line !== '' || index === 5).join('\n').trim() + '\n';
}

async function lyricsPageButton(i) {
  const match = /^music_lyrics_(prev|next|refresh|romanize|download|original|follow)_([a-f0-9]{20})$/i.exec(i.customId);
  if (!match) return false;

  const session = lyricsPanels.get(match[2]);
  if (!session || session.expiresAt <= Date.now()) {
    lyricsPanels.delete(match[2]);
    await i.reply({
      content: 'Panel lirik ini sudah tamat. Jalankan /lyrics semula.',
      flags: MessageFlags.Ephemeral
    });
    return true;
  }
  if (session.guildId !== String(i.guildId) || session.userId !== String(i.user.id)) {
    await i.reply({
      content: 'Panel lirik ini dibuka oleh pengguna lain.',
      flags: MessageFlags.Ephemeral
    });
    return true;
  }

  const action = match[1];
  if (action === 'download') {
    const pages = activeLyricsPages(session);
    if (!pages.length) {
      await i.reply({ content: 'Tiada lirik untuk dimuat turun.', flags: MessageFlags.Ephemeral });
      return true;
    }

    const content = lyricsDownloadContent(session);
    const buffer = Buffer.from(content, 'utf8');
    if (buffer.length > 256 * 1024) {
      await i.reply({
        content: 'Fail lirik melebihi had muat turun 256 KiB.',
        flags: MessageFlags.Ephemeral
      });
      return true;
    }

    await i.reply({
      content: 'Lirik dimuat turun dalam format teks.',
      files: [new AttachmentBuilder(buffer, { name: lyricsDownloadName(session) })],
      flags: MessageFlags.Ephemeral,
      allowedMentions: { parse: [] }
    });
    return true;
  }

  if (action === 'romanize') {
    if (session.displayMode === 'romanized') {
      session.displayMode = 'original';
      session.viewNote = '';
      session.page = 0;
      await i.update(lyricsPanelPayload(i.guildId, session));
      return true;
    }

    try {
      const result = romanizeLyrics(session.plainPages.join('\n'));
      session.romanizedPages = splitPages(result.text);
      session.displayMode = 'romanized';
      session.viewNote = [result.languages.join(' • '), result.note].filter(Boolean).join(' — ');
      session.page = 0;
      session.expiresAt = Date.now() + 15 * 60 * 1000;
      await i.update(lyricsPanelPayload(i.guildId, session));
    } catch (error) {
      await i.reply({
        content: '❌ ' + (error.message || 'Romanization tidak tersedia.'),
        flags: MessageFlags.Ephemeral,
        allowedMentions: { parse: [] }
      });
    }
    return true;
  }

  if (action === 'original') {
    session.displayMode = 'original';
    session.viewNote = '';
    session.page = 0;
    session.expiresAt = Date.now() + 15 * 60 * 1000;
    await i.update(lyricsPanelPayload(i.guildId, session));
    return true;
  }

  if (action === 'follow') {
    session.followEnabled = !session.followEnabled;
    if (!session.followEnabled) session.followSequence += 1;
    session.expiresAt = Date.now() + 15 * 60 * 1000;
    await i.update(lyricsPanelPayload(i.guildId, session));

    const current = state(session.guildId).current;
    if (session.followEnabled && current && !sameLyricsTrack(session.track, current)) {
      updateFollowingLyrics(session.guildId, current);
    }
    return true;
  }

  if (action === 'refresh') {
    await i.deferUpdate();
    const revision = session.followSequence;
    try {
      const result = await lyricsResult(session.track, { useCache: false });
      if (lyricsPanels.get(session.token) !== session || session.followSequence !== revision) return true;

      session.record = result.record;
      session.plainPages = result.plainPages;
      session.translatedPages = null;
      session.romanizedPages = null;
      session.displayMode = 'original';
      session.viewNote = '';
      session.notice = null;
      session.page = 0;
      session.expiresAt = Date.now() + 15 * 60 * 1000;
      await i.editReply(lyricsPanelPayload(i.guildId, session));
    } catch (error) {
      await i.followUp({
        content: '❌ Refresh lirik gagal: ' + (error.message || 'ralat tidak diketahui'),
        flags: MessageFlags.Ephemeral,
        allowedMentions: { parse: [] }
      }).catch(() => {});
    }
    return true;
  }

  const pages = activeLyricsPages(session);
  session.page = Math.max(
    0,
    Math.min(pages.length - 1, session.page + (action === 'next' ? 1 : -1))
  );
  session.expiresAt = Date.now() + 15 * 60 * 1000;
  await i.update(lyricsPanelPayload(i.guildId, session));
  return true;
}

async function lyricsTranslateSelect(i) {
  const match = /^music_lyrics_translate_([a-f0-9]{20})$/i.exec(i.customId);
  if (!match) return false;

  const session = lyricsPanels.get(match[1]);
  if (!session || session.expiresAt <= Date.now()) {
    lyricsPanels.delete(match[1]);
    await i.reply({
      content: 'Panel lirik ini sudah tamat. Jalankan /lyrics semula.',
      flags: MessageFlags.Ephemeral
    });
    return true;
  }
  if (session.guildId !== String(i.guildId) || session.userId !== String(i.user.id)) {
    await i.reply({
      content: 'Panel lirik ini dibuka oleh pengguna lain.',
      flags: MessageFlags.Ephemeral
    });
    return true;
  }

  const targetLanguage = String(i.values?.[0] || '');
  if (!Object.hasOwn(TARGET_LANGUAGES, targetLanguage)) {
    await i.reply({ content: 'Bahasa terjemahan tidak sah.', flags: MessageFlags.Ephemeral });
    return true;
  }
  if (session.translating) {
    await i.reply({ content: 'Terjemahan untuk panel ini sedang diproses.', flags: MessageFlags.Ephemeral });
    return true;
  }
  if (!session.plainPages.length) {
    await i.reply({ content: 'Tiada lirik untuk diterjemahkan.', flags: MessageFlags.Ephemeral });
    return true;
  }

  const revision = session.followSequence;
  const track = session.track;
  session.translating = true;
  session.notice = 'Sedang menterjemah lirik…';
  await i.deferUpdate();
  await i.editReply(lyricsPanelPayload(i.guildId, session));

  try {
    const result = await translateLyrics(session.plainPages.join('\n'), targetLanguage);
    if (lyricsPanels.get(session.token) !== session ||
        session.followSequence !== revision || session.track !== track) return true;

    session.translatedPages = splitPages(result.text);
    session.targetLanguage = targetLanguage;
    session.displayMode = 'translated';
    session.viewNote = 'Sumber dikesan: ' + result.sourceLanguage +
      ' • Sasaran: ' + result.targetName +
      ' • Terjemahan mesin; semak konteks lirik asal.';
    session.notice = null;
    session.page = 0;
    session.expiresAt = Date.now() + 15 * 60 * 1000;
  } catch (error) {
    if (lyricsPanels.get(session.token) !== session ||
        session.followSequence !== revision || session.track !== track) return true;
    session.displayMode = 'original';
    session.viewNote = '';
    session.notice = 'Terjemahan gagal: ' + String(error?.message || 'ralat tidak diketahui').slice(0, 500);
  } finally {
    if (lyricsPanels.get(session.token) === session &&
        session.followSequence === revision && session.track === track) {
      session.translating = false;
      await i.editReply(lyricsPanelPayload(i.guildId, session)).catch(() => {});
    }
  }
  return true;
}
async function playerAction(i, action, originPanelId = null) {
  const s = state(i.guildId);
  const reply = payload => i.reply({ ...payload, flags: (payload.flags || 0) | MessageFlags.Ephemeral, allowedMentions: { parse: [] } });
  if (!s.message || s.message.id !== (originPanelId || i.message?.id)) {
    await reply({ content: 'Player ini sudah lama. Gunakan `/nowplaying` untuk buka player semasa.' });
    return true;
  }
  if (action === 'idleMenu') {
    if (s.current || s.queue.length) await reply({ content: 'Keadaan player sudah berubah. Gunakan kawalan pada player semasa.' });
    else await reply(idleMenuPayload(s, i.user.id, {
      twentyFourSeven: Boolean(musicSettings(i.guildId).twentyFourSeven), resumeSession: getResumeSession(i.guildId)
    }));
    return true;
  }
  if (action === 'position') {
    const phase = panelPhase(s);
    const content = !s.current ? 'Tiada lagu sedang dimainkan.'
      : phase === 'loading' ? 'Audio sedang dimuatkan. Playback belum bermula.'
      : `🕒 **${short(s.current.title, 100)}**\n${time(position(s))} / ${s.current.duration ? time(s.current.duration) : 'LIVE'} • ${phase === 'reconnecting' || phase === 'disconnected' ? 'Sambungan terganggu' : isPaused(s) ? 'Dijeda' : 'Sedang dimainkan'}`;
    // Snapshot only: no public edit and no timer/collector updating this reply.
    await reply({ content });
    return true;
  }
  if (action === 'details') { await reply(detailsView(i.guildId)); return true; }
  if (action === 'lyrics') return showLyrics(i);
  if (action === 'history') { await reply(historyView(i.guildId, i.user.id, { reusePanel: Boolean(originPanelId) })); return true; }
  if (action === 'favorites') { await reply(favoritesView(i.guildId, i.user.id, { reusePanel: Boolean(originPanelId) })); return true; }
  if (action === 'playlists') {
    await reply(playlistListView(i.guildId, i.user.id));
    return true;
  }
  if (action === 'playlist') { await reply(queueView(i.guildId)); return true; }
  if (action === 'favorite') {
    if (!s.current) await reply({ content: 'Tiada lagu sedang dimainkan.' });
    else {
      const result = musicStore.toggleFavorite(i.user.id, s.current);
      await reply({ content: result.added ? `❤️ **${short(s.current.title, 90)}** disimpan ke favourite.` : `💔 **${short(s.current.title, 90)}** dibuang dari favourite.` });
    }
    return true;
  }
  if (!sameVoice(i, s)) {
    await reply({ content: 'Masuk voice channel yang sama dengan bot untuk kawal player.' });
    return true;
  }
  if (action === 'resumeSession') {
    await i.deferUpdate();
    try {
      await resumeSession(i);
      await refresh(i.guildId);
    } catch (error) {
      await i.followUp({ content: `❌ ${error.message}`, flags: MessageFlags.Ephemeral, allowedMentions: { parse: [] } });
    }
    return true;
  }
  if (action === 'add') {
    try { assertRequestChannel(i); }
    catch (error) { await reply({ content: `❌ ${error.message}` }); return true; }
    const modal = new ModalBuilder().setCustomId(`music_add:${i.user.id}:${s.message.id}`).setTitle('Tambah lagu')
      .addLabelComponents(new LabelBuilder().setLabel('Nama lagu atau pautan')
        .setTextInputComponent(new TextInputBuilder().setCustomId('music_query').setStyle(TextInputStyle.Short)
          .setPlaceholder('Contoh: YOASOBI Idol atau pautan lagu').setMinLength(1).setMaxLength(500).setRequired(true)));
    await i.showModal(modal); return true;
  }
  if (['toggle', 'skip', 'back'].includes(action) && ['loading', 'reconnecting', 'disconnected'].includes(panelPhase(s))) {
    await reply({ content: 'Tunggu audio atau sambungan bersedia dahulu. Queue masih boleh dibuka.' });
    return true;
  }
  if (action === 'skip' && requiresVoteSkip(i.member, i.guildId)) {
    try {
      const result = voteSkip(i);
      await reply({ content: result.skipped ? `✅ Vote cukup (${result.votes}/${result.needed}). Lagu dilangkau.` : `🗳️ Vote skip diterima (${result.votes}/${result.needed}).` });
    } catch (error) { await reply({ content: `❌ ${error.message}` }); }
    return true;
  }
  if (!canControl(i.member, i.guildId)) {
    await reply({ content: 'DJ Mode aktif. Hanya DJ role atau moderator boleh kawal playback.' });
    return true;
  }
  const replay = s.stopped ? s.replayTrack : !s.current && !s.queue.length ? s.lastEnded || s.replayTrack : null;
  if (action === 'replay' && !replay) {
    await reply({ content: 'Tiada lagu terakhir untuk dimainkan semula.' });
    return true;
  }
  await i.deferUpdate();
  try {
    if (action === 'replay') await enqueueTrack(i, replay);
    else command(i.guildId, action);
    await refresh(i.guildId);
  } catch (error) {
    await i.followUp({ content: `❌ ${error.message}`, flags: MessageFlags.Ephemeral, allowedMentions: { parse: [] } });
  }
  return true;
}

async function controls(i) {
  const idle = /^music_idle_controls:([^:]{1,30}):(\d{17,20})$/.exec(i.customId);
  if (i.customId !== 'music_controls' && !idle) return false;
  if (idle && (i.user.id !== idle[2] || i.message?.author?.id !== i.client.user.id)) {
    await i.reply({ content: '❌ Menu ini bukan untuk pengguna ini.', flags: MessageFlags.Ephemeral }); return true;
  }
  const action = i.values?.[0];
  const allowed = idle ? ['add', 'resumeSession', 'replay', 'history', 'favorites', 'playlists', 'stop']
    : ['position', 'details', 'lyrics', 'history', 'down', 'up', 'shuffle', 'loop', 'autoplay', 'stop'];
  if (!allowed.includes(action)) {
    await i.reply({ content: 'Pilihan muzik tidak dikenali.', flags: MessageFlags.Ephemeral });
    return true;
  }
  return playerAction(i, action, idle?.[1] || null);
}

async function modal(i) {
  if (String(i.customId || '').startsWith('music_playlist_')) return playlistModal(i);
  if (!String(i.customId || '').startsWith('music_add:')) return false;
  const match = /^music_add:(\d{17,20}):([^:]{1,30})$/.exec(i.customId);
  const reply = content => i.reply({ content, flags: MessageFlags.Ephemeral, allowedMentions: { parse: [] } });
  if (!match || !i.guildId || match[1] !== i.user.id) { await reply('❌ Borang lagu ini bukan untuk pengguna ini.'); return true; }
  const s = state(i.guildId);
  if (!s.message || s.message.id !== match[2] || i.message?.author?.id !== i.client.user.id) {
    await reply('❌ Player ini sudah lama. Buka Menu pada player semasa.'); return true;
  }
  if (!sameVoice(i, s)) { await reply('Masuk voice channel yang sama dengan bot untuk tambah lagu.'); return true; }
  let query;
  try { query = i.fields.getTextInputValue('music_query').trim(); }
  catch { await reply('❌ Masukkan nama lagu atau pautan yang sah.'); return true; }
  if (!query || query.length > 500) { await reply('❌ Nama lagu atau pautan mesti 1–500 aksara.'); return true; }
  await i.deferReply({ flags: MessageFlags.Ephemeral });
  try {
    const result = await request(i, query, { reusePanel: false, requestControls: true });
    await i.editReply(result.kind === 'select' ? result.payload : queueCard(result.track, i.guildId, { requestControls: true, playlist: result.playlist }));
    if (result.kind === 'played') {
      // The form/search receipt stays private; the new player is a public message.
      const panel = await i.followUp({ ...view(i.guildId), fetchReply: true }).catch(() => {
        throw new Error('Lagu sudah ditambah, tetapi player baharu gagal dihantar. Gunakan /nowplaying untuk membuka player.');
      });
      attach(i.guildId, panel);
    }
    await refresh(i.guildId);
  } catch (error) {
    await i.editReply({ content: `❌ ${error.message}`, embeds: [], components: [], allowedMentions: { parse: [] } });
  }
  return true;
}

async function playlistButton(i) {
  const match = /^music_playlist:(open|load|page|create|play|queue|rename|delete|confirm-delete|cancel-delete|back):([a-f0-9]{16})(?::(-?\d+))?$/.exec(i.customId);
  if (!match) return false;

  const [, action, token, pageValue] = match;
  const session = getPlaylistPanelSession(i, token);
  const fail = content => i.reply({
    content,
    flags: MessageFlags.Ephemeral,
    allowedMentions: { parse: [] }
  });

  if (!session) {
    await fail('❌ Panel playlist ini sudah tamat atau bukan milik pengguna ini. Buka semula /playlist list.');
    return true;
  }

  const { guildId, userId, playlistName, page = 0, libraryPage = 0 } = session;
  if (action === 'create') {
    const modal = new ModalBuilder()
      .setCustomId('music_playlist_create:' + token)
      .setTitle('Create Playlist')
      .addLabelComponents(new LabelBuilder().setLabel('Nama playlist')
        .setTextInputComponent(new TextInputBuilder().setCustomId('playlist_name')
          .setStyle(TextInputStyle.Short).setMinLength(1).setMaxLength(50)
          .setPlaceholder('Contoh: My Playlist').setRequired(true)));
    await i.showModal(modal);
    return true;
  }

  if (action === 'open') {
    try { await i.update(playlistDetailsView(guildId, userId, playlistName, 0, page)); }
    catch (error) { await fail('❌ ' + error.message); }
    return true;
  }

  if (action === 'page') {
    const target = Math.max(0, Number(pageValue) || 0);
    try {
      const payload = session.screen === 'details'
        ? playlistDetailsView(guildId, userId, playlistName, target, libraryPage)
        : playlistListView(guildId, userId, target);
      await i.update(payload);
    } catch (error) {
      await fail('❌ ' + error.message);
    }
    return true;
  }

  if (action === 'back') {
    await i.update(playlistListView(guildId, userId, libraryPage));
    return true;
  }

  if (action === 'cancel-delete') {
    await i.update(playlistDetailsView(guildId, userId, playlistName, page, libraryPage));
    return true;
  }

  if (action === 'delete') {
    await i.update(playlistDeleteConfirmView(guildId, userId, playlistName, page, libraryPage));
    return true;
  }

  if (action === 'confirm-delete') {
    const removed = deletePlaylist(guildId, userId, playlistName);
    await i.update(playlistListView(guildId, userId, libraryPage,
      removed ? 'Playlist ' + playlistName + ' berjaya dipadam.' : 'Playlist tidak dijumpai.'));
    return true;
  }

  if (action === 'rename') {
    const saved = musicStore.getPlaylist(guildId, userId, playlistName);
    if (!saved) {
      await fail('❌ Playlist itu tidak dijumpai.');
      return true;
    }
    const modal = new ModalBuilder()
      .setCustomId('music_playlist_rename:' + token)
      .setTitle('Rename Playlist')
      .addLabelComponents(new LabelBuilder().setLabel('Nama baharu')
        .setTextInputComponent(new TextInputBuilder().setCustomId('playlist_name')
          .setStyle(TextInputStyle.Short).setMinLength(1).setMaxLength(50)
          .setValue(saved.name).setRequired(true)));
    await i.showModal(modal);
    return true;
  }

  if (action === 'load' || action === 'queue' || action === 'play') {
    await i.deferUpdate();
    try {
      const current = state(guildId);
      if (current.connection && !sameVoice(i, current)) {
        throw new Error('Masuk voice channel yang sama dengan bot untuk mengurus playlist ini.');
      }
      const result = action === 'play'
        ? await playPlaylist(i, playlistName)
        : await loadPlaylist(i, playlistName);
      const verb = action === 'play' ? 'mula dimainkan dan queue lama diganti'
        : 'ditambah ke queue';
      await i.followUp({
        content: '✅ **' + result.playlist.name + '** ' + verb
          + ' (' + result.count + ' lagu).',
        flags: MessageFlags.Ephemeral,
        allowedMentions: { parse: [] }
      });
    } catch (error) {
      await i.followUp({
        content: '❌ ' + error.message,
        flags: MessageFlags.Ephemeral,
        allowedMentions: { parse: [] }
      });
    }
    return true;
  }

  return false;
}

async function playlistModal(i) {
  const match = /^music_playlist_(create|rename):([a-f0-9]{16})$/.exec(i.customId);
  if (!match) return false;
  const [, action, token] = match;
  const session = getPlaylistPanelSession(i, token, false);
  if (!session) {
    await i.reply({
      content: '❌ Borang playlist ini sudah tamat atau bukan milik pengguna ini. Buka semula /playlist list.',
      flags: MessageFlags.Ephemeral,
      allowedMentions: { parse: [] }
    });
    return true;
  }

  let name;
  try { name = i.fields.getTextInputValue('playlist_name').trim(); }
  catch {
    await i.reply({ content: '❌ Nama playlist tidak sah.', flags: MessageFlags.Ephemeral });
    return true;
  }
  if (!name || name.length > 50) {
    await i.reply({ content: '❌ Nama playlist mesti 1–50 aksara.', flags: MessageFlags.Ephemeral });
    return true;
  }

  try {
    let payload;
    if (action === 'create') {
      if (musicStore.getPlaylist(session.guildId, session.userId, name)) throw new Error('Nama playlist itu sudah digunakan. Gunakan Rename atau pilih nama lain.');
      const saved = savePlaylist(session.guildId, session.userId, name);
      payload = playlistListView(session.guildId, session.userId, session.page || 0,
        'Playlist ' + saved.name + ' berjaya dibuat.');
    } else {
      const renamed = renamePlaylist(session.guildId, session.userId, session.playlistName, name);
      payload = playlistDetailsView(session.guildId, session.userId, renamed.name, 0, session.libraryPage || 0);
    }
    await i.reply({ ...payload, flags: (payload.flags || 0) | MessageFlags.Ephemeral });
  } catch (error) {
    await i.reply({
      content: '❌ ' + error.message,
      flags: MessageFlags.Ephemeral,
      allowedMentions: { parse: [] }
    });
  }
  return true;
}

async function button(i) {
  if (i.customId.startsWith('music_playlist:')) return playlistButton(i);
  if (i.customId.startsWith('music_queue_title:')) return queueTitleButton(i);
  if (i.customId.startsWith('music_queue_page:') || i.customId.startsWith('music_queue_refresh:')) return queuePageButton(i);
  if (i.customId.startsWith('music_lyrics_')) return lyricsPageButton(i);
  if (i.customId.startsWith('music_req_')) return requestButton(i);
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
  const actions = {
    music_toggle: 'toggle', music_skip: 'skip', music_back: 'back',
    music_down: 'down', music_up: 'up', music_shuffle: 'shuffle',
    music_loop: 'loop', music_autoplay: 'autoplay', music_stop: 'stop',
    music_favorite: 'favorite', music_history: 'history', music_playlist: 'playlist',
    music_replay: 'replay', music_idle_menu: 'idleMenu', music_idle_info: 'details'
  };
  const action = actions[i.customId];
  return action ? playerAction(i, action) : false;
}


module.exports = {
  setPresenceListener,
  presenceSnapshot,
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
  playPlaylist,
  deletePlaylist,
  renamePlaylist,
  playlistListView,
  playlistDetailsView,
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
  playerSkin,
  setKaraokeMode,
  requiresVoteSkip,
  voteSkip,
  userStatsView,
  serverStatsView,
  resumeSession,
  checkpointSessions,
  offerResume,
  canControl,
  voiceStateUpdate,
  stats,
  attach,
  button,
  controls,
  showLyrics,
  sendLyrics,
  modal,
  refresh
};
