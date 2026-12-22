'use strict';

const assert = require('node:assert/strict');
const { spawn } = require('node:child_process');
const net = require('node:net');
const path = require('node:path');
const { test } = require('node:test');
const appUpdatePolicy = require('../ui/app-update-policy.js');
const notificationTime = require('../ui/notification-time.js');

const bridgePath = path.resolve(__dirname, '..', 'runtime-template', 'desktop-control.cjs');
const API_NAME = '__KIRIN_DESKTOP_PRESENCE_CONTROL__';
const BACKUP_API_NAME = '__KIRIN_DESKTOP_BACKUP_CONTROL__';

test('manual Check now never starts an automatic installer', () => {
  assert.equal(appUpdatePolicy.shouldInstallAutomatically(true, true), false);
  assert.equal(appUpdatePolicy.shouldInstallAutomatically(true, false), false);
});

test('scheduled checks install automatically only when the preference is enabled', () => {
  assert.equal(appUpdatePolicy.shouldInstallAutomatically(false, true), true);
  assert.equal(appUpdatePolicy.shouldInstallAutomatically(false, false), false);
});

test('notification refresh age uses the requested seconds-to-years labels', () => {
  const now = Date.UTC(2026, 0, 1);
  const cases = [
    [0, '1s ago'],
    [1, '1s ago'],
    [59, '59s ago'],
    [60, '1 Minute Ago'],
    [120, '2 Minutes Ago'],
    [3600, '1 Hour Ago'],
    [86400, '1 Day Ago'],
    [7 * 86400, '1 Week Ago'],
    [30 * 86400, '1 Month Ago'],
    [365 * 86400, '1 Year Ago']
  ];

  for (const [elapsedSeconds, expected] of cases) {
    assert.equal(notificationTime.formatRelativeTime(now - elapsedSeconds * 1000, now), expected);
  }
});

test('notification refresh age handles invalid timestamps safely', () => {
  assert.equal(notificationTime.formatRelativeTime(0, Date.now()), 'Time unavailable');
  assert.equal(notificationTime.formatRelativeTime(Number.NaN, Date.now()), 'Time unavailable');
  assert.equal(notificationTime.formatRelativeTime(Date.now(), Number.NaN), 'Time unavailable');
});

async function getFreePort() {
  const server = net.createServer();
  await new Promise((resolve, reject) => {
    server.once('error', reject);
    server.listen(0, '127.0.0.1', resolve);
  });
  const address = server.address();
  const port = address && typeof address === 'object' ? address.port : 0;
  await new Promise((resolve, reject) => server.close(error => error ? reject(error) : resolve()));
  if (!port) throw new Error('Could not allocate a local test port.');
  return port;
}

function waitForListening(child, timeoutMs = 4000) {
  return new Promise((resolve, reject) => {
    let output = '';
    const timeout = setTimeout(() => {
      cleanup();
      reject(new Error('Local control bridge did not become ready: ' + output.slice(-500)));
    }, timeoutMs);

    function onData(chunk) {
      output += chunk.toString();
      if (output.includes('[Desktop] Local control bridge ready.')) {
        cleanup();
        resolve();
      }
    }
    function onExit(code, signal) {
      cleanup();
      reject(new Error('Bridge process exited before listening (code=' + code + ', signal=' + signal + '). ' + output.slice(-500)));
    }
    function cleanup() {
      clearTimeout(timeout);
      child.stdout.off('data', onData);
      child.off('exit', onExit);
    }

    child.stdout.on('data', onData);
    child.once('exit', onExit);
  });
}

function sendLine(port, line, timeoutMs = 4000) {
  return new Promise((resolve, reject) => {
    const socket = net.createConnection({ host: '127.0.0.1', port });
    let response = '';
    let settled = false;

    const timeout = setTimeout(() => {
      finish(new Error('Local control request timed out.'));
      socket.destroy();
    }, timeoutMs);

    function finish(error, value) {
      if (settled) return;
      settled = true;
      clearTimeout(timeout);
      if (error) reject(error);
      else resolve(value);
    }

    socket.setEncoding('utf8');
    socket.once('connect', () => socket.write(line + '\n'));
    socket.on('data', chunk => {
      response += chunk;
      if (response.length > 64 * 1024) {
        finish(new Error('Local control response exceeded the test limit.'));
        socket.destroy();
      }
    });
    socket.once('error', error => finish(error));
    socket.once('end', () => finish(null, response));
  });
}

async function startBridge({ shutdownHandler = false, backupHandler = true } = {}) {
  const port = await getFreePort();
  const script = `
    const state = {
      mode: 'manual',
      manual: { type: 'playing', text: '/help' },
      effective: { type: 'playing', text: '/help' },
      source: 'manual',
      runtimeState: 'manual',
      autoEnabled: false,
      intervalSeconds: 45,
      running: true,
      rotationEntries: []
    };
    globalThis[${JSON.stringify(API_NAME)}] = Object.freeze({
      status: () => ({ ...state, manual: { ...state.manual }, effective: { ...state.effective } }),
      setManual: async (type, text) => {
        state.mode = 'manual';
        state.manual = { type, text };
        state.effective = { type, text };
        state.source = 'manual';
        state.runtimeState = 'manual';
        state.autoEnabled = false;
        return { ...state, manual: { ...state.manual }, effective: { ...state.effective } };
      },
      setAuto: async (enabled, intervalSeconds) => {
        state.mode = enabled ? 'auto' : 'manual';
        state.autoEnabled = enabled;
        state.intervalSeconds = intervalSeconds;
        state.source = enabled ? 'auto' : 'manual';
        return { ...state, manual: { ...state.manual }, effective: { ...state.effective } };
      },
      reset: async () => {
        state.mode = 'manual';
        state.manual = { type: 'playing', text: '/help' };
        state.effective = { type: 'playing', text: '/help' };
        state.autoEnabled = false;
        state.intervalSeconds = 45;
        state.source = 'manual';
        state.runtimeState = 'manual';
        return { ...state, manual: { ...state.manual }, effective: { ...state.effective } };
      }
    });
    ${backupHandler ? `
      globalThis[${JSON.stringify(BACKUP_API_NAME)}] = Object.freeze({
        create: async targetPath => ({
          name: 'KirinBots-test.kbu',
          path: targetPath,
          files: 3,
          bytes: 2048
        })
      });
    ` : ''}
    ${shutdownHandler ? "process.once('SIGINT', () => process.exit(0));" : ''}
  `;

  const child = spawn(process.execPath, ['--require', bridgePath, '-e', script], {
    env: { ...process.env, KIRIN_DESKTOP_CONTROL_PORT: String(port) },
    stdio: ['ignore', 'pipe', 'pipe']
  });
  await waitForListening(child);
  return { child, port };
}

test('local bridge exposes live Presence status and mutations', async t => {
  const { child, port } = await startBridge();
  t.after(() => {
    if (child.exitCode === null && child.signalCode === null) child.kill('SIGTERM');
  });

  const status = JSON.parse(await sendLine(port, JSON.stringify({ action: 'status' })));
  assert.equal(status.ok, true);
  assert.equal(status.data.effective.text, '/help');

  const manual = JSON.parse(await sendLine(port, JSON.stringify({
    action: 'set',
    activityType: 'watching',
    text: 'Kirin Bots Desktop'
  })));
  assert.equal(manual.ok, true);
  assert.deepEqual(manual.data.effective, { type: 'watching', text: 'Kirin Bots Desktop' });
  assert.equal(manual.data.mode, 'manual');

  const automatic = JSON.parse(await sendLine(port, JSON.stringify({
    action: 'auto',
    enabled: true,
    intervalSeconds: 90
  })));
  assert.equal(automatic.ok, true);
  assert.equal(automatic.data.autoEnabled, true);
  assert.equal(automatic.data.intervalSeconds, 90);

  const reset = JSON.parse(await sendLine(port, JSON.stringify({ action: 'reset' })));
  assert.equal(reset.ok, true);
  assert.deepEqual(reset.data.effective, { type: 'playing', text: '/help' });
  assert.equal(reset.data.autoEnabled, false);
  assert.equal(reset.data.intervalSeconds, 45);
});

test('local bridge rejects malformed and unsupported requests safely', async t => {
  const { child, port } = await startBridge();
  t.after(() => {
    if (child.exitCode === null && child.signalCode === null) child.kill('SIGTERM');
  });

  const malformed = JSON.parse(await sendLine(port, '{not-json'));
  assert.equal(malformed.ok, false);
  assert.match(malformed.error, /JSON|position|property|Unexpected/i);

  const unsupported = JSON.parse(await sendLine(port, JSON.stringify({ action: 'delete_everything' })));
  assert.equal(unsupported.ok, false);
  assert.match(unsupported.error, /Unsupported/);

  const invalidManual = JSON.parse(await sendLine(port, JSON.stringify({ action: 'set', activityType: 3 })));
  assert.equal(invalidManual.ok, false);
});

test('local bridge exports a universal KBU backup through the existing bot API', async t => {
  const { child, port } = await startBridge();
  t.after(() => {
    if (child.exitCode === null && child.signalCode === null) child.kill('SIGTERM');
  });

  const targetPath = 'C:\\\\Users\\\\Test\\\\Downloads\\\\KirinBots-test.kbu';
  const response = JSON.parse(await sendLine(port, JSON.stringify({
    action: 'backup:create',
    targetPath
  })));
  assert.equal(response.ok, true);
  assert.deepEqual(response.data, {
    name: 'KirinBots-test.kbu',
    path: targetPath,
    files: 3,
    bytes: 2048
  });
});

test('local bridge rejects backup requests without a destination or backup API', async t => {
  const first = await startBridge();
  t.after(() => {
    if (first.child.exitCode === null && first.child.signalCode === null) first.child.kill('SIGTERM');
  });
  const missingPath = JSON.parse(await sendLine(first.port, JSON.stringify({ action: 'backup:create' })));
  assert.equal(missingPath.ok, false);
  assert.match(missingPath.error, /destination path/i);

  const second = await startBridge({ backupHandler: false });
  t.after(() => {
    if (second.child.exitCode === null && second.child.signalCode === null) second.child.kill('SIGTERM');
  });
  const unavailable = JSON.parse(await sendLine(second.port, JSON.stringify({
    action: 'backup:create',
    targetPath: 'C:\\\\Users\\\\Test\\\\backup.kbu'
  })));
  assert.equal(unavailable.ok, false);
  assert.match(unavailable.error, /not connected/i);
});

test('legacy graceful shutdown command is preserved', async t => {
  const { child, port } = await startBridge({ shutdownHandler: true });
  const response = await sendLine(port, 'KIRIN_SHUTDOWN');
  assert.equal(response.trim(), 'STOPPING');

  const [code, signal] = await new Promise((resolve, reject) => {
    const timeout = setTimeout(() => {
      child.off('exit', onExit);
      reject(new Error('Bot did not exit after graceful shutdown.'));
    }, 3000);
    function onExit(exitCode, exitSignal) {
      clearTimeout(timeout);
      resolve([exitCode, exitSignal]);
    }
    child.once('exit', onExit);
  });
  assert.equal(code, 0);
  assert.equal(signal, null);
  t.after(() => {
    if (child.exitCode === null && child.signalCode === null) child.kill('SIGTERM');
  });
});
