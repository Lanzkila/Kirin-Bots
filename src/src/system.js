const fs = require('node:fs');
const path = require('node:path');
const { execFile } = require('node:child_process');
const { EmbedBuilder } = require('discord.js');
const healthWatch = require('./health-watch');

function packageVersion(name) {
  try {
    let dir = path.dirname(require.resolve(name));
    for (let i = 0; i < 8; i++) {
      const file = path.join(dir, 'package.json');
      if (fs.existsSync(file)) {
        const pkg = JSON.parse(fs.readFileSync(file, 'utf8'));
        if (pkg.name === name) return pkg.version || 'Unknown';
      }
      const parent = path.dirname(dir);
      if (parent === dir) break;
      dir = parent;
    }
  } catch {}
  return 'Unknown';
}

function commandVersion(executable, args) {
  return new Promise(resolve => {
    execFile(executable, args, { windowsHide: true, timeout: 5000 }, (error, stdout, stderr) => {
      if (error) return resolve(`❌ ${error.code === 'ENOENT' ? 'Tidak dijumpai' : 'Gagal'}`);
      const line = String(stdout || stderr || '').split(/\r?\n/).find(Boolean) || 'OK';
      resolve(`✅ ${line.slice(0, 90)}`);
    });
  });
}

function uptime(seconds) {
  let value = Math.floor(seconds);
  const days = Math.floor(value / 86400); value %= 86400;
  const hours = Math.floor(value / 3600); value %= 3600;
  const minutes = Math.floor(value / 60);
  return [days && `${days}h`, hours && `${hours}j`, `${minutes}m`].filter(Boolean).join(' ');
}

async function status(client, music) {
  const [yt, ff] = await Promise.all([
    commandVersion(process.env.YTDLP_PATH || 'yt-dlp', ['--version']),
    commandVersion(process.env.FFMPEG_PATH || 'ffmpeg', ['-version'])
  ]);

  const memory = process.memoryUsage();
  const active = music?.stats?.() || { guilds: 0, playing: 0, connected: 0 };
  const health = healthWatch.lastStatus?.() || {};
  const service = name => {
    const item = health[name];
    if (!item) return '⏳ Belum diperiksa';
    return `${item.ok ? '✅' : '❌'} ${item.detail || (item.ok ? 'OK' : 'Fail')}`.slice(0, 1024);
  };
  return {
    embeds: [
      new EmbedBuilder()
        .setColor(0x57F287)
        .setTitle('🩺 Kirin Bot Status')
        .addFields(
          { name: 'Discord Ping', value: `${client.ws.ping} ms`, inline: true },
          { name: 'Uptime', value: uptime(process.uptime()), inline: true },
          { name: 'RAM', value: `${(memory.rss / 1024 / 1024).toFixed(1)} MB`, inline: true },
          { name: 'Node.js', value: process.version, inline: true },
          { name: 'discord.js', value: `v${packageVersion('discord.js')}`, inline: true },
          { name: '@discordjs/voice', value: `v${packageVersion('@discordjs/voice')}`, inline: true },
          { name: 'Music', value: `${active.playing} playing • ${active.connected} voice connection`, inline: false },
          { name: 'yt-dlp', value: yt, inline: false },
          { name: 'FFmpeg', value: ff, inline: false },
          { name: 'AniList Health', value: service('AniList'), inline: true },
          { name: 'MAL News Health', value: service('MAL News'), inline: true }
        )
        .setTimestamp()
    ]
  };
}

module.exports = { status };
