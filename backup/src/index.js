'use strict';

const { BackupError } = require('./errors');
const { createKirinBackup } = require('./writer');
const { readKirinBackup } = require('./reader');
const { createStoreRegistry, validateStoresAgainstRegistry } = require('./registry');
const { validateArchivePath, expectedStorePath } = require('./path-policy');
const { FORMAT_ID, FORMAT_VERSION } = require('./manifest');

module.exports = {
  BackupError,
  createKirinBackup,
  readKirinBackup,
  createStoreRegistry,
  validateStoresAgainstRegistry,
  validateArchivePath,
  expectedStorePath,
  FORMAT_ID,
  FORMAT_VERSION
};
