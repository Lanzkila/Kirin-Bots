'use strict';

const {
  FORMAT_ID,
  FORMAT_VERSION,
  MINIMUM_READER_VERSION,
  STORE_ID_PATTERN,
  DISCORD_SNOWFLAKE_PATTERN,
  SHA256_PATTERN
} = require('./constants');
const { fail } = require('./errors');
const { validateEntryPath } = require('./path-policy');

function parseJsonUtf8(buffer, label) {
  let source;
  try {
    source = new TextDecoder('utf-8', { fatal: true }).decode(buffer);
  } catch {
    fail(label + ' bukan UTF-8 yang sah.', 'INVALID_JSON_UTF8');
  }
  if (source.charCodeAt(0) === 0xFEFF) fail(label + ' tidak boleh mempunyai BOM UTF-8.', 'INVALID_JSON_BOM');
  try {
    return JSON.parse(source);
  } catch {
    fail(label + ' mengandungi JSON yang rosak.', 'INVALID_JSON');
  }
}

function assertOnlyKeys(value, allowedKeys, context) {
  for (const key of Object.keys(value)) {
    if (!allowedKeys.has(key)) fail('Property tidak dikenali dalam ' + context + ': ' + key, 'UNKNOWN_MANIFEST_PROPERTY');
  }
}

function validateManifest(manifest) {
  if (!manifest || typeof manifest !== 'object' || Array.isArray(manifest)) {
    fail('Manifest backup tidak sah.', 'INVALID_MANIFEST');
  }
  assertOnlyKeys(manifest, new Set(['format', 'formatVersion', 'minimumReaderVersion', 'createdAtUtc', 'app', 'sourcePlatform', 'scope', 'compression', 'encryption', 'entries']), 'manifest');
  if (manifest.format !== FORMAT_ID) fail('Format backup tidak dikenali.', 'UNSUPPORTED_FORMAT');
  if (manifest.formatVersion !== FORMAT_VERSION) fail('Versi format backup tidak disokong.', 'UNSUPPORTED_FORMAT_VERSION');
  if (!Number.isInteger(manifest.minimumReaderVersion) || manifest.minimumReaderVersion < 1 || manifest.minimumReaderVersion > FORMAT_VERSION) {
    fail('minimumReaderVersion tidak disokong.', 'UNSUPPORTED_READER_VERSION');
  }
  if (typeof manifest.createdAtUtc !== 'string' ||
      !/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,3})?Z$/.test(manifest.createdAtUtc) ||
      Number.isNaN(Date.parse(manifest.createdAtUtc))) {
    fail('createdAtUtc mesti timestamp UTC RFC 3339.', 'INVALID_MANIFEST_TIMESTAMP');
  }
  if (!manifest.app || typeof manifest.app !== 'object' || Array.isArray(manifest.app)) {
    fail('Metadata aplikasi dalam manifest tidak sah.', 'INVALID_MANIFEST_APP');
  }
  assertOnlyKeys(manifest.app, new Set(['name', 'version']), 'app');
  if (manifest.app.name !== 'Kirin Bots' || typeof manifest.app.version !== 'string' || !manifest.app.version.trim() || manifest.app.version.length > 64) {
    fail('Metadata aplikasi dalam manifest tidak sah.', 'INVALID_MANIFEST_APP');
  }
  if (!['android', 'windows'].includes(manifest.sourcePlatform)) {
    fail('sourcePlatform tidak disokong.', 'INVALID_SOURCE_PLATFORM');
  }
  if (manifest.compression !== 'zip-deflate') fail('Algoritma mampatan manifest tidak disokong.', 'UNSUPPORTED_COMPRESSION');

  const scope = manifest.scope;
  if (!scope || typeof scope !== 'object' || Array.isArray(scope) || !['full', 'server'].includes(scope.type)) {
    fail('Scope manifest tidak sah.', 'INVALID_SCOPE');
  }
  assertOnlyKeys(scope, new Set(['type', 'guildId']), 'scope');
  if (!manifest.encryption || typeof manifest.encryption !== 'object' || Array.isArray(manifest.encryption)) {
    fail('Metadata encryption tidak sah.', 'INVALID_ENCRYPTION');
  }
  assertOnlyKeys(manifest.encryption, new Set(['algorithm']), 'encryption');
  if (manifest.encryption.algorithm !== 'none') fail('Arkib terenkripsi belum disokong oleh format v1.', 'UNSUPPORTED_ENCRYPTION');

  if (scope.type === 'full' && scope.guildId !== null) fail('Full backup mesti menggunakan guildId null.', 'INVALID_SCOPE_GUILD');
  if (scope.type === 'server' && !DISCORD_SNOWFLAKE_PATTERN.test(scope.guildId || '')) {
    fail('Server backup memerlukan Discord guildId yang sah.', 'INVALID_SCOPE_GUILD');
  }
  if (!Array.isArray(manifest.entries) || manifest.entries.length === 0 || manifest.entries.length > 253) {
    fail('Manifest mesti mempunyai 1 hingga 253 data store.', 'EMPTY_MANIFEST');
  }

  const seenPaths = new Set();
  const seenStores = new Set();
  let previousPath = '';
  for (const entry of manifest.entries) {
    if (!entry || typeof entry !== 'object' || Array.isArray(entry)) fail('Rekod entry manifest tidak sah.', 'INVALID_MANIFEST_ENTRY');
    assertOnlyKeys(entry, new Set(['path', 'storeId', 'schemaVersion', 'contentType', 'size', 'sha256', 'required']), 'entry');
    if (typeof entry.storeId !== 'string' || !STORE_ID_PATTERN.test(entry.storeId)) fail('storeId manifest tidak sah.', 'INVALID_STORE_ID');
    if (seenStores.has(entry.storeId)) fail('storeId berulang: ' + entry.storeId, 'DUPLICATE_STORE_ID');
    seenStores.add(entry.storeId);
    const entryPath = validateEntryPath(scope, entry.storeId, entry.path);
    if (seenPaths.has(entryPath)) fail('Laluan manifest berulang: ' + entryPath, 'DUPLICATE_MANIFEST_PATH');
    if (previousPath && previousPath > entryPath) fail('Manifest entries mesti tersusun mengikut path.', 'UNSORTED_MANIFEST_ENTRIES');
    previousPath = entryPath;
    seenPaths.add(entryPath);
    if (!Number.isInteger(entry.schemaVersion) || entry.schemaVersion < 1) fail('schemaVersion tidak sah untuk ' + entry.storeId + '.', 'INVALID_SCHEMA_VERSION');
    if (entry.contentType !== 'application/json') fail('contentType tidak disokong untuk ' + entry.storeId + '.', 'UNSUPPORTED_CONTENT_TYPE');
    if (!Number.isSafeInteger(entry.size) || entry.size < 0 || entry.size > 32 * 1024 * 1024) fail('Saiz entry tidak sah untuk ' + entry.storeId + '.', 'INVALID_ENTRY_SIZE');
    if (typeof entry.sha256 !== 'string' || !SHA256_PATTERN.test(entry.sha256)) fail('SHA-256 tidak sah untuk ' + entry.storeId + '.', 'INVALID_ENTRY_HASH');
    if (typeof entry.required !== 'boolean') fail('required mesti boolean untuk ' + entry.storeId + '.', 'INVALID_ENTRY_REQUIRED');
  }
  return manifest;
}

function createManifest({ sourcePlatform, appVersion, scope, entries, createdAtUtc }) {
  const manifest = {
    format: FORMAT_ID,
    formatVersion: FORMAT_VERSION,
    minimumReaderVersion: MINIMUM_READER_VERSION,
    createdAtUtc,
    app: { name: 'Kirin Bots', version: appVersion },
    sourcePlatform,
    scope,
    compression: 'zip-deflate',
    encryption: { algorithm: 'none' },
    entries
  };
  return validateManifest(manifest);
}

module.exports = { parseJsonUtf8, validateManifest, createManifest };
