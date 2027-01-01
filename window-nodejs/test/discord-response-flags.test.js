'use strict';

const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const assert = require('node:assert/strict');

test('Discord interaction responses use MessageFlags instead of deprecated ephemeral options', () => {
  for (const file of ['features/advanced.js', 'index.js']) {
    const source = fs.readFileSync(path.join(__dirname, '..', 'src', file), 'utf8');
    assert.doesNotMatch(source, /\bephemeral\s*:/, `${file} still uses deprecated ephemeral response options`);
  }
});
