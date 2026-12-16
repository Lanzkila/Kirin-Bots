'use strict';

const { readZip } = require('./zip');
const { parseChecksumFile, sha256 } = require('./checksum');
const { validateManifest } = require('./manifest');
const { validateArchivePath } = require('./path-policy');
const { fail } = require('./errors');

const { TextDecoder } = require('node:util');
const utf8Decoder = new TextDecoder('utf-8', { fatal: true, ignoreBOM: true });

function decodeUtf8(buffer, label) {
  try {
    return utf8Decoder.decode(buffer);
  } catch {
    fail('INVALID_UTF8', label + ' is not valid UTF-8.');
  }
}

function readKirinBackup(input, options = {}) {
  const files = readZip(input, options.limits || {});
  if (!files.has('manifest.json') || !files.has('checksums.sha256')) {
    fail('INVALID_BACKUP', 'manifest.json and checksums.sha256 are required.');
  }

  const manifestBytes = files.get('manifest.json');
  let manifest;
  const manifestText = decodeUtf8(manifestBytes, 'manifest.json');
  if (manifestText.charCodeAt(0) === 0xfeff) fail('INVALID_MANIFEST', 'Manifest must not contain a UTF-8 BOM.');
  try {
    manifest = JSON.parse(manifestText);
  } catch {
    fail('INVALID_MANIFEST', 'manifest.json is not valid JSON.');
  }
  validateManifest(manifest);

  const expectedNames = new Set(['manifest.json', 'checksums.sha256']);
  if (files.has('metadata/readme.txt')) {
    if (files.get('metadata/readme.txt').length > 32768) fail('ZIP_LIMIT', 'metadata/readme.txt exceeds 32 KiB.');
    expectedNames.add('metadata/readme.txt');
  }
  for (const entry of manifest.entries) expectedNames.add(entry.path);

  for (const name of files.keys()) {
    validateArchivePath(name);
    if (!expectedNames.has(name)) fail('UNDECLARED_ENTRY', 'Archive contains an entry not declared by the v1 manifest: ' + name);
  }
  for (const name of expectedNames) {
    if (name !== 'checksums.sha256' && !files.has(name)) fail('MISSING_ENTRY', 'Declared archive entry is missing: ' + name);
  }

  const checksums = parseChecksumFile(files.get('checksums.sha256'));
  const actualNames = [...files.keys()].filter(name => name !== 'checksums.sha256').sort();
  const checksumNames = [...checksums.keys()];
  if (actualNames.length !== checksumNames.length || actualNames.some((name, i) => name !== checksumNames[i])) {
    fail('INVALID_CHECKSUMS', 'Checksum list does not exactly cover the archive files.');
  }
  for (const name of actualNames) {
    if (sha256(files.get(name)) !== checksums.get(name)) fail('CHECKSUM_MISMATCH', 'SHA-256 verification failed for ' + name);
  }

  const supported = options.supportedStoreIds ? new Set(options.supportedStoreIds) : null;
  const stores = [];
  const skippedStores = [];
  for (const entry of manifest.entries) {
    const payload = files.get(entry.path);
    if (payload.length !== entry.size) fail('SIZE_MISMATCH', 'Manifest payload size does not match ' + entry.storeId);
    const isSupported = !supported || supported.has(entry.storeId);
    if (!isSupported && entry.required) fail('UNKNOWN_REQUIRED_STORE', 'Backup contains an unknown required store: ' + entry.storeId);
    if (!isSupported) {
      skippedStores.push({ storeId: entry.storeId, reason: 'unsupported-optional-store', schemaVersion: entry.schemaVersion });
      continue;
    }
    let data;
    const payloadText = decodeUtf8(payload, 'Store payload ' + entry.storeId);
    try {
      data = JSON.parse(payloadText);
    } catch {
      fail('INVALID_STORE_JSON', 'Store payload is not valid JSON: ' + entry.storeId);
    }
    stores.push({
      storeId: entry.storeId,
      schemaVersion: entry.schemaVersion,
      required: entry.required,
      path: entry.path,
      data
    });
  }

  return {
    manifest,
    stores,
    skippedStores,
    metadata: files.has('metadata/readme.txt') ? { readme: decodeUtf8(files.get('metadata/readme.txt'), 'metadata/readme.txt') } : {}
  };
}

module.exports = { readKirinBackup };
