'use strict';

const VIDEO_ID_PATTERN = /^[A-Za-z0-9_-]{11}$/;
const LAUNCH_ID_PATTERN = /^kirin:ytplayer:launch:([A-Za-z0-9_-]{11})$/;
const SDK_MODULE_URL = '/discord-sdk/npm/@discord/embedded-app-sdk@2.5.0/+esm';
let youtubeIframeApiUrl = 'https://www.youtube.com/iframe_api';

const elements = {
  activityState: document.getElementById('activity-state'),
  title: document.getElementById('video-title'),
  channel: document.getElementById('video-channel'),
  videoState: document.getElementById('video-state'),
  player: document.getElementById('video-player'),
  placeholder: document.getElementById('player-placeholder'),
  playerStatus: document.getElementById('player-status'),
  playbackStatus: document.getElementById('playback-status'),
  playbackDot: document.getElementById('playback-dot'),
  refresh: document.getElementById('refresh-button'),
  youtube: document.getElementById('youtube-button'),
  footer: document.getElementById('footer-context'),
  error: document.getElementById('error-message')
};

let discordSdk = null;
let youtubePlayer = null;
let currentVideoId = null;
let playerApiPromise = null;

function setActivityState(text, state = 'ready') {
  elements.activityState.textContent = text;
  elements.activityState.dataset.state = state;
}

function setVideoState(text, state = 'ready') {
  elements.videoState.textContent = text;
  elements.videoState.dataset.state = state;
}

function setPlaybackState(text, state = 'idle') {
  elements.playbackStatus.textContent = text;
  elements.playbackDot.dataset.state = state;
}

function showError(message) {
  elements.error.hidden = false;
  elements.error.textContent = message;
  elements.placeholder.hidden = false;
  elements.placeholder.classList.add('is-error');
  elements.playerStatus.textContent = message;
}

function clearError() {
  elements.error.hidden = true;
  elements.error.textContent = '';
  elements.placeholder.classList.remove('is-error');
}

function resolveVideoId() {
  const params = new URLSearchParams(window.location.search);
  const customId = params.get('custom_id') || '';
  const launchMatch = LAUNCH_ID_PATTERN.exec(customId);
  if (launchMatch) return launchMatch[1];

  const previewId = params.get('video') || '';
  return VIDEO_ID_PATTERN.test(previewId) ? previewId : null;
}

async function connectDiscordActivity() {
  const params = new URLSearchParams(window.location.search);
  const isEmbedded = params.has('frame_id');

  if (!isEmbedded) {
    setActivityState('PREVIEW MODE', 'preview');
    elements.footer.textContent = 'Paparan pratonton luar Discord';
    return null;
  }

  youtubeIframeApiUrl = '/youtube/iframe_api';

  const clientId = String(
    window.KIRIN_ACTIVITY_CONFIG && window.KIRIN_ACTIVITY_CONFIG.clientId || ''
  ).trim();

  if (!/^\d{16,22}$/.test(clientId)) {
    throw new Error('Application ID belum ditetapkan dalam activity/config.js.');
  }

  const sdkModule = await import(SDK_MODULE_URL);
  const DiscordSDK = sdkModule.DiscordSDK;
  if (typeof DiscordSDK !== 'function') {
    throw new Error('Discord Embedded App SDK gagal dimuatkan.');
  }

  const sdk = new DiscordSDK(clientId);
  await sdk.ready();

  if (!LAUNCH_ID_PATTERN.test(String(sdk.customId || ''))) {
    throw new Error('Discord tidak menghantar custom_id video kepada Activity.');
  }

  discordSdk = sdk;
  setActivityState('DISCORD CONNECTED', 'ready');
  elements.footer.textContent = 'Discord Embedded Activity · ' + String(sdk.platform || 'connected');
  return sdk;
}

function loadYouTubeIframeApi() {
  if (window.YT && typeof window.YT.Player === 'function') {
    return Promise.resolve(window.YT);
  }
  if (playerApiPromise) return playerApiPromise;

  playerApiPromise = new Promise((resolve, reject) => {
    const previousCallback = window.onYouTubeIframeAPIReady;
    const timeout = window.setTimeout(() => {
      reject(new Error('YouTube Player API tidak memberi respons.'));
    }, 15000);

    window.onYouTubeIframeAPIReady = () => {
      if (typeof previousCallback === 'function') previousCallback();
      window.clearTimeout(timeout);
      if (window.YT && typeof window.YT.Player === 'function') {
        resolve(window.YT);
      } else {
        reject(new Error('YouTube Player API tidak tersedia selepas dimuatkan.'));
      }
    };

    const existingScript = document.querySelector('script[data-kirin-youtube-api]');
    if (existingScript) return;

    const script = document.createElement('script');
    script.src = youtubeIframeApiUrl;
    script.async = true;
    script.dataset.kirinYoutubeApi = 'true';
    script.onerror = () => {
      window.clearTimeout(timeout);
      reject(new Error('Tidak dapat memuatkan YouTube Player API. Semak URL Mapping /youtube.'));
    };
    document.head.appendChild(script);
  });

  return playerApiPromise;
}

function describePlayerError(code) {
  const messages = {
    2: 'ID video atau parameter YouTube tidak sah.',
    5: 'YouTube HTML5 player gagal memainkan video ini.',
    100: 'Video tidak dijumpai, dipadam atau ditetapkan sebagai private.',
    101: 'Pemilik video tidak membenarkan playback melalui embed.',
    150: 'Pemilik video tidak membenarkan playback melalui embed.',
    153: 'YouTube tidak menerima maklumat referrer yang diperlukan.'
  };
  return messages[Number(code)] || 'YouTube gagal memainkan video ini (kod ' + code + ').';
}

function updateVideoDetails(player) {
  const data = player && typeof player.getVideoData === 'function'
    ? player.getVideoData()
    : null;
  if (!data) return;

  if (data.title) elements.title.textContent = data.title;
  if (data.author) elements.channel.textContent = data.author;
}

function onPlayerStateChange(event) {
  const states = window.YT && window.YT.PlayerState;
  if (!states) return;

  if (event.data === states.PLAYING) {
    setPlaybackState('SEDANG DIMAINKAN', 'playing');
    setVideoState('PLAYING', 'ready');
    updateVideoDetails(event.target);
  } else if (event.data === states.PAUSED) {
    setPlaybackState('DIJEDA', 'paused');
    setVideoState('PAUSED', 'paused');
  } else if (event.data === states.BUFFERING) {
    setPlaybackState('BUFFERING', 'loading');
    setVideoState('BUFFERING', 'loading');
  } else if (event.data === states.ENDED) {
    setPlaybackState('VIDEO TAMAT', 'ended');
    setVideoState('ENDED', 'ended');
  } else if (event.data === states.CUED) {
    setPlaybackState('SEDIA UNTUK DIMAINKAN', 'idle');
    setVideoState('READY', 'ready');
  }
}

async function createPlayer(videoId) {
  clearError();
  elements.placeholder.hidden = false;
  elements.playerStatus.textContent = 'Menyediakan player YouTube…';
  setPlaybackState('MENYAMBUNG KE YOUTUBE', 'loading');
  setVideoState('LOADING', 'loading');

  const YT = await loadYouTubeIframeApi();
  if (youtubePlayer && typeof youtubePlayer.destroy === 'function') {
    youtubePlayer.destroy();
    youtubePlayer = null;
  }

  elements.player.replaceChildren();
  const playerMount = document.createElement('div');
  playerMount.id = 'youtube-player-mount';
  elements.player.appendChild(playerMount);

  youtubePlayer = new YT.Player(playerMount, {
    width: '100%',
    height: '100%',
    videoId,
    playerVars: {
      autoplay: 1,
      controls: 1,
      playsinline: 1,
      rel: 0,
      modestbranding: 1,
      enablejsapi: 1,
      origin: window.location.origin
    },
    events: {
      onReady(event) {
        elements.placeholder.hidden = true;
        setVideoState('READY', 'ready');
        setPlaybackState('MENUNGGU PLAYBACK', 'idle');
        updateVideoDetails(event.target);
        try {
          event.target.playVideo();
        } catch {
          setPlaybackState('TEKAN PLAY UNTUK MEMULAKAN', 'idle');
        }
      },
      onStateChange: onPlayerStateChange,
      onError(event) {
        const message = describePlayerError(event.data);
        setVideoState('PLAYBACK ERROR', 'error');
        setPlaybackState('TIDAK DAPAT DIMAINKAN', 'error');
        showError(message);
      }
    }
  });
}

async function openYouTube() {
  const url = 'https://www.youtube.com/watch?v=' + currentVideoId;
  if (discordSdk) {
    await discordSdk.commands.openExternalLink({ url });
    return;
  }
  window.open(url, '_blank', 'noopener,noreferrer');
}

async function refreshPlayer() {
  if (!currentVideoId) return;
  clearError();
  if (youtubePlayer && typeof youtubePlayer.loadVideoById === 'function') {
    youtubePlayer.loadVideoById(currentVideoId);
    return;
  }
  try {
    await createPlayer(currentVideoId);
  } catch (error) {
    showError(error.message || 'Player gagal dimuatkan.');
  }
}

async function start() {
  currentVideoId = resolveVideoId();
  if (!currentVideoId) {
    setActivityState('INVALID VIDEO', 'error');
    setVideoState('INVALID', 'error');
    showError('Video ID tidak sah. Jalankan semula command /yt dengan pautan YouTube satu video.');
    return;
  }

  elements.title.textContent = 'YouTube Video';
  elements.channel.textContent = 'Kirin Video Player';
  elements.youtube.addEventListener('click', () => {
    openYouTube().catch(error => showError(error.message || 'Tidak dapat membuka YouTube.'));
  });
  elements.refresh.addEventListener('click', refreshPlayer);

  try {
    await connectDiscordActivity();
    await createPlayer(currentVideoId);
  } catch (error) {
    setActivityState('PLAYER ERROR', 'error');
    setVideoState('ERROR', 'error');
    showError(error.message || 'Kirin Video Player gagal dimulakan.');
  }
}

start();