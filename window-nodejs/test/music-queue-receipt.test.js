'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const { MessageFlags, ActionRowBuilder, ButtonBuilder, ButtonStyle } = require('discord.js');
const { queueReceiptPayload } = require('../src/music/panel');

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

function requestControls(cancelled = false) {
  return [new ActionRowBuilder().addComponents(
    new ButtonBuilder()
      .setCustomId('music_req_cancel_request123_12345678901234567')
      .setLabel('Batal')
      .setStyle(ButtonStyle.Secondary)
      .setDisabled(cancelled),
    new ButtonBuilder()
      .setCustomId('music_req_delete_request123_12345678901234567')
      .setLabel('Padam')
      .setStyle(ButtonStyle.Danger)
  )];
}

const baseTrack = {
  title: 'Song Title',
  author: 'Artist Name',
  url: 'https://example.com/song',
  thumbnail: 'https://example.com/cover.jpg',
  duration: 225,
  source: 'YouTube',
  requester: '12345678901234567'
};

test('Add to Queue card shows title, artist, duration, position, requester and controls', () => {
  const payload = queueReceiptPayload(baseTrack, {
    status: 'queued',
    position: 4,
    color: 0x7C5CFF,
    controls: requestControls()
  });
  const content = collectText(payload);
  const buttons = collectButtons(payload);

  assert.equal(payload.flags, MessageFlags.IsComponentsV2);
  assert.deepEqual(payload.allowedMentions, { parse: [] });
  assert.match(content, /Added to Queue/);
  assert.match(content, /Song Title/);
  assert.match(content, /Artist Name/);
  assert.match(content, /3:45/);
  assert.ok(content.includes('#04'));
  assert.ok(content.includes('<@12345678901234567>'));
  assert.equal(buttons.length, 2);
  assert.equal(buttons[0].custom_id, 'music_req_cancel_request123_12345678901234567');
  assert.equal(buttons[1].custom_id, 'music_req_delete_request123_12345678901234567');
});

test('Now Playing receipt uses the premium layout and preserves request controls', () => {
  const payload = queueReceiptPayload(baseTrack, {
    status: 'playing',
    controls: requestControls()
  });
  const content = collectText(payload);
  const buttons = collectButtons(payload);

  assert.equal(payload.flags, MessageFlags.IsComponentsV2);
  assert.deepEqual(payload.allowedMentions, { parse: [] });
  assert.match(content, /KIRIN MUSIC/);
  assert.match(content, /NOW PLAYING/);
  assert.match(content, /PLAYING/);
  assert.match(content, /Song Title/);
  assert.match(content, /Artist Name/);
  assert.match(content, /3:45/);
  assert.match(content, /YouTube/);
  assert.match(content, /Buka lagu asal/);
  assert.match(content, /REQUESTED BY/);
  assert.ok(content.includes('<@12345678901234567>'));
  assert.match(content, /KIRIN MUSIC PLAYER/);
  assert.equal(buttons.length, 2);
});

test('playing and cancelled states replace queue position without changing request metadata', () => {
  const playing = collectText(queueReceiptPayload(baseTrack, { status: 'playing' }));
  assert.match(playing, /Sedang Dimainkan/);
  assert.doesNotMatch(playing, /#04/);

  const cancelledPayload = queueReceiptPayload(baseTrack, {
    status: 'cancelled',
    controls: requestControls(true),
    color: 0xED4245
  });
  const cancelled = collectText(cancelledPayload);
  const buttons = collectButtons(cancelledPayload);
  assert.match(cancelled, /Request Dibatalkan/);
  assert.ok(cancelled.includes('Dibatalkan'));
  assert.equal(buttons.length, 2);
  assert.equal(Boolean(buttons[0].disabled), true);
});

test('playlist receipt shows the playlist count and first track without request controls', () => {
  const payload = queueReceiptPayload(baseTrack, {
    playlist: {
      title: 'My Playlist',
      url: 'https://example.com/playlist',
      thumbnail: 'https://example.com/playlist.jpg',
      count: 18
    },
    controls: requestControls()
  });
  const content = collectText(payload);
  assert.match(content, /Playlist Added to Queue/);
  assert.ok(content.includes('My Playlist'));
  assert.ok(content.includes('18 lagu'));
  assert.ok(content.includes('Bermula dengan: Song Title'));
  assert.equal(collectButtons(payload).length, 0);
});

test('receipt rejects unsafe links and keeps untrusted requester IDs as plain text', () => {
  const payload = queueReceiptPayload({
    ...baseTrack,
    title: '**unsafe** title',
    url: 'javascript:alert(1)',
    thumbnail: 'javascript:alert(2)',
    requester: 'not-a-discord-id'
  }, { position: 1 });
  const content = collectText(payload);
  assert.doesNotMatch(content, /javascript:/i);
  assert.ok(content.includes('unsafe'));
  assert.ok(content.includes('Tidak diketahui'));
  assert.doesNotMatch(content, /<@not-a-discord-id>/);
});
