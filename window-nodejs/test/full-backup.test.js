'use strict';

const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const { test } = require('node:test');
const fullBackup = require('../src/backup/full-backup');

function createFixture() {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'kirin-full-backup-'));
  const dataDir = path.join(root, 'data');
  fs.mkdirSync(path.join(dataDir, 'nested'), { recursive: true });
  fs.writeFileSync(path.join(dataDir, 'bot-data.json'), JSON.stringify({ guilds: { one: true } }));
  fs.writeFileSync(path.join(dataDir, 'nested', 'music.json'), JSON.stringify({ queue: [] }));
  fs.writeFileSync(path.join(dataDir, '.env'), 'DISCORD_TOKEN=must-not-be-in-backup');
  fs.writeFileSync(path.join(dataDir, 'secrets.json'), '{"apiKey":"must-not-be-in-backup"}');
  fs.writeFileSync(path.join(dataDir, 'bot-data.json.tmp'), 'partial');
  fs.writeFileSync(path.join(dataDir, 'bot-data.json.lock'), 'lock');
  return { root, dataDir };
}

test('CMD full backup creates a ZIP containing persistent data but excludes secret-named and temporary files', t => {
  const fixture = createFixture();
  t.after(() => fs.rmSync(fixture.root, { recursive: true, force: true }));

  const result = fullBackup.createFullBackup({ dataDir: fixture.dataDir });
  assert.ok(Buffer.isBuffer(result.buffer));
  assert.equal(result.files, 2);
  assert.equal(result.buffer.readUInt32LE(0), 0x04034B50);
  assert.ok(result.buffer.includes(Buffer.from('BACKUP-MANIFEST.json')));
  assert.ok(result.buffer.includes(Buffer.from('bot-data.json')));
  assert.ok(result.buffer.includes(Buffer.from('music.json')));
  assert.ok(!result.buffer.includes(Buffer.from('must-not-be-in-backup')));
  assert.ok(!result.buffer.includes(Buffer.from('partial')));
});

test('Desktop export writes the same CMD backup ZIP to the selected absolute path', t => {
  const fixture = createFixture();
  t.after(() => fs.rmSync(fixture.root, { recursive: true, force: true }));

  const destination = path.join(fixture.root, 'exports', 'kirin-full-backup-test.zip');
  fs.mkdirSync(path.dirname(destination), { recursive: true });
  const receipt = fullBackup.writeFullBackup(destination, { dataDir: fixture.dataDir });

  assert.equal(receipt.name, path.basename(destination));
  assert.equal(receipt.path, destination);
  assert.equal(receipt.files, 2);
  assert.equal(receipt.bytes, fs.statSync(destination).size);
  assert.equal(fs.readFileSync(destination).readUInt32LE(0), 0x04034B50);
});

test('Desktop export rejects relative paths, non-ZIP paths and destinations inside bot data', t => {
  const fixture = createFixture();
  t.after(() => fs.rmSync(fixture.root, { recursive: true, force: true }));

  assert.throws(() => fullBackup.writeFullBackup('relative-backup.zip', { dataDir: fixture.dataDir }), /lokasi simpan/i);
  assert.throws(() => fullBackup.writeFullBackup(path.join(fixture.root, 'backup.kbu'), { dataDir: fixture.dataDir }), /\.zip/i);
  assert.throws(() => fullBackup.writeFullBackup(path.join(fixture.dataDir, 'backup.zip'), { dataDir: fixture.dataDir }), /folder data/i);
});
