'use strict';

const zlib = require('node:zlib');
const { DEFAULT_LIMITS } = require('./constants');
const { fail } = require('./errors');
const { normalizeArchivePath } = require('./path-policy');

const LOCAL_SIGNATURE = 0x04034B50;
const CENTRAL_SIGNATURE = 0x02014B50;
const END_SIGNATURE = 0x06054B50;
const DATA_DESCRIPTOR_FLAG = 0x0008;
const UTF8_FLAG = 0x0800;
const COMPRESSION_DEFLATE = 8;
const COMPRESSION_STORE = 0;

const CRC_TABLE = (() => {
  const table = new Uint32Array(256);
  for (let index = 0; index < 256; index++) {
    let value = index;
    for (let bit = 0; bit < 8; bit++) {
      value = (value & 1) ? (0xEDB88320 ^ (value >>> 1)) : (value >>> 1);
    }
    table[index] = value >>> 0;
  }
  return table;
})();

function crc32(buffer) {
  let value = 0xFFFFFFFF;
  for (const byte of buffer) value = CRC_TABLE[(value ^ byte) & 0xFF] ^ (value >>> 8);
  return (value ^ 0xFFFFFFFF) >>> 0;
}

function dosDateTime(date) {
  const year = Math.max(1980, Math.min(2107, date.getUTCFullYear()));
  const time = (date.getUTCHours() << 11) | (date.getUTCMinutes() << 5) | Math.floor(date.getUTCSeconds() / 2);
  const day = ((year - 1980) << 9) | ((date.getUTCMonth() + 1) << 5) | date.getUTCDate();
  return { time, day };
}

function encodeName(name) {
  const normalized = normalizeArchivePath(name);
  return { normalized, buffer: Buffer.from(normalized, 'utf8') };
}

function createZip(entries, timestamp) {
  if (!Array.isArray(entries) || entries.length === 0 || entries.length > DEFAULT_LIMITS.maxEntries) {
    fail('Bilangan fail ZIP tidak sah.', 'ZIP_ENTRY_LIMIT');
  }
  const date = new Date(timestamp);
  if (Number.isNaN(date.getTime())) fail('Tarikh ZIP tidak sah.', 'INVALID_ZIP_DATE');
  const { time, day } = dosDateTime(date);
  const seen = new Set();
  const localParts = [];
  const centralParts = [];
  let localOffset = 0;
  let totalSize = 0;

  for (const entry of entries) {
    const { normalized, buffer: name } = encodeName(entry.name);
    if (seen.has(normalized)) fail('Laluan ZIP berulang: ' + normalized, 'DUPLICATE_ZIP_PATH');
    seen.add(normalized);
    const data = Buffer.isBuffer(entry.data) ? entry.data : Buffer.from(entry.data);
    if (data.length > DEFAULT_LIMITS.maxEntryBytes) fail('Fail terlalu besar: ' + normalized, 'ZIP_ENTRY_TOO_LARGE');
    totalSize += data.length;
    if (totalSize > DEFAULT_LIMITS.maxTotalUncompressedBytes) fail('Jumlah data backup melebihi had.', 'ZIP_TOTAL_TOO_LARGE');
    if (name.length > 512 || data.length > 0xFFFFFFFF || localOffset > 0xFFFFFFFF) {
      fail('Arkib melebihi had ZIP32; ZIP64 belum diaktifkan dalam core ini.', 'ZIP64_REQUIRED');
    }

    const compressed = zlib.deflateRawSync(data, { level: 9 });
    if (compressed.length > 0xFFFFFFFF) fail('Saiz termampat memerlukan ZIP64.', 'ZIP64_REQUIRED');
    const checksum = crc32(data);

    const local = Buffer.alloc(30);
    local.writeUInt32LE(LOCAL_SIGNATURE, 0);
    local.writeUInt16LE(20, 4);
    local.writeUInt16LE(UTF8_FLAG, 6);
    local.writeUInt16LE(COMPRESSION_DEFLATE, 8);
    local.writeUInt16LE(time, 10);
    local.writeUInt16LE(day, 12);
    local.writeUInt32LE(checksum, 14);
    local.writeUInt32LE(compressed.length, 18);
    local.writeUInt32LE(data.length, 22);
    local.writeUInt16LE(name.length, 26);
    local.writeUInt16LE(0, 28);
    localParts.push(local, name, compressed);

    const central = Buffer.alloc(46);
    central.writeUInt32LE(CENTRAL_SIGNATURE, 0);
    central.writeUInt16LE((3 << 8) | 20, 4);
    central.writeUInt16LE(20, 6);
    central.writeUInt16LE(UTF8_FLAG, 8);
    central.writeUInt16LE(COMPRESSION_DEFLATE, 10);
    central.writeUInt16LE(time, 12);
    central.writeUInt16LE(day, 14);
    central.writeUInt32LE(checksum, 16);
    central.writeUInt32LE(compressed.length, 20);
    central.writeUInt32LE(data.length, 24);
    central.writeUInt16LE(name.length, 28);
    central.writeUInt16LE(0, 30);
    central.writeUInt16LE(0, 32);
    central.writeUInt16LE(0, 34);
    central.writeUInt16LE(0, 36);
    central.writeUInt32LE(0, 38);
    central.writeUInt32LE(localOffset, 42);
    centralParts.push(central, name);

    localOffset += local.length + name.length + compressed.length;
  }

  const localBuffer = Buffer.concat(localParts);
  const centralBuffer = Buffer.concat(centralParts);
  if (entries.length > 0xFFFF || centralBuffer.length > 0xFFFFFFFF || localBuffer.length > 0xFFFFFFFF) {
    fail('Arkib memerlukan ZIP64 yang belum diaktifkan dalam core ini.', 'ZIP64_REQUIRED');
  }

  const end = Buffer.alloc(22);
  end.writeUInt32LE(END_SIGNATURE, 0);
  end.writeUInt16LE(0, 4);
  end.writeUInt16LE(0, 6);
  end.writeUInt16LE(entries.length, 8);
  end.writeUInt16LE(entries.length, 10);
  end.writeUInt32LE(centralBuffer.length, 12);
  end.writeUInt32LE(localBuffer.length, 16);
  end.writeUInt16LE(0, 20);
  return Buffer.concat([localBuffer, centralBuffer, end]);
}

function readU16(buffer, offset, context) {
  if (offset < 0 || offset + 2 > buffer.length) fail('ZIP terpotong ketika membaca ' + context + '.', 'TRUNCATED_ZIP');
  return buffer.readUInt16LE(offset);
}

function readU32(buffer, offset, context) {
  if (offset < 0 || offset + 4 > buffer.length) fail('ZIP terpotong ketika membaca ' + context + '.', 'TRUNCATED_ZIP');
  return buffer.readUInt32LE(offset);
}

function decodeUtf8(buffer, context) {
  try {
    return new TextDecoder('utf-8', { fatal: true }).decode(buffer);
  } catch {
    fail('Nama fail ZIP ' + context + ' bukan UTF-8 yang sah.', 'INVALID_ZIP_FILENAME');
  }
}

function findEndRecord(buffer) {
  const minimum = Math.max(0, buffer.length - 22 - 0xFFFF);
  for (let offset = buffer.length - 22; offset >= minimum; offset--) {
    if (buffer.readUInt32LE(offset) !== END_SIGNATURE) continue;
    const commentLength = readU16(buffer, offset + 20, 'EOCD comment length');
    if (offset + 22 + commentLength === buffer.length) return offset;
  }
  fail('ZIP tidak mempunyai rekod akhir yang sah.', 'INVALID_ZIP_END_RECORD');
}

function readZip(input, customLimits = {}) {
  if (!Buffer.isBuffer(input)) fail('Input arkib mesti Buffer.', 'INVALID_ARCHIVE_INPUT');
  const limits = { ...DEFAULT_LIMITS, ...customLimits };
  if (input.length < 22 || input.length > limits.maxArchiveBytes) fail('Saiz arkib di luar had.', 'ARCHIVE_SIZE_LIMIT');

  const endOffset = findEndRecord(input);
  const diskNumber = readU16(input, endOffset + 4, 'disk number');
  const centralDisk = readU16(input, endOffset + 6, 'central disk number');
  const diskEntries = readU16(input, endOffset + 8, 'disk entry count');
  const totalEntries = readU16(input, endOffset + 10, 'total entry count');
  const centralSize = readU32(input, endOffset + 12, 'central directory size');
  const centralOffset = readU32(input, endOffset + 16, 'central directory offset');
  const commentLength = readU16(input, endOffset + 20, 'comment length');

  if (diskNumber !== 0 || centralDisk !== 0 || diskEntries !== totalEntries) fail('ZIP berbilang disk tidak disokong.', 'UNSUPPORTED_MULTIDISK_ZIP');
  if (commentLength !== 0) fail('ZIP comment tidak dibenarkan dalam .kbu v1.', 'UNSUPPORTED_ZIP_COMMENT');
  if (totalEntries === 0xFFFF || centralSize === 0xFFFFFFFF || centralOffset === 0xFFFFFFFF) {
    fail('ZIP64 archive dikesan tetapi ZIP64 reader belum diaktifkan.', 'UNSUPPORTED_ZIP64');
  }
  if (totalEntries === 0 || totalEntries > limits.maxEntries) fail('Bilangan entry ZIP di luar had.', 'ZIP_ENTRY_LIMIT');
  if (centralOffset + centralSize !== endOffset || centralOffset > input.length) fail('Central directory ZIP mempunyai offset tidak sah.', 'INVALID_ZIP_DIRECTORY');

  const files = new Map();
  const localRanges = [];
  let cursor = centralOffset;
  let totalExpanded = 0;

  for (let index = 0; index < totalEntries; index++) {
    if (readU32(input, cursor, 'central header signature') !== CENTRAL_SIGNATURE) fail('Central directory ZIP rosak.', 'INVALID_ZIP_DIRECTORY');
    const madeBy = readU16(input, cursor + 4, 'version made by');
    const flags = readU16(input, cursor + 8, 'general purpose flags');
    const method = readU16(input, cursor + 10, 'compression method');
    const checksum = readU32(input, cursor + 16, 'CRC32');
    const compressedSize = readU32(input, cursor + 20, 'compressed size');
    const uncompressedSize = readU32(input, cursor + 24, 'uncompressed size');
    const nameLength = readU16(input, cursor + 28, 'filename length');
    const extraLength = readU16(input, cursor + 30, 'extra field length');
    const entryCommentLength = readU16(input, cursor + 32, 'entry comment length');
    const startDisk = readU16(input, cursor + 34, 'entry disk start');
    const externalAttributes = readU32(input, cursor + 38, 'external attributes');
    const localOffset = readU32(input, cursor + 42, 'local header offset');
    if (nameLength === 0 || nameLength > 512) fail('Panjang nama fail ZIP tidak sah.', 'INVALID_ZIP_FILENAME');
    if (extraLength !== 0 || entryCommentLength !== 0 || startDisk !== 0) fail('ZIP extra field, comment atau multi-disk entry tidak dibenarkan.', 'UNSUPPORTED_ZIP_FEATURE');
    if ((flags & ~(UTF8_FLAG | DATA_DESCRIPTOR_FLAG)) !== 0) fail('ZIP flags/encryption tidak disokong.', 'UNSUPPORTED_ZIP_FLAGS');
    if (![COMPRESSION_DEFLATE, COMPRESSION_STORE].includes(method)) fail('Kaedah mampatan ZIP tidak disokong.', 'UNSUPPORTED_ZIP_COMPRESSION');
    if (compressedSize === 0xFFFFFFFF || uncompressedSize === 0xFFFFFFFF || localOffset === 0xFFFFFFFF) fail('ZIP64 entry belum disokong.', 'UNSUPPORTED_ZIP64');
    if (uncompressedSize > limits.maxEntryBytes) fail('Saiz entry ZIP melebihi had.', 'ZIP_ENTRY_TOO_LARGE');
    totalExpanded += uncompressedSize;
    if (totalExpanded > limits.maxTotalUncompressedBytes) fail('Jumlah data ZIP selepas nyahmampat melebihi had.', 'ZIP_TOTAL_TOO_LARGE');
    if (uncompressedSize > 0 && compressedSize === 0) fail('Nisbah mampatan ZIP tidak sah.', 'ZIP_COMPRESSION_RATIO');
    if (compressedSize > 0 && uncompressedSize / compressedSize > limits.maxCompressionRatio) fail('Nisbah mampatan ZIP melebihi had.', 'ZIP_COMPRESSION_RATIO');

    const nameStart = cursor + 46;
    const nameBytes = input.subarray(nameStart, nameStart + nameLength);
    if ((flags & UTF8_FLAG) === 0 && nameBytes.some(byte => byte > 0x7F)) {
      fail('Nama fail ZIP bukan ASCII tetapi UTF-8 flag tidak ditetapkan.', 'INVALID_ZIP_FILENAME');
    }
    const name = decodeUtf8(nameBytes, 'central directory');
    const normalizedName = normalizeArchivePath(name);
    if (normalizedName !== name) fail('Nama ZIP tidak normal.', 'INVALID_ZIP_FILENAME');
    if (files.has(name)) fail('Nama fail ZIP berulang: ' + name, 'DUPLICATE_ZIP_PATH');
    if (name.endsWith('/')) fail('Folder kosong tidak dibenarkan sebagai entry ZIP.', 'UNSUPPORTED_ZIP_ENTRY_TYPE');

    const platform = madeBy >>> 8;
    if (platform === 3) {
      const mode = externalAttributes >>> 16;
      if ((mode & 0xF000) === 0xA000) fail('Symbolic link tidak dibenarkan dalam arkib.', 'UNSUPPORTED_ZIP_ENTRY_TYPE');
      if ((mode & 0xF000) !== 0 && (mode & 0xF000) !== 0x8000) fail('Jenis fail ZIP tidak disokong.', 'UNSUPPORTED_ZIP_ENTRY_TYPE');
    }

    if (localOffset + 30 > centralOffset || readU32(input, localOffset, 'local header signature') !== LOCAL_SIGNATURE) {
      fail('Local header ZIP tidak sah.', 'INVALID_ZIP_LOCAL_HEADER');
    }
    const localFlags = readU16(input, localOffset + 6, 'local flags');
    const localMethod = readU16(input, localOffset + 8, 'local compression method');
    const localCrc = readU32(input, localOffset + 14, 'local CRC32');
    const localCompressed = readU32(input, localOffset + 18, 'local compressed size');
    const localUncompressed = readU32(input, localOffset + 22, 'local uncompressed size');
    const localNameLength = readU16(input, localOffset + 26, 'local filename length');
    const localExtraLength = readU16(input, localOffset + 28, 'local extra length');
    const usesDescriptor = (flags & DATA_DESCRIPTOR_FLAG) !== 0;
    const localSizesMatch = localCrc === checksum && localCompressed === compressedSize && localUncompressed === uncompressedSize;
    const descriptorHeaderIsEmpty = localCrc === 0 && localCompressed === 0 && localUncompressed === 0;
    if (localFlags !== flags || localMethod !== method ||
        (!usesDescriptor && !localSizesMatch) ||
        (usesDescriptor && !localSizesMatch && !descriptorHeaderIsEmpty) ||
        localNameLength !== nameLength || localExtraLength !== 0) {
      fail('Local header tidak sepadan dengan central directory.', 'ZIP_HEADER_MISMATCH');
    }
    const localName = decodeUtf8(input.subarray(localOffset + 30, localOffset + 30 + localNameLength), 'local header');
    if (localName !== name) fail('Nama local header tidak sepadan.', 'ZIP_HEADER_MISMATCH');
    const dataStart = localOffset + 30 + localNameLength;
    const dataEnd = dataStart + compressedSize;
    if (dataEnd > centralOffset || dataEnd < dataStart) fail('Data ZIP keluar daripada julat archive.', 'INVALID_ZIP_DATA_RANGE');
    let localEntryEnd = dataEnd;
    if (usesDescriptor) {
      const firstValue = readU32(input, dataEnd, 'data descriptor CRC32/signature');
      let descriptorOffset = dataEnd;
      if (firstValue === 0x08074B50) {
        const signatureCrc = readU32(input, dataEnd + 4, 'signed data descriptor CRC32');
        const signatureCompressed = readU32(input, dataEnd + 8, 'signed data descriptor compressed size');
        const signatureUncompressed = readU32(input, dataEnd + 12, 'signed data descriptor uncompressed size');
        if (signatureCrc === checksum && signatureCompressed === compressedSize && signatureUncompressed === uncompressedSize) {
          descriptorOffset = dataEnd + 4;
        }
      }
      const descriptorCrc = readU32(input, descriptorOffset, 'data descriptor CRC32');
      const descriptorCompressed = readU32(input, descriptorOffset + 4, 'data descriptor compressed size');
      const descriptorUncompressed = readU32(input, descriptorOffset + 8, 'data descriptor uncompressed size');
      if (descriptorCrc !== checksum || descriptorCompressed !== compressedSize || descriptorUncompressed !== uncompressedSize) {
        fail('Data descriptor tidak sepadan dengan central directory.', 'ZIP_DATA_DESCRIPTOR_MISMATCH');
      }
      localEntryEnd = descriptorOffset + 12;
      if (localEntryEnd > centralOffset) fail('Data descriptor keluar daripada julat archive.', 'INVALID_ZIP_DATA_RANGE');
    }
    localRanges.push({ start: localOffset, end: localEntryEnd });

    const compressedData = input.subarray(dataStart, dataEnd);
    let data;
    try {
      data = method === COMPRESSION_STORE
        ? Buffer.from(compressedData)
        : zlib.inflateRawSync(compressedData, { maxOutputLength: limits.maxEntryBytes });
    } catch (error) {
      fail('Gagal nyahmampat ' + name + ': ' + error.message, 'ZIP_DECOMPRESSION_FAILED');
    }
    if (data.length !== uncompressedSize || crc32(data) !== checksum) {
      fail('Saiz atau CRC32 tidak sepadan untuk ' + name + '.', 'ZIP_ENTRY_INTEGRITY_FAILED');
    }

    files.set(name, data);
    cursor = nameStart + nameLength;
  }

  if (cursor !== endOffset) fail('Panjang central directory tidak sepadan.', 'INVALID_ZIP_DIRECTORY');
  localRanges.sort((a, b) => a.start - b.start);
  if (localRanges.length && localRanges[0].start !== 0) fail('ZIP mempunyai data awalan yang tidak dibenarkan.', 'INVALID_ZIP_LAYOUT');
  for (let index = 1; index < localRanges.length; index++) {
    if (localRanges[index].start !== localRanges[index - 1].end) fail('ZIP mempunyai local entry bertindih atau ruang data tersembunyi.', 'INVALID_ZIP_LAYOUT');
  }
  if (localRanges.length && localRanges[localRanges.length - 1].end !== centralOffset) fail('ZIP local entry tidak berakhir pada central directory.', 'INVALID_ZIP_LAYOUT');
  return files;
}

module.exports = { createZip, readZip, crc32 };
