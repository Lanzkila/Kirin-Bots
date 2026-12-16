'use strict';

class KirinBackupError extends Error {
  constructor(message, code = 'KIRIN_BACKUP_ERROR', options = {}) {
    super(message, options);
    this.name = 'KirinBackupError';
    this.code = code;
  }
}

function fail(message, code) {
  throw new KirinBackupError(message, code);
}

module.exports = { KirinBackupError, fail };
