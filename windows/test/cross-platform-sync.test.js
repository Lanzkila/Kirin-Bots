const test = require('node:test');
const assert = require('node:assert/strict');
const sync = require('../src/cross-platform-sync');

const GUILD_ID = '123456789012345678';

test('cross-platform export uses the shared Android-compatible guild schema', () => {
  const payload = sync.exportGuild(GUILD_ID);
  assert.equal(payload.format, 'kirin-bot-config');
  assert.equal(payload.guildId, GUILD_ID);
  for (const name of [
    'bot-data.json',
    'community-data.json',
    'leveling-data.json',
    'music-data.json',
    'advanced-data.json',
    'anilist-data.json',
    'social-data.json',
    'rss-feed-data.json',
    'telegram-bridge-data.json',
    'notification-data.json'
  ]) assert.ok(payload.sections[name], 'missing shared section ' + name);

  assert.equal(payload.sections['mal-news-data.json'], undefined);
  assert.ok(Array.isArray(payload.sections['bot-data.json'].cases));
  assert.ok(payload.sections['bot-data.json'].roleMenus);
  assert.ok(Array.isArray(payload.sections['leveling-data.json'].rewardRoles));
  assert.ok(Object.hasOwn(payload.sections['leveling-data.json'], 'levelRewardsEnabled'));
});

test('global snapshot exports music favourites, anime watchlists and Telegram offsets', () => {
  const payload = sync.exportGlobal();
  assert.equal(payload.format, 'kirin-bot-global-state');
  assert.ok(payload.musicUsers && typeof payload.musicUsers === 'object');
  assert.ok(payload.watchlists && typeof payload.watchlists === 'object');
  assert.ok(payload.telegram && Object.hasOwn(payload.telegram, 'lastUpdateId'));
  assert.ok(Array.isArray(payload.telegram.seenChats));
  assert.ok(Array.isArray(payload.telegram.pending));
});

test('Cloud Sync stays optional until credentials are configured', async () => {
  const previousUrl = process.env.KIRIN_SYNC_URL;
  const previousToken = process.env.KIRIN_SYNC_TOKEN;
  delete process.env.KIRIN_SYNC_URL;
  delete process.env.KIRIN_SYNC_TOKEN;
  try {
    const result = await sync.syncAll({ guilds: { cache: new Map() } });
    assert.deepEqual(result, { configured: false, synced: 0, errors: [] });
  } finally {
    if (previousUrl === undefined) delete process.env.KIRIN_SYNC_URL;
    else process.env.KIRIN_SYNC_URL = previousUrl;
    if (previousToken === undefined) delete process.env.KIRIN_SYNC_TOKEN;
    else process.env.KIRIN_SYNC_TOKEN = previousToken;
  }
});

test('three-way merge preserves independent additions and propagates deletions', () => {
  const base = [
    { url: 'https://example.test/old' },
    { url: 'https://example.test/keep' }
  ];
  const local = [
    { url: 'https://example.test/keep' },
    { url: 'https://example.test/local-add' }
  ];
  const remote = [
    { url: 'https://example.test/old' },
    { url: 'https://example.test/keep' },
    { url: 'https://example.test/remote-add' }
  ];
  const merged = sync.mergeSnapshots(local, remote, base, true);
  assert.deepEqual(merged.map(item => item.url).sort(), [
    'https://example.test/keep',
    'https://example.test/local-add',
    'https://example.test/remote-add'
  ]);
});

test('three-way merge resolves a changed nested field and an independent deletion', () => {
  const base = { settings: { enabled: true, channelId: 'old' } };
  const local = { settings: { enabled: true } };
  const remote = { settings: { enabled: false, channelId: 'old' } };
  const merged = sync.mergeSnapshots(local, remote, base, true);
  assert.equal(merged.settings.enabled, false);
  assert.equal(Object.hasOwn(merged.settings, 'channelId'), false);
});

test('history entries with the same URL but different play times are retained', () => {
  const base = { history: [] };
  const local = { history: [{ url: 'https://example.test/song', playedAt: 100 }] };
  const remote = { history: [{ url: 'https://example.test/song', playedAt: 200 }] };
  const merged = sync.mergeSnapshots(local, remote, base, true);
  assert.deepEqual(merged.history.map(item => item.playedAt).sort(), [100, 200]);
});
