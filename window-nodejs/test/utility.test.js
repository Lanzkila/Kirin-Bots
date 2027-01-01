'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const utility = require('../src/utility/utility');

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


test('scientific calculator supports constants, trigonometry, logarithms and statistics', () => {
  assert.ok(Math.abs(utility.evaluateExpression('sin(pi / 2)') - 1) < 1e-12);
  assert.equal(utility.evaluateExpression('cos(0)'), 1);
  assert.equal(utility.evaluateExpression('log(100)'), 2);
  assert.equal(utility.evaluateExpression('ln(e)'), 1);
  assert.equal(utility.evaluateExpression('factorial(5)'), 120);
  assert.equal(utility.evaluateExpression('min(8, 2, 5)'), 2);
  assert.equal(utility.evaluateExpression('max(8, 2, 5)'), 8);
  assert.equal(utility.evaluateExpression('deg(pi)'), 180);
  assert.equal(utility.evaluateExpression('2^3^2'), 512);
});

test('scientific calculator rejects invalid domains, bad arity and unknown names', () => {
  assert.throws(() => utility.evaluateExpression('sqrt(-1)'), /negatif/);
  assert.throws(() => utility.evaluateExpression('log(-2)'), /hasil|besar|domain|tidak dikenali/i);
  assert.throws(() => utility.evaluateExpression('factorial(2.5)'), /integer/);
  assert.throws(() => utility.evaluateExpression('unknown(2)'), /tidak dikenali/);
  assert.throws(() => utility.evaluateExpression('abs(1, 2)'), /argumen/);
});

test('expanded unit conversion supports volume, area and decimal/binary data sizes', () => {
  assert.equal(utility.convertUnit('volume', 1, 'l', 'ml'), 1000);
  assert.equal(utility.convertUnit('area', 1, 'ha', 'm2'), 10000);
  assert.equal(utility.convertUnit('data', 1, 'GiB', 'MiB'), 1024);
  assert.equal(utility.convertUnit('length', 1, 'nmi', 'm'), 1852);
  assert.throws(() => utility.convertUnit('data', 1, 'gb', 'MB'), /Unit tidak sepadan/);
});

test('percentage reverse mode and expanded dice / coin outcomes work', () => {
  assert.equal(utility.calculatePercentage('reverse', 20, 50), 250);
  assert.throws(() => utility.calculatePercentage('reverse', 0, 50), /Peratus sifar/);
  assert.match(utility.randomResult('dice', undefined, undefined, { sides: 20, count: 3 }), / = /);
  assert.equal(utility.randomResult('coin', undefined, undefined, { count: 3 }).split(' · ').length, 3);
  assert.throws(() => utility.randomResult('dice', undefined, undefined, { sides: 1 }), /2–1000/);
});

test('BMI exposes an adult healthy-weight reference range', () => {
  const range = utility.healthyWeightRange(175);
  assert.ok(range.minimum < range.maximum);
  assert.ok(range.minimum > 50 && range.maximum < 100);
});
