'use strict';

class BackupError extends Error {
  constructor(code, message, details) {
    super(message);
    this.name = 'BackupError';
    this.code = code;
    if (details !== undefined) this.details = details;
  }
}

function fail(code, message, details) {
  throw new BackupError(code, message, details);
}

module.exports = { BackupError, fail };
