'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const { formatRelativeTime } = require('../ui/notification-time.js');

const NOW = Date.UTC(2026, 11, 22, 0, 0, 0);
const SECOND = 1000;

test('formats seconds with the compact lowercase suffix', () => {
  assert.equal(formatRelativeTime(NOW - SECOND, NOW), '1s ago');
  assert.equal(formatRelativeTime(NOW - 59 * SECOND, NOW), '59s ago');
});

test('formats minutes and hours with capitalized relative units', () => {
  assert.equal(formatRelativeTime(NOW - 60 * SECOND, NOW), '1 Minute Ago');
  assert.equal(formatRelativeTime(NOW - 2 * 60 * SECOND, NOW), '2 Minutes Ago');
  assert.equal(formatRelativeTime(NOW - 60 * 60 * SECOND, NOW), '1 Hour Ago');
  assert.equal(formatRelativeTime(NOW - 3 * 60 * 60 * SECOND, NOW), '3 Hours Ago');
});

test('formats days, weeks, months and years', () => {
  assert.equal(formatRelativeTime(NOW - 24 * 60 * 60 * SECOND, NOW), '1 Day Ago');
  assert.equal(formatRelativeTime(NOW - 7 * 24 * 60 * 60 * SECOND, NOW), '1 Week Ago');
  assert.equal(formatRelativeTime(NOW - 30 * 24 * 60 * 60 * SECOND, NOW), '1 Month Ago');
  assert.equal(formatRelativeTime(NOW - 365 * 24 * 60 * 60 * SECOND, NOW), '1 Year Ago');
});

test('handles future and invalid timestamps safely', () => {
  assert.equal(formatRelativeTime(NOW + SECOND, NOW), '1s ago');
  assert.equal(formatRelativeTime(Number.NaN, NOW), 'Time unavailable');
  assert.equal(formatRelativeTime(NOW, 0), 'Time unavailable');
});
