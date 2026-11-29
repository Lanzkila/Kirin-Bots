const { randomUUID } = require('node:crypto');

const FRESH_FEED_MS = 10 * 60_000;
const LEASE_MS = 150_000;
const OWNER_ID = 'windows-' + randomUUID();
const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));

function credentials() {
  const endpoint = String(process.env.KIRIN_SYNC_URL || '').trim().replace(/\/+$/, '');
  const token = String(process.env.KIRIN_SYNC_TOKEN || '').trim();
  return { endpoint, token, configured: Boolean(endpoint && token), partial: Boolean(endpoint) !== Boolean(token) };
}

function isConfigured() {
  const config = credentials();
  if (config.partial) throw new Error('KIRIN_SYNC_URL dan KIRIN_SYNC_TOKEN mesti diisi bersama.');
  return config.configured;
}

async function request(path, method = 'GET', body) {
  const config = credentials();
  if (!config.configured) throw new Error('Cloud Sync belum dikonfigurasi. Tetapkan KIRIN_SYNC_URL dan KIRIN_SYNC_TOKEN.');
  const response = await fetch(config.endpoint + path, {
    method,
    headers: {
      authorization: 'Bearer ' + config.token,
      accept: 'application/json',
      ...(body === undefined ? {} : { 'content-type': 'application/json' })
    },
    body: body === undefined ? undefined : JSON.stringify(body),
    signal: AbortSignal.timeout(12_000)
  });
  const payload = await response.json().catch(() => ({}));
  if (!response.ok || payload.ok === false) throw new Error(payload.error || 'Cloud Sync request failed (' + response.status + ').');
  return payload;
}

function exportGuild(settings) {
  return {
    channelId: settings.channelId || null,
    roleId: settings.roleId || null,
    lastGuid: settings.lastGuid || null,
    lastSeenAt: Number(settings.lastSeenAt || 0) || null
  };
}

function applyGuild(target, source) {
  target.channelId = source.channelId || null;
  target.roleId = source.roleId || null;
  target.lastGuid = source.lastGuid || null;
  target.lastSeenAt = Number(source.lastSeenAt || 0) || null;
  target.syncDirty = false;
  target.syncPending = {};
}

function serialiseItem(item) {
  const rawTags = Array.isArray(item.tags) ? item.tags : Array.isArray(item.categories) ? item.categories : [];
  const tags = rawTags.map(tag => typeof tag === 'string'
    ? { name: tag, group: 0 }
    : { name: String(tag?.name || ''), group: Number(tag?.group || 0) })
    .filter(tag => tag.name);
  return {
    title: String(item.title || ''),
    link: String(item.link || ''),
    guid: String(item.guid || item.link || ''),
    description: String(item.contentSnippet || item.content || item.description || '').replace(/<[^>]+>/g, ' ').slice(0, 5000),
    publishedAt: Number.isFinite(Date.parse(item.pubDate || item.isoDate)) ? Date.parse(item.pubDate || item.isoDate) : null,
    thumbnail: typeof item.thumbnail === 'string' ? item.thumbnail : item.thumbnail?.url || item.thumbnail?.$?.url || null,
    tags
  };
}

function hydrateItems(items) {
  return (Array.isArray(items) ? items : []).map(item => ({
    title: item.title,
    link: item.link,
    guid: item.guid,
    contentSnippet: item.description || '',
    description: item.description || '',
    pubDate: item.publishedAt ? new Date(item.publishedAt).toUTCString() : '',
    isoDate: item.publishedAt ? new Date(item.publishedAt).toISOString() : '',
    thumbnail: item.thumbnail || undefined,
    tags: Array.isArray(item.tags) ? item.tags : []
  }));
}

async function getState() {
  return request('/v1/mal-news/state');
}

async function syncGuilds(db) {
  if (!isConfigured()) return { configured: false, synced: 0 };
  const state = await getState();
  const remote = new Map((state.guilds || []).map(row => [row.guildId, row.settings || {}]));
  const localRoot = db.read();
  let synced = 0;

  for (const [guildId, guild] of Object.entries(localRoot.guilds || {})) {
    const local = guild.malNews;
    if (!local) continue;
    const remoteSettings = remote.get(guildId);
    const hasLocal = Boolean(local.channelId || local.roleId || local.lastGuid || local.lastSeenAt);
    if (local.syncDirty || (!remoteSettings && hasLocal)) {
      const queued = local.syncPending && Object.keys(local.syncPending).length
        ? local.syncPending
        : exportGuild(local);
      const patch = remoteSettings ? queued : exportGuild(local);
      const result = await request('/v1/mal-news/guild/' + guildId, 'PUT', { settings: patch });
      applyGuild(local, result.settings || { ...exportGuild(local), ...patch });
      synced++;
    } else if (remoteSettings) {
      applyGuild(local, remoteSettings);
      synced++;
    }
  }

  for (const [guildId, settings] of remote) {
    // Existing local MAL records were already merged above. Do not reapply the
    // pre-write snapshot here, or it could undo a successful local patch.
    if (localRoot.guilds?.[guildId]?.malNews) continue;
    const guild = db.guild(guildId);
    guild.malNews ||= {};
    applyGuild(guild.malNews, settings);
    synced++;
  }
  db.write();
  return { configured: true, synced, fetchedAt: state.feed?.fetchedAt || null, feedCount: state.feed?.items?.length || 0 };
}

async function saveGuild(db, guildId, settings, patch) {
  const pending = { ...(settings.syncPending || {}), ...(patch || exportGuild(settings)) };
  settings.syncPending = pending;
  settings.syncDirty = true;
  db.write();
  try {
    if (!isConfigured()) return false;
    const state = await getState();
    const exists = (state.guilds || []).some(row => row.guildId === guildId);
    const payload = exists ? pending : exportGuild(settings);
    const result = await request('/v1/mal-news/guild/' + guildId, 'PUT', { settings: payload });
    applyGuild(settings, result.settings || { ...exportGuild(settings), ...payload });
    db.write();
    return true;
  } catch (error) {
    db.write();
    console.warn('MAL News sync pending:', error.message);
    return false;
  }
}

async function updateCursor(db, guildId, settings) {
  return saveGuild(db, guildId, settings, {
    lastGuid: settings.lastGuid || null,
    lastSeenAt: Number(settings.lastSeenAt || 0) || null
  });
}

async function sharedFeed(loadLocal) {
  if (!isConfigured()) return loadLocal();
  let state = await getState();
  const lease = await request('/v1/mal-news/lease', 'POST', { ownerId: OWNER_ID, leaseMs: LEASE_MS });
  if (lease.acquired) state = await getState();

  const feed = state.feed;
  const fresh = feed && Number(feed.fetchedAt) > 0 && Date.now() - Number(feed.fetchedAt) < FRESH_FEED_MS;
  if (lease.acquired && !fresh) {
    const localItems = await loadLocal();
    const payload = localItems.slice(0, 100).map(serialiseItem);
    const published = await request('/v1/mal-news/feed', 'POST', { ownerId: OWNER_ID, leaseToken: lease.leaseToken, items: payload });
    return { items: hydrateItems(payload), fetchedAt: published.fetchedAt, source: 'local-load' };
  }
  if (feed && Array.isArray(feed.items)) {
    return { items: hydrateItems(feed.items), fetchedAt: feed.fetchedAt, source: 'cloud-cache' };
  }

  for (let attempt = 0; attempt < 10; attempt++) {
    await sleep(500);
    state = await getState();
    if (state.feed && Array.isArray(state.feed.items)) {
      return { items: hydrateItems(state.feed.items), fetchedAt: state.feed.fetchedAt, source: 'cloud-wait' };
    }
  }
  throw new Error('Belum ada snapshot MAL News dalam Cloud Sync. Tunggu platform pemegang lease memuatkan berita.');
}

async function syncNow(db) {
  if (!isConfigured()) return { configured: false, synced: 0 };
  const result = await syncGuilds(db);
  await request('/v1/mal-news/lease', 'POST', { ownerId: OWNER_ID, leaseMs: LEASE_MS });
  return result;
}

module.exports = {
  FRESH_FEED_MS,
  isConfigured,
  syncGuilds,
  saveGuild,
  updateCursor,
  sharedFeed,
  syncNow,
  serialiseItem,
  hydrateItems
};
