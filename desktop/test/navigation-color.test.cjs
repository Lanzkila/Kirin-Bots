'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const { createRandomColorPicker, hueToRgb } = require('../ui/navigation-color.js');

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

test('random color picker chooses one static RGB color for each navigation change', () => {
  const values = [0.5, 0.75, 0.1];
  let index = 0;
  const picker = createRandomColorPicker(() => values[index++], 265);

  assert.deepEqual(picker.current(), hueToRgb(265));
  assert.deepEqual(picker.next(), hueToRgb(180));
  assert.deepEqual(picker.current(), hueToRgb(180));
  assert.deepEqual(picker.next(), hueToRgb(270));
  assert.deepEqual(picker.next(), hueToRgb(36));
  assert.equal(index, 3);
});

test('random color picker avoids an almost identical color and uses bounded fallback', () => {
  const repeatedHue = 265 / 360;
  const picker = createRandomColorPicker(() => repeatedHue, 265);
  const first = picker.current();
  const next = picker.next();

  assert.notDeepEqual(next, first);
  assert.deepEqual(picker.current(), next);
});

test('random color picker safely handles invalid random sources and returns independent arrays', () => {
  const picker = createRandomColorPicker(() => Number.NaN, 265);
  const first = picker.current();
  first[0] = 0;
  assert.deepEqual(picker.current(), hueToRgb(265));
  assert.notDeepEqual(picker.next(), hueToRgb(265));

  const throwingPicker = createRandomColorPicker(() => { throw new Error('random source failed'); }, 265);
  assert.notDeepEqual(throwingPicker.next(), hueToRgb(265));
});
