'use strict';

let canvasModule = null;

function canvas() {
  if (!canvasModule) {
    try {
      canvasModule = require('@napi-rs/canvas');
    } catch (error) {
      const e = new Error('Modul @napi-rs/canvas belum dipasang. Jalankan: npm install');
      e.cause = error;
      throw e;
    }
  }
  return canvasModule;
}

const imageCache = new Map();
const MAX_IMAGE_CACHE = 80;

function clamp(value, min, max) {
  return Math.max(min, Math.min(max, value));
}

function roundedRect(ctx, x, y, width, height, radius) {
  const r = Math.min(radius, width / 2, height / 2);
  ctx.beginPath();
  ctx.moveTo(x + r, y);
  ctx.arcTo(x + width, y, x + width, y + height, r);
  ctx.arcTo(x + width, y + height, x, y + height, r);
  ctx.arcTo(x, y + height, x, y, r);
  ctx.arcTo(x, y, x + width, y, r);
  ctx.closePath();
}

function fillRound(ctx, x, y, width, height, radius, fill) {
  roundedRect(ctx, x, y, width, height, radius);
  ctx.fillStyle = fill;
  ctx.fill();
}

function strokeRound(ctx, x, y, width, height, radius, stroke, lineWidth = 1) {
  roundedRect(ctx, x, y, width, height, radius);
  ctx.strokeStyle = stroke;
  ctx.lineWidth = lineWidth;
  ctx.stroke();
}

function hexFromColor(value, fallback = '#5865F2') {
  const n = Number(value);
  if (!Number.isFinite(n) || n <= 0) return fallback;
  return `#${Math.max(0, Math.min(0xffffff, n)).toString(16).padStart(6, '0')}`;
}

function truncate(ctx, text, maxWidth) {
  const raw = String(text || 'Unknown');
  if (ctx.measureText(raw).width <= maxWidth) return raw;
  let value = raw;
  while (value.length > 1 && ctx.measureText(`${value}…`).width > maxWidth) value = value.slice(0, -1);
  return `${value}…`;
}

function compact(value) {
  const n = Number(value) || 0;
  return new Intl.NumberFormat('en', { notation: 'compact', maximumFractionDigits: 1 }).format(n);
}

async function loadRemoteImage(url) {
  if (!url) return null;
  if (imageCache.has(url)) return imageCache.get(url);

  try {
    const response = await fetch(url, {
      headers: { 'User-Agent': 'KirinDiscordBot/2.1 RankCard' },
      signal: AbortSignal.timeout(8000)
    });
    if (!response.ok) return null;
    const data = Buffer.from(await response.arrayBuffer());
    const img = await canvas().loadImage(data);
    imageCache.set(url, img);
    if (imageCache.size > MAX_IMAGE_CACHE) imageCache.delete(imageCache.keys().next().value);
    return img;
  } catch {
    return null;
  }
}

function drawAvatar(ctx, image, x, y, size, accent, initials = '?') {
  const cx = x + size / 2;
  const cy = y + size / 2;

  ctx.save();
  ctx.beginPath();
  ctx.arc(cx, cy, size / 2 + 5, 0, Math.PI * 2);
  ctx.fillStyle = accent;
  ctx.fill();
  ctx.beginPath();
  ctx.arc(cx, cy, size / 2, 0, Math.PI * 2);
  ctx.clip();

  if (image) {
    const scale = Math.max(size / image.width, size / image.height);
    const w = image.width * scale;
    const h = image.height * scale;
    ctx.drawImage(image, x + (size - w) / 2, y + (size - h) / 2, w, h);
  } else {
    ctx.fillStyle = '#20242D';
    ctx.fillRect(x, y, size, size);
    ctx.fillStyle = '#FFFFFF';
    ctx.font = `700 ${Math.floor(size * 0.34)}px sans-serif`;
    ctx.textAlign = 'center';
    ctx.textBaseline = 'middle';
    ctx.fillText(String(initials || '?').slice(0, 2).toUpperCase(), cx, cy + 2);
  }
  ctx.restore();
}

function drawBackground(ctx, width, height, accent) {
  const bg = ctx.createLinearGradient(0, 0, width, height);
  bg.addColorStop(0, '#11141C');
  bg.addColorStop(0.55, '#171B25');
  bg.addColorStop(1, '#0D1017');
  ctx.fillStyle = bg;
  ctx.fillRect(0, 0, width, height);

  const glow = ctx.createRadialGradient(width * 0.84, height * 0.14, 10, width * 0.84, height * 0.14, width * 0.48);
  glow.addColorStop(0, `${accent}55`);
  glow.addColorStop(1, `${accent}00`);
  ctx.fillStyle = glow;
  ctx.fillRect(0, 0, width, height);

  ctx.globalAlpha = 0.14;
  ctx.fillStyle = '#FFFFFF';
  for (let x = -height; x < width; x += 58) {
    ctx.save();
    ctx.translate(x, 0);
    ctx.rotate(-0.38);
    ctx.fillRect(0, 0, 1, height * 1.8);
    ctx.restore();
  }
  ctx.globalAlpha = 1;
}

function drawProgress(ctx, x, y, width, height, percent, accent) {
  fillRound(ctx, x, y, width, height, height / 2, '#252B38');
  const filled = width * clamp(percent, 0, 100) / 100;
  if (filled > 0) {
    const gradient = ctx.createLinearGradient(x, 0, x + width, 0);
    gradient.addColorStop(0, accent);
    gradient.addColorStop(1, '#9B8CFF');
    fillRound(ctx, x, y, Math.max(height, filled), height, height / 2, gradient);
  }
}

async function renderRankCard({ user, member, guildName, rank, data, info }) {
  const { createCanvas } = canvas();
  const width = 1000;
  const height = 340;
  const cv = createCanvas(width, height);
  const ctx = cv.getContext('2d');
  const accent = hexFromColor(member?.displayColor, '#7C6CFF');
  const displayName = member?.displayName || user.globalName || user.username;
  const avatarUrl = user.displayAvatarURL({ extension: 'png', size: 512, forceStatic: true });
  const avatar = await loadRemoteImage(avatarUrl);

  drawBackground(ctx, width, height, accent);
  fillRound(ctx, 28, 28, width - 56, height - 56, 28, 'rgba(16,19,27,0.82)');
  strokeRound(ctx, 28, 28, width - 56, height - 56, 28, 'rgba(255,255,255,0.08)', 1.5);

  drawAvatar(ctx, avatar, 64, 80, 156, accent, displayName);

  ctx.textAlign = 'left';
  ctx.textBaseline = 'alphabetic';
  ctx.fillStyle = '#AEB6C7';
  ctx.font = '600 19px sans-serif';
  ctx.fillText(String(guildName || 'Discord Server').toUpperCase(), 252, 84);

  ctx.fillStyle = '#FFFFFF';
  ctx.font = '800 37px sans-serif';
  ctx.fillText(truncate(ctx, displayName, 430), 252, 127);

  ctx.fillStyle = '#7F889B';
  ctx.font = '500 18px sans-serif';
  ctx.fillText(`@${user.username}`, 252, 156);

  const statsX = 732;
  ctx.textAlign = 'right';
  ctx.fillStyle = '#9DA6B8';
  ctx.font = '700 16px sans-serif';
  ctx.fillText('RANK', statsX, 82);
  ctx.fillText('LEVEL', statsX + 190, 82);

  ctx.fillStyle = accent;
  ctx.font = '900 35px sans-serif';
  ctx.fillText(rank ? `#${rank}` : '#—', statsX, 120);
  ctx.fillText(String(info.level), statsX + 190, 120);

  ctx.textAlign = 'left';
  ctx.fillStyle = '#F4F6FA';
  ctx.font = '700 19px sans-serif';
  ctx.fillText(`${Number(data.xp || 0).toLocaleString()} XP`, 252, 210);

  ctx.textAlign = 'right';
  ctx.fillStyle = '#9DA6B8';
  ctx.font = '600 16px sans-serif';
  ctx.fillText(`${info.current.toLocaleString()} / ${info.needed.toLocaleString()} XP to Lv.${info.level + 1}`, 924, 210);
  ctx.textAlign = 'left';

  drawProgress(ctx, 252, 225, 672, 18, info.percent, accent);

  const cards = [
    ['CHAT XP', Number(data.chatXp || 0), '#59D5E0'],
    ['VOICE XP', Number(data.voiceXp || 0), '#7CFFB2'],
    ['NEXT LEVEL', info.nextLevelXp, accent]
  ];

  cards.forEach((item, index) => {
    const x = 252 + index * 224;
    fillRound(ctx, x, 264, 208, 48, 14, 'rgba(255,255,255,0.045)');
    ctx.fillStyle = item[2];
    ctx.font = '800 13px sans-serif';
    ctx.fillText(item[0], x + 14, 284);
    ctx.fillStyle = '#FFFFFF';
    ctx.font = '800 18px sans-serif';
    const suffix = item[0] === 'NEXT LEVEL' ? ' XP' : '';
    ctx.fillText(`${Number(item[1]).toLocaleString()}${suffix}`, x + 14, 305);
  });

  return cv.toBuffer('image/png');
}

async function resolveProfile(client, guild, userId) {
  let member = guild.members.cache.get(userId) || null;
  if (!member) member = await guild.members.fetch(userId).catch(() => null);
  let user = member?.user || client.users.cache.get(userId) || null;
  if (!user) user = await client.users.fetch(userId).catch(() => null);
  return { member, user };
}

async function renderLeaderboardCard({ client, guild, entries, page, pageSize, requesterId, levelDetails }) {
  const { createCanvas } = canvas();
  const width = 1040;
  const height = 930;
  const cv = createCanvas(width, height);
  const ctx = cv.getContext('2d');
  const accent = '#7C6CFF';
  const totalPages = Math.max(1, Math.ceil(entries.length / pageSize));
  const start = page * pageSize;
  const visible = entries.slice(start, start + pageSize);

  drawBackground(ctx, width, height, accent);
  fillRound(ctx, 28, 28, width - 56, height - 56, 28, 'rgba(16,19,27,0.86)');
  strokeRound(ctx, 28, 28, width - 56, height - 56, 28, 'rgba(255,255,255,0.08)', 1.5);

  const guildIcon = await loadRemoteImage(guild.iconURL({ extension: 'png', size: 256, forceStatic: true }));
  drawAvatar(ctx, guildIcon, 58, 52, 74, accent, guild.name);

  ctx.textAlign = 'left';
  ctx.fillStyle = '#FFFFFF';
  ctx.font = '900 31px sans-serif';
  ctx.fillText(truncate(ctx, guild.name, 580), 152, 82);
  ctx.fillStyle = '#AEB6C7';
  ctx.font = '700 16px sans-serif';
  ctx.fillText('LEVEL LEADERBOARD', 152, 108);

  ctx.textAlign = 'right';
  ctx.fillStyle = '#9DA6B8';
  ctx.font = '700 16px sans-serif';
  ctx.fillText(`PAGE ${page + 1} / ${totalPages}`, 958, 78);
  ctx.fillStyle = '#FFFFFF';
  ctx.font = '800 20px sans-serif';
  ctx.fillText(`${entries.length} PLAYERS`, 958, 106);

  const profiles = await Promise.all(visible.map(async ([userId, data]) => {
    const profile = await resolveProfile(client, guild, userId);
    const name = profile.member?.displayName || profile.user?.globalName || profile.user?.username || `User ${String(userId).slice(-4)}`;
    const avatarUrl = profile.user?.displayAvatarURL({ extension: 'png', size: 128, forceStatic: true }) || null;
    const avatar = await loadRemoteImage(avatarUrl);
    return { userId, data, ...profile, name, avatar };
  }));

  const rowY = 142;
  const rowH = 70;
  const gap = 8;

  profiles.forEach((profile, index) => {
    const absolute = start + index;
    const y = rowY + index * (rowH + gap);
    const topColor = absolute === 0 ? '#F9C74F' : absolute === 1 ? '#BFC7D5' : absolute === 2 ? '#D99B72' : '#596274';
    const rowBg = profile.userId === requesterId ? 'rgba(124,108,255,0.14)' : 'rgba(255,255,255,0.035)';
    fillRound(ctx, 54, y, 932, rowH, 16, rowBg);
    if (profile.userId === requesterId) strokeRound(ctx, 54, y, 932, rowH, 16, 'rgba(124,108,255,0.72)', 1.5);

    fillRound(ctx, 68, y + 16, 42, 38, 12, `${topColor}22`);
    ctx.textAlign = 'center';
    ctx.fillStyle = topColor;
    ctx.font = '900 18px sans-serif';
    ctx.fillText(`#${absolute + 1}`, 89, y + 41);

    drawAvatar(ctx, profile.avatar, 126, y + 10, 50, topColor, profile.name);

    ctx.textAlign = 'left';
    ctx.fillStyle = '#FFFFFF';
    ctx.font = '800 18px sans-serif';
    ctx.fillText(truncate(ctx, profile.name, 300), 194, y + 30);
    ctx.fillStyle = '#8791A4';
    ctx.font = '600 13px sans-serif';
    ctx.fillText(`💬 ${compact(profile.data.chatXp)}   🔊 ${compact(profile.data.voiceXp)}`, 194, y + 51);

    const info = levelDetails(profile.data.xp);
    ctx.textAlign = 'right';
    ctx.fillStyle = topColor;
    ctx.font = '900 18px sans-serif';
    ctx.fillText(`LV.${info.level}`, 738, y + 29);
    ctx.fillStyle = '#FFFFFF';
    ctx.font = '800 16px sans-serif';
    ctx.fillText(`${Number(profile.data.xp || 0).toLocaleString()} XP`, 958, y + 29);

    drawProgress(ctx, 620, y + 44, 338, 10, info.percent, topColor);
  });

  const ownRank = entries.findIndex(([id]) => id === requesterId);
  ctx.textAlign = 'left';
  ctx.fillStyle = '#8D96A8';
  ctx.font = '600 14px sans-serif';
  ctx.fillText('KIRIN LEVELING', 58, 900);
  ctx.textAlign = 'right';
  ctx.fillStyle = '#C8CDDA';
  ctx.font = '700 14px sans-serif';
  ctx.fillText(ownRank >= 0 ? `YOUR RANK #${ownRank + 1}` : 'YOUR RANK —', 982, 900);

  return cv.toBuffer('image/png');
}

module.exports = {
  renderRankCard,
  renderLeaderboardCard
};
