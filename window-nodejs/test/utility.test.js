'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const utility = require('../src/utility');

test('calculator evaluates arithmetic, precedence, functions and exponentiation', () => {
  assert.equal(utility.evaluateExpression('(250 + 150) * 3'), 1200);
  assert.equal(utility.evaluateExpression('2 + 3 * 4'), 14);
  assert.equal(utility.evaluateExpression('sqrt(81) + abs(-2)'), 11);
  assert.equal(utility.evaluateExpression('-2^2'), -4);
});

test('calculator rejects unsafe syntax and division by zero', () => {
  assert.throws(() => utility.evaluateExpression('process.exit()'), /Fungsi|aksara|tidak disokong/);
  assert.throws(() => utility.evaluateExpression('1 / 0'), /sifar/);
  assert.throws(() => utility.evaluateExpression('1 +'), /lengkap/);
});

test('unit conversion handles length, mass and temperature', () => {
  assert.equal(utility.convertUnit('length', 2, 'km', 'm'), 2000);
  assert.equal(utility.convertUnit('mass', 1, 'kg', 'g'), 1000);
  assert.equal(utility.convertUnit('temperature', 0, 'c', 'f'), 32);
  assert.throws(() => utility.convertUnit('length', 1, 'kg', 'm'), /Unit tidak sepadan/);
});

test('percentage and BMI calculations validate values', () => {
  assert.equal(utility.calculatePercentage('of', 15, 80), 12);
  assert.equal(utility.calculatePercentage('increase', 10, 200), 220);
  assert.equal(utility.calculateBmi(70, 175).category, 'Julat normal');
  assert.throws(() => utility.calculateBmi(0, 175), /Berat/);
});

test('time conversion validates IANA zone and explicit datetime offsets', () => {
  assert.ok(utility.convertTime('Asia/Kuala_Lumpur').formatted.length > 10);
  assert.throws(() => utility.convertTime('Not/AZone'), /tidak dikenali/);
  assert.throws(() => utility.convertTime('UTC', '2026-12-25T18:30:00'), /UTC offset/);
});

test('currency rate client validates and caches API results', async () => {
  let requests = 0;
  const client = utility.createCurrencyRateClient({
    now: () => 1000,
    fetchImpl: async () => {
      requests += 1;
      return { ok: true, json: async () => ({ base: 'USD', quote: 'MYR', rate: 4.25, date: '2026-12-24' }) };
    }
  });
  const first = await client.getRate('usd', 'myr');
  const second = await client.getRate('USD', 'MYR');
  assert.equal(first.rate, 4.25);
  assert.equal(second.date, '2026-12-24');
  assert.equal(requests, 1);
  assert.equal(client.cacheSize, 1);
  assert.equal((await client.getRate('MYR', 'MYR')).rate, 1);
  await assert.rejects(() => client.getRate('US$', 'MYR'), /ISO 4217/);
});
