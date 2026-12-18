'use strict';

const fs = require('node:fs');
const path = require('node:path');
const backup = require('./kirin-backup');

function usage() {
  process.stderr.write(
    'Penggunaan:\\n' +
    '  node src/kirin-backup-cli.js inspect <backup.kbu>\\n' +
    '  node src/kirin-backup-cli.js restore <backup.kbu> --yes\\n' +
    '  node src/kirin-backup-cli.js create <destination.kbu>\\n' +
    '  node src/kirin-backup-cli.js import <legacy.zip> <destination.kbu>\\n'
  );
}

function requireInputFile(filename, extension) {
  const file = path.resolve(filename);
  if (path.extname(file).toLowerCase() !== extension) {
    throw new Error('Fail input mesti menggunakan sambungan ' + extension + '.');
  }
  const stat = fs.statSync(file, { throwIfNoEntry: false });
  if (!stat?.isFile() || stat.size === 0) {
    throw new Error('Fail input tidak dijumpai atau kosong: ' + file);
  }
  return file;
}

function main(argv) {
  const [action, filename, argument, confirmation] = argv;
  if (!action || !filename) {
    usage();
    process.exitCode = 2;
    return;
  }

  if (action === 'import') {
    if (!argument) {
      usage();
      process.exitCode = 2;
      return;
    }
    const source = requireInputFile(filename, '.zip');
    const destination = path.resolve(argument);
    const legacy = backup.importLegacyWindowsBackup(fs.readFileSync(source));
    const written = backup.writeImportedBackup(destination, legacy.buffer);
    process.stdout.write(JSON.stringify({
      ...written,
      source: source,
      importedJsonFiles: legacy.importedJsonFiles,
      ignoredFiles: legacy.ignoredFiles,
      stores: legacy.stores,
      instruction: 'Inspect fail .kbu sebelum jalankan restore secara berasingan.'
    }, null, 2) + '\\n');
    return;
  }

  const file = path.resolve(filename);
  if (path.extname(file).toLowerCase() !== '.kbu') {
    throw new Error('Fail backup universal mesti menggunakan sambungan .kbu.');
  }
  if (action === 'create') {
    const result = backup.writeBackup(file);
    process.stdout.write(JSON.stringify(result, null, 2) + '\\n');
    return;
  }
  requireInputFile(file, '.kbu');
  if (action === 'inspect') {
    process.stdout.write(JSON.stringify(backup.inspectBackup(fs.readFileSync(file)), null, 2) + '\\n');
    return;
  }
  if (action === 'restore') {
    if (argument !== '--yes' || confirmation !== undefined) {
      throw new Error('Restore memerlukan pengesahan eksplisit: gunakan --yes selepas nama fail.');
    }
    const result = backup.restoreBackup(fs.readFileSync(file));
    process.stdout.write(JSON.stringify(result, null, 2) + '\\n');
    return;
  }
  usage();
  throw new Error('Arahan KirinBackup tidak dikenali: ' + action);
}

try {
  main(process.argv.slice(2));
} catch (error) {
  process.stderr.write(JSON.stringify({ error: String(error?.message || error) }) + '\\n');
  process.exitCode = 1;
}
