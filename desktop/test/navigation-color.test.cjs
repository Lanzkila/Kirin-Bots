'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const { createHueCycle, hueToRgb } = require('../ui/navigation-color.js');

test('hue conversion returns valid RGB channels across primary hues', () => {
  assert.deepEqual(hueToRgb(0), [238, 88, 88]);
  assert.deepEqual(hueToRgb(120), [88, 238, 88]);
  assert.deepEqual(hueToRgb(240), [88, 88, 238]);

  for (const channel of hueToRgb(312)) {
    assert.equal(Number.isInteger(channel), true);
    assert.equal(channel >= 0 && channel <= 255, true);
  }
});

test('hue conversion normalizes wrapped and invalid hue values', () => {
  assert.deepEqual(hueToRgb(360), hueToRgb(0));
  assert.deepEqual(hueToRgb(-120), hueToRgb(240));
  assert.deepEqual(hueToRgb(720 + 120), hueToRgb(120));
  assert.deepEqual(hueToRgb(Number.NaN), hueToRgb(265));
});

test('navigation hue cycle produces a distinct RGB color on each view change', () => {
  const cycle = createHueCycle(265, 47);
  assert.deepEqual(cycle.current(), hueToRgb(265));

  const colors = Array.from({ length: 8 }, () => cycle.next());
  assert.deepEqual(colors[0], hueToRgb(312));
  assert.equal(new Set(colors.map(color => color.join(','))).size, colors.length);
  assert.deepEqual(cycle.current(), colors.at(-1));
});

test('invalid cycle inputs fall back safely and returned RGB arrays are independent', () => {
  const cycle = createHueCycle(Number.NaN, 0);
  const first = cycle.current();
  first[0] = 0;
  assert.deepEqual(cycle.current(), hueToRgb(265));
  assert.deepEqual(cycle.next(), hueToRgb(312));
});
