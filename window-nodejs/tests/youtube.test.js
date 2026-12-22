'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const { EventEmitter } = require('node:events');
const { Readable } = require('node:stream');
const {
  parseYouTubeUrl,
  isYouTubeLiveUrl,
  parseUploadLimit,
  checkEmbeddability,
  progressiveFormats,
  selectProgressiveMp4,
  inspectYouTube,
  downloadProgressiveMp4,
  safeFilename,
  sendToChannel,
  formatResult
} = require('../src/youtube');

const VIDEO_ID = 'abcdefghijk';
const WATCH_URL = 'https://www.youtube.com/watch?v=' + VIDEO_ID;
const MEDIA_URL = 'https://rr4---sn.example.googlevideo.com/videoplayback?sig=temporary';
const MAX_BYTES = 1024;

function mp4Buffer(payload = 'test-video') {
  const body = Buffer.from(payload);
  const header = Buffer.alloc(12);
  header.writeUInt32BE(12 + body.length, 0);
  header.write('ftyp', 4, 'ascii');
  header.write('isom', 8, 'ascii');
  return Buffer.concat([header, body]);
}

function headers(values = {}) {
  const normalized = Object.fromEntries(
    Object.entries(values).map(([key, value]) => [key.toLowerCase(), String(value)])
  );
  return {
    get(name) {
      return normalized[String(name).toLowerCase()] ?? null;
    }
  };
}

function mediaResponse(buffer, options = {}) {
  const status = options.status || 200;
  return {
    status,
    ok: status >= 200 && status < 300,
    headers: headers({
      'content-type': options.contentType || 'video/mp4',
      ...(options.contentLength != null ? { 'content-length': options.contentLength } : {}),
      ...(options.location ? { location: options.location } : {})
    }),
    body: buffer ? Readable.toWeb(Readable.from([buffer])) : null
  };
}

function oembedResponse(status = 200, payload = { title: 'Kirin YouTube Test', author_name: 'Kirin' }) {
  return {
    status,
    ok: status >= 200 && status < 300,
    async json() { return payload; }
  };
}

function candidate(overrides = {}) {
  return {
    format_id: '18',
    ext: 'mp4',
    protocol: 'https',
    url: MEDIA_URL,
    acodec: 'mp4a.40.2',
    vcodec: 'avc1.42001E',
    height: 360,
    filesize: 500,
    ...overrides
  };
}

function fakeSpawn(metadata, options = {}) {
  return () => {
    const child = new EventEmitter();
    child.stdout = new EventEmitter();
    child.stderr = new EventEmitter();
    child.kill = () => {};
    process.nextTick(() => {
      if (options.stderr) child.stderr.emit('data', Buffer.from(options.stderr));
      if (metadata != null) child.stdout.emit('data', Buffer.from(JSON.stringify(metadata)));
      child.emit('close', options.code || 0);
    });
    return child;
  };
}

function channelMock() {
  let payload = null;
  return {
    value: {
      guild: { members: { me: {} } },
      isTextBased: () => true,
      permissionsFor: () => ({ has: () => true }),
      async send(value) {
        payload = value;
        return { id: '987654321098765432' };
      }
    },
    getPayload: () => payload
  };
}

function metadata(formats = [candidate()]) {
  return {
    title: 'Kirin YouTube Test',
    uploader: 'Kirin',
    formats
  };
}

test('parseYouTubeUrl menerima pautan watch, youtu.be, live, shorts dan embed', () => {
  const inputs = [
    WATCH_URL,
    'https://youtu.be/' + VIDEO_ID + '?si=abc',
    'https://www.youtube.com/live/' + VIDEO_ID,
    'https://www.youtube.com/shorts/' + VIDEO_ID,
    'https://www.youtube.com/embed/' + VIDEO_ID
  ];

  for (const input of inputs) {
    assert.deepEqual(parseYouTubeUrl(input), {
      videoId: VIDEO_ID,
      canonicalUrl: WATCH_URL
    });
  }
});

test('isYouTubeLiveUrl mengenal pasti laluan /live/ tanpa tersalah anggap video biasa', () => {
  assert.equal(isYouTubeLiveUrl('https://www.youtube.com/live/' + VIDEO_ID + '?si=live'), true);
  assert.equal(isYouTubeLiveUrl(WATCH_URL), false);
  assert.equal(isYouTubeLiveUrl('https://youtu.be/' + VIDEO_ID), false);
  assert.equal(isYouTubeLiveUrl('https://example.com/live/' + VIDEO_ID), false);
});

test('parseYouTubeUrl menolak host luar, HTTP, playlist dan ID tidak sah', () => {
  assert.throws(() => parseYouTubeUrl('https://example.com/watch?v=' + VIDEO_ID), /HTTPS YouTube/);
  assert.throws(() => parseYouTubeUrl('http://youtube.com/watch?v=' + VIDEO_ID), /HTTPS YouTube/);
  assert.throws(() => parseYouTubeUrl('https://www.youtube.com/playlist?list=PL1234567890'), /satu video/);
  assert.throws(() => parseYouTubeUrl('https://www.youtube.com/watch?v=short'), /satu video/);
});

test('parseUploadLimit menggunakan default dan mengehadkan konfigurasi kepada 1–24 MiB', () => {
  assert.equal(parseUploadLimit(''), 20 * 1024 * 1024);
  assert.equal(parseUploadLimit(String(5 * 1024 * 1024)), 5 * 1024 * 1024);
  assert.throws(() => parseUploadLimit('500'), /1 MiB hingga 24 MiB/);
  assert.throws(() => parseUploadLimit(String(25 * 1024 * 1024)), /1 MiB hingga 24 MiB/);
});

test('checkEmbeddability tidak menganggap HTTP 401 sebagai bukti sekatan embedding', async () => {
  const parsed = parseYouTubeUrl(WATCH_URL);
  const result = await checkEmbeddability(parsed, {
    fetchImpl: async () => oembedResponse(401)
  });
  assert.equal(result.status, 'PRECHECK_UNAVAILABLE');
  assert.match(result.reason, /tidak membuktikan embedding disekat/i);
});

test('checkEmbeddability menghentikan akses 403 tanpa menganggap ia sekatan embedding pasti', async () => {
  const result = await checkEmbeddability(parseYouTubeUrl(WATCH_URL), {
    fetchImpl: async () => oembedResponse(403)
  });
  assert.equal(result.status, 'ACCESS_RESTRICTED');
});

test('checkEmbeddability memerlukan metadata oEmbed yang sah', async () => {
  const result = await checkEmbeddability(parseYouTubeUrl(WATCH_URL), {
    fetchImpl: async () => oembedResponse(200, {})
  });
  assert.equal(result.status, 'PRECHECK_FAILED');
});

test('progressiveFormats hanya menerima MP4 HTTPS googlevideo gabungan audio dan video', () => {
  const accepted = candidate();
  const rejected = [
    candidate({ protocol: 'm3u8_native' }),
    candidate({ acodec: 'none' }),
    candidate({ vcodec: 'none' }),
    candidate({ ext: 'webm' }),
    candidate({ url: 'https://cdn.example/video.mp4' }),
    candidate({ url: 'http://rr.googlevideo.com/video.mp4' }),
    candidate({ has_drm: true })
  ];
  assert.deepEqual(progressiveFormats([accepted, ...rejected]), [accepted]);
});

test('selectProgressiveMp4 memilih resolusi tertinggi yang masih muat dalam had', () => {
  const selected = selectProgressiveMp4([
    candidate({ format_id: '360', height: 360, filesize: 500 }),
    candidate({ format_id: '720', height: 720, filesize: 900 }),
    candidate({ format_id: '1080', height: 1080, filesize: 2000 })
  ], MAX_BYTES);
  assert.equal(selected.formatId, '720');
  assert.equal(selected.height, 720);
});

test('selectProgressiveMp4 menolak semua calon jika saiz diketahui melebihi had', () => {
  assert.equal(selectProgressiveMp4([
    candidate({ filesize: 2048 })
  ], MAX_BYTES), null);
});

test('inspectYouTube menghentikan proses apabila HTTP 401 gagal mengesahkan akses', async () => {
  let extractionStarted = false;
  const result = await inspectYouTube(WATCH_URL, {
    fetchImpl: async () => oembedResponse(401),
    spawnImpl: () => {
      extractionStarted = true;
      throw new Error('yt-dlp tidak patut dijalankan');
    }
  });
  assert.equal(result.status, 'PRECHECK_UNAVAILABLE');
  assert.match(result.reason, /tidak membuktikan embedding disekat/i);
  assert.equal(extractionStarted, false);
});

test('inspectYouTube menghasilkan calon MP4 selepas oEmbed dan metadata lulus', async () => {
  const result = await inspectYouTube(WATCH_URL, {
    maxBytes: MAX_BYTES,
    fetchImpl: async () => oembedResponse(),
    spawnImpl: fakeSpawn(metadata([
      candidate({ height: 360, filesize: 500 })
    ]))
  });
  assert.equal(result.status, 'CANDIDATE_READY');
  assert.equal(result.candidate.height, 360);
  assert.equal(result.title, 'Kirin YouTube Test');
});

test('inspectYouTube mengesan siaran live daripada metadata yt-dlp untuk URL watch biasa', async () => {
  const result = await inspectYouTube(WATCH_URL, {
    fetchImpl: async () => oembedResponse(),
    spawnImpl: fakeSpawn({
      title: 'Kirin Random Live',
      is_live: true,
      live_status: 'is_live',
      formats: [{
        format_id: 'hls',
        ext: 'mp4',
        protocol: 'm3u8_native',
        url: 'https://rr.googlevideo.com/live.m3u8',
        acodec: 'aac',
        vcodec: 'h264',
        height: 1080
      }]
    })
  });
  assert.equal(result.status, 'LIVE_STREAM_DETECTED');
  assert.equal(result.title, 'Kirin Random Live');
  assert.equal(result.watchUrl, WATCH_URL);
});

test('inspectYouTube melaporkan live HLS tanpa MP4 progresif', async () => {
  const result = await inspectYouTube(WATCH_URL, {
    fetchImpl: async () => oembedResponse(),
    spawnImpl: fakeSpawn({
      title: 'Kirin Live',
      is_live: true,
      live_status: 'is_live',
      formats: [{
        format_id: 'hls',
        ext: 'mp4',
        protocol: 'm3u8_native',
        url: 'https://rr.googlevideo.com/live.m3u8',
        acodec: 'aac',
        vcodec: 'h264',
        height: 1080
      }]
    })
  });
  assert.equal(result.status, 'LIVE_STREAM_DETECTED');
  assert.equal(result.liveStatus, 'is_live');
  assert.equal(result.title, 'Kirin Live');
});

test('downloadProgressiveMp4 menerima MP4 dan membaca saiz sebenar', async () => {
  const bytes = mp4Buffer();
  const result = await downloadProgressiveMp4({ url: MEDIA_URL }, {
    maxBytes: MAX_BYTES,
    fetchImpl: async () => mediaResponse(bytes)
  });
  assert.equal(result.bytes, bytes.length);
  assert.deepEqual(result.buffer, bytes);
});

test('downloadProgressiveMp4 menguatkuasakan had saiz walaupun Content-Length tiada', async () => {
  await assert.rejects(
    () => downloadProgressiveMp4({ url: MEDIA_URL }, {
      maxBytes: 16,
      fetchImpl: async () => mediaResponse(mp4Buffer('this-is-over-limit'))
    }),
    error => error.code === 'FILE_TOO_LARGE'
  );
});

test('downloadProgressiveMp4 menolak kandungan MIME bukan video MP4', async () => {
  await assert.rejects(
    () => downloadProgressiveMp4({ url: MEDIA_URL }, {
      maxBytes: MAX_BYTES,
      fetchImpl: async () => mediaResponse(mp4Buffer(), { contentType: 'text/html' })
    }),
    error => error.code === 'INVALID_MEDIA_TYPE'
  );
});

test('downloadProgressiveMp4 menolak redirect ke host luar googlevideo', async () => {
  let calls = 0;
  await assert.rejects(
    () => downloadProgressiveMp4({ url: MEDIA_URL }, {
      maxBytes: MAX_BYTES,
      fetchImpl: async () => {
        calls += 1;
        return mediaResponse(null, {
          status: 302,
          location: 'https://evil.example/video.mp4'
        });
      }
    }),
    error => error.code === 'MEDIA_REDIRECT_BLOCKED'
  );
  assert.equal(calls, 1);
});

test('safeFilename membersihkan aksara path dan nama fail', () => {
  assert.equal(safeFilename('../folder: video?.mp4'), 'folder video .mp4');
  assert.equal(safeFilename(''), 'youtube-video.mp4');
});

test('sendToChannel menghantar pautan /live/ ke channel tanpa muat turun MP4 atau AttachFiles', async () => {
  const channel = channelMock();
  channel.value.permissionsFor = () => ({
    has: permission => permission !== 'AttachFiles'
  });
  let fetchCalls = 0;
  let extractionStarted = false;
  const result = await sendToChannel(
    channel.value,
    'https://www.youtube.com/live/' + VIDEO_ID + '?si=random',
    {
      fetchImpl: async () => { fetchCalls += 1; throw new Error('oEmbed tidak patut dipanggil'); },
      spawnImpl: () => { extractionStarted = true; throw new Error('yt-dlp tidak patut dipanggil'); }
    }
  );

  assert.equal(result.status, 'LIVE_LINK_SENT');
  assert.equal(result.watchUrl, WATCH_URL);
  assert.equal(result.previewAllowed, true);
  assert.equal(fetchCalls, 0);
  assert.equal(extractionStarted, false);

  const payload = channel.getPayload();
  assert.match(payload.content, /Pautan YouTube Live/);
  assert.equal(payload.content.split('\\n').length, 2);
  assert.match(payload.content, new RegExp(VIDEO_ID));
  assert.deepEqual(payload.allowedMentions, { parse: [] });
  assert.equal(payload.files, undefined);
});

test('sendToChannel menukar live stream yang dikesan yt-dlp kepada pautan preview Discord', async () => {
  const channel = channelMock();
  const result = await sendToChannel(channel.value, WATCH_URL, {
    fetchImpl: async () => oembedResponse(),
    spawnImpl: fakeSpawn({
      title: 'Kirin Random Live',
      is_live: true,
      live_status: 'is_live',
      formats: []
    })
  });

  assert.equal(result.status, 'LIVE_LINK_SENT');
  assert.equal(result.title, 'Kirin Random Live');
  assert.equal(channel.getPayload().content.includes(WATCH_URL), true);
  assert.equal(channel.getPayload().files, undefined);
});

test('sendToChannel menghantar MP4 sebagai attachment Discord selepas semakan lulus', async () => {
  const channel = channelMock();
  const bytes = mp4Buffer('inline-attachment');
  let calls = 0;
  const result = await sendToChannel(channel.value, WATCH_URL, {
    maxBytes: MAX_BYTES,
    fetchImpl: async () => {
      calls += 1;
      return calls === 1 ? oembedResponse() : mediaResponse(bytes);
    },
    spawnImpl: fakeSpawn(metadata([candidate({ filesize: 500 })]))
  });

  assert.equal(result.status, 'ATTACHMENT_SENT');
  assert.equal(result.filename, 'Kirin YouTube Test.mp4');
  assert.equal(result.bytes, bytes.length);
  assert.equal(result.messageId, '987654321098765432');
  assert.equal(calls, 2);

  const payload = channel.getPayload();
  assert.equal(payload.content, 'Kirin YouTube Test');
  assert.deepEqual(payload.allowedMentions, { parse: [] });
  assert.equal(payload.files[0].name, 'Kirin YouTube Test.mp4');
  assert.deepEqual(payload.files[0].attachment, bytes);
});

test('sendToChannel tidak menghantar apabila HTTP 401 gagal mengesahkan akses', async () => {
  const channel = channelMock();
  let extractionStarted = false;
  let sent = false;
  channel.value.send = async () => { sent = true; };

  const result = await sendToChannel(channel.value, WATCH_URL, {
    fetchImpl: async () => oembedResponse(401),
    spawnImpl: () => {
      extractionStarted = true;
      throw new Error('tidak sepatutnya dipanggil');
    }
  });

  assert.equal(result.status, 'PRECHECK_UNAVAILABLE');
  assert.match(result.reason, /tidak membuktikan embedding disekat/i);
  assert.equal(extractionStarted, false);
  assert.equal(sent, false);
});

test('sendToChannel melaporkan permission Attach Files yang tiada', async () => {
  const channel = channelMock();
  channel.value.permissionsFor = () => ({ has: permission => permission !== 'AttachFiles' });
  const result = await sendToChannel(channel.value, WATCH_URL, {
  });
  assert.equal(result.status, 'MISSING_CHANNEL_PERMISSIONS');
});

test('formatResult menerangkan penghantaran pautan live dan had preview Discord', () => {
  assert.match(formatResult({ status: 'LIVE_LINK_SENT', previewAllowed: true }), /Discord akan cuba memaparkan preview/);
  assert.match(formatResult({ status: 'LIVE_LINK_SENT', previewAllowed: false }), /permission Embed Links/);
});

test('formatResult menerangkan kejayaan sebagai attachment, bukan jaminan playback', () => {
  const text = formatResult({
    status: 'ATTACHMENT_SENT',
    title: 'Kirin Test',
    filename: 'Kirin Test.mp4'
  });
  assert.match(text, /attachment MP4/);
  assert.match(text, /semak paparan player/);
});

