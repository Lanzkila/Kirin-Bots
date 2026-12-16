'use strict';

const crypto = require('node:crypto');
const { SHA256_PATTERN } = require('./constants');
const { fail } = require('./errors');

function compareStrings(left, right) {
  return left < right ? -1 : left > right ? 1 : 0;
}

function sha256(data) {
  return crypto.createHash('sha256').update(data).digest('hex');
}

function createChecksumFile(entries) {
  const rows = [...entries]
    .filter(entry => entry.name !== 'checksums.sha256')
    .sort((a, b) => compareStrings(a.name, b.name))
    .map(entry => sha256(entry.data) + '  ' + entry.name);
  return Buffer.from(rows.join('\n') + '\n', 'utf8');
}

function parseChecksumFile(buffer) {
  let source;
  try {
    source = new TextDecoder('utf-8', { fatal: true }).decode(buffer);
  } catch {
    fail('checksums.sha256 bukan UTF-8 yang sah.', 'INVALID_CHECKSUM_FILE');
  }
  if (!source.endsWith('\n') || source.includes('\r')) {
    fail('Format checksums.sha256 tidak sah.', 'INVALID_CHECKSUM_FILE');
  }

  const checksums = new Map();
  const lines = source.slice(0, -1).split('\n');
  let previousPath = '';
  for (const line of lines) {
    const match = /^([a-f0-9]{64})  (.+)$/.exec(line);
    if (!match) fail('Baris checksum tidak sah.', 'INVALID_CHECKSUM_FILE');
    const [, digest, filePath] = match;
    if (!SHA256_PATTERN.test(digest) || checksums.has(filePath)) {
      fail('Checksum berulang atau tidak sah.', 'INVALID_CHECKSUM_FILE');
    }
    if (previousPath && compareStrings(previousPath, filePath) > 0) {
      fail('Senarai checksum tidak tersusun.', 'INVALID_CHECKSUM_FILE');
    }
    previousPath = filePath;
    checksums.set(filePath, digest);
  }
  return checksums;
}

function verifyChecksums(files, checksumBuffer) {
  const declared = parseChecksumFile(checksumBuffer);
  const expectedPaths = [...files.keys()]
    .filter(name => name !== 'checksums.sha256')
    .sort(compareStrings);
  if (declared.size !== expectedPaths.length) {
    fail('Bilangan checksum tidak sepadan dengan kandungan arkib.', 'CHECKSUM_SET_MISMATCH');
  }

  for (const filePath of expectedPaths) {
    const expected = declared.get(filePath);
    if (!expected) fail('Checksum tiada untuk ' + filePath + '.', 'CHECKSUM_MISSING');
    const actual = sha256(files.get(filePath));
    if (actual !== expected) fail('Checksum tidak sepadan untuk ' + filePath + '.', 'CHECKSUM_MISMATCH');
  }
  return true;
}

module.exports = { sha256, createChecksumFile, parseChecksumFile, verifyChecksums };
