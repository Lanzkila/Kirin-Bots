CREATE TABLE IF NOT EXISTS sync_control (
  id INTEGER PRIMARY KEY CHECK (id = 1),
  owner_id TEXT,
  lease_token TEXT,
  lease_expires_at INTEGER NOT NULL DEFAULT 0
) STRICT;

INSERT OR IGNORE INTO sync_control (id, owner_id, lease_token, lease_expires_at)
VALUES (1, NULL, NULL, 0);

CREATE TABLE IF NOT EXISTS mal_news_feed (
  id INTEGER PRIMARY KEY CHECK (id = 1),
  fetched_at INTEGER NOT NULL,
  items_json TEXT NOT NULL,
  revision INTEGER NOT NULL DEFAULT 1
) STRICT;

CREATE TABLE IF NOT EXISTS mal_news_guilds (
  guild_id TEXT PRIMARY KEY,
  settings_json TEXT NOT NULL,
  updated_at INTEGER NOT NULL,
  revision INTEGER NOT NULL DEFAULT 1
) STRICT;

CREATE TABLE IF NOT EXISTS sync_records (
  namespace TEXT NOT NULL,
  record_key TEXT NOT NULL,
  payload_json TEXT NOT NULL,
  revision INTEGER NOT NULL DEFAULT 1,
  updated_at INTEGER NOT NULL,
  PRIMARY KEY (namespace, record_key)
) STRICT;
