'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

const indexSource = fs.readFileSync(
  path.join(__dirname, '..', 'src', 'index.js'),
  'utf8'
);

function blockBetween(source, start, end) {
  const startIndex = source.indexOf(start);
  assert.notEqual(startIndex, -1, 'Missing source block: ' + start);
  const endIndex = source.indexOf(end, startIndex + start.length);
  assert.notEqual(endIndex, -1, 'Missing source boundary: ' + end);
  return source.slice(startIndex, endIndex);
}

test('prefix ~yt routes YouTube links to the native Discord preview player', () => {
  const block = blockBetween(
    indexSource,
    "if (name === 'youtube') {",
    "if (name === 'video') {"
  );

  assert.ok(block.includes('youtube.sendPlayerToChannel(message.channel, link)'));
  assert.ok(block.includes('youtube.formatPlayerResult(result)'));
  assert.ok(!block.includes('youtube.sendToChannel('));
});

test('slash /yt routes YouTube links to the native Discord preview player', () => {
  const block = blockBetween(
    indexSource,
    "if (name === 'yt') {",
    "if (name === 'video') {"
  );

  assert.ok(block.includes('youtube.sendPlayerToChannel('));
  assert.ok(block.includes('youtube.formatPlayerResult(result)'));
  assert.ok(!block.includes('youtube.sendToChannel('));
});

test('prefix and slash /video remain on the generic video module', () => {
  const prefixBlock = blockBetween(
    indexSource,
    "if (name === 'video') {",
    "if (name === 'history') {"
  );
  const slashBlock = blockBetween(
    indexSource,
    "if (name === 'video') {",
    "if (name === 'lyrics') {"
  );

  assert.ok(prefixBlock.includes('video.fromLink('));
  assert.ok(slashBlock.includes('video.fromLink('));
  assert.ok(!prefixBlock.includes('youtube.'));
  assert.ok(!slashBlock.includes('youtube.'));
});
