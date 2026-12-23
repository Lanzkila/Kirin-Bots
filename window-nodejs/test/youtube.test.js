'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const { EventEmitter } = require('node:events');
const { Readable, Writable } = require('node:stream');
const fs = require('node:fs/promises');
const {
  parseYouTubeUrl,
  isYouTubeLiveUrl,
  parseUploadLimit,
  parseSourceLimit,
  checkEmbeddability,
  progressiveFormats,
  selectProgressiveMp4,
  selectCompressionSource,
  inspectYouTube,
  downloadProgressiveMp4,
  downloadWithYtDlp,
  transcodeMp4ForDiscord,
  safeFilename,
  sendToChannel,
  createLivePanelPayload,
  createYouTubeVideoPanelPayload,
  refreshLivePanel,
  refreshYouTubeVideoPanel,
  formatResult,
  createYouTubePlayerPanelPayload,
  prepareYouTubePlayerRequest,
  sendPlayerToChannel,
  formatPlayerResult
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
  const payloads = [];
  return {
    value: {
      guild: { members: { me: {} } },
      isTextBased: () => true,
      permissionsFor: () => ({ has: () => true }),
      async send(value) {
        payloads.push(value);
        return { id: '987654321098765432' };
      }
    },
    getPayload: () => payloads[payloads.length - 1] || null,
    getPayloads: () => payloads.slice()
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

test('parseSourceLimit menggunakan default dan mengehadkan sumber kepada 16–512 MiB', () => {
  assert.equal(parseSourceLimit(''), 256 * 1024 * 1024);
  assert.equal(parseSourceLimit(String(128 * 1024 * 1024)), 128 * 1024 * 1024);
  assert.throws(() => parseSourceLimit('1024'), /16 MiB hingga 512 MiB/);
  assert.throws(() => parseSourceLimit(String(513 * 1024 * 1024)), /16 MiB hingga 512 MiB/);
});

test('selectCompressionSource memilih sumber MP4 progresif terkecil dalam had pemprosesan', () => {
  const chosen = selectCompressionSource([
    candidate({ format_id: '22', height: 720, filesize: 8 * 1024 * 1024 }),
    candidate({ format_id: '18', height: 360, filesize: 35 * 1024 * 1024 }),
    candidate({ format_id: '37', height: 1080, filesize: 80 * 1024 * 1024 })
  ], 64 * 1024 * 1024);
  assert.equal(chosen.formatId, '22');
  assert.equal(chosen.height, 720);
  assert.equal(selectCompressionSource([
    candidate({ filesize: 80 * 1024 * 1024 })
  ], 64 * 1024 * 1024), null);
});

test('parseUploadLimit menggunakan default dan mengehadkan konfigurasi kepada 1–24 MiB', () => {
  assert.equal(parseUploadLimit(''), 19_000_000);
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

test('inspectYouTube mengesan status upcoming dan arkib live sebelum memilih MP4', async () => {
  const cases = [
    { title: 'Kirin Upcoming', is_upcoming: true, live_status: 'is_upcoming' },
    { title: 'Kirin Live Archive', was_live: true, live_status: 'was_live' }
  ];

  for (const metadataValue of cases) {
    const result = await inspectYouTube(WATCH_URL, {
      fetchImpl: async () => oembedResponse(),
      spawnImpl: fakeSpawn({
        ...metadataValue,
        formats: [candidate({ format_id: '18', height: 360, filesize: 500 })]
      })
    });
    assert.equal(result.status, 'LIVE_STREAM_DETECTED');
    assert.equal(result.title, metadataValue.title);
    assert.equal(result.liveStatus, metadataValue.live_status);
  }
});


test('inspectYouTube memilih pemampatan apabila semua MP4 progresif melebihi had attachment', async () => {
  const result = await inspectYouTube(WATCH_URL, {
    maxBytes: MAX_BYTES,
    maxSourceBytes: 64 * 1024 * 1024,
    fetchImpl: async () => oembedResponse(),
    spawnImpl: fakeSpawn({
      ...metadata([
        candidate({ format_id: '18', height: 360, filesize: 4 * 1024 * 1024 }),
        candidate({ format_id: '22', height: 720, filesize: 12 * 1024 * 1024 })
      ]),
      duration: 300,
      thumbnail: 'https://i.ytimg.com/vi/' + VIDEO_ID + '/hqdefault.jpg'
    })
  });
  assert.equal(result.status, 'COMPRESS_REQUIRED');
  assert.equal(result.compressionCandidate.formatId, '18');
  assert.equal(result.videoMetadata.duration, 300);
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

test('sendToChannel menghantar panel khas untuk URL /live/ tanpa memerlukan AttachFiles atau oEmbed', async () => {
  const channel = channelMock();
  channel.value.permissionsFor = () => ({
    has: permission => permission !== 'AttachFiles'
  });
  let fetchCalls = 0;
  const result = await sendToChannel(
    channel.value,
    'https://www.youtube.com/live/' + VIDEO_ID + '?si=random',
    {
      fetchImpl: async () => { fetchCalls += 1; throw new Error('oEmbed tidak patut dipanggil'); },
      spawnImpl: fakeSpawn({
        title: 'Kirin Random Live',
        channel: 'Kirin Live Channel',
        is_live: true,
        live_status: 'is_live',
        concurrent_view_count: 1234,
        duration: 3661,
        thumbnail: 'https://i.ytimg.com/vi/' + VIDEO_ID + '/maxresdefault.jpg'
      })
    }
  );

  assert.equal(result.status, 'LIVE_PANEL_SENT');
  assert.equal(result.watchUrl, WATCH_URL);
  assert.equal(result.previewAllowed, true);
  assert.equal(fetchCalls, 0);

  const [preview, panel] = channel.getPayloads();
  assert.equal(channel.getPayloads().length, 2);
  assert.equal(preview.content, 'https://www.youtube.com/live/' + VIDEO_ID);
  assert.equal(preview.embeds, undefined);
  assert.deepEqual(preview.allowedMentions, { parse: [] });

  assert.equal(panel.content, undefined);
  assert.equal(panel.embeds.length, 1);
  assert.equal(panel.embeds[0].author.name, 'KIRIN LIVE PLAYER');
  assert.equal(panel.embeds[0].title, 'Kirin Random Live');
  assert.equal(panel.embeds[0].image.url, 'https://i.ytimg.com/vi/' + VIDEO_ID + '/maxresdefault.jpg');
  assert.match(panel.embeds[0].fields.find(field => field.name === 'PENONTON').value, /1,234/);
  assert.equal(panel.components[0].components.length, 2);
  assert.equal(panel.components[0].components[0].label, 'TONTON LIVE');
  assert.equal(panel.components[0].components[0].url, 'https://www.youtube.com/live/' + VIDEO_ID);
  assert.equal(panel.components[0].components[1].label, 'REFRESH');
  assert.equal(panel.components[0].components[1].custom_id, 'kirin:ytlive:refresh:' + VIDEO_ID);
  assert.equal(panel.components[0].components[1].url, undefined);
  assert.deepEqual(panel.allowedMentions, { parse: [] });
  assert.equal(panel.files, undefined);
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

  assert.equal(result.status, 'LIVE_PANEL_SENT');
  assert.equal(result.title, 'Kirin Random Live');
  const [preview, panel] = channel.getPayloads();
  assert.equal(preview.content, 'https://www.youtube.com/live/' + VIDEO_ID);
  assert.equal(preview.embeds, undefined);
  assert.equal(panel.embeds[0].title, 'Kirin Random Live');
  assert.equal(panel.components[0].components[0].label, 'TONTON LIVE');
  assert.equal(panel.components[0].components[1].label, 'REFRESH');
  assert.equal(panel.files, undefined);
});

test('sendToChannel mengekalkan mesej preview jika penghantaran panel status gagal', async () => {
  const channel = channelMock();
  let sendCount = 0;
  const originalSend = channel.value.send;
  channel.value.send = async payload => {
    sendCount += 1;
    if (sendCount === 2) throw new Error('Discord panel request failed');
    return originalSend(payload);
  };

  const result = await sendToChannel(
    channel.value,
    'https://www.youtube.com/live/' + VIDEO_ID,
    {
      spawnImpl: fakeSpawn({
        title: 'Kirin Fallback Live',
        is_live: true,
        live_status: 'is_live'
      })
    }
  );

  assert.equal(result.status, 'LIVE_PREVIEW_SENT');
  assert.equal(result.previewAllowed, true);
  assert.equal(sendCount, 2);
  assert.equal(channel.getPayloads().length, 1);
  assert.equal(channel.getPayloads()[0].content, 'https://www.youtube.com/live/' + VIDEO_ID);
  assert.match(result.reason, /panel metadata gagal dihantar/);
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
  assert.equal(payload.embeds.length, 1);
  assert.equal(payload.embeds[0].title, 'Kirin YouTube Test');
  assert.equal(payload.embeds[0].image.url, 'https://i.ytimg.com/vi/' + VIDEO_ID + '/maxresdefault.jpg');
  assert.equal(payload.embeds[0].fields.find(field => field.name === 'RESOLUSI').value, '360p');
  assert.equal(payload.embeds[0].fields.find(field => field.name === 'FORMAT').value, 'MP4');
  assert.equal(payload.components[0].components[0].label, 'TONTON VIDEO');
  assert.equal(payload.components[0].components[0].url, WATCH_URL);
  assert.equal(payload.components[0].components[1].custom_id, 'kirin:ytvideo:refresh:' + VIDEO_ID);
  assert.deepEqual(payload.allowedMentions, { parse: [] });
  assert.equal(payload.files[0].name, 'Kirin YouTube Test.mp4');
  assert.deepEqual(payload.files[0].attachment, bytes);
  assert.equal(result.panel, true);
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


test('sendToChannel memampatkan MP4 asal yang melebihi had dan mengekalkan panel YouTube Video', async () => {
  const channel = channelMock();
  const sourceBytes = mp4Buffer('original-source-video');
  const ffmpegSpawnImpl = (_executable, args) => {
    const child = new EventEmitter();
    child.stdin = new Writable({ write(chunk, encoding, callback) { callback(); } });
    child.stderr = new EventEmitter();
    child.kill = () => {};
    process.nextTick(async () => {
      await fs.writeFile(args[args.length - 1], mp4Buffer('compressed-video'));
      child.emit('close', 0, null);
    });
    return child;
  };
  let fetchCalls = 0;
  const result = await sendToChannel(channel.value, WATCH_URL, {
    maxBytes: MAX_BYTES,
    maxSourceBytes: 64 * 1024 * 1024,
    fetchImpl: async () => {
      fetchCalls += 1;
      return fetchCalls === 1 ? oembedResponse() : mediaResponse(sourceBytes);
    },
    spawnImpl: fakeSpawn({
      ...metadata([candidate({ filesize: 4 * 1024 * 1024, height: 360 })]),
      duration: 120,
      thumbnail: 'https://i.ytimg.com/vi/' + VIDEO_ID + '/hqdefault.jpg'
    }),
    ffmpegSpawnImpl
  });
  const payload = channel.getPayload();
  assert.equal(result.status, 'ATTACHMENT_SENT');
  assert.equal(result.compressed, true);
  assert.equal(result.panel, true);
  assert.ok(result.bytes <= MAX_BYTES);
  assert.deepEqual(payload.files[0].attachment, mp4Buffer('compressed-video'));
  assert.equal(payload.embeds[0].fields.find(field => field.name === 'FORMAT').value, 'MP4');
  assert.equal(payload.embeds[0].fields.find(field => field.name === 'RESOLUSI').value, '240p');
});

test('formatResult menerangkan preview dan panel Live yang dihantar berasingan', () => {
  const success = formatResult({ status: 'LIVE_PANEL_SENT', previewAllowed: true });
  assert.match(success, /dua mesej berasingan/);
  assert.match(success, /preview asal/);
  assert.match(success, /REFRESH/);

  const fallback = formatResult({ status: 'LIVE_PREVIEW_SENT', previewAllowed: false });
  assert.match(fallback, /permission Embed Links/);
  assert.match(fallback, /mesej berasingan/);
  assert.doesNotMatch(fallback, /butang Tonton Live/);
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


test('createLivePanelPayload mengekalkan preview asli dan memilih thumbnail resolusi tertinggi', () => {
  const parsed = parseYouTubeUrl('https://www.youtube.com/live/' + VIDEO_ID);
  const live = createLivePanelPayload(parsed, {
    title: 'Kirin Live',
    channel: 'Kirin Channel',
    is_live: true,
    concurrent_view_count: 2500,
    duration: 125,
    thumbnail: 'https://i.ytimg.com/vi/' + VIDEO_ID + '/default.jpg',
    thumbnails: [
      { url: 'https://i.ytimg.com/vi/' + VIDEO_ID + '/hqdefault.jpg', width: 480, height: 360 },
      { url: 'https://i.ytimg.com/vi/' + VIDEO_ID + '/maxresdefault.jpg', width: 1280, height: 720 }
    ]
  });
  assert.equal(live.embeds[0].fields.find(field => field.name === 'STATUS').value, '🔴 LIVE NOW');
  assert.equal(live.embeds[0].fields.find(field => field.name === 'PENONTON').value, '2,500');
  assert.equal(live.embeds[0].fields.find(field => field.name === 'DURASI').value, '2:05');
  assert.equal(live.content, undefined);
  assert.equal(live.embeds[0].author.name, 'KIRIN LIVE PLAYER');
  assert.equal(live.embeds[0].url, undefined);
  assert.equal(live.embeds[0].image.url, 'https://i.ytimg.com/vi/' + VIDEO_ID + '/maxresdefault.jpg');
  assert.equal(live.components[0].components.length, 2);
  assert.equal(live.components[0].components[0].label, 'TONTON LIVE');
  assert.equal(live.components[0].components[0].url, 'https://www.youtube.com/live/' + VIDEO_ID);
  assert.equal(live.components[0].components[1].label, 'REFRESH');
  assert.equal(live.components[0].components[1].url, undefined);

  const upcoming = createLivePanelPayload(parsed, {
    live_status: 'is_upcoming',
    release_timestamp: 1790000000
  });
  assert.equal(upcoming.embeds[0].fields.find(field => field.name === 'STATUS').value, '🟡 AKAN BERMULA');
  assert.ok(upcoming.embeds[0].fields.some(field => field.name === 'MULA'));

  const ended = createLivePanelPayload(parsed, { live_status: 'was_live' });
  assert.equal(ended.embeds[0].fields.find(field => field.name === 'STATUS').value, '⚪ SIARAN TAMAT');

  const unknown = createLivePanelPayload(parsed, {});
  assert.equal(unknown.embeds[0].fields.find(field => field.name === 'PENONTON').value, '—');
  assert.equal(unknown.embeds[0].fields.find(field => field.name === 'DURASI').value, 'Tidak tersedia');

  const unsafe = createLivePanelPayload(parsed, { thumbnail: 'https://example.com/track.png' });
  assert.equal(unsafe.embeds[0].image.url, 'https://i.ytimg.com/vi/' + VIDEO_ID + '/maxresdefault.jpg');
});

test('panel Live menggunakan fallback pautan apabila Embed Links tiada', async () => {
  const channel = channelMock();
  channel.value.permissionsFor = () => ({
    has: permission => permission !== 'EmbedLinks'
  });
  const result = await sendToChannel(channel.value, 'https://www.youtube.com/live/' + VIDEO_ID, {
    spawnImpl: fakeSpawn({ title: 'Kirin Live', is_live: true, live_status: 'is_live' })
  });
  const payloads = channel.getPayloads();
  assert.equal(result.status, 'LIVE_PREVIEW_SENT');
  assert.equal(result.previewAllowed, false);
  assert.equal(payloads.length, 1);
  assert.equal(payloads[0].embeds, undefined);
  assert.equal(payloads[0].content, 'https://www.youtube.com/live/' + VIDEO_ID);
  assert.equal(payloads[0].components, undefined);
});

test('panel Live kekal boleh dihantar apabila metadata yt-dlp tidak tersedia', async () => {
  const channel = channelMock();
  const result = await sendToChannel(channel.value, 'https://www.youtube.com/live/' + VIDEO_ID, {
    spawnImpl: fakeSpawn(null, { code: 1, stderr: 'metadata unavailable' })
  });
  assert.equal(result.status, 'LIVE_PANEL_SENT');
  assert.equal(result.liveState, 'UNKNOWN');
  const [preview, panel] = channel.getPayloads();
  assert.equal(preview.content, 'https://www.youtube.com/live/' + VIDEO_ID);
  assert.match(panel.embeds[0].description, /Metadata siaran belum dapat dibaca/);
});

test('refreshLivePanel menyemak metadata dan mengemas kini mesej panel milik bot', async () => {
  let editedPayload = null;
  let deferred = false;
  const interaction = {
    customId: 'kirin:ytlive:refresh:' + VIDEO_ID,
    client: { user: { id: 'bot-user-id' } },
    message: {
      author: { id: 'bot-user-id' },
      embeds: [{ footer: { text: 'Kirin-Bots · YouTube Live' } }],
      async edit(payload) { editedPayload = payload; }
    },
    async deferUpdate() { deferred = true; }
  };
  const result = await refreshLivePanel(interaction, {
    spawnImpl: fakeSpawn({
      title: 'Refreshed Kirin Live',
      live_status: 'is_upcoming',
      is_upcoming: true
    })
  });
  assert.equal(deferred, true);
  assert.equal(result.status, 'LIVE_PANEL_REFRESHED');
  assert.equal(editedPayload.embeds[0].title, 'Refreshed Kirin Live');
  assert.equal(editedPayload.embeds[0].fields.find(field => field.name === 'STATUS').value, '🟡 AKAN BERMULA');
});

test('refreshLivePanel menolak custom ID tidak sah dan mesej bukan milik bot', async () => {
  const invalidId = await refreshLivePanel({ customId: 'invalid' });
  assert.equal(invalidId.status, 'INVALID_LIVE_PANEL');
  const invalidMessage = await refreshLivePanel({
    customId: 'kirin:ytlive:refresh:' + VIDEO_ID,
    client: { user: { id: 'bot-user-id' } },
    message: { author: { id: 'different-user' }, embeds: [], edit() {} }
  });
  assert.equal(invalidMessage.status, 'INVALID_LIVE_PANEL');
});


test('createYouTubeVideoPanelPayload memaparkan thumbnail, metadata dan resolusi MP4', () => {
  const panel = createYouTubeVideoPanelPayload(
    parseYouTubeUrl(WATCH_URL),
    {
      title: 'Kirin Video Demo',
      uploader: 'Kirin Channel',
      description: 'Penerangan ringkas video.',
      duration: 754,
      thumbnail: 'https://i.ytimg.com/vi/' + VIDEO_ID + '/hqdefault.jpg'
    },
    { height: 720 }
  );
  assert.equal(panel.embeds[0].title, 'Kirin Video Demo');
  assert.equal(panel.embeds[0].image.url, 'https://i.ytimg.com/vi/' + VIDEO_ID + '/hqdefault.jpg');
  assert.equal(panel.embeds[0].fields.find(field => field.name === 'DURASI').value, '12:34');
  assert.equal(panel.embeds[0].fields.find(field => field.name === 'RESOLUSI').value, '720p');
  assert.equal(panel.embeds[0].fields.find(field => field.name === 'FORMAT').value, 'MP4');
  assert.equal(panel.embeds[0].fields.find(field => field.name === 'CHANNEL').value, 'Kirin Channel');
  assert.equal(panel.components[0].components[0].label, 'TONTON VIDEO');
  assert.equal(panel.components[0].components[0].url, WATCH_URL);
  assert.equal(panel.components[0].components[1].custom_id, 'kirin:ytvideo:refresh:' + VIDEO_ID);

  const unsafeThumbnail = createYouTubeVideoPanelPayload(
    parseYouTubeUrl(WATCH_URL),
    { thumbnail: 'https://example.com/fake-preview.jpg' },
    {}
  );
  assert.equal(unsafeThumbnail.embeds[0].image.url, 'https://i.ytimg.com/vi/' + VIDEO_ID + '/maxresdefault.jpg');
});

test('sendToChannel masih menghantar attachment MP4 jika Embed Links tiada', async () => {
  const channel = channelMock();
  channel.value.permissionsFor = () => ({
    has: permission => permission !== 'EmbedLinks'
  });
  const bytes = mp4Buffer('fallback-mp4');
  let calls = 0;
  const result = await sendToChannel(channel.value, WATCH_URL, {
    maxBytes: MAX_BYTES,
    fetchImpl: async () => {
      calls += 1;
      return calls === 1 ? oembedResponse() : mediaResponse(bytes);
    },
    spawnImpl: fakeSpawn(metadata([candidate({ filesize: 500 })]))
  });
  const payload = channel.getPayload();
  assert.equal(result.status, 'ATTACHMENT_SENT');
  assert.equal(result.panel, false);
  assert.equal(payload.embeds, undefined);
  assert.equal(payload.content, 'Kirin YouTube Test');
  assert.equal(payload.files[0].name, 'Kirin YouTube Test.mp4');
  assert.equal(payload.components[0].components.length, 1);
  assert.equal(payload.components[0].components[0].url, WATCH_URL);
});

test('refreshYouTubeVideoPanel mengemas kini metadata tanpa membuang attachment MP4 asal', async () => {
  let editedPayload = null;
  let deferred = false;
  const interaction = {
    customId: 'kirin:ytvideo:refresh:' + VIDEO_ID,
    client: { user: { id: 'bot-user-id' } },
    message: {
      author: { id: 'bot-user-id' },
      embeds: [{ footer: { text: 'Kirin-Bots · YouTube Video' } }],
      attachments: {
        values() {
          return [{
            id: 'attachment-123',
            name: 'Kirin Video.mp4',
            description: 'Video YouTube MP4'
          }][Symbol.iterator]();
        }
      },
      async edit(payload) { editedPayload = payload; }
    },
    async deferUpdate() { deferred = true; }
  };
  const result = await refreshYouTubeVideoPanel(interaction, {
    spawnImpl: fakeSpawn({
      title: 'Refreshed Kirin Video',
      uploader: 'Kirin Channel',
      duration: 305,
      formats: [candidate({ height: 480 })]
    })
  });
  assert.equal(deferred, true);
  assert.equal(result.status, 'VIDEO_PANEL_REFRESHED');
  assert.equal(editedPayload.embeds[0].title, 'Refreshed Kirin Video');
  assert.deepEqual(editedPayload.attachments, [{
    id: 'attachment-123',
    filename: 'Kirin Video.mp4',
    description: 'Video YouTube MP4'
  }]);
});

test('refreshYouTubeVideoPanel menolak panel yang bukan milik bot', async () => {
  const invalid = await refreshYouTubeVideoPanel({
    customId: 'kirin:ytvideo:refresh:' + VIDEO_ID,
    client: { user: { id: 'bot-user-id' } },
    message: { author: { id: 'another-user' }, embeds: [], edit() {} }
  });
  assert.equal(invalid.status, 'INVALID_VIDEO_PANEL');
});


test('transcodeMp4ForDiscord menjalankan FFmpeg dengan preset pantas dan memulangkan MP4 yang muat dalam had', async () => {
  let invoked = false;
  const ffmpegSpawnImpl = (_executable, args, spawnOptions) => {
    invoked = true;
    assert.ok(args.includes('libx264'));
    assert.equal(args[args.indexOf('-preset') + 1], 'ultrafast');
    assert.ok(args.includes('+faststart'));
    assert.equal(spawnOptions.stdio[0], 'pipe');
    const child = new EventEmitter();
    child.stdin = new Writable({ write(chunk, encoding, callback) { callback(); } });
    child.stderr = new EventEmitter();
    child.kill = () => {};
    process.nextTick(async () => {
      await fs.writeFile(args[args.length - 1], mp4Buffer('compressed-output'));
      child.emit('close', 0, null);
    });
    return child;
  };
  const result = await transcodeMp4ForDiscord(mp4Buffer('large-original'), {
    maxBytes: MAX_BYTES,
    duration: 300,
    sourceHeight: 720,
    spawnImpl: ffmpegSpawnImpl
  });
  assert.equal(invoked, true);
  assert.equal(result.compressed, true);
  assert.ok(result.bytes <= MAX_BYTES);
  assert.equal(result.height, 240);
  assert.equal(result.buffer.toString('ascii', 4, 8), 'ftyp');
});

test('transcodeMp4ForDiscord menangkap timeout ketika input FFmpeg masih tersekat', async () => {
  let killed = false;
  const ffmpegSpawnImpl = () => {
    const child = new EventEmitter();
    child.stdin = new Writable({
      highWaterMark: 1,
      write(_chunk, _encoding, _callback) {
        // Simulate FFmpeg stopping its input reader and applying backpressure.
      }
    });
    child.stderr = new EventEmitter();
    child.kill = () => {
      if (killed) return false;
      killed = true;
      process.nextTick(() => child.emit('close', null, 'SIGTERM'));
      return true;
    };
    return child;
  };

  await assert.rejects(
    () => transcodeMp4ForDiscord(mp4Buffer('stalled-ffmpeg-input'), {
      maxBytes: MAX_BYTES,
      duration: 30,
      timeoutMs: 25,
      spawnImpl: ffmpegSpawnImpl
    }),
    error => error.code === 'TRANSCODE_TIMEOUT'
  );
  assert.equal(killed, true);
});

test('transcodeMp4ForDiscord menolak durasi tidak diketahui tanpa memulakan FFmpeg', async () => {
  let invoked = false;
  await assert.rejects(
    () => transcodeMp4ForDiscord(mp4Buffer(), {
      maxBytes: MAX_BYTES,
      spawnImpl: () => { invoked = true; }
    }),
    error => error.code === 'TRANSCODE_METADATA_MISSING'
  );
  assert.equal(invoked, false);
});



test('createYouTubePlayerPanelPayload membina panel metadata untuk player native Discord', () => {
  const panel = createYouTubePlayerPanelPayload(parseYouTubeUrl(WATCH_URL), {
    title: 'Kirin Native Player Test',
    uploader: 'Kirin Channel',
    description: 'Video test player.',
    duration: 605,
    formats: [{ height: 1080 }, { height: 720 }],
    thumbnail: 'https://i.ytimg.com/vi/' + VIDEO_ID + '/maxresdefault.jpg'
  });

  assert.equal(panel.embeds[0].author.name, 'KIRIN VIDEO PLAYER');
  assert.equal(panel.embeds[0].title, 'Kirin Native Player Test');
  assert.equal(panel.embeds[0].image.url, 'https://i.ytimg.com/vi/' + VIDEO_ID + '/maxresdefault.jpg');
  assert.equal(panel.embeds[0].fields.find(field => field.name === 'RESOLUSI SUMBER').value, '1080p maksimum sumber');
  assert.equal(panel.embeds[0].fields.find(field => field.name === 'PLAYER').value, 'YouTube · Discord native preview');
  assert.equal(panel.components[0].components[0].url, WATCH_URL);
  assert.equal(panel.files, undefined);
});

test('prepareYouTubePlayerRequest menggunakan metadata sahaja tanpa memuat turun MP4', async () => {
  const result = await prepareYouTubePlayerRequest(WATCH_URL, {
    spawnImpl: fakeSpawn({
      title: 'Kirin Direct Player',
      uploader: 'Kirin',
      duration: 90,
      formats: []
    })
  });

  assert.equal(result.status, 'VIDEO_PLAYER_READY');
  assert.equal(result.videoId, VIDEO_ID);
  assert.equal(result.payload.files, undefined);
  assert.equal(result.payload.components[0].components[0].url, WATCH_URL);
  assert.equal(result.metadataAvailable, true);
});

test('sendPlayerToChannel menghantar URL asli untuk preview native dan panel metadata berasingan', async () => {
  const channel = channelMock();
  const result = await sendPlayerToChannel(channel.value, WATCH_URL, {
    spawnImpl: fakeSpawn({
      title: 'Kirin Native Player',
      uploader: 'Kirin Channel',
      duration: 180,
      formats: []
    })
  });

  assert.equal(result.status, 'VIDEO_PLAYER_PANEL_SENT');
  const payloads = channel.getPayloads();
  assert.equal(payloads.length, 2);
  assert.deepEqual(payloads[0], {
    content: WATCH_URL,
    allowedMentions: { parse: [] }
  });
  assert.equal(payloads[1].embeds[0].title, 'Kirin Native Player');
  assert.equal(payloads[1].files, undefined);
  assert.equal(payloads[1].components[0].components[0].url, WATCH_URL);
  assert.match(formatPlayerResult(result), /player native Discord/);
});

test('sendPlayerToChannel keeps all YouTube links on the native preview player and disables the Live panel', async () => {
  const directLiveChannel = channelMock();
  const directLive = await sendPlayerToChannel(
    directLiveChannel.value,
    'https://www.youtube.com/live/' + VIDEO_ID,
    { spawnImpl: fakeSpawn({ title: 'Kirin Direct Live', is_live: true, live_status: 'is_live' }) }
  );
  assert.equal(directLive.status, 'VIDEO_PLAYER_PANEL_SENT');
  assert.deepEqual(directLiveChannel.getPayloads()[0], {
    content: WATCH_URL,
    allowedMentions: { parse: [] }
  });
  assert.equal(directLiveChannel.getPayloads()[1].embeds[0].author.name, 'KIRIN VIDEO PLAYER');
  assert.notEqual(directLiveChannel.getPayloads()[1].embeds[0].author.name, 'KIRIN LIVE PLAYER');

  const sharedWatchUrl = WATCH_URL + '&si=share-button-token';
  const sharedWatchChannel = channelMock();
  const sharedWatch = await sendPlayerToChannel(sharedWatchChannel.value, sharedWatchUrl, {
    spawnImpl: fakeSpawn({
      title: 'Kirin Share Button Video',
      uploader: 'Kirin Channel',
      duration: 180,
      formats: []
    })
  });
  assert.equal(sharedWatch.status, 'VIDEO_PLAYER_PANEL_SENT');
  assert.equal(sharedWatch.watchUrl, WATCH_URL);
  assert.equal(sharedWatchChannel.getPayloads()[0].content, WATCH_URL);
  assert.equal(sharedWatchChannel.getPayloads()[1].embeds[0].title, 'Kirin Share Button Video');

  const detectedLiveChannel = channelMock();
  const detectedLive = await sendPlayerToChannel(detectedLiveChannel.value, WATCH_URL, {
    spawnImpl: fakeSpawn({ title: 'Kirin Watch Live', is_live: true, live_status: 'is_live' })
  });
  assert.equal(detectedLive.status, 'VIDEO_PLAYER_PANEL_SENT');
  assert.equal(detectedLiveChannel.getPayloads().length, 2);
  assert.equal(detectedLiveChannel.getPayloads()[1].embeds[0].author.name, 'KIRIN VIDEO PLAYER');
});

test('sendPlayerToChannel menghantar URL sahaja apabila permission Embed Links tiada', async () => {
  const channel = channelMock();
  channel.value.permissionsFor = () => ({
    has: permission => permission !== 'EmbedLinks'
  });
  const result = await sendPlayerToChannel(channel.value, WATCH_URL, {
    spawnImpl: fakeSpawn({ title: 'Kirin Text Fallback', uploader: 'Kirin' })
  });

  assert.equal(result.status, 'VIDEO_PREVIEW_SENT');
  assert.equal(result.previewAllowed, false);
  assert.equal(channel.getPayloads().length, 1);
  assert.equal(channel.getPayload().content, WATCH_URL);
  assert.match(formatPlayerResult(result), /Embed Links tiada/);
});

test('sendPlayerToChannel mengekalkan preview native walaupun metadata yt-dlp gagal', async () => {
  const channel = channelMock();
  const result = await sendPlayerToChannel(channel.value, WATCH_URL, {
    spawnImpl: fakeSpawn(null, { code: 1, stderr: 'metadata temporarily unavailable' })
  });

  assert.equal(result.status, 'VIDEO_PLAYER_PANEL_SENT');
  assert.equal(result.metadataAvailable, false);
  assert.equal(channel.getPayloads().length, 2);
  assert.equal(channel.getPayloads()[0].content, WATCH_URL);
  assert.match(channel.getPayloads()[1].embeds[0].description, /Metadata video belum tersedia/);
});

test('sendPlayerToChannel melaporkan kegagalan panel tanpa menarik balik preview asal', async () => {
  const channel = channelMock();
  let sends = 0;
  channel.value.send = async payload => {
    sends += 1;
    if (sends === 2) throw new Error('panel send rejected');
    return { id: 'preview-message' };
  };

  const result = await sendPlayerToChannel(channel.value, WATCH_URL, {
    spawnImpl: fakeSpawn({ title: 'Kirin Panel Failure', uploader: 'Kirin' })
  });

  assert.equal(result.status, 'VIDEO_PREVIEW_SENT');
  assert.equal(result.previewMessageId, 'preview-message');
  assert.match(result.reason, /panel send rejected/);
  assert.equal(sends, 2);
});



function fakeYtDlpDownloadSpawn(buffer, options = {}) {
  return (_executable, args) => {
    const child = new EventEmitter();
    child.stderr = new EventEmitter();
    child.kill = () => {};
    process.nextTick(async () => {
      if (options.stderr) child.stderr.emit('data', Buffer.from(options.stderr));
      if (options.code == null || options.code === 0) {
        const outputIndex = args.indexOf('--output');
        const outputTemplate = args[outputIndex + 1];
        await fs.writeFile(outputTemplate.replace('%(ext)s', 'mp4'), buffer);
      }
      child.emit('close', options.code || 0);
    });
    return child;
  };
}

test('downloadWithYtDlp memuat turun format MP4 melalui yt-dlp dan mengesahkan fail', async () => {
  let capturedArgs = null;
  const spawnImpl = (executable, args, spawnOptions) => {
    capturedArgs = args;
    assert.equal(executable, 'yt-dlp');
    assert.deepEqual(spawnOptions.stdio, ['ignore', 'ignore', 'pipe']);
    return fakeYtDlpDownloadSpawn(mp4Buffer('fresh-ytdlp-download'))(executable, args, spawnOptions);
  };

  const result = await downloadWithYtDlp(WATCH_URL, candidate({ formatId: '18' }), {
    maxBytes: MAX_BYTES,
    spawnImpl
  });

  assert.equal(result.buffer.toString('ascii', 4, 8), 'ftyp');
  assert.equal(result.buffer.toString('utf8', 12), 'fresh-ytdlp-download');
  assert.equal(result.bytes, result.buffer.length);
  assert.ok(capturedArgs.includes('--format'));
  assert.equal(capturedArgs[capturedArgs.indexOf('--format') + 1], '18');
  assert.ok(capturedArgs.includes('--max-filesize'));
  assert.equal(capturedArgs[capturedArgs.indexOf('--max-filesize') + 1], String(MAX_BYTES));
  assert.ok(capturedArgs.includes('--no-playlist'));
});

test('downloadWithYtDlp reports max-filesize and rejects invalid format IDs', async () => {
  await assert.rejects(
    () => downloadWithYtDlp(WATCH_URL, candidate({ formatId: '18' }), {
      maxBytes: MAX_BYTES,
      spawnImpl: fakeYtDlpDownloadSpawn(Buffer.alloc(0), {
        code: 1,
        stderr: 'ERROR: File is larger than max-filesize'
      })
    }),
    error => error.code === 'FILE_TOO_LARGE'
  );

  await assert.rejects(
    () => downloadWithYtDlp(WATCH_URL, candidate({ formatId: '--exec' }), {
      maxBytes: MAX_BYTES,
      spawnImpl: fakeYtDlpDownloadSpawn(mp4Buffer())
    }),
    error => error.code === 'INVALID_FORMAT_ID'
  );
});

test('sendToChannel retries an expired CDN media URL through yt-dlp and sends a native MP4 attachment', async () => {
  const channel = channelMock();
  let fetchCalls = 0;
  const result = await sendToChannel(channel.value, WATCH_URL, {
    maxBytes: MAX_BYTES,
    fetchImpl: async () => {
      fetchCalls += 1;
      return fetchCalls === 1
        ? oembedResponse()
        : mediaResponse(null, { status: 403 });
    },
    spawnImpl: fakeSpawn(metadata([candidate({ filesize: 500 })])),
    downloadSpawnImpl: fakeYtDlpDownloadSpawn(mp4Buffer('cdn-403-fallback'))
  });

  assert.equal(result.status, 'ATTACHMENT_SENT');
  assert.equal(result.compressed, false);
  assert.deepEqual(channel.getPayload().files[0].attachment, mp4Buffer('cdn-403-fallback'));
  assert.equal(channel.getPayload().embeds[0].title, 'Kirin YouTube Test');
});
