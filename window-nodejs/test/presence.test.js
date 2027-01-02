'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const {
  ACTIVITY_TYPES,
  AUTO_ACTIVITIES,
  normalizeActivity,
  normalizeInterval,
  normalizeConfig,
  createPresenceManager,
  isBotOwner
} = require('../src/core/presence');

function createHarness(options = {}) {
  const directory = fs.mkdtempSync(path.join(os.tmpdir(), 'kirin-presence-'));
  const filePath = path.join(directory, 'presence.json');
  const calls = [];
  const client = {
    user: {
      async setActivity(name, activityOptions) {
        calls.push({ name, type: activityOptions.type });
      }
    },
    application: options.application || null
  };
  let musicState = options.musicState || { state: 'idle' };
  const manager = createPresenceManager({ filePath, logger: { warn() {}, error() {} } });
  return {
    manager,
    client,
    calls,
    filePath,
    directory,
    setMusicState(value) { musicState = value; },
    async start() { await manager.start(client, () => musicState); },
    cleanup() {
      manager.stop();
      fs.rmSync(directory, { recursive: true, force: true });
    }
  };
}

test('activity types are restricted to Discord bot-supported activity types', () => {
  assert.deepEqual(ACTIVITY_TYPES, { playing: 0, listening: 2, watching: 3, competing: 5 });
  assert.deepEqual(normalizeActivity('LISTENING', '  Track   Name  '), { type: 'listening', text: 'Track Name' });
  assert.throws(() => normalizeActivity('custom', 'Online'), /Jenis Activity/);
  assert.throws(() => normalizeActivity('playing', ''), /tidak boleh kosong/);
  assert.throws(() => normalizeActivity('playing', 'x'.repeat(129)), /maksimum 128/);
});

test('Auto interval is bounded from 30 to 3600 seconds', () => {
  assert.equal(normalizeInterval(undefined), 45);
  assert.equal(normalizeInterval(30), 30);
  assert.equal(normalizeInterval(3600), 3600);
  assert.throws(() => normalizeInterval(29), /antara 30 hingga 3600/);
  assert.throws(() => normalizeInterval(3601), /antara 30 hingga 3600/);
  assert.throws(() => normalizeInterval(30.5), /antara 30 hingga 3600/);
});

test('invalid persisted preferences fall back to safe defaults', () => {
  const config = normalizeConfig({
    mode: 'auto',
    manual: { type: 'custom', text: 'not allowed' },
    auto: { intervalSeconds: 3 }
  });
  assert.equal(config.mode, 'auto');
  assert.deepEqual(config.manual, { type: 'playing', text: '/help' });
  assert.equal(config.auto.intervalSeconds, 45);
});

test('manager starts with the original Playing /help presence', async () => {
  const h = createHarness();
  try {
    await h.start();
    assert.deepEqual(h.calls, [{ name: '/help', type: 0 }]);
    assert.equal(h.manager.status().mode, 'manual');
    assert.equal(h.manager.status().running, true);
  } finally { h.cleanup(); }
});

test('manual set persists and immediately replaces the global activity', async () => {
  const h = createHarness();
  try {
    await h.start();
    await h.manager.setManual('watching', 'Kirin Bots Support');
    assert.deepEqual(h.calls.at(-1), { name: 'Kirin Bots Support', type: 3 });
    const saved = JSON.parse(fs.readFileSync(h.filePath, 'utf8'));
    assert.equal(saved.mode, 'manual');
    assert.deepEqual(saved.manual, { type: 'watching', text: 'Kirin Bots Support' });
  } finally { h.cleanup(); }
});

test('Auto mode rotates only while idle and uses real music/Voice states as overrides', async () => {
  const h = createHarness();
  try {
    await h.start();
    await h.manager.setAuto(true, 30);
    assert.deepEqual(h.calls.at(-1), { name: AUTO_ACTIVITIES[0].text, type: 0 });

    await h.manager.tick();
    assert.deepEqual(h.calls.at(-1), { name: AUTO_ACTIVITIES[1].text, type: 3 });

    h.setMusicState({ state: 'playing', title: 'Song Title' });
    await h.manager.refresh();
    assert.deepEqual(h.calls.at(-1), { name: 'Song Title', type: 2 });

    await h.manager.tick();
    assert.deepEqual(h.calls.at(-1), { name: 'Song Title', type: 2 });

    h.setMusicState({ state: 'paused', title: 'Song Title' });
    await h.manager.refresh();
    assert.deepEqual(h.calls.at(-1), { name: 'Music • Paused', type: 0 });

    h.setMusicState({ state: 'reconnecting' });
    await h.manager.refresh();
    assert.deepEqual(h.calls.at(-1), { name: 'Voice Connection', type: 3 });

    h.setMusicState({ state: 'idle' });
    await h.manager.refresh();
    assert.deepEqual(h.calls.at(-1), { name: AUTO_ACTIVITIES[1].text, type: 3 });
  } finally { h.cleanup(); }
});

test('Auto Presence reflects Discord typing, chat messages and song requests as temporary activity', async () => {
  const h = createHarness();
  try {
    await h.start();
    await h.manager.setAuto(true, 30);

    await h.manager.notifyChatActivity('typing', '', 500);
    assert.deepEqual(h.calls.at(-1), { name: 'Discord Chat', type: 3 });
    assert.equal(h.manager.status().source, 'chat');
    assert.equal(h.manager.status().runtimeState, 'typing');

    await h.manager.notifyChatActivity('message', '', 500);
    assert.deepEqual(h.calls.at(-1), { name: 'Discord Chat', type: 0 });
    assert.equal(h.manager.status().runtimeState, 'message');

    await h.manager.notifyChatActivity('music_request', 'YOASOBI - Idol', 500);
    assert.deepEqual(h.calls.at(-1), { name: 'YOASOBI - Idol', type: 2 });
    assert.equal(h.manager.status().runtimeState, 'music_request');

    h.setMusicState({ state: 'playing', title: 'Current Song' });
    await h.manager.refresh();
    assert.deepEqual(h.calls.at(-1), { name: 'YOASOBI - Idol', type: 2 });

    h.setMusicState({ state: 'reconnecting' });
    await h.manager.refresh();
    assert.deepEqual(h.calls.at(-1), { name: 'Voice Connection', type: 3 });

    h.setMusicState({ state: 'idle' });
    await h.manager.notifyChatActivity('typing', '', 500);
    await new Promise(resolve => setTimeout(resolve, 550));
    assert.equal(h.manager.status().source, 'auto');
    assert.equal(h.manager.status().runtimeState, 'idle');
    assert.deepEqual(h.calls.at(-1), { name: AUTO_ACTIVITIES[0].text, type: 0 });
  } finally { h.cleanup(); }
});

test('chat activity never overrides Manual Presence and music playback stays above ordinary chat activity', async () => {
  const h = createHarness();
  try {
    await h.start();
    await h.manager.setManual('watching', 'Kirin Manual');
    assert.equal(await h.manager.notifyChatActivity('typing'), false);
    assert.deepEqual(h.calls.at(-1), { name: 'Kirin Manual', type: 3 });

    await h.manager.setAuto(true, 30);
    h.setMusicState({ state: 'playing', title: 'Current Song' });
    await h.manager.refresh();
    await h.manager.notifyChatActivity('message');
    assert.deepEqual(h.calls.at(-1), { name: 'Current Song', type: 2 });
  } finally { h.cleanup(); }
});

test('Auto OFF returns to the last manually configured activity', async () => {
  const h = createHarness();
  try {
    await h.start();
    await h.manager.setManual('competing', 'Kirin Tournament');
    await h.manager.setAuto(true, 60);
    await h.manager.setAuto(false);
    assert.deepEqual(h.calls.at(-1), { name: 'Kirin Tournament', type: 5 });
    assert.equal(h.manager.status().mode, 'manual');
    assert.equal(h.manager.status().intervalSeconds, 60);
  } finally { h.cleanup(); }
});

test('reset restores default manual config and persists it', async () => {
  const h = createHarness();
  try {
    await h.start();
    await h.manager.setManual('watching', 'Temporary');
    await h.manager.setAuto(true, 90);
    await h.manager.reset();
    assert.deepEqual(h.calls.at(-1), { name: '/help', type: 0 });
    assert.deepEqual(JSON.parse(fs.readFileSync(h.filePath, 'utf8')), {
      version: 1,
      mode: 'manual',
      manual: { type: 'playing', text: '/help' },
      auto: { intervalSeconds: 45 }
    });
  } finally { h.cleanup(); }
});

test('owner authorization uses BOT_OWNER_ID and supports Discord team owners', async () => {
  assert.equal(await isBotOwner('123', { application: null }, { BOT_OWNER_ID: '123,456' }), true);
  assert.equal(await isBotOwner('999', { application: null }, { BOT_OWNER_ID: '123,456' }), false);

  const application = { owner: { id: 'team-id', members: { has: id => id === 'team-member' } } };
  assert.equal(await isBotOwner('team-member', { application }, {}), true);
  assert.equal(await isBotOwner('other', { application }, {}), false);
});

test('refresh avoids redundant Gateway presence updates', async () => {
  const h = createHarness();
  try {
    await h.start();
    await h.manager.refresh();
    await h.manager.refresh();
    assert.equal(h.calls.length, 1);
  } finally { h.cleanup(); }
});

test('stop clears manager readiness and prevents further updates', async () => {
  const h = createHarness();
  try {
    await h.start();
    h.manager.stop();
    assert.equal(h.manager.status().running, false);
    await h.manager.refresh(true);
    assert.equal(h.calls.length, 1);
  } finally { h.cleanup(); }
});
