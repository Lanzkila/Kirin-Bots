'use strict';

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
    const items = [];
    for (let i = 0; i < value.length; i++) {
      if (!Object.prototype.hasOwnProperty.call(value, i)) fail('INVALID_STORE_DATA', 'Sparse arrays are not valid store JSON.');
      items.push(stableJson(value[i], seen));
    }
    seen.delete(value);
    return '[' + items.join(',') + ']';
  }
  if (typeof value === 'object') {
    const prototype = Object.getPrototypeOf(value);
    if (prototype !== Object.prototype && prototype !== null) {
      fail('INVALID_STORE_DATA', 'Store data must contain only plain JSON objects.');
    }
    if (seen.has(value)) fail('INVALID_STORE_DATA', 'Store JSON cannot contain circular references.');
    seen.add(value);
    const descriptors = Object.getOwnPropertyDescriptors(value);
    const keys = Object.keys(value).sort();
    const fields = [];
    for (const key of keys) {
      if (!Object.prototype.hasOwnProperty.call(descriptors[key], 'value')) {
        fail('INVALID_STORE_DATA', 'Store JSON cannot contain getters or setters.');
      }
      fields.push(JSON.stringify(key) + ':' + stableJson(descriptors[key].value, seen));
    }
    seen.delete(value);
    return '{' + fields.join(',') + '}';
  }
  fail('INVALID_STORE_DATA', 'Store data contains a value that is not JSON serializable.');
}

function createKirinBackup(options = {}) {
  const sourcePlatform = options.sourcePlatform;
  const scope = options.scope || { type: 'full', guildId: null };
  const stores = options.stores;
  if (!['android', 'windows'].includes(sourcePlatform)) fail('INVALID_ARGUMENT', 'sourcePlatform must be android or windows.');
  if (!Array.isArray(stores) || stores.length === 0) {
    fail('INVALID_ARGUMENT', 'At least one explicitly selected store snapshot is required.');
  }
  if (options.registry) validateStoresAgainstRegistry(stores, options.registry);

  if (stores.length > 4096) fail('ZIP_LIMIT', 'Store count exceeds the manifest limit.');
  const files = new Map();
  const entries = [];
  const seenStoreIds = new Set();
  let totalPayloadBytes = 0;
  for (const store of stores) {
    if (!store || typeof store !== 'object' || Array.isArray(store)) {
      fail('INVALID_ARGUMENT', 'Each store snapshot must be an object.');
    }
    if (store.required !== undefined && typeof store.required !== 'boolean') {
      fail('INVALID_ARGUMENT', 'Store required flag must be a boolean when supplied.');
    }
    if (typeof store.storeId !== 'string' || !/^[a-z][a-z0-9_]{0,63}$/.test(store.storeId)) {
      fail('INVALID_ARGUMENT', 'Each store needs a valid logical storeId.');
    }
    if (seenStoreIds.has(store.storeId)) fail('DUPLICATE_STORE', 'Duplicate store snapshot: ' + store.storeId);
    seenStoreIds.add(store.storeId);
    const path = validateArchivePath(expectedStorePath(scope, store.storeId));
    if (!Number.isInteger(store.schemaVersion) || store.schemaVersion < 1) fail('INVALID_ARGUMENT', 'Each store needs a positive schemaVersion.');
    const payload = Buffer.from(stableJson(store.data), 'utf8');
    if (payload.length > 16 * 1024 * 1024) fail('ZIP_LIMIT', 'A single store exceeds 16 MiB.');
    totalPayloadBytes += payload.length;
    if (totalPayloadBytes > 56 * 1024 * 1024) fail('ZIP_LIMIT', 'Combined store data exceeds 64 MiB.');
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
    if (typeof options.readme !== 'string' || Buffer.byteLength(options.readme, 'utf8') > 32768) {
      fail('INVALID_ARGUMENT', 'Optional readme must be text no larger than 32 KiB.');
    }
    files.set('metadata/readme.txt', Buffer.from(options.readme, 'utf8'));
  }
  files.set('checksums.sha256', createChecksumFile(files));

  const archiveEntries = [...files.entries()].map(([name, data]) => ({ name, data }));
  const output = writeZip(archiveEntries);
  readKirinBackup(output, { supportedStoreIds: stores.map(store => store.storeId) });
  return output;
}

module.exports = { createKirinBackup };
