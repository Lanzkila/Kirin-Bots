'use strict';

const { DEFAULT_LIMITS, FORMAT_VERSION, ARCHIVE_BASENAME, ARCHIVE_EXTENSION, STORE_ID_PATTERN } = require('./constants');
const { fail } = require('./errors');
const { sha256, createChecksumFile, verifyChecksums } = require('./checksums');
const { createManifest, parseJsonUtf8, validateManifest } = require('./manifest');
const { expectedStorePath, validateArchiveFilePath } = require('./path-policy');
const { createZip, readZip } = require('./zip');

function comparePaths(left, right) {
  return left < right ? -1 : left > right ? 1 : 0;
}

function normalizeTimestamp(value) {
  const date = value instanceof Date ? value : new Date(value);
  if (Number.isNaN(date.getTime())) fail('Tarikh penciptaan backup tidak sah.', 'INVALID_CREATED_AT');
  return date.toISOString().replace(/\.000Z$/, 'Z');
}

function encodeJson(value, storeId) {
  let json;
  try {
    json = JSON.stringify(value);
  } catch (error) {
    fail('Data store ' + storeId + ' tidak boleh diserialkan: ' + error.message, 'STORE_SERIALIZATION_FAILED');
  }
  if (typeof json !== 'string') fail('Data store ' + storeId + ' bukan nilai JSON.', 'STORE_SERIALIZATION_FAILED');
  return Buffer.from(json, 'utf8');
}

function createKirinBackup({
  sourcePlatform,
  appVersion,
  scope = { type: 'full', guildId: null },
  stores,
  createdAt = new Date(),
  includeReadme = true,
  limits = {}
} = {}) {
  const activeLimits = { ...DEFAULT_LIMITS, ...limits };
  if (!['android', 'windows'].includes(sourcePlatform)) fail('sourcePlatform mesti android atau windows.', 'INVALID_SOURCE_PLATFORM');
  if (typeof appVersion !== 'string' || !appVersion.trim()) fail('appVersion diperlukan.', 'INVALID_APP_VERSION');
  if (!Array.isArray(stores) || stores.length === 0) fail('Sekurang-kurangnya satu store diperlukan.', 'EMPTY_STORE_LIST');
  if (stores.length > activeLimits.maxEntries - 3) fail('Bilangan store melebihi had arkib.', 'ZIP_ENTRY_LIMIT');
  if (scope?.type === 'full' && scope.guildId !== null) fail('Full backup mesti menggunakan guildId null.', 'INVALID_SCOPE_GUILD');

  const timestamp = normalizeTimestamp(createdAt);
  const dataEntries = [];
  const manifestEntries = [];
  const seen = new Set();
  let totalBytes = 0;

  for (const store of stores) {
    if (!store || typeof store !== 'object' || typeof store.storeId !== 'string' || !STORE_ID_PATTERN.test(store.storeId)) {
      fail('Store memerlukan storeId yang sah.', 'INVALID_STORE_ID');
    }
    if (seen.has(store.storeId)) fail('Store berulang: ' + store.storeId, 'DUPLICATE_STORE_ID');
    seen.add(store.storeId);
    const schemaVersion = store.schemaVersion ?? 1;
    if (!Number.isInteger(schemaVersion) || schemaVersion < 1) fail('schemaVersion tidak sah: ' + store.storeId, 'INVALID_SCHEMA_VERSION');
    if (store.required !== undefined && typeof store.required !== 'boolean') fail('required tidak sah: ' + store.storeId, 'INVALID_ENTRY_REQUIRED');

    const data = encodeJson(store.data, store.storeId);
    if (data.length > activeLimits.maxEntryBytes) fail('Store terlalu besar: ' + store.storeId, 'ZIP_ENTRY_TOO_LARGE');
    totalBytes += data.length;
    if (totalBytes > activeLimits.maxTotalUncompressedBytes) fail('Jumlah data store melebihi had backup.', 'ZIP_TOTAL_TOO_LARGE');
    const archivePath = expectedStorePath(scope, store.storeId);
    dataEntries.push({ name: archivePath, data });
    manifestEntries.push({
      path: archivePath,
      storeId: store.storeId,
      schemaVersion,
      contentType: 'application/json',
      size: data.length,
      sha256: sha256(data),
      required: store.required === true
    });
  }

  manifestEntries.sort((a, b) => comparePaths(a.path, b.path));
  dataEntries.sort((a, b) => comparePaths(a.name, b.name));
  const manifest = createManifest({
    sourcePlatform,
    appVersion: appVersion.trim(),
    scope,
    entries: manifestEntries,
    createdAtUtc: timestamp
  });
  const files = [
    { name: 'manifest.json', data: Buffer.from(JSON.stringify(manifest, null, 2) + '\n', 'utf8') },
    ...dataEntries
  ];
  if (includeReadme) {
    const readme = [
      'KirinBots.KirinBackup (.kbu)',
      '',
      'Portable Kirin Bots backup archive.',
      'Credentials, tokens, OS-bound secrets, caches, runtime logs and media are not included.',
      'Inspect and validate this archive with a compatible Kirin Bots version before restoring.'
    ].join('\n') + '\n';
    files.push({ name: 'metadata/readme.txt', data: Buffer.from(readme, 'utf8') });
  }
  files.sort((a, b) => comparePaths(a.name, b.name));
  const checksumFile = createChecksumFile(files);
  files.push({ name: 'checksums.sha256', data: checksumFile });

  const buffer = createZip(files, timestamp);
  if (buffer.length > activeLimits.maxArchiveBytes) fail('Arkib backup melebihi had saiz.', 'ARCHIVE_SIZE_LIMIT');
  const stamp = timestamp.replace(/[-:]/g, '').replace(/\.\d{3}Z$/, 'Z');
  return {
    buffer,
    fileName: ARCHIVE_BASENAME + '-' + stamp + ARCHIVE_EXTENSION,
    formatVersion: FORMAT_VERSION,
    manifest
  };
}

function inspectKirinBackup(buffer, { supportedStoreIds = null, limits = {} } = {}) {
  const activeLimits = { ...DEFAULT_LIMITS, ...limits };
  const files = readZip(buffer, activeLimits);
  if (!files.has('manifest.json') || !files.has('checksums.sha256')) {
    fail('Arkib mesti mengandungi manifest.json dan checksums.sha256.', 'MISSING_ARCHIVE_CONTROL_FILE');
  }

  for (const name of files.keys()) validateArchiveFilePath(name);
  if (files.has('metadata/readme.txt') && files.get('metadata/readme.txt').length > 64 * 1024) {
    fail('metadata/readme.txt terlalu besar.', 'METADATA_SIZE_LIMIT');
  }

  verifyChecksums(files, files.get('checksums.sha256'));
  const manifest = validateManifest(parseJsonUtf8(files.get('manifest.json'), 'manifest.json'));
  const manifestPaths = new Set(manifest.entries.map(entry => entry.path));
  const permittedPaths = new Set(['manifest.json', 'checksums.sha256', 'metadata/readme.txt', ...manifestPaths]);
  for (const name of files.keys()) {
    if (!permittedPaths.has(name)) fail('Fail arkib tidak disenaraikan dalam manifest: ' + name, 'UNDECLARED_ARCHIVE_ENTRY');
  }
  for (const payloadPath of manifestPaths) {
    if (!files.has(payloadPath)) fail('Payload tiada dalam arkib: ' + payloadPath, 'MISSING_PAYLOAD');
  }
  if (files.size !== permittedPaths.size - (permittedPaths.has('metadata/readme.txt') && !files.has('metadata/readme.txt') ? 1 : 0)) {
    fail('Kandungan arkib tidak sepadan dengan manifest.', 'ARCHIVE_CONTENT_MISMATCH');
  }

  const supported = supportedStoreIds == null ? null : new Set(supportedStoreIds);
  const skippedStores = [];
  for (const entry of manifest.entries) {
    const payload = files.get(entry.path);
    if (payload.length !== entry.size) fail('Saiz payload tidak sepadan: ' + entry.storeId, 'PAYLOAD_SIZE_MISMATCH');
    if (sha256(payload) !== entry.sha256) fail('SHA-256 payload tidak sepadan: ' + entry.storeId, 'PAYLOAD_HASH_MISMATCH');
    if (supported && !supported.has(entry.storeId)) {
      if (entry.required) fail('Store wajib tidak dikenali: ' + entry.storeId, 'UNKNOWN_REQUIRED_STORE');
      skippedStores.push(entry.storeId);
    }
  }
  return {
    manifest,
    archiveBytes: buffer.length,
    payloadCount: manifest.entries.length,
    skippedStores,
    files
  };
}

function readKirinBackup(buffer, options = {}) {
  const inspection = inspectKirinBackup(buffer, options);
  const supported = options.supportedStoreIds == null ? null : new Set(options.supportedStoreIds);
  const stores = [];
  for (const entry of inspection.manifest.entries) {
    if (supported && !supported.has(entry.storeId)) continue;
    stores.push({
      storeId: entry.storeId,
      schemaVersion: entry.schemaVersion,
      required: entry.required,
      data: parseJsonUtf8(inspection.files.get(entry.path), entry.path)
    });
  }
  return {
    manifest: inspection.manifest,
    stores,
    skippedStores: inspection.skippedStores
  };
}

module.exports = { createKirinBackup, inspectKirinBackup, readKirinBackup };
