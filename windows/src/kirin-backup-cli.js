'use strict';

const fs = require('node:fs');
const path = require('node:path');
const backup = require('./kirin-backup');

function usage() {
  process.stderr.write(
    'Penggunaan:\n' +
    '  node src/kirin-backup-cli.js inspect <backup.kbu>\n' +
    '  node src/kirin-backup-cli.js restore <backup.kbu> --yes\n' +
    '  node src/kirin-backup-cli.js create <destination.kbu>\n'
  );
}

function main(argv) {
  const [action, filename, confirmation] = argv;
  if (!action || !filename) {
    usage();
    process.exitCode = 2;
    return;
  }
  const file = path.resolve(filename);
  if (path.extname(file).toLowerCase() !== '.kbu') {
    throw new Error('Fail backup universal mesti menggunakan sambungan .kbu.');
  }
  if (action === 'create') {
    const result = backup.writeBackup(file);
    process.stdout.write(JSON.stringify(result, null, 2) + '\n');
    return;
  }
  if (!fs.statSync(file, { throwIfNoEntry: false })?.isFile()) {
    throw new Error('Fail input .kbu tidak dijumpai.');
  }
  if (action === 'inspect') {
    process.stdout.write(JSON.stringify(backup.inspectBackup(fs.readFileSync(file)), null, 2) + '\n');
    return;
  }
  if (action === 'restore') {
    if (confirmation !== '--yes') throw new Error('Restore memerlukan pengesahan eksplisit: tambah --yes.');
    const result = backup.restoreBackup(fs.readFileSync(file));
    process.stdout.write(JSON.stringify(result, null, 2) + '\n');
    return;
  }
  usage();
  throw new Error('Arahan KirinBackup tidak dikenali: ' + action);
}

try {
  main(process.argv.slice(2));
} catch (error) {
  process.stderr.write(JSON.stringify({ error: String(error?.message || error) }) + '\n');
  process.exitCode = 1;
}
