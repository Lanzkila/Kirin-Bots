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

function hexFromColor(value, fallback = '#7657E8') {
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

function drawImageCover(ctx, image, x, y, width, height, radius = 0) {
  ctx.save();
  if (radius > 0) {
    roundedRect(ctx, x, y, width, height, radius);
    ctx.clip();
  }

  if (image) {
    const scale = Math.max(width / image.width, height / image.height);
    const w = image.width * scale;
    const h = image.height * scale;
    ctx.drawImage(image, x + (width - w) / 2, y + (height - h) / 2, w, h);
  }
  ctx.restore();
}

function drawAvatarSquare(ctx, image, x, y, size, accent, initials = '?') {
  fillRound(ctx, x - 4, y - 4, size + 8, size + 8, 20, 'rgba(255,255,255,0.13)');
  fillRound(ctx, x, y, size, size, 17, '#252830');

  if (image) {
    drawImageCover(ctx, image, x, y, size, size, 17);
  } else {
    ctx.fillStyle = '#2B2F39';
    fillRound(ctx, x, y, size, size, 17, '#2B2F39');
    ctx.fillStyle = '#FFFFFF';
    ctx.font = `800 ${Math.floor(size * 0.34)}px sans-serif`;
    ctx.textAlign = 'center';
    ctx.textBaseline = 'middle';
    ctx.fillText(String(initials || '?').slice(0, 2).toUpperCase(), x + size / 2, y + size / 2 + 2);
  }

  strokeRound(ctx, x, y, size, size, 17, `${accent}AA`, 2);
}

function drawTatsuLikeBackground(ctx, width, height, accent) {
  const base = ctx.createLinearGradient(0, 0, width, height);
  base.addColorStop(0, '#53696C');
  base.addColorStop(0.44, '#45585C');
  base.addColorStop(1, '#303B40');
  ctx.fillStyle = base;
  ctx.fillRect(0, 0, width, height);

  const polys = [
    [0, 0, 260, 0, 110, 155, 'rgba(255,255,255,.055)'],
    [260, 0, 590, 0, 450, 180, 'rgba(255,255,255,.035)'],
    [590, 0, width, 0, 790, 190, 'rgba(0,0,0,.08)'],
    [0, 155, 250, 80, 330, height, 0, height, 'rgba(0,0,0,.08)'],
    [250, 80, 620, 135, 520, height, 330, height, 'rgba(255,255,255,.025)'],
    [620, 135, width, 80, width, height, 520, height, 'rgba(0,0,0,.11)']
  ];

  for (const p of polys) {
    const fill = p[p.length - 1];
    ctx.beginPath();
    ctx.moveTo(p[0], p[1]);
    for (let i = 2; i < p.length - 1; i += 2) ctx.lineTo(p[i], p[i + 1]);
    ctx.closePath();
    ctx.fillStyle = fill;
    ctx.fill();
  }

  const glow = ctx.createRadialGradient(width * 0.76, height * 0.25, 20, width * 0.76, height * 0.25, width * 0.55);
  glow.addColorStop(0, `${accent}22`);
  glow.addColorStop(1, `${accent}00`);
  ctx.fillStyle = glow;
  ctx.fillRect(0, 0, width, height);
}

function drawProgress(ctx, x, y, width, height, percent, accent) {
  fillRound(ctx, x, y, width, height, 8, 'rgba(236,240,242,.42)');
  const filled = width * clamp(percent, 0, 100) / 100;
  if (filled > 0) {
    const grad = ctx.createLinearGradient(x, 0, x + width, 0);
    grad.addColorStop(0, '#E7ECEE');
    grad.addColorStop(0.55, '#D8E0E2');
    grad.addColorStop(1, accent);
    fillRound(ctx, x, y, Math.max(12, filled), height, 8, grad);
  }
}

function drawKirinMark(ctx, x, y, size, accent) {
  fillRound(ctx, x, y, size, size, 8, 'rgba(25,27,31,.78)');
  ctx.textAlign = 'center';
  ctx.textBaseline = 'middle';
  ctx.fillStyle = accent;
  ctx.font = `900 ${Math.floor(size * 0.50)}px sans-serif`;
  ctx.fillText('K!', x + size / 2, y + size / 2 + 1);
}

function drawMiniBadge(ctx, x, y, size, label, value, accent) {
  ctx.save();
  ctx.shadowColor = 'rgba(0,0,0,.25)';
  ctx.shadowBlur = 7;
  fillRound(ctx, x, y, size, size, size / 2, 'rgba(36,41,44,.76)');
  ctx.shadowBlur = 0;
  strokeRound(ctx, x, y, size, size, size / 2, `${accent}88`, 2);
  ctx.textAlign = 'center';
  ctx.textBaseline = 'middle';
  ctx.fillStyle = '#F5F7F8';
  ctx.font = `900 ${Math.floor(size * 0.24)}px sans-serif`;
  ctx.fillText(label, x + size / 2, y + size * 0.42);
  ctx.fillStyle = accent;
  ctx.font = `800 ${Math.floor(size * 0.20)}px sans-serif`;
  ctx.fillText(String(value), x + size / 2, y + size * 0.67);
  ctx.restore();
}

async function renderRankCard({ user, member, guildName, rank, data, info }) {
  const { createCanvas } = canvas();
  const width = 1000;
  const height = 350;
  const cv = createCanvas(width, height);
  const ctx = cv.getContext('2d');
  const accent = hexFromColor(member?.displayColor, '#FF615D');
  const displayName = member?.displayName || user.globalName || user.username;
  const avatarUrl = user.displayAvatarURL({ extension: 'png', size: 512, forceStatic: true });
  const avatar = await loadRemoteImage(avatarUrl);

  drawTatsuLikeBackground(ctx, width, height, accent);

  // Left identity rail: a defining part of the classic Tatsu server-rank layout.
  ctx.fillStyle = 'rgba(25,29,31,.34)';
  ctx.fillRect(0, 0, 226, height);
  ctx.fillStyle = 'rgba(255,255,255,.055)';
  ctx.fillRect(225, 0, 1, height);

  drawAvatarSquare(ctx, avatar, 46, 40, 134, accent, displayName);
  fillRound(ctx, 48, 198, 130, 50, 10, 'rgba(154,173,221,.42)');
  ctx.textAlign = 'center';
  ctx.textBaseline = 'middle';
  ctx.fillStyle = '#F6F7FA';
  ctx.font = '800 16px sans-serif';
  ctx.fillText('SERVER XP', 113, 214);
  ctx.font = '900 19px sans-serif';
  ctx.fillText(compact(data.xp || 0), 113, 235);

  ctx.fillStyle = '#D7DFE1';
  ctx.font = '700 13px sans-serif';
  ctx.fillText(truncate(ctx, guildName || 'Discord Server', 150), 113, 286);
  ctx.fillStyle = '#AAB5B8';
  ctx.font = '600 12px sans-serif';
  ctx.fillText(`Chat ${compact(data.chatXp)} • Voice ${compact(data.voiceXp)}`, 113, 307);

  // Main identity area.
  ctx.textAlign = 'left';
  ctx.textBaseline = 'alphabetic';
  fillRound(ctx, 264, 49, 46, 31, 7, 'rgba(243,246,247,.92)');
  ctx.fillStyle = accent;
  ctx.beginPath();
  ctx.arc(287, 64.5, 8, 0, Math.PI * 2);
  ctx.fill();

  ctx.fillStyle = '#F7F8F8';
  ctx.font = '900 35px sans-serif';
  ctx.fillText(truncate(ctx, displayName, 460), 326, 77);
  ctx.fillStyle = '#E1E7E8';
  ctx.font = '700 19px sans-serif';
  ctx.fillText(`@${user.username}`, 326, 103);

  ctx.textAlign = 'right';
  ctx.fillStyle = '#FFFFFF';
  ctx.font = '900 44px sans-serif';
  ctx.fillText(rank ? `#${rank}` : '#—', 945, 78);
  ctx.fillStyle = '#DCE2E3';
  ctx.font = '700 14px sans-serif';
  ctx.fillText(`LEVEL ${info.level}`, 945, 102);

  // Score progress in the same visual region as Tatsu's Talk/Server Score.
  drawKirinMark(ctx, 265, 130, 43, accent);
  drawProgress(ctx, 328, 137, 617, 31, info.percent, accent);

  ctx.textAlign = 'right';
  ctx.textBaseline = 'middle';
  ctx.fillStyle = '#F4F7F7';
  ctx.font = '800 19px sans-serif';
  ctx.fillText(`${Number(data.xp || 0).toLocaleString()} / ${Number(info.nextLevelXp || 0).toLocaleString()}`, 930, 152);

  ctx.textBaseline = 'alphabetic';
  ctx.textAlign = 'left';
  ctx.fillStyle = '#E6EBEC';
  ctx.font = '700 18px sans-serif';
  ctx.fillText('Server Score', 328, 194);
  ctx.textAlign = 'right';
  ctx.fillText(`Next Level: Lv.${info.level + 1}`, 945, 194);

  // Kirin accolades: same placement idea, but original symbols/data rather than Tatsu assets.
  fillRound(ctx, 300, 216, 645, 89, 14, 'rgba(30,36,38,.28)');
  const badges = [
    ['CHAT', compact(data.chatXp || 0), '#79D7FF'],
    ['VOICE', compact(data.voiceXp || 0), '#7FE0B5'],
    ['XP', compact(data.xp || 0), '#FFD66D'],
    ['LV', info.level, '#E9A2FF'],
    ['RANK', rank ? `#${rank}` : '—', accent]
  ];
  badges.forEach((badge, index) => drawMiniBadge(ctx, 331 + index * 116, 230, 60, badge[0], badge[1], badge[2]));

  ctx.textAlign = 'left';
  ctx.fillStyle = accent;
  ctx.font = '900 13px sans-serif';
  ctx.fillText('KIRIN LEVELING', 265, 329);
  ctx.textAlign = 'right';
  ctx.fillStyle = '#C7D0D2';
  ctx.font = '600 12px sans-serif';
  ctx.fillText('CHAT + VOICE ACTIVITY', 945, 329);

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
  const totalPages = Math.max(1, Math.ceil(entries.length / pageSize));
  const start = page * pageSize;
  const visible = entries.slice(start, start + pageSize);
  const rowHeight = 57;
  const width = 760;
  const height = 222 + Math.max(1, visible.length) * rowHeight + 62;
  const cv = createCanvas(width, height);
  const ctx = cv.getContext('2d');
  const accent = '#7657E8';

  ctx.fillStyle = '#1B1C20';
  ctx.fillRect(0, 0, width, height);
  ctx.fillStyle = accent;
  ctx.fillRect(0, 0, 7, height);

  // Header, intentionally compact like Tatsu's server ranking card.
  ctx.textAlign = 'left';
  ctx.fillStyle = '#F4F4F6';
  ctx.font = '900 28px sans-serif';
  ctx.fillText(truncate(ctx, guild.name, 500), 34, 46);
  ctx.fillStyle = '#B9BBC3';
  ctx.font = '600 15px sans-serif';
  ctx.fillText('Score  •  All-time Rankings', 34, 74);

  const guildIcon = await loadRemoteImage(guild.iconURL({ extension: 'png', size: 256, forceStatic: true }));
  if (guildIcon) {
    fillRound(ctx, 650, 24, 78, 78, 10, '#2B2D33');
    drawImageCover(ctx, guildIcon, 650, 24, 78, 78, 10);
  } else {
    fillRound(ctx, 650, 24, 78, 78, 10, '#2B2D33');
    ctx.fillStyle = '#A9ACB6';
    ctx.textAlign = 'center';
    ctx.textBaseline = 'middle';
    ctx.font = '900 24px sans-serif';
    ctx.fillText(String(guild.name || 'G').slice(0, 2).toUpperCase(), 689, 64);
    ctx.textBaseline = 'alphabetic';
  }

  const ownRankIndex = entries.findIndex(([id]) => id === requesterId);
  const ownData = ownRankIndex >= 0 ? entries[ownRankIndex][1] : null;
  ctx.textAlign = 'left';
  ctx.fillStyle = '#FFFFFF';
  ctx.font = '900 17px sans-serif';
  ctx.fillText('◆ Your Rank', 34, 119);
  ctx.fillStyle = '#D7D8DE';
  ctx.font = '600 15px sans-serif';
  ctx.fillText(ownData
    ? `You are rank #${ownRankIndex + 1} on this server`
    : 'You do not have a server rank yet', 34, 144);
  ctx.fillStyle = '#E7E8EC';
  ctx.fillText(ownData
    ? `with a total of ${Number(ownData.xp || 0).toLocaleString()}  Server Score`
    : 'Chat or join voice to start earning Server Score', 34, 166);

  // Column rail.
  fillRound(ctx, 28, 184, 704, 26, 7, '#25272D');
  ctx.fillStyle = '#9B9EA8';
  ctx.font = '700 11px sans-serif';
  ctx.fillText('SERVER RANKINGS', 42, 202);
  ctx.textAlign = 'right';
  ctx.fillText(`PAGE ${page + 1}/${totalPages}`, 718, 202);

  const profiles = await Promise.all(visible.map(async ([userId, data]) => {
    const profile = await resolveProfile(client, guild, userId);
    const name = profile.member?.displayName || profile.user?.globalName || profile.user?.username || `User ${String(userId).slice(-4)}`;
    const avatarUrl = profile.user?.displayAvatarURL({ extension: 'png', size: 128, forceStatic: true }) || null;
    const avatar = await loadRemoteImage(avatarUrl);
    return { userId, data, ...profile, name, avatar };
  }));

  profiles.forEach((profile, index) => {
    const absolute = start + index;
    const y = 222 + index * rowHeight;
    const rankColor = absolute === 0 ? '#F4D64E' : absolute === 1 ? '#D5D9E0' : absolute === 2 ? '#D89461' : '#F0F1F3';
    const isSelf = profile.userId === requesterId;

    fillRound(ctx, 28, y, 704, 49, 7, isSelf ? '#565963' : '#4A4D55');
    if (isSelf) strokeRound(ctx, 28, y, 704, 49, 7, accent, 2);

    // Small square avatar like the classic leaderboard rows.
    fillRound(ctx, 34, y + 5, 39, 39, 5, '#34363C');
    if (profile.avatar) drawImageCover(ctx, profile.avatar, 34, y + 5, 39, 39, 5);

    ctx.textAlign = 'left';
    ctx.fillStyle = rankColor;
    ctx.font = '900 16px sans-serif';
    ctx.fillText(`#${absolute + 1}`, 86, y + 30);

    ctx.fillStyle = '#FFFFFF';
    ctx.font = '800 16px sans-serif';
    ctx.fillText(truncate(ctx, profile.name, 345), 135, y + 30);

    const info = levelDetails(profile.data.xp);
    ctx.textAlign = 'right';
    ctx.fillStyle = '#D8DAE0';
    ctx.font = '700 12px sans-serif';
    ctx.fillText(`Lv.${info.level}`, 570, y + 29);
    ctx.fillStyle = '#FFFFFF';
    ctx.font = '800 15px sans-serif';
    ctx.fillText(Number(profile.data.xp || 0).toLocaleString(), 713, y + 29);
  });

  const footerY = 222 + Math.max(1, profiles.length) * rowHeight + 20;
  ctx.textAlign = 'left';
  ctx.fillStyle = '#8E919B';
  ctx.font = '600 12px sans-serif';
  ctx.fillText('KIRIN SERVER SCORE', 30, footerY + 18);
  ctx.textAlign = 'right';
  ctx.fillStyle = '#B9BBC3';
  ctx.fillText(`${entries.length} ranked members`, 730, footerY + 18);

  return cv.toBuffer('image/png');
}

module.exports = {
  renderRankCard,
  renderLeaderboardCard
};
