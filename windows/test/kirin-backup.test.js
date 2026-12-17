'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const backup = require('../src/kirin-backup');
const { isRuntimeActive } = require('../src/runtime-lock');

function temporaryDirectory() {
  return fs.mkdtempSync(path.join(os.tmpdir(), 'kirin-kbu-'));
}

function writeJson(directory, name, value) {
  fs.mkdirSync(directory, { recursive: true });
  fs.writeFileSync(path.join(directory, name), JSON.stringify(value, null, 2));
}

function seedData(directory, prefix = '!') {
  writeJson(directory, 'settings.json', {
    '123456789012345678': {
      welcomeChannelId: '223456789012345678',
      leaveChannelId: '323456789012345678',
      privateExtra: 'must-stay-local',
      discordToken: 'never-export-this'
    }
  });
  writeJson(directory, 'warnings.json', {
    '123456789012345678': {
      '423456789012345678': [{ reason: 'test warning', moderatorId: '523456789012345678', at: 1700000000000 }]
    }
  });
  writeJson(directory, 'features.json', {
    guilds: {
      '123456789012345678': {
        settings: {
          suggestionChannelId: '623456789012345678',
          ticketCategoryId: '723456789012345678',
          automod: { spam: true, duplicates: false, mentions: true, invites: false, caps: false }
        },
        suggestions: { counter: 1, items: { '1': { id: 1, status: 'pending', up: [], down: [], text: 'Keep this' } } },
        tickets: { counter: 0, channels: {}, users: {} },
        cases: { counter: 0, items: {} },
        roleMenus: {}
      }
    },
    users: {
      '823456789012345678': {
        watchlist: {
          '1001': { id: 1001, title: 'Anime A', url: 'https://example.com/a', status: 'WATCHING', averageScore: 80, savedAt: 10, updatedAt: 20 },
          '1002': { id: 1002, title: 'Anime B', url: 'https://example.com/b', status: 'PLANNING', averageScore: 70, savedAt: 11, updatedAt: 21 }
        }
      }
    },
    tempRoles: [{ secretLikeRuntime: true }],
    pendingDeletes: []
  });
  writeJson(directory, 'advanced.json', {
    guilds: {
      '123456789012345678': {
        users: {
          '423456789012345678': { xp: 100, chatXp: 80, voiceXp: 20, lastChat: 1700000000000, otherField: 'preserve-on-restore' }
        },
        stats: { messages: 10, voiceMinutes: 4 },
        feeds: [{ url: 'https://example.com/feed' }]
      }
    },
    reminders: [],
    voiceSessions: { 'should-not-export': true }
  });
  writeJson(directory, 'music.json', {
    guilds: {
      '123456789012345678': {
        settings: { prefix, volume: 70, djMode: true, integrationSecret: 'not-portable' },
        history: [{ url: 'https://example.com/track', title: 'Track', duration: 120, requesterId: '423456789012345678' }],
        playlists: {},
        stats: { users: { '423456789012345678': 3 }, tracks: { Track: 1 }, artists: { Artist: 1 } },
        session: { voiceChannelId: 'active-session-must-not-export' },
        lastSession: { current: 'must-not-export' }
      }
    },
    users: { '423456789012345678': { favorites: [] } }
  });
}

test('creates a validated portable .kbu containing only the five allowlisted stores', () => {
  const directory = temporaryDirectory();
  try {
    seedData(directory);
    const result = backup.createBackup({ dataDir: directory, now: '2026-12-17T10:00:00Z' });
    assert.equal(result.name.endsWith('.kbu'), true);
    assert.equal(result.files, 5);

    const inspected = backup.inspectBackup(result.buffer);
    assert.equal(inspected.format, 'kirinbots.kirinbackup');
    assert.equal(inspected.formatVersion, 1);
    assert.equal(inspected.sourcePlatform, 'windows');
    assert.deepEqual(inspected.stores.map(item => item.storeId).sort(), [
      'anime_watchlist', 'bot', 'community', 'leveling', 'music'
    ]);

    const text = result.buffer.toString('latin1');
    assert.equal(text.includes('never-export-this'), false);
    assert.equal(text.includes('should-not-export'), false);
    assert.equal(text.includes('active-session-must-not-export'), false);
    assert.equal(text.includes('must-not-export'), false);
    assert.equal(text.includes('integrationSecret'), false);
  } finally {
    fs.rmSync(directory, { recursive: true, force: true });
  }
});

test('restores supported portable data atomically and preserves credentials, runtime sessions and local-only fields', () => {
  const source = temporaryDirectory();
  const target = temporaryDirectory();
  try {
    seedData(source, '!');
    seedData(target, '?');
    writeJson(target, 'settings.json', {
      '123456789012345678': {
        welcomeChannelId: 'old-channel',
        privateExtra: 'keep-local',
        discordToken: 'local-token'
      }
    });
    writeJson(target, 'music.json', {
      guilds: {
        '123456789012345678': {
          settings: { prefix: '?', localOnly: true },
          session: { voiceChannelId: 'live-channel' },
          lastSession: { current: 'live-track' }
        }
      },
      users: {}
    });

    const archive = backup.createBackup({ dataDir: source }).buffer;
    const receipt = backup.restoreBackup(archive, { dataDir: target, requireStopped: false });
    assert.equal(receipt.restored.length, 5);
    assert.equal(fs.existsSync(receipt.safetySnapshot), true);

    const settings = JSON.parse(fs.readFileSync(path.join(target, 'settings.json'), 'utf8'));
    assert.equal(settings['123456789012345678'].welcomeChannelId, '223456789012345678');
    assert.equal(settings['123456789012345678'].privateExtra, 'keep-local');
    assert.equal(settings['123456789012345678'].discordToken, 'local-token');

    const advanced = JSON.parse(fs.readFileSync(path.join(target, 'advanced.json'), 'utf8'));
    assert.equal(advanced.guilds['123456789012345678'].users['423456789012345678'].xp, 100);
    assert.equal(advanced.guilds['123456789012345678'].users['423456789012345678'].lastChat, 1700000000000);
    assert.equal(advanced.guilds['123456789012345678'].users['423456789012345678'].otherField, 'preserve-on-restore');
    assert.equal(advanced.voiceSessions['should-not-export'], true);

    const music = JSON.parse(fs.readFileSync(path.join(target, 'music.json'), 'utf8'));
    assert.equal(music.guilds['123456789012345678'].settings.prefix, '!');
    assert.equal(music.guilds['123456789012345678'].settings.localOnly, true);
    assert.equal(music.guilds['123456789012345678'].session.voiceChannelId, 'live-channel');
    assert.equal(music.guilds['123456789012345678'].lastSession.current, 'live-track');

    const features = JSON.parse(fs.readFileSync(path.join(target, 'features.json'), 'utf8'));
    assert.equal(features.users['823456789012345678'].watchlist['1001'].title, 'Anime A');
    assert.equal(features.tempRoles[0].secretLikeRuntime, true);
  } finally {
    fs.rmSync(source, { recursive: true, force: true });
    fs.rmSync(target, { recursive: true, force: true });
  }
});

test('imports Android-native watchlist arrays and preserves portable music metadata', () => {
  const source = temporaryDirectory();
  const target = temporaryDirectory();
  try {
    seedData(source);
    seedData(target);
    const sourceFeatures = JSON.parse(fs.readFileSync(path.join(source, 'features.json'), 'utf8'));
    sourceFeatures.users['823456789012345678'] = [
      {
        id: 2001,
        title: 'Android Watchlist Item',
        url: 'https://example.com/android',
        status: 'WATCHING',
        averageScore: 88,
        savedAt: 30,
        updatedAt: 40
      }
    ];
    fs.writeFileSync(path.join(source, 'features.json'), JSON.stringify(sourceFeatures, null, 2));

    const sourceMusic = JSON.parse(fs.readFileSync(path.join(source, 'music.json'), 'utf8'));
    sourceMusic.guilds['123456789012345678'].history[0] = {
      id: 'track-android',
      url: 'https://example.com/android-track',
      title: 'Android Track',
      duration: 150,
      requesterId: '423456789012345678',
      playedAt: 1700000001234
    };
    fs.writeFileSync(path.join(source, 'music.json'), JSON.stringify(sourceMusic, null, 2));

    const targetFeatures = JSON.parse(fs.readFileSync(path.join(target, 'features.json'), 'utf8'));
    targetFeatures.users['923456789012345678'] = {
      watchlist: { '9999': { id: 9999, title: 'Target-only stale item' } }
    };
    fs.writeFileSync(path.join(target, 'features.json'), JSON.stringify(targetFeatures, null, 2));

    const archive = backup.createBackup({ dataDir: source }).buffer;
    const receipt = backup.restoreBackup(archive, { dataDir: target, requireStopped: false });
    assert.equal(receipt.restored.includes('anime_watchlist'), true);

    const restoredFeatures = JSON.parse(fs.readFileSync(path.join(target, 'features.json'), 'utf8'));
    assert.equal(restoredFeatures.users['823456789012345678'].watchlist['2001'].title, 'Android Watchlist Item');
    assert.equal(Object.hasOwn(restoredFeatures.users, '923456789012345678'), false);

    const restoredMusic = JSON.parse(fs.readFileSync(path.join(target, 'music.json'), 'utf8'));
    const restoredTrack = restoredMusic.guilds['123456789012345678'].history[0];
    assert.equal(restoredTrack.requester, '423456789012345678');
    assert.equal(restoredTrack.playedAt, 1700000001234);
  } finally {
    fs.rmSync(source, { recursive: true, force: true });
    fs.rmSync(target, { recursive: true, force: true });
  }
});

test('refuses restore while the Windows bot runtime lock is active', () => {
  const directory = temporaryDirectory();
  try {
    fs.writeFileSync(path.join(directory, '.kirin-runtime.lock'), String(process.pid));
    assert.equal(isRuntimeActive(directory), true);
    const archive = backup.createBackup({ dataDir: directory }).buffer;
    assert.throws(
      () => backup.restoreBackup(archive, { dataDir: directory }),
      /Hentikan Windows bot dahulu/
    );
  } finally {
    fs.rmSync(directory, { recursive: true, force: true });
  }
});

test('removes a stale runtime lock without blocking restore', () => {
  const directory = temporaryDirectory();
  try {
    const lockPath = path.join(directory, '.kirin-runtime.lock');
    fs.writeFileSync(lockPath, '2147483647\n');
    assert.equal(isRuntimeActive(directory), false);
    assert.equal(fs.existsSync(lockPath), false);
  } finally {
    fs.rmSync(directory, { recursive: true, force: true });
  }
});
