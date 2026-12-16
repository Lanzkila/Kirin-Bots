'use strict';

const { fail } = require('./errors');

const CONTROL_CHARS = /[\u0000-\u001f\u007f]/;

function validateArchivePath(value) {
  if (typeof value !== 'string' || value.length === 0 || value.length > 512) {
    fail('INVALID_PATH', 'Archive path must be a non-empty string of at most 512 characters.');
  }
  if (value !== value.normalize('NFC')) fail('INVALID_PATH', 'Archive path must use NFC Unicode normalization.');
  if (CONTROL_CHARS.test(value) || value.includes('\\')) fail('INVALID_PATH', 'Archive path contains a control character or backslash.');
  if (value.startsWith('/') || /^[a-zA-Z]:/.test(value)) fail('INVALID_PATH', 'Absolute and drive-letter paths are forbidden.');

  const parts = value.split('/');
  if (parts.some(part => part.length === 0 || part === '.' || part === '..')) {
    fail('INVALID_PATH', 'Archive path contains an empty, current-directory or parent-directory segment.');
  }
  if (parts[0] !== 'data' && parts[0] !== 'metadata' && value !== 'manifest.json' && value !== 'checksums.sha256') {
    fail('INVALID_PATH', 'Archive path is outside the declared KirinBackup roots.');
  }
  if (value === 'manifest.json' || value === 'checksums.sha256') return value;
  if (value.startsWith('metadata/') && value !== 'metadata/readme.txt') {
    fail('INVALID_PATH', 'Only metadata/readme.txt is currently allowed in metadata/.');
  }
  if (value.startsWith('data/') && !(value.startsWith('data/stores/') || value.startsWith('data/guilds/'))) {
    fail('INVALID_PATH', 'Data entries must be under data/stores/ or data/guilds/.');
  }
  return value;
}

function expectedStorePath(scope, storeId) {
  if (!scope || !['full', 'server'].includes(scope.type)) {
    fail('INVALID_SCOPE', 'Backup scope must be full or server.');
  }
  if (scope.type === 'full') {
    if (scope.guildId !== null) fail('INVALID_SCOPE', 'Full backups must have a null guildId.');
    return 'data/stores/' + storeId + '.json';
  }
  if (typeof scope.guildId !== 'string' || !/^\d{17,20}$/.test(scope.guildId)) {
    fail('INVALID_SCOPE', 'Server backups require a Discord snowflake guildId.');
  }
  return 'data/guilds/' + scope.guildId + '/' + storeId + '.json';
}

module.exports = { validateArchivePath, expectedStorePath };
