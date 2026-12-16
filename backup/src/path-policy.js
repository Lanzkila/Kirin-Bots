'use strict';

const { STORE_ID_PATTERN, DISCORD_SNOWFLAKE_PATTERN } = require('./constants');
const { fail } = require('./errors');

function normalizeArchivePath(value) {
  if (typeof value !== 'string' || value.length === 0) {
    fail('Nama fail arkib kosong atau tidak sah.', 'INVALID_ARCHIVE_PATH');
  }
  if (value.length > 512 || value.includes('\0') || value.includes('\\')) {
    fail('Nama fail arkib mengandungi aksara atau panjang yang tidak dibenarkan.', 'INVALID_ARCHIVE_PATH');
  }
  if (value.startsWith('/') || /^[a-zA-Z]:/.test(value) || value.startsWith('//')) {
    fail('Laluan mutlak tidak dibenarkan dalam arkib.', 'PATH_TRAVERSAL');
  }

  const segments = value.split('/');
  if (segments.some(segment => !segment || segment === '.' || segment === '..')) {
    fail('Laluan arkib mempunyai segmen kosong atau traversal.', 'PATH_TRAVERSAL');
  }
  if (segments.some(segment => segment.includes(':') || /[\x00-\x1f\x7f]/.test(segment))) {
    fail('Laluan arkib mengandungi aksara kawalan.', 'INVALID_ARCHIVE_PATH');
  }
  return segments.join('/');
}

function expectedStorePath(scope, storeId) {
  if (!STORE_ID_PATTERN.test(storeId)) {
    fail('storeId tidak sah: ' + String(storeId), 'INVALID_STORE_ID');
  }
  if (scope?.type === 'full') return 'data/stores/' + storeId + '.json';
  if (scope?.type === 'server') {
    if (!DISCORD_SNOWFLAKE_PATTERN.test(scope.guildId || '')) {
      fail('guildId server backup tidak sah.', 'INVALID_GUILD_ID');
    }
    return 'data/guilds/' + scope.guildId + '/' + storeId + '.json';
  }
  fail('Scope backup tidak disokong.', 'INVALID_SCOPE');
}

function validateEntryPath(scope, storeId, archivePath) {
  const normalized = normalizeArchivePath(archivePath);
  const expected = expectedStorePath(scope, storeId);
  if (normalized !== expected) {
    fail('Laluan ' + normalized + ' tidak sepadan dengan store ' + storeId + '.', 'STORE_PATH_MISMATCH');
  }
  return normalized;
}

function validateArchiveFilePath(value) {
  const normalized = normalizeArchivePath(value);
  if (normalized === 'manifest.json' || normalized === 'checksums.sha256' || normalized === 'metadata/readme.txt') {
    return normalized;
  }
  if (normalized.startsWith('data/stores/') || normalized.startsWith('data/guilds/')) return normalized;
  fail('Fail tidak dibenarkan dalam arkib: ' + normalized, 'UNEXPECTED_ARCHIVE_ENTRY');
}

module.exports = {
  normalizeArchivePath,
  expectedStorePath,
  validateEntryPath,
  validateArchiveFilePath
};
