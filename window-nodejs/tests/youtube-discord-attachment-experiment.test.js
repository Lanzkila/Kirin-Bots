'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const { Readable } = require('node:stream');
const fs = require('node:fs/promises');
const { execFileSync } = require('node:child_process');
const os = require('node:os');
const path = require('node:path');
const {
  parseChannelId,
  parseUploadLimit,
  validateMediaUrl,
  downloadProgressiveMp4,
  loadLocalMp4,
  safeFilename,
  sendMp4Attachment,
  uploadLocalMp4,
  inspectAndSend
} = require('../src/experiments/youtube-discord-attachment-experiment');

const CHANNEL_ID = '123456789012345678';
const TOKEN = 'test-bot-token';
const MEDIA_URL = 'https://rr4---sn.example.googlevideo.com/videoplayback?sig=temporary';
const CANDIDATE = {
  url: MEDIA_URL,
  videoCodec: 'avc1.42001E',
  audioCodec: 'mp4a.40.2',
  height: 360
};

function mp4Buffer(payload = 'test-video') {
  const body = Buffer.from(payload);
  const header = Buffer.alloc(12);
  header.writeUInt32BE(12 + body.length, 0);
  header.write('ftyp', 4, 'ascii');
  header.write('isom', 8, 'ascii');
  return Buffer.concat([header, body]);
}

function headers(values = {}) {
  const normalized = Object.fromEntries(Object.entries(values).map(([key, value]) => [key.toLowerCase(), String(value)]));
  return { get(name) { return normalized[String(name).toLowerCase()] ?? null; } };
}

function mediaResponse(buffer, options = {}) {
  return {
    status: options.status || 200,
    ok: (options.status || 200) >= 200 && (options.status || 200) < 300,
    headers: headers({ 'content-type': options.contentType || 'video/mp4', ...(options.contentLength ? { 'content-length': options.contentLength } : {}), ...(options.location ? { location: options.location } : {}) }),
    body: buffer ? Readable.toWeb(Readable.from([buffer])) : null
  };
}

function discordResponse(status = 200, payload = { id: '987654321098765432' }) {
  return { status, ok: status >= 200 && status < 300, async json() { return payload; } };
}

function successfulInspection() {
  return {
    status: 'CANDIDATE_READY',
    videoId: 'abcdefghijk',
    title: 'Kirin Test Video',
    watchUrl: 'https://www.youtube.com/watch?v=abcdefghijk',
    candidate: CANDIDATE
  };
}

test('parseChannelId menerima ID Discord 18 digit dan menolak input lain', () => {
  assert.equal(parseChannelId(CHANNEL_ID), CHANNEL_ID);
  assert.throws(() => parseChannelId('channel-name'), /Channel ID/);
  assert.throws(() => parseChannelId('123'), /Channel ID/);
});

test('parseUploadLimit menggunakan default dan menghadkan konfigurasi kepada 1–24 MiB', () => {
  assert.equal(parseUploadLimit(''), 20 * 1024 * 1024);
  assert.equal(parseUploadLimit(String(5 * 1024 * 1024)), 5 * 1024 * 1024);
  assert.throws(() => parseUploadLimit('500'), /antara 1 MiB/);
  assert.throws(() => parseUploadLimit(String(25 * 1024 * 1024)), /antara 1 MiB/);
});

test('validateMediaUrl hanya menerima HTTPS googlevideo.com dan subdomainnya', () => {
  assert.equal(validateMediaUrl(MEDIA_URL).hostname, 'rr4---sn.example.googlevideo.com');
  assert.throws(() => validateMediaUrl('http://rr4.googlevideo.com/file.mp4'), /HTTPS/);
  assert.throws(() => validateMediaUrl('https://googlevideo.com.evil.test/file.mp4'), /host HTTPS/);
  assert.throws(() => validateMediaUrl('https://cdn.example/file.mp4'), /host HTTPS/);
});

test('downloadProgressiveMp4 menerima MP4 dan mengenal pasti saiz sebenar', async () => {
  const bytes = mp4Buffer();
  const result = await downloadProgressiveMp4(CANDIDATE, {
    maxBytes: 1024,
    fetchImpl: async () => mediaResponse(bytes)
  });
  assert.equal(result.bytes, bytes.length);
  assert.deepEqual(result.buffer, bytes);
});

test('downloadProgressiveMp4 menolak Content-Length yang melebihi had sebelum membaca body', async () => {
  let cancelled = false;
  const fetchImpl = async () => ({
    status: 200,
    ok: true,
    headers: headers({ 'content-type': 'video/mp4', 'content-length': '5000' }),
    body: { async cancel() { cancelled = true; } }
  });
  await assert.rejects(() => downloadProgressiveMp4(CANDIDATE, { maxBytes: 1000, fetchImpl }), error => error.code === 'FILE_TOO_LARGE');
  assert.equal(cancelled, true);
});

test('downloadProgressiveMp4 menguatkuasakan had semasa streaming walaupun Content-Length tiada', async () => {
  const fetchImpl = async () => mediaResponse(mp4Buffer('this-is-over-limit'));
  await assert.rejects(() => downloadProgressiveMp4(CANDIDATE, { maxBytes: 16, fetchImpl }), error => error.code === 'FILE_TOO_LARGE');
});

test('downloadProgressiveMp4 menolak signature yang bukan MP4', async () => {
  const fetchImpl = async () => mediaResponse(Buffer.from('not an mp4 file'));
  await assert.rejects(() => downloadProgressiveMp4(CANDIDATE, { maxBytes: 1024, fetchImpl }), error => error.code === 'INVALID_MP4');
});

test('downloadProgressiveMp4 menolak kandungan MIME yang tidak berkaitan', async () => {
  const fetchImpl = async () => mediaResponse(mp4Buffer(), { contentType: 'text/html' });
  await assert.rejects(() => downloadProgressiveMp4(CANDIDATE, { maxBytes: 1024, fetchImpl }), error => error.code === 'INVALID_MEDIA_TYPE');
});

test('redirect hanya diterima jika host akhir masih googlevideo.com', async () => {
  let calls = 0;
  const fetchImpl = async () => {
    calls += 1;
    if (calls === 1) return mediaResponse(null, { status: 302, location: 'https://evil.example/video.mp4' });
    throw new Error('redirect luar tidak patut diminta');
  };
  await assert.rejects(() => downloadProgressiveMp4(CANDIDATE, { maxBytes: 1024, fetchImpl }), error => error.code === 'MEDIA_REDIRECT_BLOCKED');
  assert.equal(calls, 1);
});

test('safeFilename membersihkan aksara path dan nama fail berbahaya', () => {
  assert.equal(safeFilename('../folder: video?.mp4'), 'folder video .mp4');
  assert.equal(safeFilename(''), 'youtube-video.mp4');
});

test('sendMp4Attachment menghantar multipart attachment dengan token bot dan nama fail MP4', async () => {
  let request;
  const media = { buffer: mp4Buffer(), bytes: mp4Buffer().length };
  const result = await sendMp4Attachment({
    channelId: CHANNEL_ID,
    token: TOKEN,
    title: 'Kirin Test Video',
    watchUrl: 'https://www.youtube.com/watch?v=abcdefghijk',
    media
  }, {
    fetchImpl: async (url, init) => {
      request = { url, init };
      return discordResponse();
    }
  });

  assert.equal(request.url, 'https://discord.com/api/v10/channels/' + CHANNEL_ID + '/messages');
  assert.equal(request.init.method, 'POST');
  assert.equal(request.init.headers.authorization, 'Bot ' + TOKEN);
  assert.ok(request.init.body instanceof FormData);
  const payload = JSON.parse(request.init.body.get('payload_json'));
  assert.match(payload.content, /Kirin Test Video/);
  assert.equal(payload.flags, undefined);
  assert.equal(payload.content, 'Kirin Test Video');
  assert.deepEqual(payload.allowed_mentions, { parse: [] });
  const file = request.init.body.get('files[0]');
  assert.equal(file.name, 'Kirin Test Video.mp4');
  assert.deepEqual(Buffer.from(await file.arrayBuffer()), media.buffer);
  assert.equal(result.messageId, '987654321098765432');
});

test('Discord API error dikembalikan sebagai DISCORD_SEND_FAILED tanpa token dalam mesej', async () => {
  await assert.rejects(() => sendMp4Attachment({
    channelId: CHANNEL_ID, token: TOKEN, title: 'Video', media: { buffer: mp4Buffer() }
  }, { fetchImpl: async () => discordResponse(403, { message: 'Missing Permissions' }) }), error => {
    assert.equal(error.code, 'DISCORD_SEND_FAILED');
    assert.doesNotMatch(error.message, new RegExp(TOKEN));
    return true;
  });
});

test('inspection yang disekat menghentikan muat turun dan penghantaran Discord', async () => {
  let networkCalls = 0;
  const result = await inspectAndSend('https://youtube.com/watch?v=abcdefghijk', CHANNEL_ID, {
    confirmRights: true,
    token: TOKEN,
    inspectPlaybackImpl: async () => ({ status: 'EMBEDDING_RESTRICTED', reason: 'Owner disabled embedding' }),
    fetchImpl: async () => { networkCalls += 1; throw new Error('tidak sepatutnya dipanggil'); }
  });
  assert.equal(result.status, 'EMBEDDING_RESTRICTED');
  assert.equal(networkCalls, 0);
});

test('inspectAndSend berhenti jika kebenaran upload semula belum disahkan', async () => {
  let inspected = false;
  const result = await inspectAndSend('https://youtube.com/watch?v=abcdefghijk', CHANNEL_ID, {
    inspectPlaybackImpl: async () => { inspected = true; return successfulInspection(); }
  });
  assert.equal(result.status, 'RIGHTS_CONFIRMATION_REQUIRED');
  assert.equal(inspected, false);
});

test('inspectAndSend memuat turun MP4 lalu menghantarnya sebagai attachment Discord', async () => {
  let calls = 0;
  let uploadPayload;
  const bytes = mp4Buffer('attachment-test');
  const result = await inspectAndSend('https://youtube.com/watch?v=abcdefghijk', CHANNEL_ID, {
    confirmRights: true,
    token: TOKEN,
    inspectPlaybackImpl: async () => successfulInspection(),
    maxBytes: 1024,
    fetchImpl: async (url, init) => {
      calls += 1;
      if (calls === 1) return mediaResponse(bytes);
      uploadPayload = JSON.parse(init.body.get('payload_json'));
      return discordResponse();
    }
  });
  assert.equal(result.status, 'ATTACHMENT_SENT');
  assert.equal(result.bytes, bytes.length);
  assert.equal(result.messageId, '987654321098765432');
  assert.match(uploadPayload.content, /Kirin Test Video/);
  assert.equal(calls, 2);
});

test('inspectAndSend tidak menghubungi Discord apabila media melebihi had', async () => {
  let calls = 0;
  const result = await inspectAndSend('https://youtube.com/watch?v=abcdefghijk', CHANNEL_ID, {
    confirmRights: true,
    token: TOKEN,
    inspectPlaybackImpl: async () => successfulInspection(),
    maxBytes: 16,
    fetchImpl: async () => {
      calls += 1;
      return mediaResponse(mp4Buffer('media-too-large'));
    }
  });
  assert.equal(result.status, 'FILE_TOO_LARGE');
  assert.equal(calls, 1);
});

test('loadLocalMp4 membaca fail contoh MP4 tempatan dengan had saiz', async t => {
  const directory = await fs.mkdtemp(path.join(os.tmpdir(), 'kirin-discord-mp4-'));
  t.after(() => fs.rm(directory, { recursive: true, force: true }));
  const filePath = path.join(directory, 'discord-video-test.mp4');
  const original = mp4Buffer('the-earlier-tested-discord-clip');
  await fs.writeFile(filePath, original);

  const loaded = await loadLocalMp4(filePath, { maxBytes: 1024 });
  assert.equal(loaded.bytes, original.length);
  assert.deepEqual(loaded.buffer, original);
  assert.equal(loaded.contentType, 'video/mp4');
});

test('loadLocalMp4 menolak fail tempatan yang melebihi had sebelum dibaca', async t => {
  const directory = await fs.mkdtemp(path.join(os.tmpdir(), 'kirin-discord-mp4-'));
  t.after(() => fs.rm(directory, { recursive: true, force: true }));
  const filePath = path.join(directory, 'too-large.mp4');
  await fs.writeFile(filePath, mp4Buffer('this-file-is-over-the-test-limit'));

  await assert.rejects(
    () => loadLocalMp4(filePath, { maxBytes: 16 }),
    error => error.code === 'FILE_TOO_LARGE'
  );
});

test('loadLocalMp4 menolak fail yang bukan MP4 walaupun extension mp4', async t => {
  const directory = await fs.mkdtemp(path.join(os.tmpdir(), 'kirin-discord-mp4-'));
  t.after(() => fs.rm(directory, { recursive: true, force: true }));
  const filePath = path.join(directory, 'not-a-video.mp4');
  await fs.writeFile(filePath, 'plain text, not a media file');

  await assert.rejects(
    () => loadLocalMp4(filePath, { maxBytes: 1024 }),
    error => error.code === 'INVALID_MP4'
  );
});

test('uploadLocalMp4 memerlukan pengesahan hak sebelum membaca fail atau menghantar', async () => {
  let sent = false;
  const result = await uploadLocalMp4('missing-file.mp4', CHANNEL_ID, {
    token: TOKEN,
    fetchImpl: async () => { sent = true; return discordResponse(); }
  });

  assert.equal(result.status, 'RIGHTS_CONFIRMATION_REQUIRED');
  assert.equal(sent, false);
});

test('uploadLocalMp4 menghantar fail contoh tempatan sebagai attachment terus ke Discord', async t => {
  const directory = await fs.mkdtemp(path.join(os.tmpdir(), 'kirin-discord-mp4-'));
  t.after(() => fs.rm(directory, { recursive: true, force: true }));
  const filePath = path.join(directory, 'discord-video-test.mp4');
  const original = mp4Buffer('the-exact-local-test-clip');
  await fs.writeFile(filePath, original);

  let request;
  const result = await uploadLocalMp4(filePath, CHANNEL_ID, {
    confirmRights: true,
    token: TOKEN,
    maxBytes: 1024,
    fetchImpl: async (url, init) => {
      request = { url, init };
      return discordResponse();
    }
  });

  assert.equal(result.status, 'ATTACHMENT_SENT');
  assert.equal(result.source, 'local-file');
  assert.equal(result.filename, 'discord-video-test.mp4');
  assert.equal(result.bytes, original.length);
  assert.equal(request.url, 'https://discord.com/api/v10/channels/' + CHANNEL_ID + '/messages');
  assert.equal(request.init.method, 'POST');
  const form = request.init.body;
  const payload = JSON.parse(form.get('payload_json'));
  assert.equal(payload.content, 'discord-video-test');
  assert.equal(form.get('files[0]').name, 'discord-video-test.mp4');
  assert.deepEqual(Buffer.from(await form.get('files[0]').arrayBuffer()), original);
});

test('uploadLocalMp4 tidak menghantar apa-apa jika fail contoh melebihi had', async t => {
  const directory = await fs.mkdtemp(path.join(os.tmpdir(), 'kirin-discord-mp4-'));
  t.after(() => fs.rm(directory, { recursive: true, force: true }));
  const filePath = path.join(directory, 'discord-video-test.mp4');
  await fs.writeFile(filePath, mp4Buffer('this-file-is-over-the-test-limit'));
  let sent = false;

  const result = await uploadLocalMp4(filePath, CHANNEL_ID, {
    confirmRights: true,
    token: TOKEN,
    maxBytes: 16,
    fetchImpl: async () => { sent = true; return discordResponse(); }
  });

  assert.equal(result.status, 'FILE_TOO_LARGE');
  assert.equal(sent, false);
});

test('mod fail tempatan boleh dimuatkan tanpa youtube-playback-experiment.js', async t => {
  const directory = await fs.mkdtemp(path.join(os.tmpdir(), 'kirin-attachment-standalone-'));
  t.after(() => fs.rm(directory, { recursive: true, force: true }));

  const experimentDirectory = path.join(directory, 'src', 'experiments');
  const dotenvDirectory = path.join(directory, 'node_modules', 'dotenv');
  await fs.mkdir(experimentDirectory, { recursive: true });
  await fs.mkdir(dotenvDirectory, { recursive: true });

  const originalModulePath = require.resolve('../src/experiments/youtube-discord-attachment-experiment');
  const standaloneModulePath = path.join(experimentDirectory, 'youtube-discord-attachment-experiment.js');
  await fs.copyFile(originalModulePath, standaloneModulePath);
  await fs.writeFile(
    path.join(dotenvDirectory, 'index.js'),
    'module.exports = { config: () => ({ parsed: {} }) };'
  );

  const filePath = path.join(directory, 'discord-video-test.mp4');
  const bytes = mp4Buffer('standalone-local-upload');
  await fs.writeFile(filePath, bytes);

  const runner = [
    'global.fetch = async (url, init) => ({',
    '  ok: true, status: 200,',
    '  async json() { return { id: "987654321098765432" }; }',
    '});',
    'const moduleUnderTest = require(process.argv[1]);',
    'moduleUnderTest.uploadLocalMp4(process.argv[2], process.argv[3], {',
    '  confirmRights: true, token: "test-token"',
    '}).then(result => {',
    '  process.stdout.write(JSON.stringify({ status: result.status, filename: result.filename }));',
    '  if (result.status !== "ATTACHMENT_SENT") process.exitCode = 1;',
    '}).catch(error => {',
    '  process.stderr.write(String(error.stack || error));',
    '  process.exitCode = 1;',
    '});'
  ].join('\n');

  const output = execFileSync(process.execPath, [
    '-e', runner, standaloneModulePath, filePath, CHANNEL_ID
  ], {
    cwd: directory,
    encoding: 'utf8',
    timeout: 10_000,
    windowsHide: true
  });

  assert.deepEqual(JSON.parse(output), {
    status: 'ATTACHMENT_SENT',
    filename: 'discord-video-test.mp4'
  });
});

