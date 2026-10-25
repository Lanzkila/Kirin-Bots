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
const RANK_VARIANTS = ['CLASSIC', 'AURORA', 'SPLIT', 'GLASS', 'EDGE'];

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

function hexToRgb(hex) {
  const clean = String(hex || '#7657E8').replace('#', '').padEnd(6, '0').slice(0, 6);
  const n = Number.parseInt(clean, 16);
  return {
    r: (n >> 16) & 255,
    g: (n >> 8) & 255,
    b: n & 255
  };
}

function rgba(hex, alpha) {
  const { r, g, b } = hexToRgb(hex);
  return `rgba(${r},${g},${b},${alpha})`;
}

function mixHex(a, b, ratio = 0.5) {
  const ca = hexToRgb(a);
  const cb = hexToRgb(b);
  const t = clamp(ratio, 0, 1);
  const r = Math.round(ca.r + (cb.r - ca.r) * t);
  const g = Math.round(ca.g + (cb.g - ca.g) * t);
  const bl = Math.round(ca.b + (cb.b - ca.b) * t);
  return `#${((r << 16) | (g << 8) | bl).toString(16).padStart(6, '0')}`;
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

function safeCanvasText(value, fallback = 'Unknown') {
  const raw = String(value || '').normalize('NFKD');
  const cleaned = raw
    .replace(/[\u0300-\u036f]/g, '')
    .replace(/[^\x20-\x7E\u00A0-\u00FF]/g, '')
    .replace(/\s+/g, ' ')
    .trim();
  return cleaned || String(fallback || 'Unknown');
}

function stableHash(value) {
  const text = String(value || '0');
  let hash = 2166136261;
  for (let i = 0; i < text.length; i++) {
    hash ^= text.charCodeAt(i);
    hash = Math.imul(hash, 16777619);
  }
  return hash >>> 0;
}

function rankVariantFor(userId) {
  return RANK_VARIANTS[stableHash(userId) % RANK_VARIANTS.length];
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

function drawAvatarSquare(ctx, image, x, y, size, accent, initials = '?', radius = 20) {
  fillRound(ctx, x - 4, y - 4, size + 8, size + 8, radius + 3, 'rgba(255,255,255,0.13)');
  fillRound(ctx, x, y, size, size, radius, '#252830');

  if (image) {
    drawImageCover(ctx, image, x, y, size, size, radius);
  } else {
    fillRound(ctx, x, y, size, size, radius, '#2B2F39');
    ctx.fillStyle = '#FFFFFF';
    ctx.font = `800 ${Math.floor(size * 0.34)}px sans-serif`;
    ctx.textAlign = 'center';
    ctx.textBaseline = 'middle';
    ctx.fillText(String(initials || '?').slice(0, 2).toUpperCase(), x + size / 2, y + size / 2 + 2);
  }

  strokeRound(ctx, x, y, size, size, radius, rgba(accent, 0.75), 3);
}

function drawProgress(ctx, x, y, width, height, percent, accent, track = 'rgba(236,240,242,.42)') {
  fillRound(ctx, x, y, width, height, height / 2, track);
  const filled = width * clamp(percent, 0, 100) / 100;
  if (filled > 0) {
    const grad = ctx.createLinearGradient(x, 0, x + width, 0);
    grad.addColorStop(0, '#F2F4F5');
    grad.addColorStop(0.58, mixHex('#F2F4F5', accent, 0.38));
    grad.addColorStop(1, accent);
    fillRound(ctx, x, y, Math.max(height, filled), height, height / 2, grad);
  }
}

function drawKirinMark(ctx, x, y, size, accent) {
  fillRound(ctx, x, y, size, size, 10, 'rgba(25,27,31,.82)');
  strokeRound(ctx, x, y, size, size, 10, rgba(accent, 0.48), 2);
  ctx.textAlign = 'center';
  ctx.textBaseline = 'middle';
  ctx.fillStyle = accent;
  ctx.font = `900 ${Math.floor(size * 0.48)}px sans-serif`;
  ctx.fillText('K!', x + size / 2, y + size / 2 + 1);
}

function drawMiniBadge(ctx, x, y, size, label, value, accent) {
  ctx.save();
  ctx.shadowColor = 'rgba(0,0,0,.24)';
  ctx.shadowBlur = 7;
  fillRound(ctx, x, y, size, size, size / 2, 'rgba(36,41,44,.80)');
  ctx.shadowBlur = 0;
  strokeRound(ctx, x, y, size, size, size / 2, rgba(accent, 0.58), 2);
  ctx.textAlign = 'center';
  ctx.textBaseline = 'middle';
  ctx.fillStyle = '#F5F7F8';
  ctx.font = `900 ${Math.floor(size * 0.26)}px sans-serif`;
  ctx.fillText(label, x + size / 2, y + size * 0.40);
  ctx.fillStyle = accent;
  ctx.font = `900 ${Math.floor(size * 0.24)}px sans-serif`;
  ctx.fillText(String(value), x + size / 2, y + size * 0.68);
  ctx.restore();
}

function drawStatPill(ctx, x, y, width, label, value, accent) {
  fillRound(ctx, x, y, width, 62, 18, 'rgba(24,28,31,.54)');
  strokeRound(ctx, x, y, width, 62, 18, rgba(accent, 0.40), 2);
  ctx.textAlign = 'left';
  ctx.textBaseline = 'alphabetic';
  ctx.fillStyle = '#BFC8CA';
  ctx.font = '800 17px sans-serif';
  ctx.fillText(label, x + 18, y + 24);
  ctx.fillStyle = '#FFFFFF';
  ctx.font = '900 25px sans-serif';
  ctx.fillText(String(value), x + 18, y + 51);
}

function drawPolygon(ctx, points, fill) {
  ctx.beginPath();
  ctx.moveTo(points[0][0], points[0][1]);
  for (let i = 1; i < points.length; i++) ctx.lineTo(points[i][0], points[i][1]);
  ctx.closePath();
  ctx.fillStyle = fill;
  ctx.fill();
}

function drawClassicBackground(ctx, width, height, accent) {
  const base = ctx.createLinearGradient(0, 0, width, height);
  base.addColorStop(0, '#53696C');
  base.addColorStop(0.44, '#45585C');
  base.addColorStop(1, '#303B40');
  ctx.fillStyle = base;
  ctx.fillRect(0, 0, width, height);

  drawPolygon(ctx, [[0,0],[310,0],[145,165]], 'rgba(255,255,255,.055)');
  drawPolygon(ctx, [[310,0],[680,0],[500,190]], 'rgba(255,255,255,.032)');
  drawPolygon(ctx, [[680,0],[width,0],[855,210]], 'rgba(0,0,0,.09)');
  drawPolygon(ctx, [[0,165],[280,85],[365,height],[0,height]], 'rgba(0,0,0,.08)');
  drawPolygon(ctx, [[280,85],[690,145],[560,height],[365,height]], 'rgba(255,255,255,.025)');
  drawPolygon(ctx, [[690,145],[width,85],[width,height],[560,height]], 'rgba(0,0,0,.11)');

  const glow = ctx.createRadialGradient(width * 0.78, height * 0.26, 20, width * 0.78, height * 0.26, width * 0.55);
  glow.addColorStop(0, rgba(accent, 0.14));
  glow.addColorStop(1, rgba(accent, 0));
  ctx.fillStyle = glow;
  ctx.fillRect(0, 0, width, height);
}

function drawAuroraBackground(ctx, width, height, accent) {
  const second = mixHex(accent, '#42D7D0', 0.56);
  const base = ctx.createLinearGradient(0, 0, width, height);
  base.addColorStop(0, '#111822');
  base.addColorStop(0.55, '#18262E');
  base.addColorStop(1, '#0E131A');
  ctx.fillStyle = base;
  ctx.fillRect(0, 0, width, height);

  const g1 = ctx.createRadialGradient(230, 90, 5, 230, 90, 420);
  g1.addColorStop(0, rgba(accent, 0.42));
  g1.addColorStop(1, rgba(accent, 0));
  ctx.fillStyle = g1;
  ctx.fillRect(0, 0, width, height);

  const g2 = ctx.createRadialGradient(900, 340, 5, 900, 340, 430);
  g2.addColorStop(0, rgba(second, 0.28));
  g2.addColorStop(1, rgba(second, 0));
  ctx.fillStyle = g2;
  ctx.fillRect(0, 0, width, height);

  drawPolygon(ctx, [[0,330],[430,190],[770,420],[0,420]], 'rgba(255,255,255,.025)');
  drawPolygon(ctx, [[630,0],[1100,0],[1100,205]], rgba(second, 0.07));
}

function drawSplitBackground(ctx, width, height, accent) {
  ctx.fillStyle = '#191C22';
  ctx.fillRect(0, 0, width, height);
  const left = ctx.createLinearGradient(0, 0, 300, height);
  left.addColorStop(0, mixHex(accent, '#1B1D24', 0.40));
  left.addColorStop(1, '#252933');
  ctx.fillStyle = left;
  ctx.fillRect(0, 0, 300, height);
  ctx.fillStyle = rgba(accent, 0.92);
  ctx.fillRect(294, 0, 6, height);
  drawPolygon(ctx, [[300,0],[610,0],[470,height],[300,height]], 'rgba(255,255,255,.025)');
  drawPolygon(ctx, [[760,0],[1100,0],[1100,height],[900,height]], rgba(accent, 0.06));
}

function drawGlassBackground(ctx, width, height, accent) {
  const base = ctx.createLinearGradient(0, 0, width, height);
  base.addColorStop(0, '#20242C');
  base.addColorStop(0.48, '#303B43');
  base.addColorStop(1, '#161B22');
  ctx.fillStyle = base;
  ctx.fillRect(0, 0, width, height);

  for (let i = 0; i < 7; i++) {
    const x = 70 + i * 175;
    drawPolygon(ctx, [[x,-20],[x+150,-20],[x+20,height+20],[x-130,height+20]], i % 2 ? rgba(accent, 0.035) : 'rgba(255,255,255,.018)');
  }
  const glow = ctx.createRadialGradient(840, 120, 20, 840, 120, 480);
  glow.addColorStop(0, rgba(accent, 0.18));
  glow.addColorStop(1, rgba(accent, 0));
  ctx.fillStyle = glow;
  ctx.fillRect(0, 0, width, height);
}

function drawEdgeBackground(ctx, width, height, accent) {
  ctx.fillStyle = '#17191F';
  ctx.fillRect(0, 0, width, height);
  const top = ctx.createLinearGradient(0, 0, width, 0);
  top.addColorStop(0, accent);
  top.addColorStop(0.55, mixHex(accent, '#FFFFFF', 0.18));
  top.addColorStop(1, rgba(accent, 0.25));
  ctx.fillStyle = top;
  ctx.fillRect(0, 0, width, 22);
  drawPolygon(ctx, [[0,22],[560,22],[350,210],[0,165]], rgba(accent, 0.09));
  drawPolygon(ctx, [[620,22],[1100,22],[1100,255],[870,180]], 'rgba(255,255,255,.025)');
  const glow = ctx.createLinearGradient(0, 0, width, height);
  glow.addColorStop(0, rgba(accent, 0.09));
  glow.addColorStop(1, 'rgba(0,0,0,0)');
  ctx.fillStyle = glow;
  ctx.fillRect(0, 22, width, height - 22);
}

function rankBadges(data, info, rank, accent) {
  return [
    ['CHAT', compact(data.chatXp || 0), '#79D7FF'],
    ['VOICE', compact(data.voiceXp || 0), '#7FE0B5'],
    ['XP', compact(data.xp || 0), '#FFD66D'],
    ['LV', info.level, '#E9A2FF'],
    ['RANK', rank ? `#${rank}` : '-', accent]
  ];
}

function drawVariantLabel(ctx, variant, x, y, accent, align = 'right') {
  ctx.textAlign = align;
  ctx.textBaseline = 'alphabetic';
  ctx.fillStyle = rgba(accent, 0.95);
  ctx.font = '900 16px sans-serif';
  ctx.fillText(`CARD ${variant}`, x, y);
}

function drawClassicRank(ctx, width, height, p) {
  const { accent, avatar, displayName, username, guildName, rank, data, info } = p;
  drawClassicBackground(ctx, width, height, accent);

  ctx.fillStyle = 'rgba(25,29,31,.34)';
  ctx.fillRect(0, 0, 245, height);
  ctx.fillStyle = 'rgba(255,255,255,.055)';
  ctx.fillRect(244, 0, 1, height);

  drawAvatarSquare(ctx, avatar, 44, 38, 156, accent, displayName);
  fillRound(ctx, 44, 218, 156, 66, 13, 'rgba(154,173,221,.42)');
  ctx.textAlign = 'center';
  ctx.textBaseline = 'middle';
  ctx.fillStyle = '#F6F7FA';
  ctx.font = '900 22px sans-serif';
  ctx.fillText('SERVER XP', 122, 240);
  ctx.font = '900 30px sans-serif';
  ctx.fillText(compact(data.xp || 0), 122, 268);

  ctx.fillStyle = '#D7DFE1';
  ctx.font = '800 18px sans-serif';
  ctx.fillText(truncate(ctx, guildName, 180), 122, 321);
  ctx.fillStyle = '#C5CFD1';
  ctx.font = '700 16px sans-serif';
  ctx.fillText(`Chat ${compact(data.chatXp)} | Voice ${compact(data.voiceXp)}`, 122, 349);

  ctx.textAlign = 'left';
  ctx.textBaseline = 'alphabetic';
  ctx.fillStyle = '#F7F8F8';
  ctx.font = '900 49px sans-serif';
  ctx.fillText(truncate(ctx, displayName, 520), 285, 80);
  ctx.fillStyle = '#E7EDEE';
  ctx.font = '800 26px sans-serif';
  ctx.fillText(`@${username}`, 285, 114);

  ctx.textAlign = 'right';
  ctx.fillStyle = '#FFFFFF';
  ctx.font = '900 58px sans-serif';
  ctx.fillText(rank ? `#${rank}` : '#-', 1045, 80);
  ctx.fillStyle = '#EEF2F3';
  ctx.font = '900 21px sans-serif';
  ctx.fillText(`LEVEL ${info.level}`, 1045, 114);

  drawKirinMark(ctx, 285, 145, 54, accent);
  drawProgress(ctx, 358, 154, 687, 40, info.percent, accent);
  ctx.textAlign = 'right';
  ctx.textBaseline = 'middle';
  ctx.fillStyle = '#F4F7F7';
  ctx.font = '900 24px sans-serif';
  ctx.fillText(`${Number(data.xp || 0).toLocaleString()} / ${Number(info.nextLevelXp || 0).toLocaleString()}`, 1030, 174);

  ctx.textBaseline = 'alphabetic';
  ctx.textAlign = 'left';
  ctx.fillStyle = '#E6EBEC';
  ctx.font = '900 23px sans-serif';
  ctx.fillText('Server Score', 358, 228);
  ctx.textAlign = 'right';
  ctx.fillText(`Next Level Lv.${info.level + 1}`, 1045, 228);

  fillRound(ctx, 285, 246, 760, 112, 16, 'rgba(30,36,38,.28)');
  rankBadges(data, info, rank, accent).forEach((badge, index) => drawMiniBadge(ctx, 320 + index * 143, 263, 78, badge[0], badge[1], badge[2]));
  drawVariantLabel(ctx, 'CLASSIC', 1045, 400, accent);
}

function drawAuroraRank(ctx, width, height, p) {
  const { accent, avatar, displayName, username, guildName, rank, data, info } = p;
  drawAuroraBackground(ctx, width, height, accent);

  fillRound(ctx, 34, 32, 1032, 356, 28, 'rgba(9,14,20,.42)');
  strokeRound(ctx, 34, 32, 1032, 356, 28, 'rgba(255,255,255,.09)', 2);
  drawAvatarSquare(ctx, avatar, 68, 74, 168, accent, displayName, 34);

  ctx.textAlign = 'left';
  ctx.fillStyle = '#FFFFFF';
  ctx.font = '900 51px sans-serif';
  ctx.fillText(truncate(ctx, displayName, 480), 270, 92);
  ctx.fillStyle = '#C8D5DC';
  ctx.font = '800 26px sans-serif';
  ctx.fillText(`@${username}`, 270, 128);
  ctx.fillStyle = '#9EB0BA';
  ctx.font = '800 20px sans-serif';
  ctx.fillText(truncate(ctx, guildName, 420), 270, 158);

  fillRound(ctx, 850, 62, 170, 106, 24, rgba(accent, 0.18));
  strokeRound(ctx, 850, 62, 170, 106, 24, rgba(accent, 0.52), 2);
  ctx.textAlign = 'center';
  ctx.fillStyle = '#FFFFFF';
  ctx.font = '900 49px sans-serif';
  ctx.fillText(rank ? `#${rank}` : '#-', 935, 112);
  ctx.fillStyle = '#C7D1D8';
  ctx.font = '900 19px sans-serif';
  ctx.fillText(`LEVEL ${info.level}`, 935, 143);

  ctx.textAlign = 'left';
  ctx.fillStyle = '#F3F7F9';
  ctx.font = '900 25px sans-serif';
  ctx.fillText('SERVER SCORE', 270, 210);
  ctx.textAlign = 'right';
  ctx.fillText(`${Number(data.xp || 0).toLocaleString()} XP`, 1018, 210);
  drawProgress(ctx, 270, 228, 748, 42, info.percent, accent, 'rgba(255,255,255,.18)');
  ctx.textAlign = 'right';
  ctx.fillStyle = '#C8D5DC';
  ctx.font = '800 18px sans-serif';
  ctx.fillText(`${Number(data.xp || 0).toLocaleString()} / ${Number(info.nextLevelXp || 0).toLocaleString()}  |  Next Lv.${info.level + 1}`, 1018, 296);

  drawStatPill(ctx, 270, 316, 165, 'CHAT XP', compact(data.chatXp), '#79D7FF');
  drawStatPill(ctx, 451, 316, 165, 'VOICE XP', compact(data.voiceXp), '#7FE0B5');
  drawStatPill(ctx, 632, 316, 165, 'LEVEL', info.level, '#E9A2FF');
  drawStatPill(ctx, 813, 316, 205, 'SERVER RANK', rank ? `#${rank}` : '-', accent);
  drawVariantLabel(ctx, 'AURORA', 236, 382, accent, 'left');
}

function drawSplitRank(ctx, width, height, p) {
  const { accent, avatar, displayName, username, guildName, rank, data, info } = p;
  drawSplitBackground(ctx, width, height, accent);

  drawAvatarSquare(ctx, avatar, 60, 50, 180, accent, displayName, 26);
  ctx.textAlign = 'center';
  ctx.fillStyle = '#FFFFFF';
  ctx.font = '900 30px sans-serif';
  ctx.fillText(truncate(ctx, displayName, 230), 150, 274);
  ctx.fillStyle = '#C1C5CD';
  ctx.font = '800 20px sans-serif';
  ctx.fillText(`@${username}`, 150, 305);
  ctx.fillStyle = '#AEB4BF';
  ctx.font = '800 17px sans-serif';
  ctx.fillText(truncate(ctx, guildName, 235), 150, 338);
  drawVariantLabel(ctx, 'SPLIT', 150, 387, accent, 'center');

  ctx.textAlign = 'left';
  ctx.fillStyle = '#FFFFFF';
  ctx.font = '900 29px sans-serif';
  ctx.fillText('SERVER PROGRESSION', 344, 58);
  ctx.fillStyle = '#9EA4AF';
  ctx.font = '800 18px sans-serif';
  ctx.fillText('Chat and voice activity score', 344, 87);

  fillRound(ctx, 820, 42, 230, 96, 18, rgba(accent, 0.13));
  strokeRound(ctx, 820, 42, 230, 96, 18, rgba(accent, 0.46), 2);
  ctx.textAlign = 'center';
  ctx.fillStyle = '#FFFFFF';
  ctx.font = '900 46px sans-serif';
  ctx.fillText(rank ? `#${rank}` : '#-', 880, 93);
  ctx.font = '900 33px sans-serif';
  ctx.fillText(`Lv.${info.level}`, 990, 93);
  ctx.fillStyle = '#B9BEC7';
  ctx.font = '800 15px sans-serif';
  ctx.fillText('RANK', 880, 120);
  ctx.fillText('LEVEL', 990, 120);

  ctx.textAlign = 'left';
  ctx.fillStyle = '#FFFFFF';
  ctx.font = '900 25px sans-serif';
  ctx.fillText('Server Score', 344, 166);
  ctx.textAlign = 'right';
  ctx.fillText(`${Number(data.xp || 0).toLocaleString()} XP`, 1050, 166);
  drawProgress(ctx, 344, 184, 706, 44, info.percent, accent, '#343842');
  ctx.fillStyle = '#B5BBC4';
  ctx.font = '800 18px sans-serif';
  ctx.fillText(`Next Level ${Number(info.nextLevelXp || 0).toLocaleString()} XP`, 1050, 257);

  drawStatPill(ctx, 344, 294, 205, 'CHAT XP', compact(data.chatXp), '#79D7FF');
  drawStatPill(ctx, 566, 294, 205, 'VOICE XP', compact(data.voiceXp), '#7FE0B5');
  drawStatPill(ctx, 788, 294, 262, 'TOTAL XP', compact(data.xp), accent);
}

function drawGlassRank(ctx, width, height, p) {
  const { accent, avatar, displayName, username, guildName, rank, data, info } = p;
  drawGlassBackground(ctx, width, height, accent);

  fillRound(ctx, 38, 36, 1024, 346, 30, 'rgba(255,255,255,.045)');
  strokeRound(ctx, 38, 36, 1024, 346, 30, 'rgba(255,255,255,.10)', 2);
  fillRound(ctx, 62, 62, 226, 294, 25, 'rgba(12,15,19,.44)');
  drawAvatarSquare(ctx, avatar, 88, 83, 174, accent, displayName, 30);

  ctx.textAlign = 'center';
  ctx.fillStyle = '#FFFFFF';
  ctx.font = '900 29px sans-serif';
  ctx.fillText(truncate(ctx, displayName, 196), 175, 291);
  ctx.fillStyle = '#BCC7CE';
  ctx.font = '800 19px sans-serif';
  ctx.fillText(`@${username}`, 175, 322);
  drawVariantLabel(ctx, 'GLASS', 175, 348, accent, 'center');

  ctx.textAlign = 'left';
  ctx.fillStyle = '#FFFFFF';
  ctx.font = '900 48px sans-serif';
  ctx.fillText('LEVELING PROFILE', 326, 95);
  ctx.fillStyle = '#AFBBC2';
  ctx.font = '800 20px sans-serif';
  ctx.fillText(truncate(ctx, guildName, 450), 326, 126);

  ctx.textAlign = 'right';
  ctx.fillStyle = '#FFFFFF';
  ctx.font = '900 53px sans-serif';
  ctx.fillText(rank ? `#${rank}` : '#-', 1018, 92);
  ctx.fillStyle = '#C5CDD2';
  ctx.font = '900 20px sans-serif';
  ctx.fillText(`LEVEL ${info.level}`, 1018, 124);

  fillRound(ctx, 326, 157, 692, 104, 22, 'rgba(14,18,22,.42)');
  ctx.textAlign = 'left';
  ctx.fillStyle = '#EAF0F2';
  ctx.font = '900 23px sans-serif';
  ctx.fillText('SERVER SCORE', 348, 190);
  ctx.textAlign = 'right';
  ctx.fillText(`${Number(data.xp || 0).toLocaleString()} / ${Number(info.nextLevelXp || 0).toLocaleString()}`, 994, 190);
  drawProgress(ctx, 348, 209, 646, 34, info.percent, accent, 'rgba(255,255,255,.12)');

  drawStatPill(ctx, 326, 285, 210, 'CHAT', compact(data.chatXp), '#79D7FF');
  drawStatPill(ctx, 554, 285, 210, 'VOICE', compact(data.voiceXp), '#7FE0B5');
  drawStatPill(ctx, 782, 285, 236, 'NEXT LEVEL', `Lv.${info.level + 1}`, accent);
}

function drawEdgeRank(ctx, width, height, p) {
  const { accent, avatar, displayName, username, guildName, rank, data, info } = p;
  drawEdgeBackground(ctx, width, height, accent);

  drawAvatarSquare(ctx, avatar, 54, 64, 166, accent, displayName, 24);
  ctx.textAlign = 'left';
  ctx.fillStyle = '#FFFFFF';
  ctx.font = '900 52px sans-serif';
  ctx.fillText(truncate(ctx, displayName, 500), 254, 90);
  ctx.fillStyle = '#C1C5CD';
  ctx.font = '800 25px sans-serif';
  ctx.fillText(`@${username}`, 254, 126);
  ctx.fillStyle = '#949AA6';
  ctx.font = '800 18px sans-serif';
  ctx.fillText(truncate(ctx, guildName, 430), 254, 155);

  ctx.textAlign = 'right';
  ctx.fillStyle = accent;
  ctx.font = '900 21px sans-serif';
  ctx.fillText('SERVER RANK', 1044, 55);
  ctx.fillStyle = '#FFFFFF';
  ctx.font = '900 61px sans-serif';
  ctx.fillText(rank ? `#${rank}` : '#-', 1044, 111);
  ctx.fillStyle = '#C1C5CD';
  ctx.font = '900 22px sans-serif';
  ctx.fillText(`LEVEL ${info.level}`, 1044, 145);

  fillRound(ctx, 254, 190, 790, 88, 18, '#252831');
  ctx.textAlign = 'left';
  ctx.fillStyle = '#FFFFFF';
  ctx.font = '900 23px sans-serif';
  ctx.fillText('SERVER SCORE', 278, 221);
  ctx.textAlign = 'right';
  ctx.fillText(`${Number(data.xp || 0).toLocaleString()} XP`, 1020, 221);
  drawProgress(ctx, 278, 237, 742, 26, info.percent, accent, '#3A3E48');

  drawStatPill(ctx, 54, 309, 205, 'TOTAL XP', compact(data.xp), accent);
  drawStatPill(ctx, 276, 309, 205, 'CHAT XP', compact(data.chatXp), '#79D7FF');
  drawStatPill(ctx, 498, 309, 205, 'VOICE XP', compact(data.voiceXp), '#7FE0B5');
  drawStatPill(ctx, 720, 309, 324, 'NEXT LEVEL', `${Number(info.nextLevelXp || 0).toLocaleString()} XP`, accent);
  drawVariantLabel(ctx, 'EDGE', 1044, 404, accent);
}

function polishedText(value, fallback = '') {
  return String(value || fallback).replace(/[\u0000-\u001f\u007f]/g, ' ').replace(/\s+/g, ' ').trim().slice(0, 180) || fallback;
}

function drawPolishedRank(ctx, width, height, p) {
  const families = new Set((canvas().GlobalFonts?.families || []).map(item => item.family));
  const fontFamily = ['Inter', 'Segoe UI', 'Arial', 'DejaVu Sans', 'Liberation Sans', 'Noto Sans', 'Nimbus Sans']
    .find(name => families.has(name)) || 'sans-serif';
  const purple = '#C7B6FF';
  const muted = '#B1B3CB';
  const ink = '#F0EFF9';
  const fmt = n => Math.max(0, Number(n) || 0).toLocaleString('en-US');
  ctx.save();
  roundedRect(ctx, 0, 0, width, height, 30); ctx.clip();
  ctx.fillStyle = '#1C2030'; ctx.fillRect(0, 0, width, height);
  const cover = ctx.createLinearGradient(0, 0, width, 150);
  cover.addColorStop(0, '#303251'); cover.addColorStop(0.6, '#393054'); cover.addColorStop(1, '#5B3F78');
  ctx.fillStyle = cover; ctx.fillRect(0, 0, width, 150);
  ctx.strokeStyle = 'rgba(196,167,242,.15)'; ctx.lineWidth = 1.5;
  for (let x = -180; x < width + 200; x += 115) { ctx.beginPath(); ctx.moveTo(x, 150); ctx.lineTo(x + 220, 0); ctx.stroke(); }
  ctx.beginPath(); ctx.ellipse(770, 15, 265, 125, -0.4, 0, Math.PI * 2); ctx.stroke();
  ctx.beginPath(); ctx.ellipse(770, 15, 307, 153, -0.4, 0, Math.PI * 2); ctx.stroke();
  ctx.textBaseline = 'alphabetic'; ctx.textAlign = 'left'; ctx.fillStyle = purple; ctx.font = `700 25px "${fontFamily}"`;
  ctx.fillText('KIRIN RANK', 40, 49);
  ctx.fillStyle = '#DDD3F0'; ctx.font = `500 25px "${fontFamily}"`; ctx.textAlign = 'right';
  ctx.fillText(truncate(ctx, p.guildName, 480), width - 40, 49);
  ctx.textAlign = 'left';
  if (p.rewardName) {
    ctx.font = `600 23px "${fontFamily}"`;
    const label = truncate(ctx, `Tier · ${p.rewardName}`, 580);
    fillRound(ctx, 198, 107, Math.min(612, ctx.measureText(label).width + 30), 36, 12, '#28243D');
    ctx.fillStyle = purple; ctx.fillText(label, 213, 133);
  }

  fillRound(ctx, 33, 103, 146, 146, 39, '#1C2030');
  const rim = ctx.createLinearGradient(40, 110, 172, 242);
  rim.addColorStop(0, '#CFBBFF'); rim.addColorStop(.5, '#9D73D8'); rim.addColorStop(1, '#514266');
  fillRound(ctx, 40, 110, 132, 132, 33, rim);
  const avatarBase = ctx.createLinearGradient(45, 115, 167, 237);
  avatarBase.addColorStop(0, '#8D6AB8'); avatarBase.addColorStop(1, '#403B61');
  fillRound(ctx, 45, 115, 122, 122, 29, avatarBase);
  if (p.avatar) drawImageCover(ctx, p.avatar, 45, 115, 122, 122, 29);
  else {
    ctx.textAlign = 'center'; ctx.fillStyle = '#F6EFFF'; ctx.font = `700 46px "${fontFamily}"`;
    const initials = Array.from(p.displayName.split(/\s+/).map(word => Array.from(word)[0]).join('')).slice(0, 2).join('').toUpperCase() || 'K!';
    ctx.fillText(initials, 106, 194); ctx.textAlign = 'left';
  }
  ctx.fillStyle = ink; ctx.font = `700 44px "${fontFamily}"`; ctx.fillText(truncate(ctx, p.displayName, 620), 198, 193);
  ctx.fillStyle = muted; ctx.font = `400 28px "${fontFamily}"`; ctx.fillText(truncate(ctx, `@${p.username}`, 620), 200, 231);

  fillRound(ctx, 40, 269, 800, 126, 20, '#24293B');
  ctx.fillStyle = muted; ctx.font = `500 27px "${fontFamily}"`; ctx.fillText('LEVEL', 69, 308); ctx.fillText('RANK SERVER', 480, 308);
  ctx.strokeStyle = '#373B51'; ctx.beginPath(); ctx.moveTo(440, 290); ctx.lineTo(440, 373); ctx.stroke();
  ctx.fillStyle = purple; ctx.font = `700 65px "${fontFamily}"`; ctx.fillText(String(p.info.level), 68, 371);
  ctx.fillStyle = ink; ctx.fillText(p.rank ? `#${p.rank}` : '—', 478, 371);

  ctx.fillStyle = ink; ctx.font = `600 31px "${fontFamily}"`; ctx.fillText(`Menuju Level ${p.info.level + 1}`, 40, 441);
  fillRound(ctx, 752, 410, 88, 40, 8, '#39304F');
  ctx.fillStyle = purple; ctx.font = `600 28px "${fontFamily}"`; ctx.textAlign = 'center'; ctx.fillText(`${p.info.percent}%`, 796, 439); ctx.textAlign = 'left';
  fillRound(ctx, 40, 464, 800, 16, 8, '#3B3654');
  ctx.save(); roundedRect(ctx, 40, 464, 800, 16, 8); ctx.clip();
  const progress = ctx.createLinearGradient(40, 0, 840, 0); progress.addColorStop(0, '#9980E3'); progress.addColorStop(1, purple);
  ctx.fillStyle = progress; ctx.fillRect(40, 464, 800 * clamp(p.info.current / p.info.needed, 0, 1), 16); ctx.restore();
  ctx.fillStyle = muted; ctx.font = `400 29px "${fontFamily}"`;
  ctx.fillText(`${fmt(p.info.current)} / ${fmt(p.info.needed)} XP`, 40, 522);
  ctx.textAlign = 'right'; ctx.fillText(`${fmt(p.info.nextLevelXp - Number(p.data.xp || 0))} XP lagi`, 840, 522);
  ctx.textAlign = 'left'; ctx.strokeStyle = '#373B51'; ctx.beginPath(); ctx.moveTo(40, 553); ctx.lineTo(840, 553); ctx.stroke();
  ctx.fillStyle = muted; ctx.font = `400 28px "${fontFamily}"`; ctx.fillText('Jumlah terkumpul', 40, 604);
  ctx.fillStyle = ink; ctx.font = `600 32px "${fontFamily}"`; ctx.textAlign = 'right'; ctx.fillText(`${fmt(p.data.xp)} XP`, 840, 604);
  ctx.restore();
}

async function renderRankCard({ user, member, guildName, rank, data, info, rewardName = null }) {
  const { createCanvas } = canvas();
  const width = 880;
  const height = 636;
  const cv = createCanvas(width, height);
  const ctx = cv.getContext('2d');
  const displayName = polishedText(member?.displayName || user.globalName || user.username, user.username);
  const username = polishedText(user.username, 'user');
  const safeGuildName = polishedText(guildName, 'Discord Server');
  const avatarOptions = { extension: 'png', size: 256, forceStatic: true };
  const avatarUrl = member?.displayAvatarURL?.(avatarOptions) || user.displayAvatarURL(avatarOptions);
  const avatar = await loadRemoteImage(avatarUrl);
  drawPolishedRank(ctx, width, height, { avatar, displayName, username, guildName: safeGuildName, rank, data, info,
    rewardName: rewardName ? polishedText(rewardName) : null });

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
  const rowHeight = 76;
  const width = 820;
  const height = 230 + Math.max(1, visible.length) * rowHeight + 68;
  const cv = createCanvas(width, height);
  const ctx = cv.getContext('2d');
  const accent = '#7657E8';

  ctx.fillStyle = '#1B1C20';
  ctx.fillRect(0, 0, width, height);
  ctx.fillStyle = accent;
  ctx.fillRect(0, 0, 8, height);

  ctx.textAlign = 'left';
  ctx.fillStyle = '#F4F4F6';
  ctx.font = '900 37px sans-serif';
  ctx.fillText(truncate(ctx, safeCanvasText(guild.name, 'Discord Server'), 535), 36, 52);
  ctx.fillStyle = '#B9BBC3';
  ctx.font = '700 20px sans-serif';
  ctx.fillText('Server Score  |  All-time Rankings', 36, 88);

  const guildIcon = await loadRemoteImage(guild.iconURL({ extension: 'png', size: 256, forceStatic: true }));
  if (guildIcon) {
    fillRound(ctx, 702, 26, 84, 84, 12, '#2B2D33');
    drawImageCover(ctx, guildIcon, 702, 26, 84, 84, 12);
  } else {
    fillRound(ctx, 702, 26, 84, 84, 12, '#2B2D33');
    ctx.fillStyle = '#A9ACB6';
    ctx.textAlign = 'center';
    ctx.textBaseline = 'middle';
    ctx.font = '900 27px sans-serif';
    ctx.fillText(safeCanvasText(String(guild.name || 'G'), 'G').slice(0, 2).toUpperCase(), 744, 68);
    ctx.textBaseline = 'alphabetic';
  }

  const ownRankIndex = entries.findIndex(([id]) => id === requesterId);
  const ownData = ownRankIndex >= 0 ? entries[ownRankIndex][1] : null;
  ctx.textAlign = 'left';
  ctx.fillStyle = '#FFFFFF';
  ctx.font = '900 23px sans-serif';
  ctx.fillText('YOUR RANK', 36, 133);
  ctx.fillStyle = '#D7D8DE';
  ctx.font = '700 20px sans-serif';
  ctx.fillText(ownData
    ? `You are rank #${ownRankIndex + 1} on this server`
    : 'You do not have a server rank yet', 36, 161);
  ctx.fillStyle = '#E7E8EC';
  ctx.fillText(ownData
    ? `with a total of ${Number(ownData.xp || 0).toLocaleString()} Server Score`
    : 'Chat or join voice to start earning Server Score', 36, 188);

  fillRound(ctx, 30, 201, 760, 29, 7, '#25272D');
  ctx.fillStyle = '#9B9EA8';
  ctx.font = '700 13px sans-serif';
  ctx.fillText('SERVER RANKINGS', 44, 221);
  ctx.textAlign = 'right';
  ctx.fillText(`PAGE ${page + 1}/${totalPages}`, 776, 221);

  const profiles = await Promise.all(visible.map(async ([userId, data]) => {
    const profile = await resolveProfile(client, guild, userId);
    const name = profile.member?.displayName || profile.user?.globalName || profile.user?.username || `User ${String(userId).slice(-4)}`;
    const avatarUrl = profile.user?.displayAvatarURL({ extension: 'png', size: 128, forceStatic: true }) || null;
    const avatar = await loadRemoteImage(avatarUrl);
    return { userId, data, ...profile, name, avatar };
  }));

  profiles.forEach((profile, index) => {
    const absolute = start + index;
    const y = 244 + index * rowHeight;
    const rankColor = absolute === 0 ? '#F4D64E' : absolute === 1 ? '#D5D9E0' : absolute === 2 ? '#D89461' : '#F0F1F3';
    const isSelf = profile.userId === requesterId;

    fillRound(ctx, 30, y, 760, 65, 9, isSelf ? '#565963' : '#4A4D55');
    if (isSelf) strokeRound(ctx, 30, y, 760, 65, 9, accent, 2);

    fillRound(ctx, 37, y + 7, 51, 51, 8, '#34363C');
    if (profile.avatar) drawImageCover(ctx, profile.avatar, 37, y + 7, 51, 51, 8);

    ctx.textAlign = 'left';
    ctx.fillStyle = rankColor;
    ctx.font = '900 22px sans-serif';
    ctx.fillText(`#${absolute + 1}`, 103, y + 41);

    ctx.fillStyle = '#FFFFFF';
    ctx.font = '900 22px sans-serif';
    ctx.fillText(truncate(ctx, safeCanvasText(profile.name, profile.user?.username || 'User'), 350), 164, y + 41);

    const info = levelDetails(profile.data.xp);
    ctx.textAlign = 'right';
    ctx.fillStyle = '#D8DAE0';
    ctx.font = '800 18px sans-serif';
    ctx.fillText(`Lv.${info.level}`, 627, y + 40);
    ctx.fillStyle = '#FFFFFF';
    ctx.font = '900 21px sans-serif';
    ctx.fillText(Number(profile.data.xp || 0).toLocaleString(), 772, y + 40);
  });

  const footerY = 244 + Math.max(1, profiles.length) * rowHeight + 22;
  ctx.textAlign = 'left';
  ctx.fillStyle = '#8E919B';
  ctx.font = '700 13px sans-serif';
  ctx.fillText('KIRIN SERVER SCORE', 32, footerY + 18);
  ctx.textAlign = 'right';
  ctx.fillStyle = '#B9BBC3';
  ctx.fillText(`${entries.length} ranked members`, 790, footerY + 18);

  return cv.toBuffer('image/png');
}

module.exports = {
  renderRankCard,
  renderLeaderboardCard,
  rankVariantFor
};

