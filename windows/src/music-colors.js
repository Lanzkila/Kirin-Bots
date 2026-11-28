'use strict';

const DEFAULT_PLAYER_COLOR = '#5865F2';
const CANCELLED_QUEUE_COLOR = 0xED4245;

// Keep the original six colors first so existing RGB rotation order stays familiar.
// The remaining colors expand the player and queue accent palette to fourteen colors.
const RGB_COLORS = Object.freeze([
  0xFF5C8A, // Pink
  0xFFB347, // Orange
  0xF5E663, // Yellow
  0x59D98E, // Green
  0x45C8FF, // Cyan
  0xB16CFF, // Violet
  0xFF6B6B, // Red
  0xFF8A65, // Coral
  0xA3E635, // Lime
  0x2DD4BF, // Turquoise
  0x3B82F6, // Blue
  0x6366F1, // Indigo
  0x8B5CF6, // Purple
  0xE879F9  // Magenta
]);

function normalizeHexColor(value) {
  const raw = String(value || '').trim();
  if (!raw || /^default$/i.test(raw)) return DEFAULT_PLAYER_COLOR;
  const match = /^#?([0-9a-f]{6})$/i.exec(raw);
  if (!match) throw new Error('Gunakan HEX 6 digit, contoh #7C5CFF, atau `rgb` / `default` untuk warna RGB.');
  return `#${match[1].toUpperCase()}`;
}

function normalizedAccentIndex(index) {
  const value = Number.isFinite(Number(index)) ? Math.trunc(Number(index)) : 0;
  return ((value % RGB_COLORS.length) + RGB_COLORS.length) % RGB_COLORS.length;
}

function resolvePlayerColor(settings = {}, accentIndex = 0) {
  if (settings.playerColorMode === 'rgb') return RGB_COLORS[normalizedAccentIndex(accentIndex)];
  const hex = normalizeHexColor(settings.playerColor || DEFAULT_PLAYER_COLOR);
  return Number.parseInt(hex.slice(1), 16);
}

function resolveQueueColor(settings = {}, accentIndex = 0, cancelled = false) {
  return cancelled ? CANCELLED_QUEUE_COLOR : resolvePlayerColor(settings, accentIndex);
}

module.exports = {
  DEFAULT_PLAYER_COLOR,
  CANCELLED_QUEUE_COLOR,
  RGB_COLORS,
  normalizeHexColor,
  resolvePlayerColor,
  resolveQueueColor
};
