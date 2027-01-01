'use strict';

const fs = require('node:fs');
const path = require('node:path');

function pidIsRunning(pid) {
  if (!Number.isSafeInteger(pid) || pid <= 0) return false;
  try {
    process.kill(pid, 0);
    return true;
  } catch (error) {
    return error?.code === 'EPERM';
  }
}

function readLock(lockPath) {
  try {
    const raw = fs.readFileSync(lockPath, 'utf8').trim();
    const pid = Number(raw);
    return Number.isSafeInteger(pid) && pid > 0 ? pid : null;
  } catch {
    return null;
  }
}

function isRuntimeActive(dataDir) {
  const lockPath = path.join(dataDir, '.kirin-runtime.lock');
  if (!fs.existsSync(lockPath)) return false;
  const pid = readLock(lockPath);
  if (pid !== null && pidIsRunning(pid)) return true;
  try { fs.unlinkSync(lockPath); } catch {}
  return false;
}

function acquireRuntimeLock(dataDir) {
  fs.mkdirSync(dataDir, { recursive: true });
  const lockPath = path.join(dataDir, '.kirin-runtime.lock');
  for (let attempt = 0; attempt < 2; attempt++) {
    let descriptor;
    try {
      descriptor = fs.openSync(lockPath, 'wx', 0o600);
      fs.writeFileSync(descriptor, String(process.pid) + '\n');
      fs.fsyncSync(descriptor);
      fs.closeSync(descriptor);
      descriptor = null;
      let released = false;
      return function release() {
        if (released) return;
        released = true;
        if (readLock(lockPath) === process.pid) {
          try { fs.unlinkSync(lockPath); } catch {}
        }
      };
    } catch (error) {
      if (descriptor !== undefined && descriptor !== null) {
        try { fs.closeSync(descriptor); } catch {}
      }
      if (error?.code !== 'EEXIST') throw error;
      const pid = readLock(lockPath);
      if (pid !== null && pidIsRunning(pid)) {
        throw new Error('Kirin Bots sudah berjalan menggunakan PID ' + pid + '.');
      }
      try { fs.unlinkSync(lockPath); } catch {}
    }
  }
  throw new Error('Tidak dapat memperoleh lock runtime Kirin Bots.');
}

module.exports = { acquireRuntimeLock, isRuntimeActive };
