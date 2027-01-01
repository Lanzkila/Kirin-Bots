const fs = require('fs');
const path = require('path');

const ROOT = path.join(__dirname, '..', '..');
const DATA_DIR = path.join(ROOT, 'data');

// Minimal ZIP writer using STORE (no compression), so no new npm dependency is needed.
const CRC_TABLE = (() => {
  const table = new Uint32Array(256);
  for (let n = 0; n < 256; n++) {
    let c = n;
    for (let k = 0; k < 8; k++) c = (c & 1) ? (0xEDB88320 ^ (c >>> 1)) : (c >>> 1);
    table[n] = c >>> 0;
  }
  return table;
})();

function crc32(buffer) {
  let crc = 0xFFFFFFFF;
  for (const byte of buffer) crc = CRC_TABLE[(crc ^ byte) & 0xFF] ^ (crc >>> 8);
  return (crc ^ 0xFFFFFFFF) >>> 0;
}

function dosDateTime(date = new Date()) {
  const year = Math.max(1980, date.getFullYear());
  const dosTime = ((date.getHours() & 0x1F) << 11) | ((date.getMinutes() & 0x3F) << 5) | (Math.floor(date.getSeconds() / 2) & 0x1F);
  const dosDate = (((year - 1980) & 0x7F) << 9) | (((date.getMonth() + 1) & 0x0F) << 5) | (date.getDate() & 0x1F);
  return { dosTime, dosDate };
}

function listFiles(dir, prefix = '') {
  if (!fs.existsSync(dir)) return [];
  const rows = [];
  for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
    const abs = path.join(dir, entry.name);
    const rel = path.posix.join(prefix, entry.name);
    if (entry.isDirectory()) rows.push(...listFiles(abs, rel));
    else if (entry.isFile()) rows.push({ abs, rel });
  }
  return rows;
}

function buildZip(entries) {
  const localParts = [];
  const centralParts = [];
  let offset = 0;

  for (const entry of entries) {
    const name = Buffer.from(entry.name.replace(/\\/g, '/'));
    const data = Buffer.isBuffer(entry.data) ? entry.data : Buffer.from(entry.data);
    const checksum = crc32(data);
    const { dosTime, dosDate } = dosDateTime(entry.mtime || new Date());

    const local = Buffer.alloc(30);
    local.writeUInt32LE(0x04034B50, 0);
    local.writeUInt16LE(20, 4);
    local.writeUInt16LE(0, 6);
    local.writeUInt16LE(0, 8); // STORE
    local.writeUInt16LE(dosTime, 10);
    local.writeUInt16LE(dosDate, 12);
    local.writeUInt32LE(checksum, 14);
    local.writeUInt32LE(data.length, 18);
    local.writeUInt32LE(data.length, 22);
    local.writeUInt16LE(name.length, 26);
    local.writeUInt16LE(0, 28);
    localParts.push(local, name, data);

    const central = Buffer.alloc(46);
    central.writeUInt32LE(0x02014B50, 0);
    central.writeUInt16LE(20, 4);
    central.writeUInt16LE(20, 6);
    central.writeUInt16LE(0, 8);
    central.writeUInt16LE(0, 10);
    central.writeUInt16LE(dosTime, 12);
    central.writeUInt16LE(dosDate, 14);
    central.writeUInt32LE(checksum, 16);
    central.writeUInt32LE(data.length, 20);
    central.writeUInt32LE(data.length, 24);
    central.writeUInt16LE(name.length, 28);
    central.writeUInt16LE(0, 30);
    central.writeUInt16LE(0, 32);
    central.writeUInt16LE(0, 34);
    central.writeUInt16LE(0, 36);
    central.writeUInt32LE(0, 38);
    central.writeUInt32LE(offset, 42);
    centralParts.push(central, name);

    offset += local.length + name.length + data.length;
  }

  const localBuffer = Buffer.concat(localParts);
  const centralBuffer = Buffer.concat(centralParts);
  const end = Buffer.alloc(22);
  end.writeUInt32LE(0x06054B50, 0);
  end.writeUInt16LE(0, 4);
  end.writeUInt16LE(0, 6);
  end.writeUInt16LE(entries.length, 8);
  end.writeUInt16LE(entries.length, 10);
  end.writeUInt32LE(centralBuffer.length, 12);
  end.writeUInt32LE(localBuffer.length, 16);
  end.writeUInt16LE(0, 20);
  return Buffer.concat([localBuffer, centralBuffer, end]);
}

function safeDataFiles(dataDir = DATA_DIR) {
  return listFiles(dataDir, 'data').filter(item => {
    const lower = item.rel.toLowerCase();
    if (lower.endsWith('.tmp') || lower.endsWith('.lock')) return false;
    if (/(^|\/)(\.env|credentials?|secrets?|tokens?|passwords?)(\.|$)/i.test(lower)) return false;
    return true;
  });
}

function createFullBackup(options = {}) {
  const dataDir = options.dataDir || DATA_DIR;
  const files = safeDataFiles(dataDir);
  const now = new Date();
  const manifest = {
    format: 'kirin-discord-bot-full-data-backup',
    version: 1,
    createdAt: now.toISOString(),
    node: process.version,
    dataFiles: files.length,
    note: 'Backup ini mengandungi folder data persistent Kirin Bot. .env/token/password tidak dimasukkan.'
  };
  const readme = [
    'Kirin Discord Bot - Full Persistent Data Backup',
    '',
    'Kandungan: data persistent seperti rank/XP, music history/playlist/favourite/stats,',
    'notification checkpoint, AniList/MAL/Social/Telegram config, reminder, ticket, cases,',
    'role menu, AutoMod setting, quiet hours dan state restore lain yang disimpan dalam data/.',
    '',
    'Fail .env, token API dan password TIDAK dimasukkan.',
    'Untuk restore manual, hentikan bot dahulu dan pulihkan fail dalam folder data/ dengan berhati-hati.'
  ].join('\n');

  const entries = [
    { name: 'BACKUP-MANIFEST.json', data: Buffer.from(JSON.stringify(manifest, null, 2)), mtime: now },
    { name: 'README.txt', data: Buffer.from(readme), mtime: now }
  ];

  for (const file of files) {
    const stat = fs.statSync(file.abs);
    entries.push({ name: file.rel, data: fs.readFileSync(file.abs), mtime: stat.mtime });
  }

  const buffer = buildZip(entries);
  const stamp = now.toISOString().replace(/[:.]/g, '-');
  return {
    buffer,
    name: `kirin-full-backup-${stamp}.zip`,
    files: files.length,
    bytes: buffer.length
  };
}


/**
 * Write the exact archive generated by the existing Windows CMD /backup flow.
 * The caller must provide an absolute .zip destination selected by the user.
 */
function writeFullBackup(targetPath, options = {}) {
  if (typeof targetPath !== 'string' || !targetPath.trim() || !path.isAbsolute(targetPath)) {
    throw new Error('Pilih lokasi simpan backup yang sah.');
  }

  const outputPath = path.resolve(targetPath);
  if (path.extname(outputPath).toLowerCase() !== '.zip') {
    throw new Error('Fail backup mesti menggunakan sambungan .zip.');
  }

  const outputDirectory = path.dirname(outputPath);
  if (!fs.statSync(outputDirectory).isDirectory()) {
    throw new Error('Folder destinasi backup tidak sah.');
  }

  const dataRoot = path.resolve(options.dataDir || DATA_DIR);
  const relativeToData = path.relative(dataRoot, outputPath);
  const insideDataDirectory = relativeToData === '' ||
    (relativeToData !== '..' &&
      !relativeToData.startsWith('..' + path.sep) &&
      !path.isAbsolute(relativeToData));
  if (insideDataDirectory) {
    throw new Error('Simpan backup di luar folder data bot supaya arkib tidak dimasukkan semula ke dalam backup seterusnya.');
  }

  const backup = createFullBackup(options);
  const temporaryPath = path.join(
    outputDirectory,
    '.' + path.basename(outputPath) + '.tmp-' + process.pid + '-' + require('crypto').randomBytes(8).toString('hex')
  );
  let descriptor = null;

  try {
    descriptor = fs.openSync(temporaryPath, 'wx', 0o600);
    fs.writeFileSync(descriptor, backup.buffer);
    fs.fsyncSync(descriptor);
    fs.closeSync(descriptor);
    descriptor = null;
    fs.renameSync(temporaryPath, outputPath);
  } catch (error) {
    if (descriptor !== null) {
      try { fs.closeSync(descriptor); } catch {}
    }
    try { fs.unlinkSync(temporaryPath); } catch {}
    throw error;
  }

  return {
    name: path.basename(outputPath),
    path: outputPath,
    files: backup.files,
    bytes: backup.bytes
  };
}

function dataSize(dataDir = DATA_DIR) {
  return safeDataFiles(dataDir).reduce((sum, file) => {
    try { return sum + fs.statSync(file.abs).size; } catch { return sum; }
  }, 0);
}

module.exports = { createFullBackup, writeFullBackup, dataSize, DATA_DIR };
