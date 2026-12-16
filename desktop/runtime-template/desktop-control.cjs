'use strict';

const net = require('node:net');

const port = Number(process.env.KIRIN_DESKTOP_CONTROL_PORT);
if (!Number.isInteger(port) || port < 1 || port > 65535) {
  console.error('[Desktop] Invalid shutdown bridge port.');
} else {
  const server = net.createServer(socket => {
    socket.setEncoding('utf8');
    let input = '';
    socket.on('data', chunk => {
      input += chunk;
      if (!input.includes('\n')) return;
      const command = input.trim();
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
      } else {
        socket.end('READY\n');
      }
    });
  });

  server.on('error', error => console.error('[Desktop] Shutdown bridge:', error.message));
  server.listen(port, '127.0.0.1', () => {
    console.log('[Desktop] Graceful shutdown bridge ready.');
  });
}
