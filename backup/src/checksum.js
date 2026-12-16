'use strict';

const crypto = require('node:crypto');
const { fail } = require('./errors');
const { validateArchivePath } = require('./path-policy');

function sha256(data) {
  return crypto.createHash('sha256').update(data).digest('hex');
}

function createChecksumFile(files) {
  const names = [...files.keys()].filter(name => name !== 'checksums.sha256').sort();
  return Buffer.from(names.map(name => sha256(files.get(name)) + '  ' + name).join('\n') + '\n', 'utf8');
}

function parseChecksumFile(input) {
  const text = Buffer.isBuffer(input) ? input.toString('utf8') : String(input);
  if (text.length > 1024 * 1024 || text.includes('\r') || !text.endsWith('\n')) {
    fail('INVALID_CHECKSUMS', 'Checksum file has invalid line endings, size or final newline.');
  }
  const lines = text.slice(0, -1).split('\n');
  const result = new Map();
  let previous = '';
  for (const line of lines) {
    const match = /^([a-f0-9]{64})  (.+)$/.exec(line);
    if (!match) fail('INVALID_CHECKSUMS', 'Checksum line is malformed.');
    const name = validateArchivePath(match[2]);
    if (name === 'checksums.sha256' || result.has(name)) fail('INVALID_CHECKSUMS', 'Checksum file contains a duplicate or self-reference.');
    if (previous && name <= previous) fail('INVALID_CHECKSUMS', 'Checksum entries must be sorted by archive path.');
    previous = name;
    result.set(name, match[1]);
  }
  return result;
}

module.exports = { sha256, createChecksumFile, parseChecksumFile };
