# Kirin Bots KirinBackup Format (`.kbu`)

Status: .kbu v1 contract, five shared core stores, and five optional Windows extension stores are implemented. Windows ten-store Create/Inspect/Restore, legacy Windows ZIP conversion, older-archive preservation, source checks and bot tests pass in [Windows CI #50238414084](https://github.com/Lanzkila/Kirin-Bots/actions/runs/50238414084). Android/Windows optional-store parity, immutable cross-platform fixtures and real-device acceptance remain open.

## 1. Purpose

`.kbu` means **KirinBots.KirinBackup** and is the canonical portable backup format for Kirin Bots Android and Windows. It replaces platform-specific full-backup ZIP layouts over time and provides one validated container for full-app backups and server-scoped configuration backups.

The file is a standard ZIP/ZIP64 archive with the `.kbu` extension. ZIP tools can inspect its contents, but Kirin Bots must validate the manifest and checksums before offering import or restore.

## 2. Archive layout

```text
KirinBots.kbu
├── manifest.json
├── checksums.sha256
├── metadata/
│   └── readme.txt
└── data/
    ├── stores/
    │   ├── bot.json
    │   ├── community.json
    │   ├── leveling.json
    │   ├── music.json
    │   ├── notifications.json
    │   ├── advanced.json
    │   └── ...
    └── guilds/
        └── <guild-id>/
            └── ...
```

`manifest.json` and `checksums.sha256` are mandatory. `metadata/readme.txt` is optional. A full backup stores approved persistent stores under `data/stores/`; a server-scoped backup stores only the selected server's approved sections under `data/guilds/<guild-id>/`. A backup must never contain both scopes unless a future format version explicitly defines that behavior.

## 3. Manifest schema

Example:

```json
{
  "format": "kirinbots.kirinbackup",
  "formatVersion": 1,
  "minimumReaderVersion": 1,
  "createdAtUtc": "2026-12-16T09:30:00Z",
  "app": {
    "name": "Kirin Bots",
    "version": "0.3.17"
  },
  "sourcePlatform": "android",
  "scope": {
    "type": "full",
    "guildId": null
  },
  "compression": "zip-deflate",
  "encryption": {
    "algorithm": "none"
  },
  "entries": [
    {
      "path": "data/stores/music.json",
      "storeId": "music",
      "schemaVersion": 1,
      "contentType": "application/json",
      "size": 2048,
      "sha256": "<64 lowercase hexadecimal characters>",
      "required": false
    }
  ]
}
```

Rules:
- `format` must equal `kirinbots.kirinbackup` and `formatVersion` must equal a supported integer version.
- `sourcePlatform` is `android` or `windows`; it describes the writer, not the only platform allowed to restore the file.
- `scope.type` is `full` or `server`. `guildId` is null for `full` and a valid Discord snowflake string for `server`.
- All timestamps are UTC RFC 3339 strings. All payload JSON is UTF-8 without a BOM.
- Every payload entry has a normalized relative `path`, non-negative uncompressed `size`, SHA-256 digest, content type and logical `storeId` or a documented asset identifier.
- `schemaVersion` belongs to the individual logical store and is independent of `formatVersion`.
- Unknown optional entries may be skipped and reported. An unknown required entry must stop restore before any live data is changed.

## 4. Checksum rules

`checksums.sha256` uses one UTF-8 line per file, sorted by normalized path:

```text
<sha256>  manifest.json
<sha256>  data/stores/music.json
```

It covers `manifest.json` and every payload/metadata file except `checksums.sha256` itself. The SHA-256 in each manifest entry must also match its payload. CRC32 supplied by ZIP is not an integrity substitute.

## 5. Portable store registry

Platform adapters map their native persistence files and storage APIs to stable logical store IDs and canonical archive paths. Every writer must use an explicit allowlist; a file's presence in a data directory is not permission to export it.

### Shared core stores

- `bot` — approved core bot/server settings and moderation warnings.
- `community` — moderation cases, warnings, tickets, suggestions, role menus and AutoMod configuration.
- `leveling` — XP, ranking, voice/chat XP, rewards, counters and portable reminders.
- `music` — playlists, favourites, history, statistics and persistent player settings.
- `anime_watchlist` — per-user anime watchlists.

These five IDs have Android Kotlin and Windows NodeJS adapters. Their native filenames/shapes are not part of the archive contract; platform adapters perform the schema mapping.

### Optional Windows extension stores

The Windows NodeJS adapter also writes the following IDs as optional entries. They are valid v1 registry extensions, but the current Android reader may skip them as unknown optional stores until Android-native mappings and tests are implemented:

- `server_integrations` — Windows RSS/GitHub feed definitions, AniList/MAL subscriptions/channels and level-reward role configuration. Polling cursors, sent maps and runtime state are excluded.
- `social_subscriptions` — YouTube, Twitch and GitHub source/channel/role subscriptions from `advanced.json`. Polling keys, timestamps, errors and caches are excluded.
- `telegram_bridges` — Telegram-to-Discord bridge configuration only. Tokens, pending updates, seen chats, delivery cursors, attachments and errors are excluded.
- `notification_preferences` — Quiet Hours settings only. Pending messages, retry queues, event history and attachment files are excluded.
- `presence_preferences` — Manual/Auto activity preferences and rotation interval. Discord Gateway sessions and runtime state are excluded.

Windows-only optional entries must have `required: false`. A reader that does not support one may skip it and report the skipped store; it must never fail the entire archive solely because of an unknown optional ID. Cross-platform behavior is not considered accepted until fixtures prove that each platform preserves or explicitly reports unsupported stores.

`notification-feed.json` is local notification event history, not a portable store. It is intentionally excluded. Windows legacy ZIP v1 conversion is a Windows-only read-only migration and imports only explicitly allowlisted JSON files; it does not define a legacy ZIP format for Android.

### Registry entry contract

Each registered store must declare its stable `storeId`, independent `schemaVersion`, canonical archive path, data scope (global, guild or mixed), required/optional status, portable-field allowlist, excluded-field rules, platform adapter mapping and tested restore migration. The registry must not infer IDs or portability from filenames at runtime.

### Audit and change rules

Before adding a store, inspect the code that creates and writes it on each platform. Record its owner module, native path/API, scope, schema, portable fields, excluded secrets/runtime fields, platform mapping and test coverage. Mark a store unsupported or platform-specific explicitly when there is no safe mapping; never silently omit it. Windows Desktop is a UI/controller only and does not own a separate backup store.
## 6. Security and exclusions

Version 1 does not export credentials and declares `encryption.algorithm` as `none`. Do not include or restore:

- Discord bot tokens, OAuth access/refresh tokens or manager credentials.
- Gemini, Twitch, Telegram or other API keys, passwords, client secrets or `.env` files.
- Android Keystore material, SharedPreferences used for secrets, Windows Credential Manager/DPAPI data or OS-bound encrypted blobs.
- Temporary files, locks, caches, logs, runtime event buffers, downloaded media or generated APK/EXE files.

After restore, the user must re-enter platform credentials in the existing secure credential store. Optional passphrase encryption is a future format extension and must not be claimed as supported until Android and Windows use the same tested cryptographic envelope.

## 7. Writer requirements

- Read only registered persistent stores; never recursively archive a whole data directory as an implicit allowlist.
- Capture a consistent snapshot. Flush/close active stores or use each store's safe snapshot API before reading it.
- Write to a temporary file, close it, reopen and validate the archive, verify every size/hash, then atomically rename it to `.kbu`.
- Do not delete old backups until the newly created archive has passed validation.
- Keep ZIP entry names normalized with `/`; reject duplicate paths and unsupported entry types.

## 8. Reader and restore requirements

- Inspect `manifest.json` before extracting any payload.
- Reject absolute paths, drive-letter paths, `..`, NUL bytes, backslash traversal, duplicate names, symlinks and entries outside the declared payload roots.
- Enforce configurable limits for entry count, total expanded size, per-entry size and compression ratio to mitigate ZIP bombs.
- Verify the checksum list, manifest entry size and per-entry SHA-256 before parsing or applying payloads.
- Parse and validate every supported JSON store, schema version and destination mapping before modifying live data.
- Show a restore preview listing stores to restore, stores to skip and any version migrations.
- Stop the bot runtime before applying a restore. Create a safety snapshot of current data first, stage all replacements, then apply atomically with rollback on failure.
- Never partially overwrite a live store when validation fails. Never import credentials or overwrite the platform's secure credential store.
- Cross-platform restore must report unsupported platform-specific sections rather than silently dropping them.

## 9. Legacy compatibility

The reader migration layer must recognize existing archives without changing their source files:

- Windows ZIP manifest `kirin-discord-bot-full-data-backup`, version 1 (`BACKUP-MANIFEST.json`).
- Android ZIP manifest `kirinbots-full-data-backup`, version 1 (`BACKUP-MANIFEST.json`).
- Existing Android server config JSON `kirin-bot-config`, versions 1 and 2.
- Any currently published/manual server-scoped ZIP wrapper around the Android config JSON.

Legacy archives are read-only import sources. New backups must always be written as `.kbu` v1. Legacy inputs must pass the same path, size, JSON and security checks as native v1 archives.

## 10. Platform implementation boundary

The backup format, manifest schema, store IDs, integrity rules and restore behavior are universal. Android and Windows keep native file-system, lifecycle and UI adapters:

- Android adapter: Kotlin; app-private files; existing Keystore-backed credential storage remains separate.
- Windows adapter: Node.js; `window-nodejs/data`; existing secure OS credential storage remains separate.
- Windows Desktop UI invokes the existing bot process and must not create a second persistence implementation.

Do not copy Node.js runtime code into Android. Interoperability is achieved by following this specification and sharing fixtures/tests, not by forcing one platform-specific runtime onto the other.

## 11. Raw reference core and platform consumers

The platform-independent reference package lives in the repository-root `backup/` directory. It owns the v1 archive mechanics and contract tests, not native data discovery or live-file restore.

Current raw-core responsibilities:
- Build and read the `.kbu` ZIP container.
- Validate the v1 manifest, archive path policy, entry limits, CRC32 and SHA-256 checksum list.
- Serialize store payloads as stable UTF-8 JSON.
- Validate an explicit store registry supplied by a platform adapter.
- Reject unknown required stores and report unknown optional stores when a supported-store list is supplied.

Platform responsibilities:
- Windows NodeJS calls the raw core and maps audited Windows stores to portable store snapshots.
- Android implements the same archive contract in Kotlin using the schema and shared test fixtures. NodeJS modules are not loaded into the Android process.
- Windows Desktop sends requests through the existing Windows bot runtime/control bridge. It does not bundle or execute a second backup engine.

The current raw writer emits bounded standard ZIP entries. The reader is designed for standard ZIP and ZIP64 central directories. ZIP64 output, immutable cross-platform binary fixtures and live restore are not marked complete until their dedicated tests pass. The raw core does not read arbitrary filesystem folders, discover credentials, apply a restore or modify live application data.

## 12. Versioning

`formatVersion` changes only when the archive/container contract changes. Individual `schemaVersion` values change when a logical store schema changes. Readers must use explicit, tested migrations; they must not guess based on filenames or app version strings.

Version 1 is intentionally unencrypted. Encryption, incremental/differential backups and media-library inclusion require a separately specified compatible extension.
