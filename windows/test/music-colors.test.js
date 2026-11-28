'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const {
  DEFAULT_PLAYER_COLOR,
  CANCELLED_QUEUE_COLOR,
  RGB_COLORS,
  normalizeHexColor,
  resolvePlayerColor,
  resolveQueueColor
} = require('../src/music-colors');

test('keeps the original six RGB colors and adds eight more unique colors', () => {
  assert.deepEqual(RGB_COLORS.slice(0, 6), [
    0xFF5C8A, 0xFFB347, 0xF5E663, 0x59D98E, 0x45C8FF, 0xB16CFF
  ]);
  assert.equal(RGB_COLORS.length, 14);
  assert.equal(new Set(RGB_COLORS).size, RGB_COLORS.length);
  assert.ok(RGB_COLORS.every(color => Number.isInteger(color) && color >= 0 && color <= 0xFFFFFF));
});

test('RGB player and queue use the same active palette color and wrap safely', () => {
  const settings = { playerColorMode: 'rgb', playerColor: DEFAULT_PLAYER_COLOR };

  for (let index = 0; index < RGB_COLORS.length; index++) {
    assert.equal(resolvePlayerColor(settings, index), RGB_COLORS[index]);
    assert.equal(resolveQueueColor(settings, index), RGB_COLORS[index]);
  }

  assert.equal(resolvePlayerColor(settings, RGB_COLORS.length), RGB_COLORS[0]);
  assert.equal(resolveQueueColor(settings, -1), RGB_COLORS.at(-1));
});

test('custom HEX player skin is shared by the queue', () => {
  const settings = { playerColorMode: 'static', playerColor: '#12aBcD' };

  assert.equal(normalizeHexColor('#12aBcD'), '#12ABCD');
  assert.equal(resolvePlayerColor(settings), 0x12ABCD);
  assert.equal(resolveQueueColor(settings), 0x12ABCD);
});

test('request cancellation keeps its dedicated red status color', () => {
  assert.equal(resolveQueueColor({ playerColorMode: 'rgb' }, 3, true), CANCELLED_QUEUE_COLOR);
  assert.equal(resolveQueueColor({ playerColorMode: 'static', playerColor: '#123456' }, 3, true), CANCELLED_QUEUE_COLOR);
});

test('invalid HEX values are rejected and default remains the original blue', () => {
  assert.equal(normalizeHexColor('default'), DEFAULT_PLAYER_COLOR);
  assert.throws(() => normalizeHexColor('#123'), /HEX 6 digit/);
});
