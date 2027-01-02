'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const { MessageFlags } = require('discord.js');
const { queuePayload, queueTrackToken } = require('../src/music/panel');

function collectNodes(value, output = []) {
  if (Array.isArray(value)) {
    for (const item of value) collectNodes(item, output);
    return output;
  }
  if (!value || typeof value !== 'object') return output;
  output.push(value);
  for (const child of Object.values(value)) {
    if (child && typeof child === 'object') collectNodes(child, output);
  }
  return output;
}

function collectText(payload) {
  return collectNodes(payload.components)
    .filter(node => typeof node.content === 'string')
    .map(node => node.content)
    .join('\n');
}

function collectButtons(payload) {
  return collectNodes(payload.components)
    .filter(node => node.type === 2 && typeof node.custom_id === 'string');
}

function track(index, overrides = {}) {
  return {
    title: 'Track ' + index,
    author: 'Artist ' + index,
    url: 'https://example.com/track/' + index,
    duration: 90 + index,
    requester: '12345678901234567',
    ...overrides
  };
}

test('queue panel renders the current track, next tracks and safe V2 payload', () => {
  const payload = queuePayload({
    current: track(0, { title: 'Current Song', duration: 210, thumbnail: 'https://example.com/cover.jpg' }),
    queue: [track(1, { duration: 60 }), track(2, { duration: 100 }), track(3, { duration: 0 })],
    history: [{ title: 'Previous Song' }]
  }, { color: 0x7C5CFF, historyCount: 4 });

  const content = collectText(payload);
  assert.equal(payload.flags, MessageFlags.IsComponentsV2);
  assert.deepEqual(payload.allowedMentions, { parse: [] });
  assert.match(content, /KIRIN MUSIC/);
  assert.match(content, /SEDANG DIMAINKAN/);
  assert.match(content, /Current Song/);
  assert.match(content, /Track 1/);
  assert.ok(content.includes('2:40 + 1 tidak diketahui'));
  assert.match(content, /Diminta oleh <@12345678901234567>/);
  assert.match(content, /4 dalam history/);
});

test('long queue titles are clamped with an ellipsis and expose a private full-title action', () => {
  const fullTitle = 'A'.repeat(180);
  const queuedTrack = track(1, { title: fullTitle });
  const payload = queuePayload({
    current: null,
    queue: [queuedTrack],
    history: []
  });

  const content = collectText(payload);
  const titleButton = collectButtons(payload).find(button =>
    button.custom_id.startsWith('music_queue_title:')
  );

  assert.ok(titleButton, 'long title should have a compact reveal button');
  assert.equal(titleButton.label, '…');
  assert.equal(titleButton.custom_id, 'music_queue_title:' + queueTrackToken(queuedTrack, 0));
  assert.ok(content.includes('A'.repeat(55) + '…'));
  assert.ok(!content.includes('A'.repeat(57)));
  assert.ok(!content.includes(fullTitle));
});

test('short queue titles do not add unnecessary full-title buttons', () => {
  const payload = queuePayload({
    current: null,
    queue: [track(1, { title: 'Short video title' })],
    history: []
  });

  assert.equal(
    collectButtons(payload).filter(button => button.custom_id.startsWith('music_queue_title:')).length,
    0
  );
});

test('queue pagination clamps to the last page and exposes refresh controls', () => {
  const payload = queuePayload({
    current: null,
    queue: Array.from({ length: 12 }, (_, index) => track(index + 1)),
    history: []
  }, { page: 999, pageSize: 10 });

  const content = collectText(payload);
  const buttons = collectButtons(payload);
  assert.match(content, /11–12 daripada 12 lagu/);
  assert.ok(content.includes('Halaman 2/2'));
  assert.match(content, /Track 11/);
  assert.match(content, /Track 12/);
  assert.equal(buttons.length, 3);
  assert.equal(buttons[0].custom_id, 'music_queue_page:0');
  assert.equal(Boolean(buttons[0].disabled), false);
  assert.equal(buttons[1].custom_id, 'music_queue_refresh:1');
  assert.equal(Boolean(buttons[1].disabled), false);
  assert.equal(buttons[2].custom_id, 'music_queue_page:2');
  assert.equal(buttons[2].disabled, true);
});

test('queue panel escapes markdown and rejects unsafe track links', () => {
  const payload = queuePayload({
    current: null,
    queue: [track(1, {
      title: '**spoof** [title]',
      url: 'javascript:alert(1)',
      author: '*artist*',
      requester: 'not-a-discord-id'
    })]
  });

  const content = collectText(payload);
  assert.doesNotMatch(content, /javascript:/i);
  assert.match(content, /spoof/);
  assert.match(content, /artist/);
  assert.match(content, /Diminta oleh Tidak diketahui/);
  assert.doesNotMatch(content, /<@not-a-discord-id>/);
});

test('empty queue renders a clear state and disables unavailable navigation', () => {
  const payload = queuePayload({ current: null, queue: [], history: [] });
  const content = collectText(payload);
  const buttons = collectButtons(payload);

  assert.match(content, /Queue kosong/);
  assert.match(content, /0 daripada 0 lagu/);
  assert.equal(buttons.length, 3);
  assert.equal(buttons[0].disabled, true);
  assert.equal(Boolean(buttons[1].disabled), false);
  assert.equal(buttons[2].disabled, true);
});
