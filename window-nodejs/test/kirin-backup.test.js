'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const backup = require('../src/backup/kirin-backup');
const fullBackup = require('../src/backup/full-backup');
const { readKirinBackup } = require('../../backup/src');
const { isRuntimeActive } = require('../src/core/runtime-lock');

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

test('creates a validated portable .kbu containing all reviewed stores', () => {
  const directory = temporaryDirectory();
  try {
    seedData(directory);
    const result = backup.createBackup({ dataDir: directory, now: '2026-12-17T10:00:00Z' });
    assert.equal(result.name.endsWith('.kbu'), true);
    assert.equal(result.files, 10);

    const inspected = backup.inspectBackup(result.buffer);
    assert.equal(inspected.format, 'kirinbots.kirinbackup');
    assert.equal(inspected.formatVersion, 1);
    assert.equal(inspected.sourcePlatform, 'windows');
    assert.deepEqual(inspected.stores.map(item => item.storeId).sort(), [
      'anime_watchlist', 'bot', 'community', 'leveling', 'music',
      'notification_preferences', 'presence_preferences', 'server_integrations',
      'social_subscriptions', 'telegram_bridges'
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
    assert.equal(receipt.restored.length, 10);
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
    assert.equal(restoredFeatures.users['923456789012345678'].watchlist, undefined);

    const restoredMusic = JSON.parse(fs.readFileSync(path.join(target, 'music.json'), 'utf8'));
    const restoredTrack = restoredMusic.guilds['123456789012345678'].history[0];
    assert.equal(restoredTrack.requester, '423456789012345678');
    assert.equal(restoredTrack.playedAt, 1700000001234);
  } finally {
    fs.rmSync(source, { recursive: true, force: true });
    fs.rmSync(target, { recursive: true, force: true });
  }
});

test('maps Android community, music playlists and reminders into Windows stores', () => {
  const source = temporaryDirectory();
  const target = temporaryDirectory();
  try {
    seedData(source);
    seedData(target);

    const sourceFeatures = JSON.parse(fs.readFileSync(path.join(source, 'features.json'), 'utf8'));
    const guild = sourceFeatures.guilds['123456789012345678'];
    guild.communitySettings = {
      suggestionChannelId: '623456789012345678',
      ticketCategoryId: '723456789012345678'
    };
    delete guild.settings;
    guild.automod = { spam: true, duplicates: true, mentions: false, invites: true, caps: false };
    guild.suggestions.items['1'] = {
      id: 1,
      status: 'pending',
      upVotes: ['823456789012345678'],
      downVotes: ['923456789012345678'],
      authorId: '823456789012345678',
      authorTag: 'AndroidUser',
      text: 'Android suggestion',
      channelId: '623456789012345678',
      messageId: '723456789012345678',
      createdAt: 100
    };
    guild.tickets.channels['723456789012345678'] = {
      id: 1,
      userId: '823456789012345678',
      channelId: '723456789012345678',
      openedAt: 200,
      status: 'open'
    };
    guild.tickets.users = { '823456789012345678': '723456789012345678' };
    sourceFeatures.users['823456789012345678'] = [
      { id: 2001, title: 'Android Watchlist', url: 'https://example.com/a', status: 'WATCHING', averageScore: 88, savedAt: 30, updatedAt: 40 }
    ];
    fs.writeFileSync(path.join(source, 'features.json'), JSON.stringify(sourceFeatures, null, 2));

    const sourceMusic = JSON.parse(fs.readFileSync(path.join(source, 'music.json'), 'utf8'));
    sourceMusic.guilds['123456789012345678'].playlists = {
      users: {
        '823456789012345678': {
          favourites: {
            name: 'Favourites',
            savedAt: 50,
            tracks: [{
              id: 'android-playlist-track',
              url: 'https://example.com/playlist-track',
              title: 'Playlist Track',
              duration: 180,
              requesterId: '823456789012345678',
              requestId: 'request-1'
            }]
          }
        }
      }
    };
    fs.writeFileSync(path.join(source, 'music.json'), JSON.stringify(sourceMusic, null, 2));

    const sourceAdvanced = JSON.parse(fs.readFileSync(path.join(source, 'advanced.json'), 'utf8'));
    sourceAdvanced.reminders = [
      {
        guildId: '123456789012345678',
        channelId: '623456789012345678',
        userId: '823456789012345678',
        text: 'Android reminder',
        at: 1700000002000
      },
      {
        guildId: '987654321098765432',
        channelId: '876543210987654321',
        userId: '765432109876543210',
        text: 'Reminder without XP records',
        at: 1700000003000
      }
    ];
    fs.writeFileSync(path.join(source, 'advanced.json'), JSON.stringify(sourceAdvanced, null, 2));

    const targetAdvanced = JSON.parse(fs.readFileSync(path.join(target, 'advanced.json'), 'utf8'));
    targetAdvanced.reminders = [
      {
        guildId: '123456789012345678',
        channelId: '623456789012345678',
        userId: '823456789012345678',
        text: 'Stale target reminder',
        at: 10
      }
    ];
    fs.writeFileSync(path.join(target, 'advanced.json'), JSON.stringify(targetAdvanced, null, 2));

    const archive = backup.createBackup({ dataDir: source }).buffer;
    backup.restoreBackup(archive, { dataDir: target, requireStopped: false });

    const restoredFeatures = JSON.parse(fs.readFileSync(path.join(target, 'features.json'), 'utf8'));
    const restoredGuild = restoredFeatures.guilds['123456789012345678'];
    assert.equal(restoredGuild.settings.suggestionChannelId, '623456789012345678');
    assert.equal(restoredGuild.settings.automod.spam, true);
    assert.deepEqual(restoredGuild.suggestions.items['1'].up, ['823456789012345678']);
    assert.deepEqual(restoredGuild.suggestions.items['1'].down, ['923456789012345678']);
    assert.equal(restoredGuild.tickets.channels['723456789012345678'].uid, '823456789012345678');

    const restoredMusic = JSON.parse(fs.readFileSync(path.join(target, 'music.json'), 'utf8'));
    const playlist = restoredMusic.guilds['123456789012345678'].playlists['823456789012345678'].favourites;
    assert.equal(playlist.tracks[0].requester, '823456789012345678');
    assert.equal(playlist.tracks[0].requestId, 'request-1');

    const restoredAdvanced = JSON.parse(fs.readFileSync(path.join(target, 'advanced.json'), 'utf8'));
    assert.equal(restoredAdvanced.reminders.find(item => item.text === 'Android reminder').at, 1700000002000);
    assert.equal(restoredAdvanced.reminders.find(item => item.text === 'Reminder without XP records').guildId, '987654321098765432');
    assert.equal(restoredAdvanced.reminders.some(item => item.text === 'Stale target reminder'), false);
  } finally {
    fs.rmSync(source, { recursive: true, force: true });
    fs.rmSync(target, { recursive: true, force: true });
  }
});

test('requires the Windows bot to be stopped for external CLI file export', () => {
  const directory = temporaryDirectory();
  const destination = path.join(path.dirname(directory), path.basename(directory) + '.kbu');
  try {
    seedData(directory);
    fs.writeFileSync(path.join(directory, '.kirin-runtime.lock'), String(process.pid));
    assert.throws(
      () => backup.writeBackup(destination, { dataDir: directory }),
      /Hentikan bot Windows dahulu/
    );
  } finally {
    fs.rmSync(directory, { recursive: true, force: true });
    fs.rmSync(destination, { force: true });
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


function seedWindowsOnlyStores(directory) {
  writeJson(directory, 'advanced.json', {
    guilds: {
      '123456789012345678': {
        users: { '423456789012345678': { xp: 250, chatXp: 200, voiceXp: 50 } },
        stats: { messages: 12, voiceMinutes: 8 },
        reminders: [],
        voiceSessions: { '423456789012345678': { channelId: '923456789012345678', startedAt: 10 } },
        aiChannelId: '223456789012345678',
        tempCreatorId: '323456789012345678',
        feeds: [
          { type: 'github', source: 'Lanzkila/Kirin-Bots', channelId: '223456789012345678', createdAt: 100, lastSeenAt: 200, lastCheckedAt: 300, lastKey: 'must-not-export' },
          { type: 'rss', source: 'https://example.com/feed?api_key=PRIVATE_SECRET', channelId: '223456789012345678' }
        ],
        social: [{
          type: 'github', source: 'Lanzkila/Kirin-Bots',
          url: 'https://github.com/Lanzkila/Kirin-Bots',
          channelId: '223456789012345678', roleId: '523456789012345678',
          lastKey: 'social-local-cursor', lastSeenAt: 111, lastCheckedAt: 222,
          lastError: 'private local poll error'
        }],
        anime: {
          channelId: '223456789012345678',
          roleId: '523456789012345678',
          subscriptions: [{ id: 21, title: 'Anime A' }],
          userSubscriptions: { '423456789012345678': [{ id: 22, title: 'Anime B', channelId: '223456789012345678', addedAt: 500 }] },
          sent: { '21': 999 },
          userSent: { '423456789012345678': { '22': 999 } }
        },
        malNews: { channelId: '223456789012345678', roleId: '523456789012345678', lastGuid: 'local-feed-cursor', lastSeenAt: 700 },
        levelRewards: { enabled: true, channelId: '223456789012345678', roles: { '5': '523456789012345678' }, lastError: 'runtime-only-error' }
      }
    },
    reminders: [],
    voiceSessions: {}
  });
  writeJson(directory, 'telegram.json', {
    version: 1,
    lastUpdateId: 900,
    seenChats: [{ chatId: '-1001234567890', title: 'private local cache' }],
    pending: [{ id: 'pending-secret', payload: 'do-not-export' }],
    guilds: {
      '123456789012345678': {
        bridges: [{
          id: '12345678-1234-1234-1234-123456789abc',
          telegramChatId: '-1001234567890',
          title: 'Kirin Updates',
          username: 'kirin_updates',
          type: 'channel',
          discordChannelId: '223456789012345678',
          roleId: '523456789012345678',
          enabled: true,
          createdAt: 1000,
          lastDeliveredUpdateId: 899,
          lastDeliveredMessageId: 888,
          lastError: 'temporary API error'
        }]
      }
    }
  });
  writeJson(directory, 'notification-center.json', {
    version: 1,
    guilds: {
      '123456789012345678': {
        quiet: { enabled: true, start: '22:30', end: '07:15', timezone: 'Asia/Kuala_Lumpur' }
      }
    },
    pending: [{ payload: { content: 'private pending message', files: [{ path: 'C:/private/attachment.png' }] } }],
    deliveryLog: [{ status: 'sent', messageId: 'local-only' }],
    runtime: { lastHeartbeatAt: 1000 }
  });
  writeJson(directory, 'presence.json', {
    version: 1,
    mode: 'auto',
    manual: { type: 'watching', text: 'Saved desktop presence' },
    auto: { intervalSeconds: 90 },
    runtime: { active: true }
  });
}

test('exports reviewed Windows integration preferences without tokens, cursors or queued payloads', () => {
  const directory = temporaryDirectory();
  try {
    seedData(directory);
    seedWindowsOnlyStores(directory);
    const archive = backup.createBackup({ dataDir: directory }).buffer;
    const parsed = readKirinBackup(archive);
    const stores = new Map(parsed.stores.map(store => [store.storeId, store.data]));
    assert.deepEqual([...stores.keys()].sort(), [
      'anime_watchlist', 'bot', 'community', 'leveling', 'music',
      'notification_preferences', 'presence_preferences', 'server_integrations', 'social_subscriptions', 'telegram_bridges'
    ]);

    const integrations = stores.get('server_integrations').guilds['123456789012345678'];
    assert.equal(integrations.aiChannelId, '223456789012345678');
    assert.equal(integrations.feeds.length, 1);
    assert.equal(integrations.feeds[0].source, 'Lanzkila/Kirin-Bots');
    assert.equal(Object.hasOwn(integrations.feeds[0], 'lastKey'), false);
    assert.equal(Object.hasOwn(integrations.feeds[0], 'lastSeenAt'), false);
    assert.equal(Object.hasOwn(integrations.feeds[0], 'lastCheckedAt'), false);
    assert.equal(Object.hasOwn(integrations.malNews, 'lastSeenAt'), false);
    assert.equal(integrations.anime.subscriptions[0].id, 21);
    assert.equal(integrations.anime.userSubscriptions['423456789012345678'][0].id, 22);
    assert.deepEqual(integrations.levelRewards.roles, { '5': '523456789012345678' });

    const social = stores.get('social_subscriptions').guilds['123456789012345678'].social[0];
    assert.equal(social.type, 'github');
    assert.equal(social.source, 'Lanzkila/Kirin-Bots');
    assert.equal(social.url, 'https://github.com/Lanzkila/Kirin-Bots');
    assert.equal(Object.hasOwn(social, 'lastKey'), false);

    const telegram = stores.get('telegram_bridges').guilds['123456789012345678'].bridges[0];
    assert.equal(telegram.telegramChatId, '-1001234567890');
    assert.equal(Object.hasOwn(telegram, 'lastDeliveredUpdateId'), false);
    assert.deepEqual(stores.get('notification_preferences').guilds['123456789012345678'].quiet, {
      enabled: true, start: '22:30', end: '07:15', timezone: 'Asia/Kuala_Lumpur'
    });
    assert.equal(stores.get('presence_preferences').config.manual.text, 'Saved desktop presence');

    const portablePayload = JSON.stringify(parsed.stores);
    for (const excluded of [
      'PRIVATE_SECRET', 'must-not-export', 'private local cache', 'pending-secret',
      'private pending message', 'C:/private/attachment.png', 'local-only',
      'lastDeliveredUpdateId', 'temporary API error', 'local-feed-cursor',
      'social-local-cursor', 'private local poll error', 'runtime-only-error'
    ]) {
      assert.equal(portablePayload.includes(excluded), false, 'Unexpected private/runtime value: ' + excluded);
    }
  } finally {
    fs.rmSync(directory, { recursive: true, force: true });
  }
});

test('restores optional Windows preferences while preserving target-only runtime queues and cursors', () => {
  const source = temporaryDirectory();
  const target = temporaryDirectory();
  try {
    seedData(source);
    seedWindowsOnlyStores(source);
    const archive = backup.createBackup({ dataDir: source }).buffer;

    seedData(target);
    writeJson(target, 'advanced.json', {
      guilds: {
        '123456789012345678': {
          users: { '423456789012345678': { xp: 1, customLocal: true } },
          stats: { messages: 1, voiceMinutes: 1 },
          feeds: [],
          voiceSessions: { '423456789012345678': { channelId: '923456789012345678', startedAt: 10 } }
        }
      },
      reminders: [],
      voiceSessions: {}
    });
    writeJson(target, 'telegram.json', {
      version: 1,
      lastUpdateId: 12345,
      seenChats: [{ chatId: '-1001234567890', title: 'local-seen' }],
      pending: [{ id: 'target-pending', payload: 'keep-target-queue' }],
      guilds: { '123456789012345678': { bridges: [] } }
    });
    writeJson(target, 'notification-center.json', {
      version: 1,
      guilds: { '123456789012345678': { quiet: { enabled: false, start: '23:00', end: '07:00', timezone: 'UTC' }, localFlag: true } },
      pending: [{ payload: { content: 'keep-target-pending' } }],
      deliveryLog: [{ status: 'target-only' }],
      runtime: { lastHeartbeatAt: 987654 }
    });
    writeJson(target, 'presence.json', {
      version: 1, mode: 'manual', manual: { type: 'playing', text: 'Target old setting' }, auto: { intervalSeconds: 45 }
    });

    const result = backup.restoreBackup(archive, { dataDir: target });
    assert.ok(result.restored.includes('server_integrations'));
    assert.ok(result.restored.includes('telegram_bridges'));
    assert.ok(result.restored.includes('notification_preferences'));
    assert.ok(result.restored.includes('presence_preferences'));

    const advanced = JSON.parse(fs.readFileSync(path.join(target, 'advanced.json'), 'utf8'));
    const guild = advanced.guilds['123456789012345678'];
    assert.equal(guild.aiChannelId, '223456789012345678');
    assert.equal(guild.feeds.length, 1);
    assert.equal(Object.hasOwn(guild.feeds[0], 'lastSeenAt'), false);
    assert.equal(Object.hasOwn(guild.feeds[0], 'lastCheckedAt'), false);
    assert.equal(Object.hasOwn(guild.malNews, 'lastSeenAt'), false);
    assert.equal(guild.users['423456789012345678'].xp, 250);
    assert.equal(guild.users['423456789012345678'].customLocal, true);
    assert.ok(guild.voiceSessions['423456789012345678']);
    assert.equal(guild.social[0].source, 'Lanzkila/Kirin-Bots');
    assert.equal(Object.hasOwn(guild.social[0], 'lastKey'), false);

    const telegram = JSON.parse(fs.readFileSync(path.join(target, 'telegram.json'), 'utf8'));
    assert.equal(telegram.lastUpdateId, 12345);
    assert.equal(telegram.pending[0].id, 'target-pending');
    assert.equal(telegram.guilds['123456789012345678'].bridges[0].telegramChatId, '-1001234567890');

    const notifications = JSON.parse(fs.readFileSync(path.join(target, 'notification-center.json'), 'utf8'));
    assert.equal(notifications.pending[0].payload.content, 'keep-target-pending');
    assert.equal(notifications.runtime.lastHeartbeatAt, 987654);
    assert.equal(notifications.guilds['123456789012345678'].quiet.enabled, true);
    assert.equal(notifications.guilds['123456789012345678'].localFlag, true);

    const presence = JSON.parse(fs.readFileSync(path.join(target, 'presence.json'), 'utf8'));
    assert.equal(presence.mode, 'auto');
    assert.equal(presence.manual.text, 'Saved desktop presence');
    assert.equal(fs.existsSync(result.safetySnapshot), true);
  } finally {
    fs.rmSync(source, { recursive: true, force: true });
    fs.rmSync(target, { recursive: true, force: true });
  }
});

test('converts the known Windows legacy ZIP using only allowlisted JSON files', () => {
  const directory = temporaryDirectory();
  const destination = path.join(path.dirname(directory), path.basename(directory) + '-converted.kbu');
  try {
    seedData(directory);
    seedWindowsOnlyStores(directory);
    fs.mkdirSync(path.join(directory, 'notification-pending'), { recursive: true });
    fs.writeFileSync(path.join(directory, 'notification-pending', 'secret-attachment.bin'), 'ATTACHMENT_MUST_NOT_IMPORT');
    fs.writeFileSync(path.join(directory, 'debug.log'), 'DEBUG_LOG_MUST_NOT_IMPORT');

    const legacy = fullBackup.createFullBackup({ dataDir: directory });
    const imported = backup.importLegacyWindowsBackup(legacy.buffer);
    const inspected = backup.inspectBackup(imported.buffer);
    assert.equal(inspected.format, 'kirinbots.kirinbackup');
    assert.equal(inspected.sourcePlatform, 'windows');
    assert.ok(inspected.stores.some(store => store.storeId === 'telegram_bridges'));
    assert.ok(inspected.stores.some(store => store.storeId === 'presence_preferences'));
    assert.ok(imported.ignoredFiles >= 2);

    const importedPayload = JSON.stringify(readKirinBackup(imported.buffer).stores);
    assert.equal(importedPayload.includes('ATTACHMENT_MUST_NOT_IMPORT'), false);
    assert.equal(importedPayload.includes('DEBUG_LOG_MUST_NOT_IMPORT'), false);

    const written = backup.writeImportedBackup(destination, imported.buffer, { dataDir: directory });
    assert.ok(fs.statSync(written.path).size > 0);
    assert.throws(
      () => backup.writeImportedBackup(destination, imported.buffer, { dataDir: directory }),
      /sudah wujud/
    );
  } finally {
    fs.rmSync(directory, { recursive: true, force: true });
    fs.rmSync(destination, { force: true });
  }
});

test('rejects unrelated ZIP files and runtime-active legacy conversion', () => {
  const directory = temporaryDirectory();
  try {
    assert.throws(() => backup.importLegacyWindowsBackup(Buffer.from('not a zip')), /ZIP|backup|arkib/i);
    const destination = path.join(path.dirname(directory), path.basename(directory) + '-active.kbu');
    fs.writeFileSync(path.join(directory, '.kirin-runtime.lock'), String(process.pid));
    assert.throws(
      () => backup.writeImportedBackup(destination, Buffer.from('not empty'), { dataDir: directory }),
      /Hentikan bot Windows dahulu/
    );
    fs.rmSync(destination, { force: true });
  } finally {
    fs.rmSync(directory, { recursive: true, force: true });
  }
});



test('legacy ZIP without newer Windows preferences does not clear target-only settings', () => {
  const source = temporaryDirectory();
  const target = temporaryDirectory();
  try {
    seedData(source);
    const legacy = fullBackup.createFullBackup({ dataDir: source });
    const imported = backup.importLegacyWindowsBackup(legacy.buffer);
    const parsed = readKirinBackup(imported.buffer);
    const importedIds = parsed.stores.map(store => store.storeId).sort();

    assert.deepEqual(importedIds, [
      'anime_watchlist', 'bot', 'community', 'leveling', 'music'
    ]);

    seedData(target);
    seedWindowsOnlyStores(target);
    const receipt = backup.restoreBackup(imported.buffer, { dataDir: target, requireStopped: false });
    assert.equal(receipt.restored.length, 5);
    assert.equal(receipt.restored.includes('server_integrations'), false);
    assert.equal(receipt.restored.includes('social_subscriptions'), false);
    assert.equal(receipt.restored.includes('telegram_bridges'), false);
    assert.equal(receipt.restored.includes('notification_preferences'), false);
    assert.equal(receipt.restored.includes('presence_preferences'), false);

    const advanced = JSON.parse(fs.readFileSync(path.join(target, 'advanced.json'), 'utf8'));
    const guild = advanced.guilds['123456789012345678'];
    assert.equal(guild.aiChannelId, '223456789012345678');
    assert.equal(guild.feeds[0].source, 'Lanzkila/Kirin-Bots');
    assert.equal(guild.social[0].source, 'Lanzkila/Kirin-Bots');
    assert.deepEqual(guild.levelRewards.roles, { '5': '523456789012345678' });

    const telegram = JSON.parse(fs.readFileSync(path.join(target, 'telegram.json'), 'utf8'));
    assert.equal(telegram.guilds['123456789012345678'].bridges[0].telegramChatId, '-1001234567890');
    assert.equal(telegram.pending[0].id, 'pending-secret');

    const notifications = JSON.parse(fs.readFileSync(path.join(target, 'notification-center.json'), 'utf8'));
    assert.equal(notifications.guilds['123456789012345678'].quiet.start, '22:30');
    assert.equal(notifications.pending[0].payload.content, 'private pending message');

    const presence = JSON.parse(fs.readFileSync(path.join(target, 'presence.json'), 'utf8'));
    assert.equal(presence.mode, 'auto');
    assert.equal(presence.manual.text, 'Saved desktop presence');
    assert.equal(fs.existsSync(receipt.safetySnapshot), true);
  } finally {
    fs.rmSync(source, { recursive: true, force: true });
    fs.rmSync(target, { recursive: true, force: true });
  }
});
