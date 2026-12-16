'use strict';

const { fail } = require('./errors');
const { validateArchivePath, expectedStorePath } = require('./path-policy');

const FORMAT_ID = 'kirinbots.kirinbackup';
const FORMAT_VERSION = 1;
const STORE_ID = /^[a-z][a-z0-9_]{0,63}$/;
const SHA256 = /^[a-f0-9]{64}$/;

function isRecord(value) {
  return value !== null && typeof value === 'object' && !Array.isArray(value);
}

function assertOnlyKeys(value, allowed, label) {
  for (const key of Object.keys(value)) {
    if (!allowed.includes(key)) fail('INVALID_MANIFEST', label + ' contains an unsupported field: ' + key);
  }
}

function validateManifest(manifest) {
  if (!isRecord(manifest)) fail('INVALID_MANIFEST', 'Manifest must be a JSON object.');
  assertOnlyKeys(manifest, [
    'format', 'formatVersion', 'minimumReaderVersion', 'createdAtUtc',
    'app', 'sourcePlatform', 'scope', 'compression', 'encryption', 'entries'
  ], 'Manifest');

  if (manifest.format !== FORMAT_ID || manifest.formatVersion !== FORMAT_VERSION) {
    fail('UNSUPPORTED_FORMAT', 'Backup format identifier or version is not supported.');
  }
  if (!Number.isInteger(manifest.minimumReaderVersion) || manifest.minimumReaderVersion < 1 || manifest.minimumReaderVersion > FORMAT_VERSION) {
    fail('UNSUPPORTED_READER', 'Backup requires an unsupported reader version.');
  }
  if (typeof manifest.createdAtUtc !== 'string' ||
      !/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,3})?Z$/.test(manifest.createdAtUtc) ||
      !Number.isFinite(Date.parse(manifest.createdAtUtc))) {
    fail('INVALID_MANIFEST', 'createdAtUtc must be a valid UTC RFC 3339 timestamp.');
  }

  if (!isRecord(manifest.app)) fail('INVALID_MANIFEST', 'Manifest app must be an object.');
  assertOnlyKeys(manifest.app, ['name', 'version'], 'Manifest app');
  if (typeof manifest.app.name !== 'string' || !manifest.app.name.trim() ||
      typeof manifest.app.version !== 'string' || !manifest.app.version.trim()) {
    fail('INVALID_MANIFEST', 'Manifest app name and version are required.');
  }
  if (!['android', 'windows'].includes(manifest.sourcePlatform)) {
    fail('INVALID_MANIFEST', 'sourcePlatform must be android or windows.');
  }

  if (!isRecord(manifest.scope)) fail('INVALID_SCOPE', 'Manifest scope must be an object.');
  assertOnlyKeys(manifest.scope, ['type', 'guildId'], 'Manifest scope');
  if (!['full', 'server'].includes(manifest.scope.type)) fail('INVALID_SCOPE', 'Manifest scope must be full or server.');
  if (manifest.scope.type === 'full' && manifest.scope.guildId !== null) {
    fail('INVALID_SCOPE', 'Full backup guildId must be null.');
  }
  if (manifest.scope.type === 'server' &&
      (typeof manifest.scope.guildId !== 'string' || !/^\d{17,20}$/.test(manifest.scope.guildId))) {
    fail('INVALID_SCOPE', 'Server backup guildId must be a Discord snowflake string.');
  }

  if (!isRecord(manifest.encryption)) fail('UNSUPPORTED_FEATURE', 'Encryption metadata must be an object.');
  assertOnlyKeys(manifest.encryption, ['algorithm'], 'Encryption metadata');
  if (manifest.compression !== 'zip-deflate' || manifest.encryption.algorithm !== 'none') {
    fail('UNSUPPORTED_FEATURE', 'KirinBackup v1 requires ZIP Deflate and no encryption.');
  }
  if (!Array.isArray(manifest.entries) || manifest.entries.length > 4096) {
    fail('INVALID_MANIFEST', 'Manifest entries must be an array within the entry limit.');
  }

  const paths = new Set();
  const stores = new Set();
  for (const entry of manifest.entries) {
    if (!isRecord(entry)) fail('INVALID_MANIFEST', 'Each manifest entry must be an object.');
    assertOnlyKeys(entry, ['path', 'storeId', 'schemaVersion', 'contentType', 'size', 'sha256', 'required'], 'Manifest entry');

    if (typeof entry.storeId !== 'string' || !STORE_ID.test(entry.storeId)) fail('INVALID_MANIFEST', 'Store ID is invalid.');
    if (stores.has(entry.storeId)) fail('DUPLICATE_STORE', 'Manifest contains a duplicate store ID.');
    stores.add(entry.storeId);
    if (!Number.isInteger(entry.schemaVersion) || entry.schemaVersion < 1) fail('INVALID_MANIFEST', 'Store schemaVersion must be a positive integer.');
    if (!Number.isSafeInteger(entry.size) || entry.size < 0) fail('INVALID_MANIFEST', 'Store size must be a non-negative safe integer.');
    if (typeof entry.sha256 !== 'string' || !SHA256.test(entry.sha256)) fail('INVALID_MANIFEST', 'Store SHA-256 digest is invalid.');
    if (entry.contentType !== 'application/json' || typeof entry.required !== 'boolean') fail('INVALID_MANIFEST', 'Store contentType or required flag is invalid.');

    const expected = expectedStorePath(manifest.scope, entry.storeId);
    if (typeof entry.path !== 'string' || validateArchivePath(entry.path) !== expected) {
      fail('INVALID_MANIFEST', 'Store path does not match its scope and logical store ID.');
    }
    if (paths.has(entry.path)) fail('DUPLICATE_PATH', 'Manifest contains a duplicate payload path.');
    paths.add(entry.path);
  }
  return manifest;
}

module.exports = { FORMAT_ID, FORMAT_VERSION, STORE_ID, validateManifest };
