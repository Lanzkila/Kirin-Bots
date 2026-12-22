'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const { EventEmitter } = require('node:events');
const {
  parseYouTubeUrl,
  checkEmbeddability,
  selectProgressiveMp4,
  inspectPlayback
} = require('../src/experiments/youtube-playback-experiment');

const ID = 'dQw4w9WgXcQ';
const WATCH = 'https://www.youtube.com/watch?v=' + ID;

function response(status, payload = {}) {
  return {
    status,
    ok: status >= 200 && status < 300,
    async json() { return payload; }
  };
}

function fakeSpawn(payload, options = {}) {
  return () => {
    const child = new EventEmitter();
    child.stdout = new EventEmitter();
    child.stderr = new EventEmitter();
    child.kill = () => {};
    process.nextTick(() => {
      if (payload != null) child.stdout.emit('data', Buffer.from(JSON.stringify(payload)));
      if (options.stderr) child.stderr.emit('data', Buffer.from(options.stderr));
      child.emit('close', options.code || 0);
    });
    return child;
  };
}

test('menerima URL watch, youtu.be, live, shorts dan embed', () => {
  const inputs = [
    WATCH,
    'https://youtu.be/' + ID + '?si=abc',
    'https://www.youtube.com/live/' + ID,
    'https://www.youtube.com/shorts/' + ID,
    'https://www.youtube.com/embed/' + ID
  ];
  for (const input of inputs) {
    assert.deepEqual(parseYouTubeUrl(input), {
      videoId: ID,
      canonicalUrl: WATCH
    });
  }
});

test('menolak host luar dan ID video tidak sah', () => {
  assert.throws(() => parseYouTubeUrl('https://example.com/watch?v=' + ID), /hanya menerima pautan YouTube/);
  assert.throws(() => parseYouTubeUrl('https://www.youtube.com/watch?v=short'), /ID video/);
});

test('oEmbed HTTP 401 mengenal pasti kemungkinan sekatan embedding', async () => {
  const result = await checkEmbeddability(parseYouTubeUrl(WATCH), {
    fetchImpl: async () => response(401)
  });
  assert.equal(result.status, 'EMBEDDING_RESTRICTED');
});

test('oEmbed HTTP 403 diklasifikasikan sebagai sekatan akses yang belum diketahui sebabnya', async () => {
  const result = await checkEmbeddability(parseYouTubeUrl(WATCH), {
    fetchImpl: async () => response(403)
  });
  assert.equal(result.status, 'ACCESS_RESTRICTED');
});

test('sekatan oEmbed menghentikan proses sebelum yt-dlp dipanggil', async () => {
  let called = false;
  const result = await inspectPlayback(WATCH, {
    fetchImpl: async () => response(401),
    spawnImpl: () => { called = true; throw new Error('Tidak sepatutnya dipanggil'); }
  });
  assert.equal(result.status, 'EMBEDDING_RESTRICTED');
  assert.equal(called, false);
});

test('memilih MP4 progresif gabungan audio dan video, bukan HLS atau format terpisah', () => {
  const selected = selectProgressiveMp4([
    { format_id: 'hls', ext: 'mp4', protocol: 'm3u8_native', url: 'https://cdn.example/live.m3u8', acodec: 'aac', vcodec: 'h264', height: 1080 },
    { format_id: 'video-only', ext: 'mp4', protocol: 'https', url: 'https://cdn.example/video.mp4', acodec: 'none', vcodec: 'h264', height: 1080 },
    { format_id: 'audio-only', ext: 'm4a', protocol: 'https', url: 'https://cdn.example/audio.m4a', acodec: 'mp4a', vcodec: 'none' },
    { format_id: '360', ext: 'mp4', protocol: 'https', url: 'https://cdn.example/360.mp4', acodec: 'mp4a', vcodec: 'avc1', height: 360 },
    { format_id: '720', ext: 'mp4', protocol: 'https', url: 'https://cdn.example/720.mp4', acodec: 'mp4a', vcodec: 'avc1', height: 720 }
  ]);
  assert.equal(selected.formatId, '720');
  assert.equal(selected.height, 720);
});

test('video yang lulus prasyarat menghasilkan calon URL tanpa menghantar mesej Discord', async () => {
  const result = await inspectPlayback(WATCH, {
    fetchImpl: async () => response(200, { title: 'Test Video', author_name: 'Test Channel' }),
    spawnImpl: fakeSpawn({
      title: 'Test Video',
      formats: [{
        format_id: '18',
        ext: 'mp4',
        protocol: 'https',
        url: 'https://cdn.example/test.mp4?sig=temporary',
        acodec: 'mp4a.40.2',
        vcodec: 'avc1.42001E',
        height: 360
      }]
    })
  });
  assert.equal(result.status, 'CANDIDATE_READY');
  assert.equal(result.candidate.height, 360);
  assert.match(result.candidate.url, /^https:\/\/cdn\.example\//);
});

test('Live HLS tanpa MP4 progresif dilapor tanpa calon media', async () => {
  const result = await inspectPlayback(WATCH, {
    fetchImpl: async () => response(200, { title: 'Test Live' }),
    spawnImpl: fakeSpawn({
      title: 'Test Live',
      is_live: true,
      live_status: 'is_live',
      formats: [{
        format_id: 'hls',
        ext: 'mp4',
        protocol: 'm3u8_native',
        url: 'https://cdn.example/live.m3u8',
        acodec: 'aac',
        vcodec: 'h264',
        height: 1080
      }]
    })
  });
  assert.equal(result.status, 'NO_DISCORD_FRIENDLY_MP4');
  assert.equal(result.liveStatus, 'is_live');
});

test('mesej larangan embedding daripada extractor dikenal pasti', async () => {
  const result = await inspectPlayback(WATCH, {
    fetchImpl: async () => response(200, { title: 'Test Video' }),
    spawnImpl: fakeSpawn(null, {
      code: 1,
      stderr: 'ERROR: Playback on other websites has been disabled by the video owner'
    })
  });
  assert.equal(result.status, 'EMBEDDING_RESTRICTED');
});

test('kegagalan semakan rangkaian tidak diteruskan ke yt-dlp', async () => {
  let called = false;
  const result = await inspectPlayback(WATCH, {
    fetchImpl: async () => { throw new Error('network unavailable'); },
    spawnImpl: () => { called = true; throw new Error('Tidak sepatutnya dipanggil'); }
  });
  assert.equal(result.status, 'PRECHECK_UNAVAILABLE');
  assert.equal(called, false);
});
