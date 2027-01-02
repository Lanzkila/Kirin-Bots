'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const { MessageFlags } = require('discord.js');
const {
  playlistLibraryPayload,
  playlistDetailsPayload,
  playlistDeleteConfirmPayload
} = require('../src/music/panel');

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

function playlist(name, count) {
  return {
    name,
    tracks: Array.from({ length: count }, (_, index) => ({
      title: 'Track ' + (index + 1),
      author: 'Artist ' + (index + 1),
      url: 'https://example.com/track/' + (index + 1),
      thumbnail: index === 0 ? 'https://example.com/cover.jpg' : null,
      duration: 180 + index
    }))
  };
}

test('playlist library renders cards, metadata, artwork and owner actions', () => {
  const payload = playlistLibraryPayload([
    { ...playlist('My Playlist', 18), openId: 'music_playlist:open:aaaaaaaaaaaaaaaa', loadId: 'music_playlist:load:aaaaaaaaaaaaaaaa' },
    { ...playlist('Favourite Mix', 12), openId: 'music_playlist:open:bbbbbbbbbbbbbbbb', loadId: 'music_playlist:load:bbbbbbbbbbbbbbbb' }
  ], {
    totalPlaylists: 2,
    totalTracks: 30,
    previousId: 'music_playlist:page:cccccccccccccccc:0',
    nextId: 'music_playlist:page:cccccccccccccccc:0',
    createId: 'music_playlist:create:cccccccccccccccc'
  });
  const content = collectText(payload);
  const buttons = collectButtons(payload);

  assert.equal(payload.flags, MessageFlags.IsComponentsV2);
  assert.deepEqual(payload.allowedMentions, { parse: [] });
  assert.match(content, /Playlist Library/);
  assert.match(content, /2 Playlist/);
  assert.match(content, /30 lagu tersimpan/);
  assert.match(content, /My Playlist/);
  assert.match(content, /18 lagu/);
  assert.match(content, /Favourite Mix/);
  assert.ok(buttons.some(button => button.custom_id === 'music_playlist:open:aaaaaaaaaaaaaaaa'));
  assert.ok(buttons.some(button => button.custom_id === 'music_playlist:load:bbbbbbbbbbbbbbbb'));
  assert.ok(buttons.some(button => button.custom_id === 'music_playlist:create:cccccccccccccccc'));
});

test('playlist library stays within Discord container and action-row limits at four entries', () => {
  const entries = Array.from({ length: 4 }, (_, index) => ({
    name: 'Playlist ' + index,
    tracks: playlist('Playlist ' + index, 2).tracks,
    openId: 'music_playlist:open:' + String(index).padStart(16, 'a'),
    loadId: 'music_playlist:load:' + String(index).padStart(16, 'b')
  }));
  const payload = playlistLibraryPayload(entries, {
    totalPlaylists: 4,
    totalTracks: 8,
    previousId: 'music_playlist:page:cccccccccccccccc:0',
    nextId: 'music_playlist:page:cccccccccccccccc:0',
    createId: 'music_playlist:create:cccccccccccccccc'
  });
  const container = payload.components[0];
  const rows = collectNodes(container.components).filter(node => node.type === 1);
  assert.ok(container.components.length <= 10);
  assert.equal(rows.length, 5);
});
test('playlist library shows an empty state and disables unavailable navigation', () => {
  const payload = playlistLibraryPayload([], {
    page: 9,
    totalPlaylists: 0,
    totalTracks: 0,
    previousId: 'music_playlist:page:aaaaaaaaaaaaaaaa:0',
    nextId: 'music_playlist:page:aaaaaaaaaaaaaaaa:0',
    createId: 'music_playlist:create:aaaaaaaaaaaaaaaa'
  });
  const content = collectText(payload);
  const buttons = collectButtons(payload);

  assert.match(content, /Koleksi masih kosong/);
  assert.match(content, /0 Playlists/);
  assert.match(content, /Page 1\/1/);
  assert.equal(buttons.length, 3);
  assert.equal(buttons[0].disabled, true);
  assert.equal(buttons[2].disabled, true);
});

test('playlist details shows paginated tracks and management actions', () => {
  const payload = playlistDetailsPayload(playlist('My Playlist', 12), {
    page: 1,
    playId: 'music_playlist:play:aaaaaaaaaaaaaaaa',
    queueId: 'music_playlist:queue:aaaaaaaaaaaaaaaa',
    renameId: 'music_playlist:rename:aaaaaaaaaaaaaaaa',
    deleteId: 'music_playlist:delete:aaaaaaaaaaaaaaaa',
    previousId: 'music_playlist:page:aaaaaaaaaaaaaaaa:0',
    backId: 'music_playlist:back:aaaaaaaaaaaaaaaa',
    nextId: 'music_playlist:page:aaaaaaaaaaaaaaaa:2'
  });
  const content = collectText(payload);
  const buttons = collectButtons(payload);

  assert.equal(payload.flags, MessageFlags.IsComponentsV2);
  assert.match(content, /Playlist Details/);
  assert.match(content, /My Playlist/);
  assert.match(content, /Track List/);
  assert.match(content, /Track 6/);
  assert.match(content, /Track 10/);
  assert.match(content, /Showing 6–10 of 12 tracks/);
  for (const action of ['play', 'queue', 'rename', 'delete', 'back']) {
    assert.ok(buttons.some(button => button.custom_id.startsWith('music_playlist:' + action + ':')));
  }
  assert.equal(buttons.length, 7);
});

test('playlist deletion confirmation requires an explicit confirmation action', () => {
  const payload = playlistDeleteConfirmPayload('My Playlist', {
    confirmId: 'music_playlist:confirm-delete:aaaaaaaaaaaaaaaa',
    cancelId: 'music_playlist:cancel-delete:aaaaaaaaaaaaaaaa'
  });
  const content = collectText(payload);
  const buttons = collectButtons(payload);

  assert.equal(payload.flags, MessageFlags.IsComponentsV2);
  assert.match(content, /Delete Playlist/);
  assert.match(content, /My Playlist/);
  assert.equal(buttons.length, 2);
  assert.ok(buttons.some(button => button.custom_id.includes('confirm-delete')));
  assert.ok(buttons.some(button => button.custom_id.includes('cancel-delete')));
});
