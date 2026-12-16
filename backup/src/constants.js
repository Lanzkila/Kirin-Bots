'use strict';

const FORMAT_ID = 'kirinbots.kirinbackup';
const FORMAT_VERSION = 1;
const MINIMUM_READER_VERSION = 1;
const ARCHIVE_EXTENSION = '.kbu';
const ARCHIVE_BASENAME = 'KirinBots';

const DEFAULT_LIMITS = Object.freeze({
  maxArchiveBytes: 128 * 1024 * 1024,
  maxEntries: 256,
  maxEntryBytes: 32 * 1024 * 1024,
  maxTotalUncompressedBytes: 128 * 1024 * 1024,
  maxCompressionRatio: 1000
});

const STORE_ID_PATTERN = /^[a-z][a-z0-9_]{0,63}$/;
const DISCORD_SNOWFLAKE_PATTERN = /^[0-9]{17,20}$/;
const SHA256_PATTERN = /^[a-f0-9]{64}$/;

module.exports = {
  FORMAT_ID,
  FORMAT_VERSION,
  MINIMUM_READER_VERSION,
  ARCHIVE_EXTENSION,
  ARCHIVE_BASENAME,
  DEFAULT_LIMITS,
  STORE_ID_PATTERN,
  DISCORD_SNOWFLAKE_PATTERN,
  SHA256_PATTERN
};
