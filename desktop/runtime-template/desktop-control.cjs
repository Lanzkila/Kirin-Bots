'use strict';

const net = require('node:net');

const port = Number(process.env.KIRIN_DESKTOP_CONTROL_PORT);
const MAX_REQUEST_LENGTH = 16 * 1024;
const PRESENCE_API_KEY = '__KIRIN_DESKTOP_PRESENCE_CONTROL__';

function sendJson(socket, value) {
  if (socket.destroyed) return;
  socket.end(JSON.stringify(value) + '\n');
}

async function handlePresenceRequest(line, socket) {
  try {
    const request = JSON.parse(line);
    if (!request || typeof request !== 'object' || Array.isArray(request)) {
      throw new Error('Invalid control request.');
    }

    const api = globalThis[PRESENCE_API_KEY];
    if (!api) {
      throw new Error('Presence manager is not ready yet. Try again after Discord connects.');
    }

    let data;
    switch (request.action) {
      case 'status':
        data = api.status();
        break;
      case 'set':
        if (typeof request.activityType !== 'string' || typeof request.text !== 'string') {
          throw new Error('Activity type and text are required.');
        }
        data = await api.setManual(request.activityType, request.text);
        break;
      case 'auto':
        if (typeof request.enabled !== 'boolean' || !Number.isInteger(request.intervalSeconds)) {
          throw new Error('Auto mode and interval are required.');
        }
        data = await api.setAuto(request.enabled, request.intervalSeconds);
        break;
      case 'reset':
        data = await api.reset();
        break;
      default:
        throw new Error('Unsupported desktop control action.');
    }

    sendJson(socket, { ok: true, data });
  } catch (error) {
    sendJson(socket, {
      ok: false,
      error: String(error?.message || error).slice(0, 240)
    });
  }
}

if (!Number.isInteger(port) || port < 1 || port > 65535) {
  console.error('[Desktop] Invalid shutdown bridge port.');
} else {
  const server = net.createServer(socket => {
    socket.setEncoding('utf8');
    socket.setTimeout(10000, () => socket.destroy());

    let input = '';
    let handled = false;

    socket.on('data', chunk => {
      if (handled) return;
      input += chunk;

      if (input.length > MAX_REQUEST_LENGTH) {
        handled = true;
        sendJson(socket, { ok: false, error: 'Control request is too large.' });
        return;
      }

      const newline = input.indexOf('\n');
      if (newline < 0) return;
      handled = true;

      const command = input.slice(0, newline).trim();
      if (command === 'KIRIN_SHUTDOWN') {
        socket.end('STOPPING\n');
        server.close();
        const emitShutdown = () => {
          if (process.listenerCount('SIGINT') > 0) {
            process.emit('SIGINT');
            return;
          }
          setTimeout(emitShutdown, 100);
        };
        setTimeout(emitShutdown, 100);
        return;
      }

      void handlePresenceRequest(command, socket);
    });

    socket.on('error', () => {});
  });

  server.maxConnections = 8;
  server.on('error', error => console.error('[Desktop] Local control bridge:', error.message));
  server.listen(port, '127.0.0.1', () => {
    console.log('[Desktop] Local control bridge ready.');
  });
}
