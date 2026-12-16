'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const {
  BackupError,
  createKirinBackup,
  readKirinBackup,
  createStoreRegistry,
  validateArchivePath
} = require('../src');

function sampleStores() {
  return [
    { storeId: 'bot', schemaVersion: 1, required: true, data: { prefix: '!', locale: 'en', nested: { enabled: true } } },
    { storeId: 'music', schemaVersion: 2, required: false, data: { volume: 65, favorites: ['track-a', 'track-b'] } }
  ];
}

test('writes and reads a universal full .kbu archive', () => {
  const archive = createKirinBackup({
    sourcePlatform: 'windows',
    appVersion: '0.3.17',
    createdAtUtc: '2026-12-16T09:30:00Z',
    stores: sampleStores(),
    readme: 'KirinBots.KirinBackup test fixture'
  });
  const restored = readKirinBackup(archive, { supportedStoreIds: ['bot', 'music'] });
  assert.equal(restored.manifest.format, 'kirinbots.kirinbackup');
  assert.equal(restored.manifest.scope.type, 'full');
  assert.equal(restored.stores.length, 2);
  assert.deepEqual(restored.stores[0].data, sampleStores()[0].data);
  assert.equal(restored.metadata.readme, 'KirinBots.KirinBackup test fixture');
});

test('writes and reads a server-scoped .kbu archive', () => {
  const archive = createKirinBackup({
    sourcePlatform: 'android',
    scope: { type: 'server', guildId: '123456789012345678' },
    stores: [{ storeId: 'community', schemaVersion: 1, data: { cases: [] } }]
  });
  const restored = readKirinBackup(archive);
  assert.equal(restored.manifest.scope.guildId, '123456789012345678');
  assert.equal(restored.stores[0].path, 'data/guilds/123456789012345678/community.json');
});

test('rejects unknown required stores but reports unknown optional stores', () => {
  const archive = createKirinBackup({
    sourcePlatform: 'windows',
    stores: [
      { storeId: 'bot', schemaVersion: 1, required: true, data: {} },
      { storeId: 'music', schemaVersion: 1, required: false, data: {} }
    ]
  });
  const optionalResult = readKirinBackup(archive, { supportedStoreIds: ['bot'] });
  assert.equal(optionalResult.skippedStores.length, 1);
  assert.throws(
    () => readKirinBackup(archive, { supportedStoreIds: [] }),
    error => error instanceof BackupError && error.code === 'UNKNOWN_REQUIRED_STORE'
  );
});

test('validates an explicit platform-neutral store registry', () => {
  const registry = createStoreRegistry([{
    storeId: 'bot',
    schemaVersion: 1,
    scope: 'mixed',
    required: true,
    portableFields: ['prefix', 'locale'],
    excludedFields: ['token'],
    adapters: { android: 'BotDataStore', windows: 'bot-settings.json' }
  }]);
  assert.equal(registry.has('bot'), true);
  assert.equal(registry.get('bot').schemaVersion, 1);
  assert.throws(() => createStoreRegistry([{
    storeId: 'bot',
    schemaVersion: 1,
    scope: 'global',
    portableFields: ['token'],
    excludedFields: ['token'],
    adapters: { android: 'x', windows: 'y' }
  }]), error => error instanceof BackupError && error.code === 'INVALID_REGISTRY');
});

test('rejects traversal and non-normalized archive paths', () => {
  for (const path of ['../secret', '/absolute/file', 'C:/secret', 'data/stores/../x.json', 'data\\secret.json', 'data//double.json']) {
    assert.throws(() => validateArchivePath(path), BackupError);
  }
});

test('rejects modified ZIP entry content', () => {
  const archive = createKirinBackup({
    sourcePlatform: 'android',
    stores: [{ storeId: 'bot', schemaVersion: 1, data: { prefix: '!' } }]
  });
  const corrupted = Buffer.from(archive);
  assert.equal(corrupted.readUInt32LE(0), 0x04034b50);
  const nameLength = corrupted.readUInt16LE(26);
  const extraLength = corrupted.readUInt16LE(28);
  const dataOffset = 30 + nameLength + extraLength;
  corrupted[dataOffset] ^= 0xff;
  assert.throws(() => readKirinBackup(corrupted), BackupError);
});
