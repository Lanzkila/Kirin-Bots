'use strict';
const fs = require('node:fs');
const path = require('node:path');
const net = require('node:net');
const http = require('node:http');
const https = require('node:https');
const dns = require('node:dns').promises;
const { randomUUID } = require('node:crypto');
const { spawn } = require('node:child_process');
const {
  ActionRowBuilder, ButtonBuilder, ButtonStyle, EmbedBuilder, StringSelectMenuBuilder,
  PermissionFlagsBits, MessageFlags, escapeMarkdown
} = require('discord.js');
const voice = require('@discordjs/voice');

const MAX_STATIONS_PER_GUILD = 30;
const MAX_STORE_BYTES = 2 * 1024 * 1024;
const MAX_STATION_NAME = 50;
const MAX_URL_LENGTH = 2048;
const VOICE_READY_TIMEOUT_MS = 20000;
const PROCESS_SPAWN_TIMEOUT_MS = 10000;
const MAX_RECONNECT_DELAY_MS = 30000;
const DEFAULT_RECONNECT_DELAY_MS = 2000;
const METADATA_REQUEST_TIMEOUT_MS = 15000;
const METADATA_RETRY_DELAY_MS = 15000;
const MAX_METADATA_REDIRECTS = 4;
const MAX_METADATA_INTERVAL = 10_000_000;

function isPublicIpv4(address) {
  const bytes = address.split('.').map(Number);
  if (bytes.length !== 4 || bytes.some(value => !Number.isInteger(value) || value < 0 || value > 255)) return false;
  const [a, b, c] = bytes;
  if (a === 0 || a === 10 || a === 127 || a >= 224) return false;
  if (a === 100 && b >= 64 && b <= 127) return false;
  if (a === 169 && b === 254) return false;
  if (a === 172 && b >= 16 && b <= 31) return false;
  if (a === 192 && b === 0) return false;
  if (a === 192 && b === 2) return false;
  if (a === 192 && b === 88 && c === 99) return false;
  if (a === 192 && b === 168) return false;
  if (a === 198 && (b === 18 || b === 19)) return false;
  if (a === 198 && b === 51 && c === 100) return false;
  if (a === 203 && b === 0 && c === 113) return false;
  return true;
}

function isPublicIp(address) {
  const family = net.isIP(address);
  if (family === 4) return isPublicIpv4(address);
  if (family !== 6) return false;
  const normalized = address.toLowerCase().split('%')[0];
  const firstBlock = Number.parseInt(normalized.split(':')[0] || '0', 16);
  if (!Number.isFinite(firstBlock) || (firstBlock & 0xe000) !== 0x2000) return false;
  if (normalized.startsWith('2001:db8:')) return false;
  return true;
}

async function validateRadioUrl(value, lookupHost = host => dns.lookup(host, { all: true, verbatim: true })) {
  const raw = String(value || '').trim();
  if (!raw || raw.length > MAX_URL_LENGTH) throw new Error('URL radio kosong atau terlalu panjang.');
  let url;
  try { url = new URL(raw); }
  catch { throw new Error('URL radio tidak sah. Gunakan URL HTTP atau HTTPS penuh.'); }

  if (!['http:', 'https:'].includes(url.protocol)) throw new Error('Radio hanya menerima protokol HTTP atau HTTPS.');
  if (url.username || url.password) throw new Error('URL radio tidak boleh mengandungi username atau password.');
  if (url.hash) throw new Error('Buang fragment (#...) daripada URL radio.');

  const host = url.hostname.replace(/^\[|\]$/g, '').replace(/\.$/, '').toLowerCase();
  if (!host || host === 'localhost' || host.endsWith('.localhost') ||
      ['.local', '.internal', '.lan', '.home', '.test', '.invalid', '.example'].some(suffix => host.endsWith(suffix))) {
    throw new Error('Host radio tempatan atau reserved tidak dibenarkan.');
  }

  if (net.isIP(host)) {
    if (!isPublicIp(host)) throw new Error('Alamat IP private, loopback atau reserved tidak dibenarkan.');
  } else {
    if (!host.includes('.')) throw new Error('Host radio mesti menggunakan domain awam yang lengkap.');
    let records;
    try { records = await lookupHost(host); }
    catch { throw new Error('Domain radio tidak dapat diselesaikan melalui DNS.'); }
    const addresses = Array.isArray(records) ? records : records ? [records] : [];
    if (!addresses.length || addresses.some(record => !isPublicIp(String(record.address || '')))) {
      throw new Error('Domain radio mesti menyelesaikan kepada alamat IP awam sahaja.');
    }
  }
  url.hash = '';
  return url.toString();
}

function ffmpegArguments(url) {
  return [
    '-hide_banner', '-loglevel', 'error', '-nostdin',
    '-reconnect', '1', '-reconnect_streamed', '1', '-reconnect_delay_max', '10',
    '-rw_timeout', '15000000',
    '-protocol_whitelist', 'http,https,tcp,tls,crypto',
    '-i', url, '-vn', '-sn', '-dn',
    '-f', 's16le', '-ar', '48000', '-ac', '2', 'pipe:1'
  ];
}

function safeName(value) {
  const name = String(value || '').trim().replace(/\s+/g, ' ');
  if (!name || name.length > MAX_STATION_NAME) throw new Error('Nama stesen mesti antara 1 hingga ' + MAX_STATION_NAME + ' aksara.');
  return name;
}

function isUrlInput(value) {
  return /^[a-z][a-z\d+.-]*:\/\//i.test(String(value || '').trim());
}

async function resolvePlaybackStation(guildId, sourceValue, stationLookup, lookupHost) {
  const source = String(sourceValue || '').trim();
  if (!source) throw new Error('Masukkan URL stream HTTP/HTTPS atau Station ID daripada /radio add.');

  if (isUrlInput(source)) {
    const safeUrl = await validateRadioUrl(source, lookupHost);
    const hostname = new URL(safeUrl).hostname;
    const displayHost = hostname.length > MAX_STATION_NAME - 7
      ? hostname.slice(0, MAX_STATION_NAME - 7)
      : hostname;
    return {
      id: null,
      name: safeName('Radio: ' + displayHost),
      url: safeUrl,
      temporary: true
    };
  }

  const station = stationLookup(guildId).find(item =>
    item.id.toLowerCase() === source.toLowerCase()
  );
  if (!station) {
    throw new Error('Station ID tidak dijumpai. Masukkan URL stream penuh atau gunakan ID daripada /radio add.');
  }

  const safeUrl = await validateRadioUrl(station.url, lookupHost);
  return { ...station, url: safeUrl, temporary: false };
}

function loadStore(filePath) {
  try {
    const stat = fs.statSync(filePath);
    if (stat.size > MAX_STORE_BYTES) throw new Error('Fail stesen radio melebihi had saiz.');
    const parsed = JSON.parse(fs.readFileSync(filePath, 'utf8'));
    if (parsed?.version !== 1 || !parsed.guilds || typeof parsed.guilds !== 'object') throw new Error('Format simpanan stesen radio tidak disokong.');
    const guilds = {};
    for (const [guildId, items] of Object.entries(parsed.guilds)) {
      if (!Array.isArray(items)) continue;
      guilds[guildId] = items
        .filter(item => item && typeof item.id === 'string' && typeof item.name === 'string' && typeof item.url === 'string')
        .slice(0, MAX_STATIONS_PER_GUILD)
        .map(item => ({ id: item.id, name: item.name.slice(0, MAX_STATION_NAME), url: item.url.slice(0, MAX_URL_LENGTH) }));
    }
    return { version: 1, guilds };
  } catch (error) {
    if (error.code !== 'ENOENT') console.error('[Kirin Radio] Simpanan stesen tidak dapat dibaca:', error.message);
    return { version: 1, guilds: {} };
  }
}

function saveStore(filePath, store) {
  fs.mkdirSync(path.dirname(filePath), { recursive: true });
  const temporaryPath = filePath + '.' + process.pid + '.' + randomUUID() + '.tmp';
  try {
    fs.writeFileSync(temporaryPath, JSON.stringify(store, null, 2), { encoding: 'utf8', mode: 0o600 });
    fs.renameSync(temporaryPath, filePath);
  } catch (error) {
    try { fs.rmSync(temporaryPath, { force: true }); } catch {}
    throw new Error('Simpanan stesen radio gagal dikemas kini: ' + error.message);
  }
}

function waitForSpawn(child, timeoutMs = PROCESS_SPAWN_TIMEOUT_MS) {
  return new Promise((resolve, reject) => {
    let settled = false;
    const timer = setTimeout(() => finish(new Error('FFmpeg mengambil masa terlalu lama untuk bermula.')), timeoutMs);
    timer.unref?.();
    const onSpawn = () => finish(null);
    const onError = error => finish(error);
    const onClose = code => finish(new Error('FFmpeg berhenti sebelum bermula (kod ' + (code ?? 'tidak diketahui') + ').'));
    function finish(error) {
      if (settled) return;
      settled = true;
      clearTimeout(timer);
      child.removeListener('spawn', onSpawn);
      child.removeListener('error', onError);
      child.removeListener('close', onClose);
      if (error) reject(error);
      else resolve();
    }
    child.once('spawn', onSpawn);
    child.once('error', onError);
    child.once('close', onClose);
  });
}


function cleanMetadataText(value, maxLength = 300) {
  return String(value || '')
    .replace(/[\r\n\t]+/g, ' ')
    .replace(/[\u0000-\u001f\u007f]/g, '')
    .replace(/\s+/g, ' ')
    .trim()
    .slice(0, maxLength);
}

function parseIcyMetadataBlock(block) {
  const decoded = Buffer.from(block)
    .toString('utf8')
    .replace(/\0/g, '')
    .trim();
  const match = /(?:^|;)\s*StreamTitle\s*=\s*(?:"((?:\\.|[^"])*)"|'((?:\\.|[^'])*)')\s*(?=;|$)/i.exec(decoded);
  if (!match) return null;

  const streamTitle = cleanMetadataText(match[1] ?? match[2] ?? '', 450)
    .replace(/\\(['"\\])/g, '$1');
  if (!streamTitle) return { streamTitle: '', artist: '', title: '' };

  const split = /^(.+?)\s+[-–—]\s+(.+)$/.exec(streamTitle);
  return {
    streamTitle,
    artist: split ? cleanMetadataText(split[1], 450) : '',
    title: split ? cleanMetadataText(split[2], 450) : ''
  };
}

function parseIcyStationInfo(headers = {}) {
  const read = name => cleanMetadataText(headers[String(name).toLowerCase()], 300);
  const name = read('icy-name');
  const genre = read('icy-genre');
  const description = read('icy-description');
  const bitrateValue = read('icy-br');
  const bitrateMatch = /\d{1,4}/.exec(bitrateValue);
  const bitrate = bitrateMatch ? Number(bitrateMatch[0]) : 0;

  if (!name && !genre && !description && !bitrate) return null;
  return {
    name,
    genre,
    description,
    bitrate: bitrate >= 8 && bitrate <= 10_000 ? bitrate : 0
  };
}


function normalizeCatalogText(value) {
  return cleanMetadataText(value, 450)
    .normalize('NFKD')
    .replace(/\p{Diacritic}/gu, '')
    .toLowerCase()
    .replace(/\b(feat|ft)\.?\b.*$/i, '')
    .replace(/[^\p{L}\p{N}]+/gu, '');
}

function isTrustedArtworkUrl(value) {
  try {
    const url = new URL(String(value || ''));
    const host = url.hostname.toLowerCase();
    return url.protocol === 'https:' &&
      !url.username && !url.password &&
      (host === 'mzstatic.com' || host.endsWith('.mzstatic.com')) &&
      url.toString().length <= MAX_URL_LENGTH;
  } catch {
    return false;
  }
}

async function lookupTrackArtwork(artistValue, titleValue, fetchImpl = globalThis.fetch) {
  const artist = cleanMetadataText(artistValue, 200);
  const title = cleanMetadataText(titleValue, 200);
  if (!title || typeof fetchImpl !== 'function') return null;

  try {
    const endpoint = new URL('https://itunes.apple.com/search');
    endpoint.searchParams.set('term', artist ? artist + ' ' + title : title);
    endpoint.searchParams.set('entity', 'song');
    endpoint.searchParams.set('limit', '15');

    const response = await fetchImpl(endpoint, {
      headers: { Accept: 'application/json', 'User-Agent': 'KirinRadio/1.0' },
      signal: AbortSignal.timeout(7000)
    });
    if (!response?.ok) return null;

    const payload = await response.json();
    const expectedArtist = normalizeCatalogText(artist);
    const expectedTitle = normalizeCatalogText(title);
    const results = Array.isArray(payload?.results) ? payload.results.slice(0, 15) : [];
    const match = results.find(item =>
      normalizeCatalogText(item?.trackName) === expectedTitle &&
      (!expectedArtist || normalizeCatalogText(item?.artistName) === expectedArtist) &&
      isTrustedArtworkUrl(item?.artworkUrl100)
    );
    if (!match) return null;

    const artwork = new URL(match.artworkUrl100);
    artwork.pathname = artwork.pathname.replace(/\/100x100bb(?=\.|\/|$)/i, '/600x600bb');
    return {
      url: artwork.toString(),
      album: cleanMetadataText(match.collectionName, 200),
      artist: cleanMetadataText(match.artistName, 200),
      title: cleanMetadataText(match.trackName, 200)
    };
  } catch {
    return null;
  }
}
function createIcyMetadataParser(intervalValue, onMetadata) {
  const interval = Number(intervalValue);
  if (!Number.isSafeInteger(interval) || interval < 1 || interval > MAX_METADATA_INTERVAL) {
    throw new Error('Nilai icy-metaint tidak sah.');
  }

  let mode = 'audio';
  let audioRemaining = interval;
  let metadataRemaining = 0;
  let metadataChunks = [];
  let metadataBytes = 0;

  function push(chunk) {
    const data = Buffer.isBuffer(chunk) ? chunk : Buffer.from(chunk);
    let offset = 0;

    while (offset < data.length) {
      if (mode === 'audio') {
        const count = Math.min(audioRemaining, data.length - offset);
        offset += count;
        audioRemaining -= count;
        if (audioRemaining === 0) mode = 'length';
        continue;
      }

      if (mode === 'length') {
        const lengthUnits = data[offset++];
        metadataRemaining = lengthUnits * 16;
        if (metadataRemaining === 0) {
          mode = 'audio';
          audioRemaining = interval;
        } else {
          metadataChunks = [];
          metadataBytes = 0;
          mode = 'metadata';
        }
        continue;
      }

      const count = Math.min(metadataRemaining, data.length - offset);
      metadataChunks.push(data.subarray(offset, offset + count));
      metadataBytes += count;
      metadataRemaining -= count;
      offset += count;

      if (metadataRemaining === 0) {
        const parsed = parseIcyMetadataBlock(Buffer.concat(metadataChunks, metadataBytes));
        metadataChunks = [];
        metadataBytes = 0;
        mode = 'audio';
        audioRemaining = interval;
        if (parsed && typeof onMetadata === 'function') onMetadata(parsed);
      }
    }
  }

  return { push };
}

function createRadioManager(options = {}) {
  const stationFile = options.stationFile || path.join(__dirname, '..', 'data', 'radio-stations.json');
  const spawnProcess = options.spawnProcess || spawn;
  const lookupHost = options.lookupHost || (host => dns.lookup(host, { all: true, verbatim: true }));
  const voiceApi = options.voiceApi || voice;
  const requestMetadata = options.requestMetadata || ((url, requestOptions) => {
    const client = url.protocol === 'https:' ? https : http;
    return client.get(url, requestOptions);
  });
  const artworkLookup = options.artworkLookup || lookupTrackArtwork;
  const ffmpegPath = typeof options.ffmpegPath === 'function'
    ? options.ffmpegPath
    : () => options.ffmpegPath || process.env.FFMPEG_PATH || 'ffmpeg';
  const store = loadStore(stationFile);
  const sessions = new Map();
  const startingGuilds = new Set();

  function stations(guildId) {
    return (store.guilds[String(guildId)] || []).map(item => ({ ...item }));
  }

  function persist() {
    saveStore(stationFile, store);
  }

  async function addStation(guildId, nameValue, urlValue) {
    const gid = String(guildId || '');
    if (!gid) throw new Error('Server tidak sah.');
    const name = safeName(nameValue);
    const url = await validateRadioUrl(urlValue, lookupHost);
    const items = store.guilds[gid] || [];
    if (items.length >= MAX_STATIONS_PER_GUILD) throw new Error('Had ' + MAX_STATIONS_PER_GUILD + ' stesen bagi setiap server sudah dicapai.');
    if (items.some(item => item.url === url)) throw new Error('URL radio itu sudah berada dalam senarai.');
    let id = randomUUID().replace(/-/g, '').slice(0, 8);
    while (items.some(item => item.id === id)) id = randomUUID().replace(/-/g, '').slice(0, 8);
    const station = { id, name, url };
    store.guilds[gid] = [...items, station];
    persist();
    return { ...station };
  }

  function removeStation(guildId, stationId) {
    const gid = String(guildId || '');
    const items = store.guilds[gid] || [];
    const index = items.findIndex(item => item.id.toLowerCase() === String(stationId || '').trim().toLowerCase());
    if (index < 0) return null;
    const removed = items.splice(index, 1)[0];
    if (!items.length) delete store.guilds[gid];
    persist();
    return { ...removed };
  }

  function isActive(guildId) {
    const gid = String(guildId);
    return sessions.has(gid) || startingGuilds.has(gid);
  }

  function snapshot(session) {
    return {
      guildId: session.guildId,
      station: { ...session.station },
      stationPage: Number.isSafeInteger(session.stationPage) ? session.stationPage : 0,
      voiceChannelId: session.voiceChannelId,
      status: session.status,
      volume: session.volume,
      muted: session.muted,
      paused: session.status === 'paused',
      reconnectCount: session.reconnectCount,
      liveSince: session.liveSince,
      metadata: session.metadata ? { ...session.metadata } : null,
      metadataStatus: session.metadataStatus || 'checking',
      stationInfo: session.stationInfo ? { ...session.stationInfo } : null,
      metadataHistory: (session.metadataHistory || []).map(item => ({ ...item })),
      artwork: session.artwork ? { ...session.artwork } : null,
      artworkStatus: session.artworkStatus || 'unavailable'
    };
  }

  function stopProcess(session) {
    const child = session.proc;
    session.proc = null;
    if (!child || child.killed || child.exitCode != null || child.signalCode != null) return;
    try { child.kill(); } catch {}
  }

  function updatePanel(session) {
    if (!session?.panelMessage?.edit || session.stopping) return;
    if (session.panelUpdatePending) {
      session.panelUpdateQueued = true;
      return;
    }
    session.panelUpdatePending = true;
    Promise.resolve(session.panelMessage.edit(panelPayload(snapshot(session))))
      .catch(() => {
        session.panelMessage = null;
      })
      .finally(() => {
        session.panelUpdatePending = false;
        if (session.panelUpdateQueued && !session.stopping) {
          session.panelUpdateQueued = false;
          updatePanel(session);
        }
      });
  }

  function setPanelMessage(guildId, message) {
    const session = sessions.get(String(guildId));
    if (!session || !message?.edit) return false;
    session.panelMessage = message;
    updatePanel(session);
    return true;
  }


  function metadataIsCurrent(session, generation) {
    return !session.stopping &&
      sessions.get(session.guildId) === session &&
      session.metadataGeneration === generation;
  }


  function artworkIsCurrent(session, generation) {
    return !session.stopping &&
      sessions.get(session.guildId) === session &&
      session.artworkGeneration === generation;
  }

    function updateTrackArtwork(session, metadata) {
    const artist = cleanMetadataText(metadata?.artist, 200);
    const title = cleanMetadataText(metadata?.title || metadata?.streamTitle, 200);
    const cacheKey = title
      ? normalizeCatalogText(artist) + '\u0000' + normalizeCatalogText(title)
      : '';

    if (!cacheKey) {
      session.artworkGeneration += 1;
      session.artworkRequestKey = '';
      session.artwork = null;
      session.artworkStatus = 'unavailable';
      queueMetadataPanelUpdate(session);
      return;
    }
    if (session.artworkRequestKey === cacheKey) return;

    session.artworkRequestKey = cacheKey;
    const generation = ++session.artworkGeneration;
    if (session.artworkCache.has(cacheKey)) {
      session.artwork = session.artworkCache.get(cacheKey);
      session.artworkStatus = session.artwork ? 'available' : 'not_found';
      queueMetadataPanelUpdate(session);
      return;
    }

    session.artwork = null;
    session.artworkStatus = 'searching';
    queueMetadataPanelUpdate(session);

    Promise.resolve()
      .then(() => artworkLookup(artist, title))
      .then(result => {
        if (!artworkIsCurrent(session, generation)) return;
        const artwork = result && isTrustedArtworkUrl(result.url)
          ? {
              url: result.url,
              album: cleanMetadataText(result.album, 200),
              artist: cleanMetadataText(result.artist || artist, 200),
              title: cleanMetadataText(result.title || title, 200)
            }
          : null;

        session.artworkCache.set(cacheKey, artwork);
        while (session.artworkCache.size > 20) {
          const oldestKey = session.artworkCache.keys().next().value;
          session.artworkCache.delete(oldestKey);
        }

        session.artwork = artwork;
        session.artworkStatus = artwork ? 'available' : 'not_found';
        queueMetadataPanelUpdate(session);
      })
      .catch(() => {
        if (!artworkIsCurrent(session, generation)) return;
        session.artworkCache.set(cacheKey, null);
        session.artworkStatus = 'not_found';
        session.artwork = null;
        queueMetadataPanelUpdate(session);
      });
  }

  function queueMetadataPanelUpdate(session) {
    if (!session?.panelMessage?.edit || session.stopping) return;
    if (session.metadataPanelTimer) clearTimeout(session.metadataPanelTimer);
    session.metadataPanelTimer = setTimeout(() => {
      session.metadataPanelTimer = null;
      updatePanel(session);
    }, 1200);
    session.metadataPanelTimer.unref?.();
  }

  function stopMetadataReader(session) {
    if (!session) return;
    session.metadataGeneration = (session.metadataGeneration || 0) + 1;
    session.artworkGeneration = (session.artworkGeneration || 0) + 1;
    if (session.metadataRetryTimer) clearTimeout(session.metadataRetryTimer);
    session.metadataRetryTimer = null;

    const response = session.metadataResponse;
    const request = session.metadataRequest;
    session.metadataResponse = null;
    session.metadataRequest = null;

    try { response?.destroy(); } catch {}
    try { request?.destroy(); } catch {}
  }

  function scheduleMetadataRetry(session, generation) {
    if (!metadataIsCurrent(session, generation) ||
        session.metadataSupported === false ||
        session.metadataRetryTimer) return;

    session.metadataRetryTimer = setTimeout(() => {
      session.metadataRetryTimer = null;
      if (metadataIsCurrent(session, generation)) startMetadataReader(session);
    }, METADATA_RETRY_DELAY_MS);
    session.metadataRetryTimer.unref?.();
  }

  function metadataFailure(session, generation, retry = true) {
    if (!metadataIsCurrent(session, generation)) return;
    session.metadataRequest = null;
    session.metadataResponse = null;
    session.metadataStatus = session.metadataSupported === false ? 'unsupported' : 'unavailable';
    queueMetadataPanelUpdate(session);
    if (retry) scheduleMetadataRetry(session, generation);
  }

  async function openMetadataRequest(session, generation, urlValue, redirectCount = 0) {
    if (!metadataIsCurrent(session, generation)) return;

    let safeUrl;
    try {
      safeUrl = await validateRadioUrl(urlValue, lookupHost);
    } catch {
      session.metadataSupported = false;
      metadataFailure(session, generation, false);
      return;
    }
    if (!metadataIsCurrent(session, generation)) return;

    let request;
    try {
      request = requestMetadata(new URL(safeUrl), {
        headers: {
          'Icy-MetaData': '1',
          'User-Agent': 'KirinRadio/1.0'
        }
      });
    } catch {
      metadataFailure(session, generation, true);
      return;
    }

    if (!request || typeof request.once !== 'function') {
      metadataFailure(session, generation, true);
      return;
    }

    session.metadataRequest = request;
    request.setTimeout?.(METADATA_REQUEST_TIMEOUT_MS, () => {
      request.destroy?.(new Error('Metadata radio timeout.'));
    });
    request.once('error', () => {
      if (session.metadataRequest === request) metadataFailure(session, generation, true);
    });

    request.once('response', response => {
      if (!metadataIsCurrent(session, generation) || session.metadataRequest !== request) {
        response.destroy?.();
        return;
      }

      const statusCode = Number(response.statusCode || 0);
      const location = response.headers?.location;
      if ([301, 302, 303, 307, 308].includes(statusCode) && location) {
        if (redirectCount >= MAX_METADATA_REDIRECTS) {
          response.resume?.();
          session.metadataSupported = false;
          session.metadataRequest = null;
          metadataFailure(session, generation, false);
          return;
        }

        let target;
        try {
          target = new URL(location, safeUrl).toString();
        } catch {
          response.resume?.();
          session.metadataSupported = false;
          session.metadataRequest = null;
          metadataFailure(session, generation, false);
          return;
        }

        response.on('error', () => {});
        response.resume?.();
        session.metadataRequest = null;
        openMetadataRequest(session, generation, target, redirectCount + 1)
          .catch(() => metadataFailure(session, generation, true));
        return;
      }

      if (statusCode < 200 || statusCode >= 300) {
        response.resume?.();
        session.metadataSupported = [400, 401, 403, 404, 405, 406, 416].includes(statusCode)
          ? false
          : null;
        session.metadataRequest = null;
        metadataFailure(session, generation, session.metadataSupported !== false);
        return;
      }

      const interval = Number.parseInt(response.headers?.['icy-metaint'], 10);
      if (!Number.isSafeInteger(interval) || interval < 1 || interval > MAX_METADATA_INTERVAL) {
        session.metadataSupported = false;
        session.metadataStatus = 'unsupported';
        session.metadataRequest = null;
        queueMetadataPanelUpdate(session);
        response.destroy?.();
        return;
      }

      session.metadataSupported = true;
      session.metadataStatus = 'listening';
      session.stationInfo = parseIcyStationInfo(response.headers);
      session.metadataResponse = response;
      if (session.metadataRetryTimer) clearTimeout(session.metadataRetryTimer);
      session.metadataRetryTimer = null;
      queueMetadataPanelUpdate(session);

      const parser = createIcyMetadataParser(interval, metadata => {
        if (!metadataIsCurrent(session, generation)) return;
        const nextMetadata = metadata.streamTitle ? metadata : null;
        const previous = session.metadata ? JSON.stringify(session.metadata) : '';
        const next = nextMetadata ? JSON.stringify(nextMetadata) : '';
        if (previous === next) return;

        session.metadata = nextMetadata;
        session.metadataStatus = nextMetadata ? 'available' : 'listening';
        updateTrackArtwork(session, nextMetadata);
        if (nextMetadata) {
          const lastTrack = session.metadataHistory[0];
          if (!lastTrack || lastTrack.streamTitle !== nextMetadata.streamTitle) {
            session.metadataHistory.unshift({
              streamTitle: nextMetadata.streamTitle,
              artist: nextMetadata.artist,
              title: nextMetadata.title,
              seenAt: Date.now()
            });
            session.metadataHistory = session.metadataHistory.slice(0, 5);
          }
        }
        queueMetadataPanelUpdate(session);
      });

      let disconnected = false;
      const handleDisconnect = () => {
        if (disconnected) return;
        disconnected = true;
        if (session.metadataRequest !== request) return;
        metadataFailure(session, generation, true);
      };

      response.on('data', chunk => {
        try { parser.push(chunk); }
        catch { handleDisconnect(); }
      });
      response.once('end', handleDisconnect);
      response.once('aborted', handleDisconnect);
      response.once('error', handleDisconnect);
      response.once('close', handleDisconnect);
    });
  }

  function startMetadataReader(session) {
    if (!session || session.stopping || sessions.get(session.guildId) !== session) return;
    stopMetadataReader(session);
    const generation = session.metadataGeneration;
    session.metadataSupported = null;
    session.metadataStatus = 'checking';
    queueMetadataPanelUpdate(session);
    openMetadataRequest(session, generation, session.station.url)
      .catch(() => metadataFailure(session, generation, true));
  }

  function teardown(session) {
    if (!session || session.stopping) return;
    session.stopping = true;
    session.status = 'stopped';
    session.generation += 1;
    if (session.retryTimer) clearTimeout(session.retryTimer);
    if (session.startupTimer) clearTimeout(session.startupTimer);
    session.retryTimer = null;
    session.startupTimer = null;
    if (session.metadataPanelTimer) clearTimeout(session.metadataPanelTimer);
    session.metadataPanelTimer = null;
    stopMetadataReader(session);
    stopProcess(session);
    try { session.player?.stop(true); } catch {}
    try { session.connection?.destroy(); } catch {}
    sessions.delete(session.guildId);
    if (session.panelMessage?.edit) {
      Promise.resolve(session.panelMessage.edit(panelPayload(snapshot(session), true))).catch(() => {});
    }
  }

  function scheduleReconnect(session, error) {
    if (session.stopping || sessions.get(session.guildId) !== session || session.retryTimer || session.launching) return;
    session.lastError = String(error?.message || 'Stream terputus').slice(0, 500);
    session.reconnectCount += 1;
    session.status = 'reconnecting';
    const exponent = Math.min(Math.max(session.reconnectCount - 1, 0), 4);
    const delay = Math.min(MAX_RECONNECT_DELAY_MS, DEFAULT_RECONNECT_DELAY_MS * (2 ** exponent));
    if (session.startupTimer) clearTimeout(session.startupTimer);
    session.startupTimer = null;
    session.retryTimer = setTimeout(() => {
      session.retryTimer = null;
      startStream(session, false).catch(startError => scheduleReconnect(session, startError));
    }, delay);
    session.retryTimer.unref?.();
    stopMetadataReader(session);
    updatePanel(session);
    stopProcess(session);
    session.resource = null;
    try { session.player?.stop(true); } catch {}
  }

  async function startStream(session, initial) {
    if (session.stopping || sessions.get(session.guildId) !== session || session.launching) return false;
    session.launching = true;
    const generation = ++session.generation;
    let child = null;
    let launchError = null;
    try {
      child = spawnProcess(ffmpegPath(), ffmpegArguments(session.station.url), {
        windowsHide: true,
        stdio: ['ignore', 'pipe', 'pipe']
      });
      if (!child?.stdout || typeof child.once !== 'function') throw new Error('FFmpeg tidak menghasilkan stream output yang sah.');
      session.proc = child;
      child.stderr?.on('data', data => { session.lastError = String(data).trim().slice(0, 500); });
      child.on('error', error => {
        if (generation === session.generation && !session.stopping && !session.launching) scheduleReconnect(session, error);
      });
      child.on('close', code => {
        if (generation === session.generation && !session.stopping && !session.launching) {
          scheduleReconnect(session, new Error('FFmpeg stream berhenti (kod ' + (code ?? 'tidak diketahui') + ').'));
        }
      });

      await waitForSpawn(child);
      if (session.stopping || sessions.get(session.guildId) !== session || generation !== session.generation) {
        stopProcess(session);
        return false;
      }
      if (child.exitCode != null || child.signalCode != null) throw new Error('FFmpeg berhenti sebelum audio dapat dimainkan.');
      const resource = voiceApi.createAudioResource(child.stdout, {
        inputType: voiceApi.StreamType.Raw,
        inlineVolume: true
      });
      session.resource = resource;
      applySessionVolume(session);
      session.status = 'buffering';
      session.player.play(resource);
      session.startupTimer = setTimeout(() => {
        if (!session.stopping && sessions.get(session.guildId) === session && session.status !== 'live') {
          scheduleReconnect(session, new Error('Radio tidak mula menghasilkan audio dalam masa 30 saat.'));
        }
      }, 30_000);
      session.startupTimer.unref?.();
      startMetadataReader(session);
      return true;
    } catch (error) {
      launchError = error;
    } finally {
      session.launching = false;
    }

    if (child && session.proc === child) stopProcess(session);
    if (session.stopping || sessions.get(session.guildId) !== session) return false;
    if (initial) throw launchError;
    if (launchError?.code === 'ENOENT') {
      teardown(session);
      return false;
    }
    scheduleReconnect(session, launchError);
    return false;
  }

  async function play(context, sourceValue, musicState) {
    const guildId = String(context?.guildId || context?.guild?.id || '');
    const voiceChannel = context?.member?.voice?.channel;
    if (!guildId || !context?.guild || !voiceChannel) {
      throw new Error('Masuk voice channel dahulu sebelum menggunakan radio.');
    }
    if (sessions.has(guildId) || startingGuilds.has(guildId)) {
      throw new Error('Radio sedang dimainkan atau sedang disediakan dalam server ini.');
    }
    if (musicState && (musicState.connection || musicState.current || musicState.queue?.length ||
        (musicState.player?.state?.status && musicState.player.state.status !== voiceApi.AudioPlayerStatus.Idle))) {
      throw new Error('Music Player masih mempunyai sesi Voice atau queue. Hentikan dan biarkan bot keluar daripada voice dahulu sebelum memulakan radio.');
    }

    startingGuilds.add(guildId);
    let session = null;
    try {
      const station = await resolvePlaybackStation(guildId, sourceValue, stations, lookupHost);
      if (sessions.has(guildId)) throw new Error('Satu sesi radio baru telah dimulakan.');

      const connection = voiceApi.joinVoiceChannel({
        channelId: voiceChannel.id,
        guildId,
        adapterCreator: context.guild.voiceAdapterCreator,
        selfDeaf: true
      });
      session = {
        guildId,
        station: { ...station },
        stationPage: 0,
        voiceChannelId: voiceChannel.id,
        panelMessage: null,
        panelUpdatePending: false,
        connection,
        player: voiceApi.createAudioPlayer({ behaviors: { noSubscriber: voiceApi.NoSubscriberBehavior.Pause } }),
        resource: null,
        proc: null,
        retryTimer: null,
        startupTimer: null,
        reconnectCount: 0,
        liveSince: 0,
        metadata: null,
        metadataStatus: 'checking',
        stationInfo: null,
        metadataHistory: [],
        artwork: null,
        artworkStatus: 'unavailable',
        artworkRequestKey: '',
        artworkGeneration: 0,
        artworkCache: new Map(),
        metadataSupported: null,
        metadataRequest: null,
        metadataResponse: null,
        metadataGeneration: 0,
        metadataRetryTimer: null,
        metadataPanelTimer: null,
        status: 'connecting',
        lastError: '',
        volume: 0.7,
        muted: false,
        manualReconnect: false,
        stopping: false,
        launching: false,
        generation: 0
      };

      // Reserve the guild before waiting for Discord Voice readiness.
      sessions.set(guildId, session);
      await voiceApi.entersState(connection, voiceApi.VoiceConnectionStatus.Ready, VOICE_READY_TIMEOUT_MS);
      if (sessions.get(guildId) !== session || session.stopping) throw new Error('Sesi radio telah dibatalkan.');
      connection.subscribe(session.player);
      session.player.on(voiceApi.AudioPlayerStatus.Playing, () => {
        if (session.stopping || sessions.get(guildId) !== session) return;
        if (session.liveSince && Date.now() - session.liveSince >= 60_000) session.reconnectCount = 0;
        session.liveSince = Date.now();
        session.status = 'live';
        if (session.startupTimer) clearTimeout(session.startupTimer);
        session.startupTimer = null;
        updatePanel(session);
      });
      session.player.on(voiceApi.AudioPlayerStatus.Idle, () => {
        if (!session.stopping && !session.manualReconnect && sessions.get(guildId) === session) {
          scheduleReconnect(session, new Error('Stream radio tamat atau terputus.'));
        }
      });
      session.player.on('error', error => scheduleReconnect(session, error));
      connection.on('error', error => {
        if (!session.stopping) session.lastError = String(error?.message || 'Voice connection error').slice(0, 500);
      });
      connection.on('stateChange', (_oldState, newState) => {
        if (!session.stopping && newState?.status === voiceApi.VoiceConnectionStatus.Destroyed) teardown(session);
      });

      await startStream(session, true);
      return snapshot(session);
    } catch (error) {
      if (session) teardown(session);
      throw error;
    } finally {
      startingGuilds.delete(guildId);
    }
  }

  function stop(guildId) {
    const session = sessions.get(String(guildId));
    if (!session) return null;
    const current = snapshot(session);
    teardown(session);
    return current;
  }

  // Keep the panel visible in a final session-ended state after playback is stopped.
  function panelPayload(sessionValue, stopped = false, withControls = true) {
    const session = sessionValue;
    const status = stopped ? 'SESSION ENDED'
      : session.status === 'live' ? 'LIVE'
      : session.status === 'paused' ? 'PAUSED'
      : session.status === 'reconnecting' ? 'RECONNECTING'
      : session.status === 'buffering' ? 'CONNECTING'
      : 'STARTING';
    const volume = Number.isFinite(session.volume) ? session.volume : 0.7;
    const volumeText = session.muted ? 'MUTED' : Math.round(volume * 100) + '%';
    const metadata = session.metadata;
    const metadataFallback = session.metadataStatus === 'checking'
      ? 'Mencari metadata ICY...'
      : session.metadataStatus === 'listening'
        ? 'Menunggu tajuk lagu...'
        : session.metadataStatus === 'unsupported'
          ? 'Metadata tidak tersedia'
          : 'Metadata belum tersedia';
    const currentTrack = stopped
      ? metadata?.artist && metadata?.title
        ? '**' + escapeMarkdown(metadata.artist.slice(0, 300)) + '**\n' + escapeMarkdown(metadata.title.slice(0, 400))
        : metadata?.streamTitle
          ? escapeMarkdown(metadata.streamTitle.slice(0, 450))
          : 'Tiada metadata lagu direkodkan.'
      : metadata?.artist && metadata?.title
        ? '**' + escapeMarkdown(metadata.artist.slice(0, 300)) + '**\n' +
          escapeMarkdown(metadata.title.slice(0, 400))
        : metadata?.streamTitle
          ? escapeMarkdown(metadata.streamTitle.slice(0, 450))
          : metadataFallback;
    const stationInfo = session.stationInfo;
    const stationInfoLines = stationInfo
      ? [
          stationInfo.name && stationInfo.name !== session.station.name
            ? '**Name:** ' + escapeMarkdown(stationInfo.name) : '',
          stationInfo.genre ? '**Genre:** ' + escapeMarkdown(stationInfo.genre) : '',
          stationInfo.bitrate ? '**Bitrate:** ' + stationInfo.bitrate + ' kbps' : '',
          stationInfo.description ? '**Info:** ' + escapeMarkdown(stationInfo.description) : ''
        ].filter(Boolean)
      : [];
    const stationInfoField = stationInfoLines.length
      ? [{ name: 'STATION INFO', value: stationInfoLines.join('\n').slice(0, 1024), inline: false }]
      : [];
    const historyItems = (session.metadataHistory || []).slice(0, 5);
    const historyText = historyItems.length
      ? historyItems.map((item, index) => {
          const label = item.artist && item.title
            ? item.artist + ' — ' + item.title
            : item.streamTitle;
          const when = item.seenAt
            ? ' · <t:' + Math.floor(item.seenAt / 1000) + ':R>'
            : '';
          return '**' + (index + 1) + '.** ' + escapeMarkdown(label.slice(0, 300)) + when;
        }).join('\n')
      : 'Belum ada rekod lagu.';
    const historyField = [{
      name: 'RECENT TRACKS · LAST 5',
      value: historyText.slice(0, 1024),
      inline: false
    }];
    const started = session.liveSince
      ? '<t:' + Math.floor(session.liveSince / 1000) + ':R>'
      : 'Belum LIVE';
    let host = 'Stream radio';
    try { host = new URL(session.station.url).host; } catch {}

    const separatorField = () => ({
      name: '\u200b',
      value: '━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━',
      inline: false
    });

    const embed = new EmbedBuilder()
      .setColor(stopped ? 0x747F8D : session.status === 'live' ? 0x57F287 : 0xFAA61A)
      .setTitle(stopped ? 'KIRIN RADIO • SESSION ENDED' : 'KIRIN RADIO • LIVE PLAYER')
      .setDescription(stopped
        ? '**' + escapeMarkdown(session.station.name) + '**\n\n### Sesi radio tamat\nRadio dihentikan dan sesi audio ditutup.\n\n🔈 Terputus dari <#' + session.voiceChannelId + '>'
        : '**' + escapeMarkdown(session.station.name) + '**\nRadio internet • Dedicated playback')
      .addFields(
        { name: 'STATUS', value: status, inline: true },
        { name: 'VOLUME', value: volumeText, inline: true },
        { name: 'LIVE SINCE', value: started, inline: true },
        separatorField(),
        { name: 'VOICE CHANNEL', value: '<#' + session.voiceChannelId + '>', inline: true },
        { name: 'STREAM SOURCE', value: host, inline: true },
        {
          name: 'STATION',
          value: session.station.temporary ? 'Direct Stream' : 'Saved Station · ID: ' + session.station.id,
          inline: true
        },
        separatorField(),
        { name: stopped ? 'LAST TRACK' : 'NOW PLAYING', value: currentTrack, inline: false },
        ...(stationInfoField.length ? [separatorField(), ...stationInfoField] : []),
        separatorField(),
        ...historyField
      )
      .setFooter({
        text: stopped
          ? 'Kirin Radio • Sesi tamat • Gunakan /radio play untuk mula semula'
          : 'Kirin Radio • Panel kawalan khas radio • Tidak berkongsi kawalan Music Player'
      })
      .setTimestamp();

    if (session.artwork?.url && isTrustedArtworkUrl(session.artwork.url)) {
      embed.setThumbnail(session.artwork.url);
    }

    const controls = [];
    if (withControls) {
      controls.push(
        new ActionRowBuilder().addComponents(
          new ButtonBuilder()
            .setCustomId('kirin_radio:pause:' + session.guildId)
            .setLabel(session.status === 'paused' ? 'Resume' : 'Pause')
            .setStyle(session.status === 'paused' ? ButtonStyle.Success : ButtonStyle.Primary)
            .setDisabled(stopped),
          new ButtonBuilder()
            .setCustomId('kirin_radio:volume_down:' + session.guildId)
            .setLabel('Vol −')
            .setStyle(ButtonStyle.Secondary)
            .setDisabled(stopped),
          new ButtonBuilder()
            .setCustomId('kirin_radio:volume_up:' + session.guildId)
            .setLabel('Vol +')
            .setStyle(ButtonStyle.Secondary)
            .setDisabled(stopped),
          new ButtonBuilder()
            .setCustomId('kirin_radio:mute:' + session.guildId)
            .setLabel(session.muted ? 'Unmute' : 'Mute')
            .setStyle(session.muted ? ButtonStyle.Success : ButtonStyle.Secondary)
            .setDisabled(stopped),
          new ButtonBuilder()
            .setCustomId('kirin_radio:stop:' + session.guildId)
            .setLabel('Stop')
            .setStyle(ButtonStyle.Danger)
            .setDisabled(stopped)
        )
      );

      const availableStations = stations(session.guildId);
      if (availableStations.length) {
        const pageSize = 24;
        const pageCount = Math.max(1, Math.ceil(availableStations.length / pageSize));
        const requestedPage = Number.isSafeInteger(session.stationPage) ? session.stationPage : 0;
        const page = Math.max(0, Math.min(requestedPage, pageCount - 1));
        const start = page * pageSize;
        const pageStations = availableStations.slice(start, start + pageSize);
        const options = pageStations.map(station => ({
          label: station.name.slice(0, 100),
          value: station.id,
          description: station.id === session.station.id ? 'Sedang dimainkan' : 'Tukar ke stesen ini',
          default: station.id === session.station.id
        }));

        if (page > 0) {
          options.push({
            label: 'Stesen sebelumnya',
            value: '__previous',
            description: 'Lihat halaman stesen sebelumnya'
          });
        }
        if (page + 1 < pageCount) {
          options.push({
            label: 'Stesen seterusnya',
            value: '__next',
            description: 'Lihat halaman stesen seterusnya'
          });
        }

        controls.push(new ActionRowBuilder().addComponents(
          new StringSelectMenuBuilder()
            .setCustomId('kirin_radio:station:' + session.guildId)
            .setPlaceholder('Pilih atau tukar stesen radio…')
            .setMinValues(1)
            .setMaxValues(1)
            .addOptions(options)
            .setDisabled(stopped)
        ));
      }
    }

    return {
      embeds: [embed],
      components: controls,
      allowedMentions: { parse: [] }
    };
  }

  function nowPlayingPayload(guildId) {
    const session = sessions.get(String(guildId));
    return session
      ? panelPayload(snapshot(session), false, false)
      : { content: 'Tiada stesen radio sedang dimainkan.' };
  }

  function applySessionVolume(session) {
    const target = session.muted ? 0 : session.volume;
    if (session.resource?.volume?.setVolume) {
      session.resource.volume.setVolume(target);
    }
  }

  function setSessionVolume(session, value) {
    session.volume = Math.max(0, Math.min(1.5, Math.round(value * 100) / 100));
    applySessionVolume(session);
    return snapshot(session);
  }

  function toggleSessionMute(session) {
    session.muted = !session.muted;
    applySessionVolume(session);
    return snapshot(session);
  }

  function toggleSessionPause(session) {
    if (session.status === 'paused') {
      if (!session.player?.unpause?.()) throw new Error('Radio tidak dapat disambung semula sekarang.');
      session.status = 'live';
    } else {
      if (!session.player?.pause?.(true)) throw new Error('Radio belum boleh dipause sekarang.');
      session.status = 'paused';
    }
    return snapshot(session);
  }

  async function reconnect(guildId) {
    const session = sessions.get(String(guildId));
    if (!session || session.stopping) throw new Error('Tiada sesi radio aktif untuk reconnect.');
    if (session.launching) throw new Error('Radio masih sedang menyediakan stream. Cuba semula sebentar lagi.');

    if (session.retryTimer) clearTimeout(session.retryTimer);
    if (session.startupTimer) clearTimeout(session.startupTimer);
    session.retryTimer = null;
    session.startupTimer = null;
    session.manualReconnect = true;
    stopMetadataReader(session);
    session.status = 'reconnecting';
    session.generation += 1;
    stopProcess(session);
    session.resource = null;
    session.liveSince = 0;
    try { session.player?.stop(true); } catch {}

    let launchError = null;
    try {
      await startStream(session, true);
    } catch (error) {
      launchError = error;
    } finally {
      session.manualReconnect = false;
    }

    if (launchError) {
      scheduleReconnect(session, launchError);
      throw launchError;
    }
    updatePanel(session);
    return snapshot(session);
  }

  async function switchStation(guildId, stationId) {
    const session = sessions.get(String(guildId));
    if (!session || session.stopping) throw new Error('Tiada sesi radio aktif untuk menukar stesen.');
    if (session.launching) throw new Error('Radio masih sedang menyediakan stream. Cuba semula sebentar lagi.');

    const availableStations = stations(guildId);
    const stationIndex = availableStations.findIndex(item => item.id === String(stationId || ''));
    if (stationIndex < 0) throw new Error('Stesen tidak dijumpai. Muat semula panel dan cuba lagi.');

    const station = availableStations[stationIndex];
    if (session.station.id === station.id && !session.station.temporary) {
      return snapshot(session);
    }

    session.station = { ...station, temporary: false };
    session.stationPage = Math.floor(stationIndex / 24);
    session.metadata = null;
    session.metadataStatus = 'checking';
    session.stationInfo = null;
    session.metadataHistory = [];
    session.metadataSupported = null;
    session.artwork = null;
    session.artworkStatus = 'unavailable';
    session.artworkRequestKey = '';
    session.liveSince = 0;
    session.reconnectCount = 0;

    await reconnect(guildId);
    return snapshot(session);
  }

  async function component(interaction) {
    const customId = String(interaction.customId || '');
    const buttonMatch = /^kirin_radio:(pause|volume_down|volume_up|mute|stop):(\d{1,24})$/.exec(customId);
    const stationMatch = /^kirin_radio:station:(\d{1,24})$/.exec(customId);
    if (!buttonMatch && !stationMatch) return false;

    const action = buttonMatch ? buttonMatch[1] : 'station';
    const guildId = buttonMatch ? buttonMatch[2] : stationMatch[1];
    if (String(interaction.guildId || '') !== guildId) {
      await interaction.reply({ content: 'Panel radio ini bukan untuk server ini.', flags: MessageFlags.Ephemeral });
      return true;
    }

    const session = sessions.get(guildId);
    if (!session || session.panelMessage?.id !== interaction.message?.id) {
      await interaction.reply({ content: 'Panel ini sudah tamat atau bukan panel radio yang aktif.', flags: MessageFlags.Ephemeral });
      return true;
    }

    const inSameVoice = interaction.member?.voice?.channel?.id === session.voiceChannelId;
    const canManage = Boolean(interaction.memberPermissions?.has(PermissionFlagsBits.ManageGuild));
    if (!inSameVoice && !canManage) {
      await interaction.reply({
        content: 'Masuk voice channel radio yang sama atau gunakan permission Manage Server untuk mengawal panel ini.',
        flags: MessageFlags.Ephemeral
      });
      return true;
    }

    try {
      if (action === 'station') {
        const selected = String(interaction.values?.[0] || '');
        if (selected === '__next' || selected === '__previous') {
          const availableStations = stations(guildId);
          const pageCount = Math.max(1, Math.ceil(availableStations.length / 24));
          const currentPage = Number.isSafeInteger(session.stationPage) ? session.stationPage : 0;
          session.stationPage = selected === '__next'
            ? Math.min(pageCount - 1, currentPage + 1)
            : Math.max(0, currentPage - 1);
          await interaction.update(panelPayload(snapshot(session)));
          return true;
        }

        const targetStation = stations(guildId).find(item => item.id === selected);
        if (!targetStation) {
          await interaction.reply({
            content: 'Stesen tidak dijumpai. Senarai stesen mungkin sudah berubah; gunakan semula dropdown.',
            flags: MessageFlags.Ephemeral
          });
          return true;
        }
        if (session.station.id === targetStation.id && !session.station.temporary) {
          await interaction.reply({ content: 'Stesen itu sedang dimainkan sekarang.', flags: MessageFlags.Ephemeral });
          return true;
        }

        await interaction.deferUpdate();
        await switchStation(guildId, targetStation.id);
        return true;
      }

      if (action === 'stop') {
        await interaction.deferUpdate();
        stop(guildId);
        return true;
      }
      if (action === 'pause') toggleSessionPause(session);
      else if (action === 'volume_down') setSessionVolume(session, session.volume - 0.1);
      else if (action === 'volume_up') setSessionVolume(session, session.volume + 0.1);
      else if (action === 'mute') toggleSessionMute(session);

      await interaction.update(panelPayload(snapshot(session)));
      return true;
    } catch (error) {
      const payload = {
        content: 'Kawalan Radio gagal: ' + String(error?.message || error).slice(0, 500),
        flags: MessageFlags.Ephemeral,
        allowedMentions: { parse: [] }
      };
      if (interaction.deferred || interaction.replied) {
        await interaction.followUp(payload).catch(() => {});
      } else {
        await interaction.reply(payload).catch(() => {});
      }
      return true;
    }
  }

  function listPayload(guildId) {
    const items = stations(guildId);
    const embed = new EmbedBuilder()
      .setColor(0x5865F2)
      .setTitle('KIRIN RADIO • STATION LIST')
      .setDescription(items.length
        ? items.map((item, index) => '**' + (index + 1) + '. ' + escapeMarkdown(item.name) + '**\nID: ' + item.id).join('\n\n')
        : 'Belum ada stesen. Admin boleh tambah URL stream melalui /radio add.')
      .setFooter({ text: items.length + '/' + MAX_STATIONS_PER_GUILD + ' stesen • /radio play untuk mula' });
    return { embeds: [embed], allowedMentions: { parse: [] } };
  }

  async function handleInteraction(interaction, musicState) {
    const subcommand = interaction.options.getSubcommand();
    const guildId = interaction.guildId;
    try {
      if (subcommand === 'list') {
        await interaction.reply({ ...listPayload(guildId), flags: MessageFlags.Ephemeral });
        return;
      }
      if (subcommand === 'nowplaying') {
        await interaction.reply({ ...nowPlayingPayload(guildId), flags: MessageFlags.Ephemeral });
        return;
      }
      if (subcommand === 'add') {
        if (!interaction.memberPermissions?.has(PermissionFlagsBits.ManageGuild)) {
          await interaction.reply({ content: 'Tambah stesen memerlukan permission Manage Server.', flags: MessageFlags.Ephemeral });
          return;
        }
        await interaction.deferReply({ flags: MessageFlags.Ephemeral });
        const station = await addStation(guildId, interaction.options.getString('name', true), interaction.options.getString('url', true));
        await interaction.editReply('Stesen **' + escapeMarkdown(station.name) + '** ditambah. ID: ' + station.id);
        return;
      }
      if (subcommand === 'remove') {
        if (!interaction.memberPermissions?.has(PermissionFlagsBits.ManageGuild)) {
          await interaction.reply({ content: 'Buang stesen memerlukan permission Manage Server.', flags: MessageFlags.Ephemeral });
          return;
        }
        const removed = removeStation(guildId, interaction.options.getString('station_id', true));
        await interaction.reply({
          content: removed ? 'Stesen **' + escapeMarkdown(removed.name) + '** dibuang.' : 'ID stesen tidak dijumpai.',
          flags: MessageFlags.Ephemeral
        });
        return;
      }
      if (subcommand === 'play') {
        await interaction.deferReply();
        const source = interaction.options.getString('source') ||
          interaction.options.getString('station_id');
        const session = await play(interaction, source, musicState);
        const panelMessage = await interaction.editReply(panelPayload(session));
        setPanelMessage(guildId, panelMessage);
        return;
      }
      if (subcommand === 'reconnect') {
        const session = sessions.get(String(guildId));
        if (!session) {
          await interaction.reply({ content: 'Tiada sesi radio aktif untuk reconnect.', flags: MessageFlags.Ephemeral });
          return;
        }
        const inSameVoice = interaction.member?.voice?.channel?.id === session.voiceChannelId;
        if (!inSameVoice && !interaction.memberPermissions?.has(PermissionFlagsBits.ManageGuild)) {
          await interaction.reply({
            content: 'Masuk voice channel radio yang sama atau gunakan permission Manage Server untuk reconnect.',
            flags: MessageFlags.Ephemeral
          });
          return;
        }
        await interaction.deferReply({ flags: MessageFlags.Ephemeral });
        await reconnect(guildId);
        await interaction.editReply('Sambungan radio berjaya dimulakan semula.');
        return;
      }

      if (subcommand === 'stop') {
        const session = sessions.get(String(guildId));
        if (!session) {
          await interaction.reply({ content: 'Tiada radio sedang dimainkan.', flags: MessageFlags.Ephemeral });
          return;
        }
        const inSameVoice = interaction.member?.voice?.channel?.id === session.voiceChannelId;
        if (!inSameVoice && !interaction.memberPermissions?.has(PermissionFlagsBits.ManageGuild)) {
          await interaction.reply({ content: 'Masuk voice channel radio yang sama atau gunakan permission Manage Server untuk menghentikannya.', flags: MessageFlags.Ephemeral });
          return;
        }
        stop(guildId);
        await interaction.reply({ content: 'Radio dihentikan dan sambungan voice ditutup.', flags: MessageFlags.Ephemeral });
        return;
      }
      await interaction.reply({ content: 'Subcommand radio tidak dikenali.', flags: MessageFlags.Ephemeral });
    } catch (error) {
      const content = 'Radio gagal: ' + String(error?.message || error).slice(0, 1500);
      if (interaction.deferred || interaction.replied) await interaction.editReply({ content, embeds: [], components: [] }).catch(() => {});
      else await interaction.reply({ content, flags: MessageFlags.Ephemeral }).catch(() => {});
    }
  }

  async function handlePrefix(message, rawArgs, musicState) {
    const parts = String(rawArgs || '').trim().split(/\s+/).filter(Boolean);
    const sub = (parts.shift() || 'help').toLowerCase();
    const args = parts.join(' ').trim();
    const requireAdmin = () => Boolean(message.member?.permissions?.has(PermissionFlagsBits.ManageGuild));
    try {
      if (sub === 'help') {
        await message.reply('Radio: ~radio list, ~radio play <URL atau Station ID>, ~radio nowplaying, ~radio reconnect, ~radio stop, ~radio add Nama | URL, ~radio remove <ID>.');
        return true;
      }
      if (sub === 'list') {
        await message.reply(listPayload(message.guildId));
        return true;
      }
      if (sub === 'now' || sub === 'nowplaying') {
        await message.reply(nowPlayingPayload(message.guildId));
        return true;
      }
      if (sub === 'add') {
        if (!requireAdmin()) {
          await message.reply('Tambah stesen memerlukan permission Manage Server.');
          return true;
        }
        const separator = args.indexOf('|');
        if (separator < 1 || separator >= args.length - 1) {
          await message.reply('Gunakan ~radio add Nama Stesen | https://host/stream.');
          return true;
        }
        const station = await addStation(message.guildId, args.slice(0, separator), args.slice(separator + 1));
        await message.reply('Stesen **' + escapeMarkdown(station.name) + '** ditambah. ID: ' + station.id);
        return true;
      }
      if (sub === 'remove') {
        if (!requireAdmin()) {
          await message.reply('Buang stesen memerlukan permission Manage Server.');
          return true;
        }
        const removed = removeStation(message.guildId, args);
        await message.reply(removed ? 'Stesen **' + escapeMarkdown(removed.name) + '** dibuang.' : 'ID stesen tidak dijumpai.');
        return true;
      }
      if (sub === 'play') {
        const session = await play(message, args, musicState);
        const panelMessage = await message.reply(panelPayload(session));
        setPanelMessage(message.guildId, panelMessage);
        return true;
      }
      if (sub === 'reconnect') {
        const session = sessions.get(String(message.guildId));
        if (!session) {
          await message.reply('Tiada sesi radio aktif untuk reconnect.');
          return true;
        }
        const inSameVoice = message.member?.voice?.channel?.id === session.voiceChannelId;
        if (!inSameVoice && !requireAdmin()) {
          await message.reply('Masuk voice channel radio yang sama atau gunakan permission Manage Server untuk reconnect.');
          return true;
        }
        await reconnect(message.guildId);
        await message.reply('Sambungan radio berjaya dimulakan semula.');
        return true;
      }

      if (sub === 'stop') {
        const session = sessions.get(String(message.guildId));
        if (!session) {
          await message.reply('Tiada radio sedang dimainkan.');
          return true;
        }
        const inSameVoice = message.member?.voice?.channel?.id === session.voiceChannelId;
        if (!inSameVoice && !requireAdmin()) {
          await message.reply('Masuk voice channel radio yang sama atau gunakan permission Manage Server untuk menghentikannya.');
          return true;
        }
        stop(message.guildId);
        await message.reply('Radio dihentikan dan sambungan voice ditutup.');
        return true;
      }
      await message.reply('Subcommand tidak dikenali. Gunakan ~radio help.');
      return true;
    } catch (error) {
      await message.reply('Radio gagal: ' + String(error?.message || error).slice(0, 1500));
      return true;
    }
  }

  function shutdown() {
    for (const session of [...sessions.values()]) teardown(session);
  }

  return {
    addStation, removeStation, stations, play, stop, isActive,
    nowPlayingPayload, listPayload, panelPayload, setPanelMessage, handleInteraction, handlePrefix, component, reconnect, shutdown
  };
}

const manager = createRadioManager();

module.exports = {
  ...manager,
  createRadioManager,
  isPublicIp,
  validateRadioUrl,
  ffmpegArguments,
  parseIcyMetadataBlock,
  parseIcyStationInfo,
  lookupTrackArtwork,
  isTrustedArtworkUrl,
  createIcyMetadataParser,
  MAX_STATIONS_PER_GUILD
};
