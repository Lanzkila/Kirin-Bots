const MAX_BODY_BYTES = 400_000;
const MAX_FEED_ITEMS = 100;
const MAX_LEASE_MS = 180_000;
const MIN_LEASE_MS = 90_000;

function json(data, status = 200) {
  return new Response(JSON.stringify(data), {
    status,
    headers: {
      "content-type": "application/json; charset=utf-8",
      "cache-control": "no-store",
      "x-content-type-options": "nosniff"
    }
  });
}

function error(message, status = 400) {
  return json({ ok: false, error: message }, status);
}

function validToken(request, env) {
  const expected = String(env.SYNC_API_TOKEN || "");
  if (expected.length < 32) return false;
  const supplied = request.headers.get("authorization") || "";
  return supplied === "Bearer " + expected;
}

async function readBody(request) {
  const raw = await request.text();
  if (new TextEncoder().encode(raw).byteLength > MAX_BODY_BYTES) {
    throw new Error("Request body is too large.");
  }
  try {
    return JSON.parse(raw);
  } catch {
    throw new Error("Invalid JSON body.");
  }
}

function safeGuildId(value) {
  const id = String(value || "");
  return /^\d{17,20}$/.test(id) ? id : null;
}

function safeArticle(value) {
  if (!value || typeof value !== "object") return null;
  const title = String(value.title || "").trim().slice(0, 1000);
  const link = String(value.link || "").trim();
  const guid = String(value.guid || link).trim().slice(0, 2048);
  let url;
  try { url = new URL(link); } catch { return null; }
  if (!title || !guid || url.protocol !== "https:" ||
      !["myanimelist.net", "www.myanimelist.net"].includes(url.hostname) ||
      !/^\/news\/\d+\/?$/.test(url.pathname)) return null;
  const publishedAt = Number(value.publishedAt || 0);
  return {
    title,
    link: "https://myanimelist.net" + url.pathname.replace(/\/$/, ""),
    guid,
    description: String(value.description || "").slice(0, 5000),
    publishedAt: Number.isFinite(publishedAt) && publishedAt > 0 ? Math.floor(publishedAt) : null,
    thumbnail: typeof value.thumbnail === "string" ? value.thumbnail.slice(0, 2048) : null,
    tags: Array.isArray(value.tags) ? value.tags.slice(0, 12).map(tag => ({
      name: String(tag?.name || "").slice(0, 80),
      group: Number(tag?.group || 0)
    })) : []
  };
}

async function loadState(env) {
  const [feed, guildRows, lease] = await Promise.all([
    env.DB.prepare("SELECT fetched_at, items_json, revision FROM mal_news_feed WHERE id = 1").first(),
    env.DB.prepare("SELECT guild_id, settings_json, updated_at, revision FROM mal_news_guilds ORDER BY guild_id").all(),
    env.DB.prepare("SELECT owner_id, lease_expires_at FROM sync_control WHERE id = 1").first()
  ]);
  let items = [];
  if (feed?.items_json) {
    try { items = JSON.parse(feed.items_json); } catch { items = []; }
  }
  const guilds = (guildRows?.results || []).map(row => {
    let settings = {};
    try { settings = JSON.parse(row.settings_json); } catch {}
    return { guildId: row.guild_id, settings, updatedAt: row.updated_at, revision: row.revision };
  });
  return {
    ok: true,
    feed: feed ? { fetchedAt: feed.fetched_at, revision: feed.revision, items } : null,
    guilds,
    lease: lease ? { ownerId: lease.owner_id, expiresAt: lease.lease_expires_at } : null
  };
}

async function acquireLease(env, body) {
  const ownerId = String(body.ownerId || "").slice(0, 120);
  if (ownerId.length < 8) return error("Invalid sync owner.", 400);
  const leaseMs = Math.max(MIN_LEASE_MS, Math.min(MAX_LEASE_MS, Number(body.leaseMs) || MAX_LEASE_MS));
  const now = Date.now();
  const current = await env.DB.prepare(
    "SELECT owner_id, lease_token, lease_expires_at FROM sync_control WHERE id = 1"
  ).first();
  if (current?.owner_id === ownerId && Number(current.lease_expires_at) > now) {
    const expiresAt = now + leaseMs;
    await env.DB.prepare(
      "UPDATE sync_control SET lease_expires_at = ? WHERE id = 1 AND owner_id = ? AND lease_token = ?"
    ).bind(expiresAt, ownerId, current.lease_token).run();
    return json({ ok: true, acquired: true, leaseToken: current.lease_token, expiresAt });
  }
  if (!current || Number(current.lease_expires_at || 0) <= now) {
    const token = crypto.randomUUID();
    const expiresAt = now + leaseMs;
    await env.DB.prepare(
      "UPDATE sync_control SET owner_id = ?, lease_token = ?, lease_expires_at = ? WHERE id = 1 AND lease_expires_at <= ?"
    ).bind(ownerId, token, expiresAt, now).run();
    const after = await env.DB.prepare(
      "SELECT owner_id, lease_token, lease_expires_at FROM sync_control WHERE id = 1"
    ).first();
    if (after?.owner_id === ownerId && after?.lease_token === token) {
      return json({ ok: true, acquired: true, leaseToken: token, expiresAt: after.lease_expires_at });
    }
  }
  const after = await env.DB.prepare(
    "SELECT owner_id, lease_expires_at FROM sync_control WHERE id = 1"
  ).first();
  return json({ ok: true, acquired: false, ownerId: after?.owner_id || null, expiresAt: after?.lease_expires_at || 0 });
}

async function publishFeed(env, body) {
  const ownerId = String(body.ownerId || "");
  const leaseToken = String(body.leaseToken || "");
  const row = await env.DB.prepare(
    "SELECT owner_id, lease_token, lease_expires_at FROM sync_control WHERE id = 1"
  ).first();
  const now = Date.now();
  if (!row || row.owner_id !== ownerId || row.lease_token !== leaseToken || Number(row.lease_expires_at) <= now) {
    return error("Feed lease expired or is owned by another platform.", 409);
  }
  if (!Array.isArray(body.items) || body.items.length > MAX_FEED_ITEMS) return error("Invalid feed item list.", 400);
  const items = body.items.map(safeArticle).filter(Boolean);
  const itemsJson = JSON.stringify(items);
  if (itemsJson.length > MAX_BODY_BYTES - 1024) return error("Feed snapshot is too large.", 413);
  await env.DB.prepare(
    "INSERT INTO mal_news_feed (id, fetched_at, items_json, revision) VALUES (1, ?, ?, 1) " +
    "ON CONFLICT(id) DO UPDATE SET fetched_at = excluded.fetched_at, items_json = excluded.items_json, revision = mal_news_feed.revision + 1"
  ).bind(now, itemsJson).run();
  await env.DB.prepare(
    "UPDATE sync_control SET lease_expires_at = ? WHERE id = 1 AND owner_id = ? AND lease_token = ?"
  ).bind(now + MAX_LEASE_MS, ownerId, leaseToken).run();
  return json({ ok: true, fetchedAt: now, count: items.length });
}

async function updateGuild(env, guildId, body) {
  const safeId = safeGuildId(guildId);
  if (!safeId) return error("Invalid Discord server ID.", 400);
  const patch = body?.settings && typeof body.settings === "object" ? body.settings : body;
  const row = await env.DB.prepare(
    "SELECT settings_json, revision FROM mal_news_guilds WHERE guild_id = ?"
  ).bind(safeId).first();
  let current = {};
  if (row?.settings_json) {
    try { current = JSON.parse(row.settings_json); } catch {}
  }
  const next = { ...current };
  for (const key of ["channelId", "roleId"]) {
    if (Object.prototype.hasOwnProperty.call(patch, key)) {
      const value = patch[key];
      next[key] = value == null || value === "" ? null : String(value).slice(0, 24);
    }
  }
  if (Object.prototype.hasOwnProperty.call(patch, "lastSeenAt")) {
    const incomingAt = patch.lastSeenAt == null ? 0 : Number(patch.lastSeenAt);
    const currentAt = Number(current.lastSeenAt || 0);
    if (Number.isFinite(incomingAt) && incomingAt >= currentAt) {
      next.lastSeenAt = incomingAt > 0 ? Math.floor(incomingAt) : null;
      if (Object.prototype.hasOwnProperty.call(patch, "lastGuid")) {
        next.lastGuid = patch.lastGuid == null ? null : String(patch.lastGuid).slice(0, 2048);
      }
    }
  } else if (Object.prototype.hasOwnProperty.call(patch, "lastGuid") && !current.lastGuid) {
    next.lastGuid = patch.lastGuid == null ? null : String(patch.lastGuid).slice(0, 2048);
  }
  const now = Date.now();
  await env.DB.prepare(
    "INSERT INTO mal_news_guilds (guild_id, settings_json, updated_at, revision) VALUES (?, ?, ?, 1) " +
    "ON CONFLICT(guild_id) DO UPDATE SET settings_json = excluded.settings_json, updated_at = excluded.updated_at, revision = mal_news_guilds.revision + 1"
  ).bind(safeId, JSON.stringify(next), now).run();
  return json({ ok: true, guildId: safeId, settings: next });
}

async function genericSync(env, request, namespace, recordKey) {
  if (!/^[a-z0-9._-]{1,64}$/i.test(namespace) || !/^[a-z0-9._:-]{1,160}$/i.test(recordKey)) {
    return error("Invalid sync namespace or key.", 400);
  }
  if (request.method === "GET") {
    const row = await env.DB.prepare(
      "SELECT payload_json, revision, updated_at FROM sync_records WHERE namespace = ? AND record_key = ?"
    ).bind(namespace, recordKey).first();
    if (!row) return json({ ok: true, record: null });
    let payload = null;
    try { payload = JSON.parse(row.payload_json); } catch {}
    return json({ ok: true, record: { payload, revision: row.revision, updatedAt: row.updated_at } });
  }
  if (request.method === "PUT") {
    const body = await readBody(request);
    if (!Object.prototype.hasOwnProperty.call(body, "payload")) return error("Sync payload is required.", 400);
    const payloadJson = JSON.stringify(body.payload);
    if (payloadJson.length > MAX_BODY_BYTES) return error("Sync record is too large.", 413);
    const now = Date.now();
    const expected = Number.isInteger(body.expectedRevision) ? body.expectedRevision : null;
    if (expected !== null) {
      const current = await env.DB.prepare(
        "SELECT revision FROM sync_records WHERE namespace = ? AND record_key = ?"
      ).bind(namespace, recordKey).first();
      const currentRevision = Number(current?.revision || 0);
      if (currentRevision !== expected) {
        return json({ ok: false, conflict: true, revision: currentRevision }, 409);
      }
      if (currentRevision === 0) {
        const inserted = await env.DB.prepare(
          "INSERT INTO sync_records (namespace, record_key, payload_json, revision, updated_at) VALUES (?, ?, ?, 1, ?) ON CONFLICT(namespace, record_key) DO NOTHING"
        ).bind(namespace, recordKey, payloadJson, now).run();
        if (Number(inserted.meta?.changes || 0) !== 1) return error("Sync record changed during write.", 409);
      } else {
        const updated = await env.DB.prepare(
          "UPDATE sync_records SET payload_json = ?, revision = revision + 1, updated_at = ? WHERE namespace = ? AND record_key = ? AND revision = ?"
        ).bind(payloadJson, now, namespace, recordKey, expected).run();
        if (Number(updated.meta?.changes || 0) !== 1) return error("Sync record changed during write.", 409);
      }
    } else {
      await env.DB.prepare(
        "INSERT INTO sync_records (namespace, record_key, payload_json, revision, updated_at) VALUES (?, ?, ?, 1, ?) " +
        "ON CONFLICT(namespace, record_key) DO UPDATE SET payload_json = excluded.payload_json, revision = sync_records.revision + 1, updated_at = excluded.updated_at"
      ).bind(namespace, recordKey, payloadJson, now).run();
    }
    const row = await env.DB.prepare(
      "SELECT revision, updated_at FROM sync_records WHERE namespace = ? AND record_key = ?"
    ).bind(namespace, recordKey).first();
    return json({ ok: true, revision: row.revision, updatedAt: row.updated_at });
  }
  return error("Method not allowed.", 405);
}


const GITHUB_REPOSITORY = "Lanzkila/Kirin-Bots";
const GITHUB_API_BASE = "https://api.github.com";
const UPDATE_ASSETS = {
  android: {
    checksumNames: new Set(["SHA256SUMS-ANDROID.txt", "SHA256SUMS.txt"]),
    apkNames(version) {
      return ["armeabi-v7a", "arm64-v8a", "x86", "x86_64", "universal"]
        .map(abi => "KirinBots-" + version + "-" + abi + ".apk");
    }
  },
  windows: {
    checksumNames: new Set(["SHA256SUMS-WINDOWS.txt", "SHA256SUMS.txt"]),
    installerName: "Kirin-Bots-Desktop-Setup.exe"
  }
};

function stableReleaseVersion(platform, tagName) {
  const pattern = platform === "android"
    ? /^v(\d+)\.(\d+)\.(\d+)$/
    : /^desktop-v(\d+)\.(\d+)\.(\d+)$/;
  const match = pattern.exec(String(tagName || ""));
  if (!match) return null;
  const parts = match.slice(1).map(part => Number(part));
  if (parts.some(part => !Number.isSafeInteger(part) || part < 0)) return null;
  return { text: parts.join("."), parts };
}

function compareVersionParts(left, right) {
  for (let index = 0; index < 3; index++) {
    if (left[index] !== right[index]) return left[index] - right[index];
  }
  return 0;
}

function selectLatestStableRelease(platform, releases) {
  if (!UPDATE_ASSETS[platform] || !Array.isArray(releases)) return null;
  const candidates = releases
    .filter(release => release && !release.draft && !release.prerelease)
    .map(release => ({ release, version: stableReleaseVersion(platform, release.tag_name) }))
    .filter(entry => entry.version)
    .sort((left, right) => compareVersionParts(right.version.parts, left.version.parts));
  return candidates[0] || null;
}

function isAllowedUpdateAsset(platform, version, assetName) {
  const config = UPDATE_ASSETS[platform];
  if (!config) return false;
  if (config.checksumNames.has(assetName)) return true;
  if (platform === "android") return config.apkNames(version).includes(assetName);
  return assetName === config.installerName;
}

async function githubRequest(env, path, accept = "application/vnd.github+json", options = {}) {
  const token = String(env.GITHUB_RELEASES_TOKEN || "").trim();
  if (token.length < 20) {
    throw new Error("The private GitHub release proxy is not configured. Set GITHUB_RELEASES_TOKEN on the Worker.");
  }
  return fetch(GITHUB_API_BASE + path, {
    ...options,
    headers: {
      "Accept": accept,
      "Authorization": "Bearer " + token,
      "User-Agent": "Kirin-Bots-Update-Proxy",
      "X-GitHub-Api-Version": "2022-11-28",
      ...(options.headers || {})
    }
  });
}

async function loadLatestStableRelease(env, platform) {
  if (!UPDATE_ASSETS[platform]) return null;
  const response = await githubRequest(
    env,
    "/repos/" + GITHUB_REPOSITORY + "/releases?per_page=100"
  );
  if (!response.ok) {
    throw new Error("GitHub release listing failed with HTTP " + response.status + ".");
  }
  const releases = await response.json();
  if (!Array.isArray(releases)) throw new Error("GitHub returned an invalid release list.");

  return selectLatestStableRelease(platform, releases);
}

async function loadStableReleaseByTag(env, platform, tagName) {
  const version = stableReleaseVersion(platform, tagName);
  if (!version) return null;
  const response = await githubRequest(
    env,
    "/repos/" + GITHUB_REPOSITORY + "/releases/tags/" + encodeURIComponent(tagName)
  );
  if (response.status === 404) return null;
  if (!response.ok) {
    throw new Error("GitHub release lookup failed with HTTP " + response.status + ".");
  }
  const release = await response.json();
  if (!release || release.draft || release.prerelease ||
      stableReleaseVersion(platform, release.tag_name)?.text !== version.text) {
    return null;
  }
  return { release, version };
}

async function updateReleaseMetadata(env, platform) {
  const entry = await loadLatestStableRelease(env, platform);
  if (!entry) return json({ ok: true, release: null });

  const { release } = entry;
  const assets = Array.isArray(release.assets) ? release.assets : [];
  const allowedAssets = assets
    .filter(asset => Number.isSafeInteger(asset.id) && asset.id > 0 &&
      Number.isSafeInteger(asset.size) && asset.size > 0 &&
      isAllowedUpdateAsset(platform, entry.version.text, String(asset.name || "")))
    .map(asset => ({
      id: asset.id,
      name: String(asset.name),
      size: asset.size
    }));

  return json({
    ok: true,
    release: {
      version: entry.version.text,
      tagName: release.tag_name,
      releaseNotes: String(release.body || "").slice(0, 12000),
      publishedAt: release.published_at || null,
      assets: allowedAssets
    }
  });
}

async function proxyStableReleaseAsset(request, env, platform, tagName, assetId) {
  if (request.method !== "GET") return error("Method not allowed.", 405);
  if (!/^\d{1,20}$/.test(assetId)) return error("Invalid update asset ID.", 400);

  const entry = await loadStableReleaseByTag(env, platform, tagName);
  if (!entry) return error("The requested stable release is not available.", 404);

  const assets = Array.isArray(entry.release.assets) ? entry.release.assets : [];
  const asset = assets.find(item => String(item.id) === assetId);
  if (!asset || !isAllowedUpdateAsset(platform, entry.version.text, String(asset.name || ""))) {
    return error("The requested asset is not part of this stable application release.", 404);
  }

  const response = await githubRequest(
    env,
    "/repos/" + GITHUB_REPOSITORY + "/releases/assets/" + assetId,
    "application/octet-stream",
    { redirect: "manual" }
  );

  if ([301, 302, 303, 307, 308].includes(response.status)) {
    const location = response.headers.get("location");
    if (!location) return error("GitHub did not provide a signed asset URL.", 502);
    let target;
    try { target = new URL(location); } catch { return error("GitHub returned an invalid asset URL.", 502); }
    const allowedHost = target.protocol === "https:" &&
      (target.hostname.endsWith(".githubusercontent.com") ||
       target.hostname === "github-cloud.s3.amazonaws.com");
    if (!allowedHost) return error("GitHub returned an untrusted asset redirect.", 502);
    return new Response(null, {
      status: 302,
      headers: {
        "location": target.toString(),
        "cache-control": "no-store",
        "referrer-policy": "no-referrer",
        "x-content-type-options": "nosniff"
      }
    });
  }

  if (!response.ok || !response.body) {
    return error("GitHub release asset download failed with HTTP " + response.status + ".", 502);
  }

  const headers = new Headers({
    "cache-control": "no-store",
    "x-content-type-options": "nosniff",
    "content-type": response.headers.get("content-type") || "application/octet-stream"
  });
  const length = response.headers.get("content-length");
  if (length) headers.set("content-length", length);
  return new Response(response.body, { status: 200, headers });
}

export default {
  async fetch(request, env) {
    if (!validToken(request, env)) {
      const missing = String(env.SYNC_API_TOKEN || "").length < 32;
      return error(missing ? "Sync service is not configured." : "Unauthorized.", missing ? 503 : 401);
    }
    const url = new URL(request.url);
    const path = url.pathname.replace(/\/$/, "");
    try {
      const updateMetadataMatch = path.match(/^\/v1\/app-updates\/(android|windows)$/);
      if (updateMetadataMatch) {
        if (request.method !== "GET") return error("Method not allowed.", 405);
        if (String(env.GITHUB_RELEASES_TOKEN || "").trim().length < 20) {
          return error("The private GitHub release proxy is not configured.", 503);
        }
        return await updateReleaseMetadata(env, updateMetadataMatch[1]);
      }
      const updateAssetMatch = path.match(/^\/v1\/app-updates\/(android|windows)\/releases\/([^/]+)\/assets\/(\d+)$/);
      if (updateAssetMatch) {
        if (String(env.GITHUB_RELEASES_TOKEN || "").trim().length < 20) {
          return error("The private GitHub release proxy is not configured.", 503);
        }
        return await proxyStableReleaseAsset(
          request,
          env,
          updateAssetMatch[1],
          decodeURIComponent(updateAssetMatch[2]),
          updateAssetMatch[3]
        );
      }
      if (!env.DB) return error("Database binding is missing.", 503);
      if (path === "/v1/health" && request.method === "GET") {
        return json({ ok: true, service: "kirin-bots-sync", time: Date.now() });
      }
      if (path === "/v1/mal-news/state" && request.method === "GET") return json(await loadState(env));
      if (path === "/v1/mal-news/lease" && request.method === "POST") return acquireLease(env, await readBody(request));
      if (path === "/v1/mal-news/feed" && request.method === "POST") return publishFeed(env, await readBody(request));
      const guildMatch = path.match(/^\/v1\/mal-news\/guild\/(\d{17,20})$/);
      if (guildMatch && request.method === "PUT") return updateGuild(env, guildMatch[1], await readBody(request));
      const genericMatch = path.match(/^\/v1\/sync\/([^/]+)\/([^/]+)$/);
      if (genericMatch) return genericSync(env, request, decodeURIComponent(genericMatch[1]), decodeURIComponent(genericMatch[2]));
      return error("Not found.", 404);
    } catch (cause) {
      return error(cause instanceof Error ? cause.message : "Sync request failed.", 400);
    }
  }
};

export { stableReleaseVersion, compareVersionParts, selectLatestStableRelease, isAllowedUpdateAsset };
