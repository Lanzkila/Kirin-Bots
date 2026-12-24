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
  ffmpegArguments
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
      players.push(player);
      return player;
    },
    createAudioResource: stream => ({ stream })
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

test('plays a direct stream URL temporarily without saving it', async t => {
  const directory = makeTemporaryDirectory();
  t.after(() => fs.rmSync(directory, { recursive: true, force: true }));
  const { voiceApi, connection } = fakeVoiceApi();
  const child = fakeChildProcess();
  const spawnCalls = [];
  const manager = createRadioManager({
    stationFile: path.join(directory, 'stations.json'),
    lookupHost: async () => [{ address: '93.184.216.34', family: 4 }],
    voiceApi,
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
  assert.equal(session.station.name, 'Ujian: radio.example.org');
  assert.equal(session.station.url, streamUrl);
  assert.equal(manager.stations('guild-a').length, 0);
  assert.equal(spawnCalls.length, 1);
  assert.ok(spawnCalls[0][1].includes(streamUrl));

  const payload = manager.panelPayload(session);
  assert.equal(payload.embeds[0].data.fields.some(field =>
    field.name === 'Mode' && field.value.includes('Ujian sementara')
  ), true);

  manager.stop('guild-a');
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
