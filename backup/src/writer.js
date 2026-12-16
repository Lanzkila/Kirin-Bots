'use strict';

const { createHash } = require('node:crypto');
const { writeZip } = require('./zip');
const { createChecksumFile, sha256 } = require('./checksum');
const { FORMAT_ID, FORMAT_VERSION, validateManifest } = require('./manifest');
const { expectedStorePath, validateArchivePath } = require('./path-policy');
const { validateStoresAgainstRegistry } = require('./registry');
const { readKirinBackup } = require('./reader');
const { fail } = require('./errors');

function stableJson(value, seen = new Set()) {
  if (value === null || typeof value === 'string' || typeof value === 'boolean') return JSON.stringify(value);
  if (typeof value === 'number') {
    if (!Number.isFinite(value)) fail('INVALID_STORE_DATA', 'Store JSON cannot contain non-finite numbers.');
    return JSON.stringify(value);
  }
  if (Array.isArray(value)) {
    if (seen.has(value)) fail('INVALID_STORE_DATA', 'Store JSON cannot contain circular references.');
    seen.add(value);
    const result = '[' + value.map(item => stableJson(item, seen)).join(',') + ']';
    seen.delete(value);
    return result;
  }
  if (typeof value === 'object') {
    if (Object.getPrototypeOf(value) !== Object.prototype && Object.getPrototypeOf(value) !== null) {
      fail('INVALID_STORE_DATA', 'Store data must contain only plain JSON objects.');
    }
    if (seen.has(value)) fail('INVALID_STORE_DATA', 'Store JSON cannot contain circular references.');
    seen.add(value);
    const keys = Object.keys(value).sort();
    const result = '{' + keys.map(key => JSON.stringify(key) + ':' + stableJson(value[key], seen)).join(',') + '}';
    seen.delete(value);
    return result;
  }
  fail('INVALID_STORE_DATA', 'Store data contains a value that is not JSON serializable.');
}

function createKirinBackup(options = {}) {
  const sourcePlatform = options.sourcePlatform;
  const scope = options.scope || { type: 'full', guildId: null };
  const stores = options.stores;
  if (!['android', 'windows'].includes(sourcePlatform)) fail('INVALID_ARGUMENT', 'sourcePlatform must be android or windows.');
  if (!Array.isArray(stores)) fail('INVALID_ARGUMENT', 'stores must be an array of explicitly selected store snapshots.');
  if (options.registry) validateStoresAgainstRegistry(stores, options.registry);

  const files = new Map();
  const entries = [];
  for (const store of stores) {
    if (!store || typeof store !== 'object') fail('INVALID_ARGUMENT', 'Each store snapshot must be an object.');
    const path = validateArchivePath(expectedStorePath(scope, store.storeId));
    if (!Number.isInteger(store.schemaVersion) || store.schemaVersion < 1) fail('INVALID_ARGUMENT', 'Each store needs a positive schemaVersion.');
    const payload = Buffer.from(stableJson(store.data), 'utf8');
    const entry = {
      path,
      storeId: store.storeId,
      schemaVersion: store.schemaVersion,
      contentType: 'application/json',
      size: payload.length,
      sha256: sha256(payload),
      required: store.required === true
    };
    entries.push(entry);
    files.set(path, payload);
  }

  const manifest = {
    format: FORMAT_ID,
    formatVersion: FORMAT_VERSION,
    minimumReaderVersion: 1,
    createdAtUtc: options.createdAtUtc || new Date().toISOString(),
    app: {
      name: options.appName || 'Kirin Bots',
      version: options.appVersion || '0.0.0'
    },
    sourcePlatform,
    scope,
    compression: 'zip-deflate',
    encryption: { algorithm: 'none' },
    entries
  };
  validateManifest(manifest);
  const manifestBytes = Buffer.from(JSON.stringify(manifest, null, 2) + '\n', 'utf8');
  files.set('manifest.json', manifestBytes);

  if (options.readme !== undefined) {
    if (typeof options.readme !== 'string' || Buffer.byteLength(options.readme, 'utf8') > 32768) fail('INVALID_ARGUMENT', 'Optional readme must be text no larger than 32 KiB.');
    files.set('metadata/readme.txt', Buffer.from(options.readme, 'utf8'));
  }

  files.set('checksums.sha256', createChecksumFile(files));
  const archiveEntries = [...files.entries()].map(([name, data]) => ({ name, data }));
  const output = writeZip(archiveEntries);

  // Reopen the output before returning it. A malformed archive is never emitted as a successful backup.
  readKirinBackup(output, { supportedStoreIds: stores.map(store => store.storeId) });
  return output;
}

module.exports = { createKirinBackup };
