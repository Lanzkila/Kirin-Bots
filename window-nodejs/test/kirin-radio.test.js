'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const { EventEmitter } = require('node:events');
const { PassThrough } = require('node:stream');

const {
  createRadioManager,
  isPublicIp,
  validateRadioUrl,
  ffmpegArguments,
  createIcyMetadataParser,
  parseIcyStationInfo,
  parseIcyMetadataBlock,
  lookupTrackArtwork
} = require('../src/kirin-radio');

test('blocks private, loopback, link-local and reserved addresses', () => {
  for (const address of [
    '0.0.0.0', '10.1.2.3', '100.64.0.1', '127.0.0.1', '169.254.1.2',
    '172.16.0.1', '172.31.255.254', '192.0.2.1', '192.168.1.1',
    '198.18.0.1', '203.0.113.8', '224.0.0.1', '::', '::1',
    '::ffff:127.0.0.1', 'fc00::1', 'fd12::1', 'fe80::1', 'ff02::1',
    '2001:db8::1'
  ]) {
    assert.equal(isPublicIp(address), false, address);
  }
});

test('allows public IPv4 and IPv6 stream hosts', () => {
  assert.equal(isPublicIp('8.8.8.8'), true);
  assert.equal(isPublicIp('93.184.216.34'), true);
  assert.equal(isPublicIp('2606:4700:4700::1111'), true);
});

test('accepts HTTP/HTTPS domains only after all DNS answers are public', async () => {
  const lookup = async host => {
    assert.equal(host, 'radio.example.org');
    return [{ address: '93.184.216.34', family: 4 }];
  };
  assert.equal(
    await validateRadioUrl('https://radio.example.org:8443/live.mp3', lookup),
    'https://radio.example.org:8443/live.mp3'
  );
  await assert.rejects(
    validateRadioUrl('https://radio.example.org/live', async () => [
      { address: '93.184.216.34', family: 4 },
      { address: '10.0.0.5', family: 4 }
    ]),
    /alamat IP awam/
  );
});

test('rejects unsupported protocols, credentials, local hosts and private IP literals', async () => {
  await assert.rejects(validateRadioUrl('file:///etc/passwd'), /HTTP atau HTTPS/);
  await assert.rejects(validateRadioUrl('https://user:pass@radio.example.org/live'), /username atau password/);
  await assert.rejects(validateRadioUrl('http://localhost:8000/stream'), /tempatan atau reserved/);
  await assert.rejects(validateRadioUrl('http://192.168.1.20:8000/stream'), /private, loopback atau reserved/);
  await assert.rejects(validateRadioUrl('https://radio.example.org/live', async () => {
    throw new Error('DNS failure');
  }), /DNS/);
});

test('parses ICY metadata packets across arbitrary network chunk boundaries', () => {
  const buildFrame = (interval, title) => {
    const raw = Buffer.from("StreamTitle='" + title + "';", 'utf8');
    const paddedLength = Math.ceil(raw.length / 16) * 16;
    const padded = Buffer.alloc(paddedLength);
    raw.copy(padded);
    return Buffer.concat([Buffer.alloc(interval, 0x55), Buffer.from([paddedLength / 16]), padded]);
  };

  const results = [];
  const parser = createIcyMetadataParser(5, metadata => results.push(metadata));
  const stream = Buffer.concat([
    buildFrame(5, 'Queen - Dont Stop Me Now'),
    buildFrame(5, 'Coldplay - Yellow')
  ]);

  for (let offset = 0; offset < stream.length; offset += 7) {
    parser.push(stream.subarray(offset, Math.min(offset + 7, stream.length)));
  }

  assert.deepEqual(results, [
    { streamTitle: 'Queen - Dont Stop Me Now', artist: 'Queen', title: 'Dont Stop Me Now' },
    { streamTitle: 'Coldplay - Yellow', artist: 'Coldplay', title: 'Yellow' }
  ]);
});

test('parses escaped ICY titles and station response headers', () => {
  const raw = Buffer.from("StreamTitle='Guns N Roses - Dont Stop';", 'utf8');
  assert.deepEqual(parseIcyMetadataBlock(raw), {
    streamTitle: 'Guns N Roses - Dont Stop',
    artist: 'Guns N Roses',
    title: 'Dont Stop'
  });

  const quoted = parseIcyMetadataBlock(Buffer.from(String.raw`StreamTitle="Artist \"Live\" - Track";`));
  assert.equal(quoted.streamTitle, 'Artist "Live" - Track');

  assert.deepEqual(parseIcyStationInfo({
    'icy-name': 'Kirin Test FM',
    'icy-genre': 'Pop / Hits',
    'icy-br': '128',
    'icy-description': 'Music all day'
  }), {
    name: 'Kirin Test FM',
    genre: 'Pop / Hits',
    description: 'Music all day',
    bitrate: 128
  });
  assert.equal(parseIcyStationInfo({}), null);
});

test('finds artwork only for an exact artist and track match', async () => {
  let requestedUrl = null;
  const fetchMock = async (url, options) => {
    requestedUrl = new URL(url);
    assert.equal(options.headers.Accept, 'application/json');
    return {
      ok: true,
      json: async () => ({
        results: [
          {
            artistName: 'Wrong Artist',
            trackName: 'Hello',
            artworkUrl100: 'https://is1-ssl.mzstatic.com/image/100x100bb.jpg'
          },
          {
            artistName: 'Adele',
            trackName: 'Hello',
            collectionName: '25',
            artworkUrl100: 'https://is1-ssl.mzstatic.com/image/100x100bb.jpg'
          }
        ]
      })
    };
  };

  const artwork = await lookupTrackArtwork('Adele', 'Hello', fetchMock);
  assert.equal(requestedUrl.hostname, 'itunes.apple.com');
  assert.equal(artwork.artist, 'Adele');
  assert.equal(artwork.title, 'Hello');
  assert.equal(artwork.album, '25');
  assert.match(artwork.url, /600x600bb/);

  const wrongHost = await lookupTrackArtwork('Adele', 'Hello', async () => ({
    ok: true,
    json: async () => ({
      results: [{
        artistName: 'Adele',
        trackName: 'Hello',
        artworkUrl100: 'https://example.com/100x100bb.jpg'
      }]
    })
  }));
  assert.equal(wrongHost, null);

  const titleOnly = await lookupTrackArtwork('', 'Hello', async () => ({
    ok: true,
    json: async () => ({
      results: [{
        artistName: 'Adele',
        trackName: 'Hello',
        artworkUrl100: 'https://is1-ssl.mzstatic.com/image/100x100bb.jpg'
      }]
    })
  }));
  assert.equal(titleOnly.artist, 'Adele');
  assert.equal(titleOnly.title, 'Hello');
  assert.match(titleOnly.url, /600x600bb/);
});

test('rejects invalid ICY metadata intervals', () => {
  assert.throws(() => createIcyMetadataParser(0, () => {}), /icy-metaint/);
  assert.throws(() => createIcyMetadataParser(10_000_001, () => {}), /icy-metaint/);
});

test('builds a restricted FFmpeg HTTP stream to Discord PCM pipeline', () => {
  const args = ffmpegArguments('https://radio.example.org/live.m3u8');
  assert.ok(args.includes('-protocol_whitelist'));
  assert.ok(args.includes('http,https,tcp,tls,crypto'));
  assert.ok(args.includes('https://radio.example.org/live.m3u8'));
  assert.ok(args.includes('s16le'));
  assert.ok(args.includes('48000'));
  assert.ok(args.includes('pipe:1'));
  assert.ok(!args.includes('file'));
  assert.ok(!args.includes('pipe:0'));
});

function makeTemporaryDirectory() {
  return fs.mkdtempSync(path.join(os.tmpdir(), 'kirin-radio-test-'));
}

function unusedMetadataRequest() {
  const request = new EventEmitter();
  request.setTimeout = () => request;
  request.destroy = () => { request.destroyed = true; return request; };
  return request;
}

test('persists stations per guild, rejects duplicates and removes by station ID', async t => {
  const directory = makeTemporaryDirectory();
  t.after(() => fs.rmSync(directory, { recursive: true, force: true }));
  const stationFile = path.join(directory, 'data', 'radio-stations.json');
  const manager = createRadioManager({
    stationFile,
    lookupHost: async () => [{ address: '93.184.216.34', family: 4 }]
  });

  const station = await manager.addStation('guild-a', 'Radio Test', 'https://radio.example.org/live');
  assert.match(station.id, /^[a-f0-9]{8}$/);
  assert.equal(manager.stations('guild-a').length, 1);
  assert.equal(manager.stations('guild-b').length, 0);
  await assert.rejects(
    manager.addStation('guild-a', 'Duplicate', 'https://radio.example.org/live'),
    /sudah berada/
  );

  const restored = createRadioManager({
    stationFile,
    lookupHost: async () => [{ address: '93.184.216.34', family: 4 }]
  });
  assert.equal(restored.stations('guild-a')[0].name, 'Radio Test');
  assert.equal(restored.removeStation('guild-a', 'not-found'), null);
  assert.equal(restored.removeStation('guild-a', station.id).name, 'Radio Test');
  assert.equal(restored.stations('guild-a').length, 0);
});

function fakeVoiceApi() {
  const players = [];
  const connection = new EventEmitter();
  connection.subscribe = player => {
    connection.subscribedPlayer = player;
    return { player };
  };
  connection.destroy = () => {
    connection.destroyed = true;
    connection.emit('stateChange', { status: 'ready' }, { status: 'destroyed' });
  };

  const voiceApi = {
    AudioPlayerStatus: { Idle: 'idle', Playing: 'playing' },
    VoiceConnectionStatus: { Ready: 'ready', Destroyed: 'destroyed' },
    NoSubscriberBehavior: { Pause: 'pause' },
    StreamType: { Raw: 'raw' },
    joinVoiceChannel: () => connection,
    entersState: async () => connection,
    createAudioPlayer: () => {
      const player = new EventEmitter();
      player.state = { status: 'idle' };
      player.play = resource => {
        player.resource = resource;
        player.state.status = 'buffering';
      };
      player.stop = () => {
        player.state.status = 'idle';
        player.emit('idle');
        return true;
      };
      player.pause = () => {
        player.state.status = 'paused';
        return true;
      };
      player.unpause = () => {
        player.state.status = 'playing';
        return true;
      };
      players.push(player);
      return player;
    },
    createAudioResource: (stream, options) => ({
      stream,
      options,
      volume: {
        value: 1,
        setVolume(value) { this.value = value; }
      }
    })
  };
  return { voiceApi, connection, players };
}

function fakeChildProcess() {
  const child = new EventEmitter();
  child.stdout = new PassThrough();
  child.stderr = new PassThrough();
  child.killed = false;
  child.exitCode = null;
  child.signalCode = null;
  child.kill = () => {
    child.killed = true;
    child.signalCode = 'SIGTERM';
    child.emit('close', null, 'SIGTERM');
    child.stdout.destroy();
    child.stderr.destroy();
    return true;
  };
  return child;
}

test('starts radio in its own player and fully cleans up process and voice connection', async t => {
  const directory = makeTemporaryDirectory();
  t.after(() => fs.rmSync(directory, { recursive: true, force: true }));
  const { voiceApi, connection, players } = fakeVoiceApi();
  const child = fakeChildProcess();
  const spawnCalls = [];
  const manager = createRadioManager({
    stationFile: path.join(directory, 'stations.json'),
    lookupHost: async () => [{ address: '93.184.216.34', family: 4 }],
    voiceApi,
    requestMetadata: unusedMetadataRequest,
    ffmpegPath: 'ffmpeg-test',
    spawnProcess: (...args) => {
      spawnCalls.push(args);
      queueMicrotask(() => child.emit('spawn'));
      return child;
    }
  });

  const station = await manager.addStation('guild-a', 'Test Radio', 'https://radio.example.org/live');
  const context = {
    guildId: 'guild-a',
    guild: { voiceAdapterCreator: {} },
    member: { voice: { channel: { id: 'voice-a' } } }
  };
  const musicState = {
    connection: null,
    current: null,
    queue: [],
    player: { state: { status: 'idle' } }
  };

  const session = await manager.play(context, station.id, musicState);
  assert.equal(session.status, 'buffering');
  assert.equal(manager.isActive('guild-a'), true);
  assert.equal(players.length, 1);
  assert.equal(connection.subscribedPlayer, players[0]);
  assert.equal(spawnCalls.length, 1);
  assert.equal(spawnCalls[0][0], 'ffmpeg-test');
  assert.ok(spawnCalls[0][1].includes(station.url));

  const stopped = manager.stop('guild-a');
  assert.equal(stopped.station.id, station.id);
  assert.equal(manager.isActive('guild-a'), false);
  assert.equal(child.killed, true);
  assert.equal(connection.destroyed, true);
  assert.equal(manager.stop('guild-a'), null);
});

test('plays a direct stream URL without adding it to the saved station list', async t => {
  const directory = makeTemporaryDirectory();
  t.after(() => fs.rmSync(directory, { recursive: true, force: true }));
  const { voiceApi, connection } = fakeVoiceApi();
  const child = fakeChildProcess();
  const spawnCalls = [];
  const manager = createRadioManager({
    stationFile: path.join(directory, 'stations.json'),
    lookupHost: async () => [{ address: '93.184.216.34', family: 4 }],
    voiceApi,
    requestMetadata: unusedMetadataRequest,
    ffmpegPath: 'ffmpeg-test',
    spawnProcess: (...args) => {
      spawnCalls.push(args);
      queueMicrotask(() => child.emit('spawn'));
      return child;
    }
  });

  const context = {
    guildId: 'guild-a',
    guild: { voiceAdapterCreator: {} },
    member: { voice: { channel: { id: 'voice-a' } } }
  };
  const musicState = {
    connection: null,
    current: null,
    queue: [],
    player: { state: { status: 'idle' } }
  };
  const streamUrl = 'https://radio.example.org/live';

  const session = await manager.play(context, streamUrl, musicState);
  assert.equal(session.station.id, null);
  assert.equal(session.station.temporary, true);
  assert.equal(session.station.name, 'Radio: radio.example.org');
  assert.equal(session.station.url, streamUrl);
  assert.equal(manager.stations('guild-a').length, 0);
  assert.equal(spawnCalls.length, 1);
  assert.ok(spawnCalls[0][1].includes(streamUrl));

  const payload = manager.panelPayload(session);
  assert.equal(
    payload.embeds[0].data.fields.find(field => field.name === 'STATION').value,
    'Direct Stream'
  );

  manager.stop('guild-a');
  assert.equal(child.killed, true);
  assert.equal(connection.destroyed, true);
});


test('reads live ICY StreamTitle metadata into the dedicated radio panel', async t => {
  const directory = makeTemporaryDirectory();
  t.after(() => fs.rmSync(directory, { recursive: true, force: true }));
  const { voiceApi, connection } = fakeVoiceApi();
  const child = fakeChildProcess();
  let metadataRequestCount = 0;
  let metadataResponse = null;
  const manager = createRadioManager({
    stationFile: path.join(directory, 'stations.json'),
    lookupHost: async () => [{ address: '93.184.216.34', family: 4 }],
    voiceApi,
    ffmpegPath: 'ffmpeg-test',
    artworkLookup: async (artist, title) => ({
      url: 'https://is1-ssl.mzstatic.com/image/600x600bb.jpg',
      album: '25', artist, title
    }),
    spawnProcess: () => {
      queueMicrotask(() => child.emit('spawn'));
      return child;
    },
    requestMetadata: (url, requestOptions) => {
      metadataRequestCount += 1;
      assert.equal(url.hostname, 'radio.example.org');
      assert.equal(requestOptions.headers['Icy-MetaData'], '1');
      const request = new EventEmitter();
      request.setTimeout = () => request;
      request.destroy = () => {
        request.destroyed = true;
        metadataResponse?.destroy();
        return request;
      };
      queueMicrotask(() => {
        if (request.destroyed) return;
        metadataResponse = new PassThrough();
        metadataResponse.statusCode = 200;
        metadataResponse.headers = {
          'icy-metaint': '4',
          'icy-name': 'Kirin Test FM',
          'icy-genre': 'Pop / Hits',
          'icy-br': '128',
          'icy-description': 'Music all day'
        };
        request.emit('response', metadataResponse);
        const raw = Buffer.from("StreamTitle='Adele - Hello';", 'utf8');
        const paddedLength = Math.ceil(raw.length / 16) * 16;
        const padded = Buffer.alloc(paddedLength);
        raw.copy(padded);
        const nextRaw = Buffer.from("StreamTitle='Coldplay - Yellow';", 'utf8');
        const nextPaddedLength = Math.ceil(nextRaw.length / 16) * 16;
        const nextPadded = Buffer.alloc(nextPaddedLength);
        nextRaw.copy(nextPadded);
        metadataResponse.write(Buffer.concat([
          Buffer.alloc(4, 0x44),
          Buffer.from([paddedLength / 16]),
          padded,
          Buffer.alloc(4, 0x45),
          Buffer.from([nextPaddedLength / 16]),
          nextPadded
        ]));
      });
      return request;
    }
  });

  const context = {
    guildId: 'guild-metadata',
    guild: { voiceAdapterCreator: {} },
    member: { voice: { channel: { id: 'voice-metadata' } } }
  };
  const musicState = {
    connection: null,
    current: null,
    queue: [],
    player: { state: { status: 'idle' } }
  };

  await manager.play(context, 'https://radio.example.org/live', musicState);
  await new Promise(resolve => setImmediate(resolve));
  await new Promise(resolve => setImmediate(resolve));

  const payload = manager.nowPlayingPayload('guild-metadata');
  const fields = payload.embeds[0].data.fields;
  assert.equal(metadataRequestCount, 1);
  const currentTrack = fields.find(field => field.name === 'NOW PLAYING').value;
  assert.match(currentTrack, /Coldplay/);
  assert.match(currentTrack, /Yellow/);
  assert.match(fields.find(field => field.name === 'STATION INFO').value, /Kirin Test FM/);
  assert.match(fields.find(field => field.name === 'STATION INFO').value, /128 kbps/);
  const nowPlayingIndex = fields.findIndex(field => field.name === 'NOW PLAYING');
  const stationInfoIndex = fields.findIndex(field => field.name === 'STATION INFO');
  const recentTracksIndex = fields.findIndex(field => field.name === 'RECENT TRACKS · LAST 5');
  assert.equal(fields[nowPlayingIndex + 1].name, '\u200b');
  assert.equal(fields[stationInfoIndex + 1].name, '\u200b');
  assert.equal(fields[recentTracksIndex - 1].name, '\u200b');
  const history = fields.find(field => field.name === 'RECENT TRACKS · LAST 5').value;
  assert.match(history, /Coldplay — Yellow/);
  assert.match(history, /Adele — Hello/);
  assert.equal(payload.embeds[0].data.thumbnail.url, 'https://is1-ssl.mzstatic.com/image/600x600bb.jpg');

  manager.stop('guild-metadata');
  assert.equal(child.killed, true);
  assert.equal(connection.destroyed, true);
});

test('rejects unsupported stream protocols and unknown station IDs before joining voice', async t => {
  const directory = makeTemporaryDirectory();
  t.after(() => fs.rmSync(directory, { recursive: true, force: true }));
  const { voiceApi } = fakeVoiceApi();
  let joined = false;
  const manager = createRadioManager({
    stationFile: path.join(directory, 'stations.json'),
    lookupHost: async () => [{ address: '93.184.216.34', family: 4 }],
    voiceApi: {
      ...voiceApi,
      joinVoiceChannel: (...args) => {
        joined = true;
        return voiceApi.joinVoiceChannel(...args);
      }
    }
  });
  const context = {
    guildId: 'guild-a',
    guild: { voiceAdapterCreator: {} },
    member: { voice: { channel: { id: 'voice-a' } } }
  };
  const musicState = {
    connection: null,
    current: null,
    queue: [],
    player: { state: { status: 'idle' } }
  };

  await assert.rejects(manager.play(context, 'rtmp://radio.example.org/live', musicState), /HTTP atau HTTPS/);
  await assert.rejects(manager.play(context, 'unknown1', musicState), /Station ID tidak dijumpai/);
  assert.equal(joined, false);
});

test('creates a dedicated radio panel with independent playback and volume controls', async t => {
  const directory = makeTemporaryDirectory();
  t.after(() => fs.rmSync(directory, { recursive: true, force: true }));
  const { voiceApi, players } = fakeVoiceApi();
  const children = [];
  const manager = createRadioManager({
    stationFile: path.join(directory, 'stations.json'),
    lookupHost: async () => [{ address: '93.184.216.34', family: 4 }],
    voiceApi,
    requestMetadata: unusedMetadataRequest,
    ffmpegPath: 'ffmpeg-test',
    spawnProcess: () => {
      const child = fakeChildProcess();
      children.push(child);
      queueMicrotask(() => child.emit('spawn'));
      return child;
    }
  });
  const station = await manager.addStation('12345678901234567', 'Panel Radio', 'https://radio.example.org/live');
  const secondStation = await manager.addStation('12345678901234567', 'Alternative Radio', 'https://radio.example.org/alternative');
  const context = {
    guildId: '12345678901234567',
    guild: { voiceAdapterCreator: {} },
    member: { voice: { channel: { id: 'voice-a' } } }
  };
  const session = await manager.play(context, station.id, {
    connection: null, current: null, queue: [], player: { state: { status: 'idle' } }
  });
  const panelMessage = { id: 'panel-radio-1', edit: async payload => { panelMessage.payload = payload; } };
  manager.setPanelMessage('12345678901234567', panelMessage);

  const panel = manager.panelPayload(session);
  const rows = panel.components.map(row => row.toJSON());
  assert.equal(rows.length, 2);
  assert.deepEqual(rows[0].components.map(button => button.label), ['Pause', 'Vol −', 'Vol +', 'Mute', 'Stop']);
  assert.equal(rows[1].components.length, 1);
  assert.equal(rows[1].components[0].type, 3);
  assert.equal(rows[1].components[0].custom_id, 'kirin_radio:station:12345678901234567');
  assert.deepEqual(rows[1].components[0].options.map(option => option.value), [station.id, secondStation.id]);
  assert.equal(rows[1].components[0].options[0].default, true);
  assert.deepEqual(rows[0].components.map(button => button.custom_id), [
    'kirin_radio:pause:12345678901234567',
    'kirin_radio:volume_down:12345678901234567',
    'kirin_radio:volume_up:12345678901234567',
    'kirin_radio:mute:12345678901234567',
    'kirin_radio:stop:12345678901234567'
  ]);
  assert.equal(panel.embeds[0].data.title, 'KIRIN RADIO • LIVE PLAYER');
  assert.equal(panel.embeds[0].data.fields.find(field => field.name === 'VOLUME').value, '70%');
  assert.deepEqual(
    panel.embeds[0].data.fields.map(field => [field.name, field.inline]),
    [
      ['STATUS', true],
      ['VOLUME', true],
      ['LIVE SINCE', true],
      ['\u200b', false],
      ['VOICE CHANNEL', true],
      ['STREAM SOURCE', true],
      ['STATION', true],
      ['\u200b', false],
      ['NOW PLAYING', false],
      ['\u200b', false],
      ['RECENT TRACKS · LAST 5', false]
    ]
  );
  assert.equal(panel.embeds[0].data.thumbnail, undefined);

  const stoppedPanel = manager.panelPayload(session, true);
  const stoppedFields = stoppedPanel.embeds[0].data.fields;
  assert.equal(stoppedPanel.embeds[0].data.title, 'KIRIN RADIO • SESSION ENDED');
  assert.match(stoppedPanel.embeds[0].data.description, /Sesi radio tamat/);
  assert.match(stoppedPanel.embeds[0].data.description, /Radio dihentikan/);
  assert.equal(stoppedFields.find(field => field.name === 'STATUS').value, 'SESSION ENDED');
  assert.equal(stoppedFields.find(field => field.name === 'LAST TRACK').value, 'Tiada metadata lagu direkodkan.');
  const stoppedRows = stoppedPanel.components.map(row => row.toJSON());
  assert.ok(stoppedRows[0].components.every(button => button.disabled));
  assert.equal(stoppedRows[1].components[0].disabled, true);

  const makeInteraction = action => {
    const interaction = {
      customId: 'kirin_radio:' + action + ':12345678901234567',
      guildId: '12345678901234567',
      message: panelMessage,
      member: { voice: { channel: { id: 'voice-a' } } },
      memberPermissions: { has: () => false },
      values: [],
      isButton: () => true,
      isStringSelectMenu: () => action === 'station',
      update: async payload => { interaction.updated = payload; },
      deferUpdate: async () => { interaction.deferred = true; },
      reply: async payload => { interaction.replied = payload; },
      followUp: async payload => { interaction.followed = payload; }
    };
    return interaction;
  };

  let interaction = makeInteraction('volume_up');
  await manager.component(interaction);
  assert.equal(interaction.updated.embeds[0].data.fields.find(field => field.name === 'VOLUME').value, '80%');
  assert.equal(players[0].resource.volume.value, 0.8);

  interaction = makeInteraction('mute');
  await manager.component(interaction);
  assert.equal(interaction.updated.embeds[0].data.fields.find(field => field.name === 'VOLUME').value, 'MUTED');
  assert.equal(players[0].resource.volume.value, 0);

  interaction = makeInteraction('mute');
  await manager.component(interaction);
  assert.equal(players[0].resource.volume.value, 0.8);

  interaction = makeInteraction('pause');
  await manager.component(interaction);
  assert.equal(interaction.updated.embeds[0].data.fields.find(field => field.name === 'STATUS').value, 'PAUSED');

  interaction = makeInteraction('pause');
  await manager.component(interaction);
  assert.equal(interaction.updated.embeds[0].data.fields.find(field => field.name === 'STATUS').value, 'LIVE');

  interaction = makeInteraction('station');
  interaction.values = [secondStation.id];
  await manager.component(interaction);
  assert.equal(interaction.deferred, true);
  assert.equal(children.length, 2);
  assert.equal(children[0].killed, true);
  assert.ok(manager.isActive('12345678901234567'));
  assert.equal(panelMessage.payload.embeds[0].data.fields.find(field => field.name === 'STATION').value,
    'Saved Station · ID: ' + secondStation.id);

  interaction = makeInteraction('volume_down');
  interaction.member.voice.channel.id = 'other-voice';
  await manager.component(interaction);
  assert.equal(interaction.replied.content.includes('Masuk voice channel'), true);

  manager.stop('12345678901234567');
  assert.equal(children[1].killed, true);
  assert.equal(panelMessage.payload.embeds[0].data.title, 'KIRIN RADIO • SESSION ENDED');
  assert.match(panelMessage.payload.embeds[0].data.description, /Sesi radio tamat/);
});

test('refuses to start radio while the Music Player owns an active voice session', async t => {
  const directory = makeTemporaryDirectory();
  t.after(() => fs.rmSync(directory, { recursive: true, force: true }));
  const { voiceApi } = fakeVoiceApi();
  let spawned = false;
  const manager = createRadioManager({
    stationFile: path.join(directory, 'stations.json'),
    lookupHost: async () => [{ address: '93.184.216.34', family: 4 }],
    voiceApi,
    spawnProcess: () => {
      spawned = true;
      return fakeChildProcess();
    }
  });

  const station = await manager.addStation('guild-a', 'Test Radio', 'https://radio.example.org/live');
  const context = {
    guildId: 'guild-a',
    guild: { voiceAdapterCreator: {} },
    member: { voice: { channel: { id: 'voice-a' } } }
  };
  await assert.rejects(manager.play(context, station.id, {
    connection: {},
    current: null,
    queue: [],
    player: { state: { status: 'idle' } }
  }), /Music Player masih/);
  assert.equal(spawned, false);
});
