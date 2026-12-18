'use strict';

const zlib = require('node:zlib');
const { TextDecoder } = require('node:util');
const { fail } = require('./errors');
const { validateArchivePath } = require('./path-policy');

const SIG_LOCAL = 0x04034b50;
const SIG_CENTRAL = 0x02014b50;
const SIG_EOCD = 0x06054b50;
const SIG_ZIP64_EOCD = 0x06064b50;
const SIG_ZIP64_LOCATOR = 0x07064b50;
const decoder = new TextDecoder('utf-8', { fatal: true });

let crcTable;
function getCrcTable() {
  if (crcTable) return crcTable;
  crcTable = new Uint32Array(256);
  for (let n = 0; n < 256; n++) {
    let c = n;
    for (let k = 0; k < 8; k++) c = (c & 1) ? (0xedb88320 ^ (c >>> 1)) : (c >>> 1);
    crcTable[n] = c >>> 0;
  }
  return crcTable;
}

function crc32(buffer) {
  const table = getCrcTable();
  let c = 0xffffffff;
  for (let i = 0; i < buffer.length; i++) c = table[(c ^ buffer[i]) & 0xff] ^ (c >>> 8);
  return (c ^ 0xffffffff) >>> 0;
}

function readSafe64(buffer, offset, label) {
  const value = buffer.readBigUInt64LE(offset);
  if (value > BigInt(Number.MAX_SAFE_INTEGER)) fail('ZIP_LIMIT', label + ' exceeds the safe integer range.');
  return Number(value);
}

function writeZip(entries) {
  if (!Array.isArray(entries) || entries.length > 4100) fail('ZIP_LIMIT', 'Too many ZIP entries.');
  const localParts = [];
  const centralParts = [];
  const seen = new Set();
  let offset = 0;

  for (const entry of entries) {
    const name = validateArchivePath(entry.name);
    if (seen.has(name)) fail('DUPLICATE_PATH', 'ZIP writer received a duplicate path.');
    seen.add(name);
    const data = Buffer.from(entry.data);
    const compressed = zlib.deflateRawSync(data, { level: 6 });
    const method = 8;
    const nameBytes = Buffer.from(name, 'utf8');
    const checksum = crc32(data);
    if (data.length > 0xffffffff || compressed.length > 0xffffffff || offset > 0xffffffff) {
      fail('ZIP64_WRITE_REQUIRED', 'ZIP64 output is not enabled for this bounded v1 writer.');
    }

    const local = Buffer.alloc(30 + nameBytes.length);
    local.writeUInt32LE(SIG_LOCAL, 0);
    local.writeUInt16LE(20, 4);
    local.writeUInt16LE(0x0800, 6);
    local.writeUInt16LE(method, 8);
    local.writeUInt16LE(0, 10);
    local.writeUInt16LE(33, 12);
    local.writeUInt32LE(checksum, 14);
    local.writeUInt32LE(compressed.length, 18);
    local.writeUInt32LE(data.length, 22);
    local.writeUInt16LE(nameBytes.length, 26);
    local.writeUInt16LE(0, 28);
    nameBytes.copy(local, 30);
    localParts.push(local, compressed);

    const central = Buffer.alloc(46 + nameBytes.length);
    central.writeUInt32LE(SIG_CENTRAL, 0);
    central.writeUInt16LE(0x0314, 4);
    central.writeUInt16LE(20, 6);
    central.writeUInt16LE(0x0800, 8);
    central.writeUInt16LE(method, 10);
    central.writeUInt16LE(0, 12);
    central.writeUInt16LE(33, 14);
    central.writeUInt32LE(checksum, 16);
    central.writeUInt32LE(compressed.length, 20);
    central.writeUInt32LE(data.length, 24);
    central.writeUInt16LE(nameBytes.length, 28);
    central.writeUInt16LE(0, 30);
    central.writeUInt16LE(0, 32);
    central.writeUInt16LE(0, 34);
    central.writeUInt16LE(0, 36);
    central.writeUInt32LE((0o100644 << 16) >>> 0, 38);
    central.writeUInt32LE(offset, 42);
    nameBytes.copy(central, 46);
    centralParts.push(central);

    offset += local.length + compressed.length;
  }

  const centralOffset = offset;
  const centralBuffer = Buffer.concat(centralParts);
  if (centralOffset > 0xffffffff || centralBuffer.length > 0xffffffff || entries.length > 0xffff) {
    fail('ZIP64_WRITE_REQUIRED', 'ZIP64 output is not enabled for this bounded v1 writer.');
  }
  const eocd = Buffer.alloc(22);
  eocd.writeUInt32LE(SIG_EOCD, 0);
  eocd.writeUInt16LE(0, 4);
  eocd.writeUInt16LE(0, 6);
  eocd.writeUInt16LE(entries.length, 8);
  eocd.writeUInt16LE(entries.length, 10);
  eocd.writeUInt32LE(centralBuffer.length, 12);
  eocd.writeUInt32LE(centralOffset, 16);
  eocd.writeUInt16LE(0, 20);
  return Buffer.concat([...localParts, centralBuffer, eocd]);
}

function findEndRecord(buffer) {
  const min = Math.max(0, buffer.length - 65557);
  for (let offset = buffer.length - 22; offset >= min; offset--) {
    if (buffer.readUInt32LE(offset) === SIG_EOCD) {
      const commentLength = buffer.readUInt16LE(offset + 20);
      if (offset + 22 + commentLength === buffer.length) return offset;
    }
  }
  fail('INVALID_ZIP', 'ZIP end-of-central-directory record is missing.');
}

function validateLegacyDataPath(value) {
  if (typeof value !== 'string' || value.length === 0 || value.length > 512) {
    fail('INVALID_PATH', 'Legacy ZIP path must be a non-empty string of at most 512 characters.');
  }
  if (value !== value.normalize('NFC') || /[\u0000-\u001f\u007f]/.test(value) || value.includes('\\')) {
    fail('INVALID_PATH', 'Legacy ZIP path contains invalid Unicode, a control character or backslash.');
  }
  if (value.startsWith('/') || /^[a-zA-Z]:/.test(value)) {
    fail('INVALID_PATH', 'Absolute and drive-letter legacy paths are forbidden.');
  }
  const parts = value.split('/');
  if (parts.length < 2 || parts[0] !== 'data' ||
      parts.some(part => part.length === 0 || part === '.' || part === '..')) {
    fail('INVALID_PATH', 'Legacy ZIP entries must be safe relative paths under data/.');
  }
  return value;
}

function readZip(input, options = {}) {
  const buffer = Buffer.from(input);
  const limits = {
    maxArchiveBytes: options.maxArchiveBytes ?? 64 * 1024 * 1024,
    maxEntries: options.maxEntries ?? 4100,
    maxEntryBytes: options.maxEntryBytes ?? 16 * 1024 * 1024,
    maxTotalBytes: options.maxTotalBytes ?? 64 * 1024 * 1024,
    maxCompressionRatio: options.maxCompressionRatio ?? 10000
  };
  if (buffer.length > limits.maxArchiveBytes) fail('ZIP_LIMIT', 'Archive exceeds the configured compressed-size limit.');
  if (buffer.length < 22) fail('INVALID_ZIP', 'Archive is too short to be a ZIP file.');

  const eocd = findEndRecord(buffer);
  const disk = buffer.readUInt16LE(eocd + 4);
  const cdDisk = buffer.readUInt16LE(eocd + 6);
  let count = buffer.readUInt16LE(eocd + 10);
  let cdSize = buffer.readUInt32LE(eocd + 12);
  let cdOffset = buffer.readUInt32LE(eocd + 16);
  if (disk !== 0 || cdDisk !== 0 || buffer.readUInt16LE(eocd + 8) !== count) fail('INVALID_ZIP', 'Multi-disk ZIP archives are not supported.');

  if (count === 0xffff || cdSize === 0xffffffff || cdOffset === 0xffffffff) {
    const locator = eocd - 20;
    if (locator < 0 || buffer.readUInt32LE(locator) !== SIG_ZIP64_LOCATOR) fail('INVALID_ZIP64', 'ZIP64 locator is missing.');
    if (buffer.readUInt32LE(locator + 4) !== 0 || buffer.readUInt32LE(locator + 16) !== 1) fail('INVALID_ZIP64', 'Multi-disk ZIP64 archives are not supported.');
    const zip64Offset = readSafe64(buffer, locator + 8, 'ZIP64 record offset');
    if (zip64Offset + 56 > buffer.length || buffer.readUInt32LE(zip64Offset) !== SIG_ZIP64_EOCD) fail('INVALID_ZIP64', 'ZIP64 end record is malformed.');
    if (buffer.readUInt32LE(zip64Offset + 16) !== 0 || buffer.readUInt32LE(zip64Offset + 20) !== 0) fail('INVALID_ZIP64', 'Multi-disk ZIP64 archives are not supported.');
    const diskCount = readSafe64(buffer, zip64Offset + 24, 'ZIP64 disk entry count');
    count = readSafe64(buffer, zip64Offset + 32, 'ZIP64 entry count');
    if (diskCount !== count) fail('INVALID_ZIP64', 'ZIP64 entry counts do not match.');
    cdSize = readSafe64(buffer, zip64Offset + 40, 'ZIP64 central directory size');
    cdOffset = readSafe64(buffer, zip64Offset + 48, 'ZIP64 central directory offset');
  }

  if (count > limits.maxEntries || cdOffset + cdSize > buffer.length || cdOffset > eocd) fail('ZIP_LIMIT', 'ZIP directory exceeds configured bounds.');
  const files = new Map();
  const ranges = [];
  let cursor = cdOffset;
  let total = 0;

  for (let i = 0; i < count; i++) {
    if (cursor + 46 > cdOffset + cdSize || buffer.readUInt32LE(cursor) !== SIG_CENTRAL) fail('INVALID_ZIP', 'Central directory entry is malformed.');
    const madeBy = buffer.readUInt16LE(cursor + 4);
    const flags = buffer.readUInt16LE(cursor + 8);
    const method = buffer.readUInt16LE(cursor + 10);
    const expectedCrc = buffer.readUInt32LE(cursor + 16);
    let compressedSize = buffer.readUInt32LE(cursor + 20);
    let uncompressedSize = buffer.readUInt32LE(cursor + 24);
    const nameLength = buffer.readUInt16LE(cursor + 28);
    const extraLength = buffer.readUInt16LE(cursor + 30);
    const commentLength = buffer.readUInt16LE(cursor + 32);
    const diskStart = buffer.readUInt16LE(cursor + 34);
    const externalAttributes = buffer.readUInt32LE(cursor + 38);
    let localOffset = buffer.readUInt32LE(cursor + 42);
    const end = cursor + 46 + nameLength + extraLength + commentLength;
    if (end > cdOffset + cdSize || diskStart !== 0) fail('INVALID_ZIP', 'Central directory fields exceed their bounds or use another disk.');

    let name;
    try {
      name = decoder.decode(buffer.subarray(cursor + 46, cursor + 46 + nameLength));
    } catch {
      fail('INVALID_ZIP', 'ZIP entry name is not valid UTF-8.');
    }
    if (options.allowLegacyDataPaths && (name === 'BACKUP-MANIFEST.json' || name === 'README.txt')) {
      if (name !== 'BACKUP-MANIFEST.json' && name !== 'README.txt') {
        fail('INVALID_PATH', 'Unexpected legacy backup root entry.');
      }
    } else if (options.allowLegacyDataPaths && name.startsWith('data/')) {
      validateLegacyDataPath(name);
    } else {
      validateArchivePath(name);
    }
    if (name.endsWith('/')) fail('INVALID_ZIP', 'Directory entries are not allowed.');
    if (files.has(name)) fail('DUPLICATE_PATH', 'ZIP archive contains duplicate entry names.');
    if ((flags & 0x0001) !== 0) fail('UNSUPPORTED_FEATURE', 'Encrypted ZIP entries are not supported.');
    if ((flags & 0x0040) !== 0) fail('UNSUPPORTED_FEATURE', 'Strong ZIP encryption is not supported.');
    if (method !== 0 && method !== 8) fail('UNSUPPORTED_FEATURE', 'Only ZIP STORE and DEFLATE methods are supported.');
    if ((madeBy >>> 8) === 3) {
      const mode = externalAttributes >>> 16;
      if ((mode & 0xf000) === 0xa000) fail('INVALID_ZIP', 'Symbolic links are not allowed in backup archives.');
    }

    const extraStart = cursor + 46 + nameLength;
    let extraCursor = extraStart;
    const extraEnd = extraStart + extraLength;
    while (extraCursor + 4 <= extraEnd) {
      const id = buffer.readUInt16LE(extraCursor);
      const length = buffer.readUInt16LE(extraCursor + 2);
      const dataAt = extraCursor + 4;
      if (dataAt + length > extraEnd) fail('INVALID_ZIP', 'ZIP extra field is malformed.');
      if (id === 0x0001) {
        let p = dataAt;
        const limit = dataAt + length;
        if (uncompressedSize === 0xffffffff) { if (p + 8 > limit) fail('INVALID_ZIP64', 'ZIP64 uncompressed size is missing.'); uncompressedSize = readSafe64(buffer, p, 'ZIP64 uncompressed size'); p += 8; }
        if (compressedSize === 0xffffffff) { if (p + 8 > limit) fail('INVALID_ZIP64', 'ZIP64 compressed size is missing.'); compressedSize = readSafe64(buffer, p, 'ZIP64 compressed size'); p += 8; }
        if (localOffset === 0xffffffff) { if (p + 8 > limit) fail('INVALID_ZIP64', 'ZIP64 local header offset is missing.'); localOffset = readSafe64(buffer, p, 'ZIP64 local header offset'); p += 8; }
      }
      extraCursor = dataAt + length;
    }
    if (compressedSize > limits.maxEntryBytes || uncompressedSize > limits.maxEntryBytes) fail('ZIP_LIMIT', 'ZIP entry exceeds its configured size limit.');
    if (compressedSize === 0 ? uncompressedSize > 0 : uncompressedSize / compressedSize > limits.maxCompressionRatio) fail('ZIP_LIMIT', 'ZIP entry exceeds the compression-ratio limit.');
    total += uncompressedSize;
    if (total > limits.maxTotalBytes) fail('ZIP_LIMIT', 'Archive exceeds the total expanded-size limit.');

    if (localOffset + 30 > cdOffset || buffer.readUInt32LE(localOffset) !== SIG_LOCAL) fail('INVALID_ZIP', 'Local ZIP header is missing or outside the data section.');
    const localFlags = buffer.readUInt16LE(localOffset + 6);
    const localMethod = buffer.readUInt16LE(localOffset + 8);
    const localNameLength = buffer.readUInt16LE(localOffset + 26);
    const localExtraLength = buffer.readUInt16LE(localOffset + 28);
    if (localFlags !== flags || localMethod !== method) fail('INVALID_ZIP', 'Local and central ZIP headers disagree.');
    const localNameAt = localOffset + 30;
    let localName;
    try { localName = decoder.decode(buffer.subarray(localNameAt, localNameAt + localNameLength)); }
    catch { fail('INVALID_ZIP', 'Local ZIP entry name is not valid UTF-8.'); }
    if (localName !== name) fail('INVALID_ZIP', 'Local and central ZIP entry names disagree.');
    const dataOffset = localNameAt + localNameLength + localExtraLength;
    const dataEnd = dataOffset + compressedSize;
    if (dataOffset > cdOffset || dataEnd > cdOffset) fail('INVALID_ZIP', 'ZIP entry data overlaps the central directory.');
    ranges.push([localOffset, dataEnd]);

    const compressed = buffer.subarray(dataOffset, dataEnd);
    let data;
    try {
      data = method === 0 ? Buffer.from(compressed) : zlib.inflateRawSync(compressed, { maxOutputLength: limits.maxEntryBytes });
    } catch (error) {
      fail('INVALID_ZIP', 'ZIP entry could not be decompressed.', { cause: error.message });
    }
    if (data.length !== uncompressedSize || crc32(data) !== expectedCrc) fail('INVALID_ZIP', 'ZIP entry size or CRC32 does not match.');
    files.set(name, data);
    cursor = end;
  }
  if (cursor !== cdOffset + cdSize) fail('INVALID_ZIP', 'Central directory size does not match its entries.');

  ranges.sort((a, b) => a[0] - b[0]);
  for (let i = 1; i < ranges.length; i++) {
    if (ranges[i][0] < ranges[i - 1][1]) fail('INVALID_ZIP', 'ZIP local entries overlap.');
  }
  return files;
}

module.exports = { crc32, writeZip, readZip };
