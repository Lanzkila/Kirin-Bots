const test = require('node:test');
const assert = require('node:assert/strict');
const { isPlaylistUrl, playlistTracksFromMetadata } = require('../src/music-playlist');

test('detects YouTube and YouTube Music playlist URLs', () => {
  assert.equal(isPlaylistUrl('https://music.youtube.com/playlist?list=PLabc123'), true);
  assert.equal(isPlaylistUrl('https://www.youtube.com/playlist?list=OLAK5uy_test'), true);
  assert.equal(isPlaylistUrl('https://www.youtube.com/watch?v=video123&list=PLabc123'), true);
});

test('does not classify single videos, unrelated hosts, or generated Mix streams as playlists', () => {
  assert.equal(isPlaylistUrl('https://music.youtube.com/watch?v=video123'), false);
  assert.equal(isPlaylistUrl('https://example.com/playlist?list=PLabc123'), false);
  assert.equal(isPlaylistUrl('https://music.youtube.com/playlist?list=RDCLAK5uy_test'), false);
  assert.equal(isPlaylistUrl('not a url'), false);
});

test('preserves playlist order and intentional duplicate entries', () => {
  const tracks = playlistTracksFromMetadata({
    entries: [
      { id: 'video_A123', title: 'First Song', artist: 'Artist A', duration: 125, album: 'Album A' },
      { id: 'video_B456', title: 'Second Song', uploader: 'Artist B', duration: 90 },
      { id: 'video_A123', title: 'First Song', artist: 'Artist A', duration: 125 }
    ]
  }, 'user-1');

  assert.deepEqual(tracks.map(track => track.title), ['First Song', 'Second Song', 'First Song']);
  assert.deepEqual(tracks.map(track => track.url), [
    'https://www.youtube.com/watch?v=video_A123',
    'https://www.youtube.com/watch?v=video_B456',
    'https://www.youtube.com/watch?v=video_A123'
  ]);
  assert.equal(tracks[0].requester, 'user-1');
  assert.equal(tracks[0].source, 'YouTube Playlist');
  assert.equal(tracks[0].album, 'Album A');
});

test('skips unavailable or malformed playlist entries without reordering valid tracks', () => {
  const tracks = playlistTracksFromMetadata({
    entries: [
      { id: 'video_111', title: 'One Song' },
      { id: 'deleted_222', title: 'Deleted video' },
      { id: 'private_333', title: 'Private video' },
      { title: 'Missing video ID', webpage_url: 'https://example.com/watch?v=nope' },
      null,
      { id: 'video_444', title: 'Four Song', availability: 'private' },
      { id: 'video_555', title: 'Five Song' }
    ]
  }, 'user-2');

  assert.deepEqual(tracks.map(track => track.title), ['One Song', 'Five Song']);
});

test('handles playlist metadata with no entries as an empty result', () => {
  assert.deepEqual(playlistTracksFromMetadata({ title: 'Empty Playlist' }, 'user-3'), []);
});
