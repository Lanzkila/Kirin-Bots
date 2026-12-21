# KirinBackup v1 — Portable Store Matrix

Date: 2026-12-18  
Status: Five shared core stores and five optional Windows extension stores are implemented and covered by Windows CI. Cross-platform binary fixtures and real-device restore acceptance remain open.

"Full" means every store registered by the archive's source adapter, not every persistent file or event in Kirin Bots. Each adapter exports an explicit allowlist; it never recursively copies the data directory.

## Shared core stores

| Logical store | Android source | Windows source | Portable data |
| --- | --- | --- | --- |
| `bot` | BotDataStore | `settings.json` + `warnings.json` | Approved guild setup fields and moderation warnings |
| `community` | CommunityDataStore + BotDataStore | `features.json` | AutoMod, suggestions/votes, tickets, moderation cases, role menus and channel/category settings |
| `leveling` | LevelingDataStore | `advanced.json` | XP, chat/voice XP, last chat, reward roles, counters and queued reminders |
| `music` | MusicDataStore | `music.json` | Persistent player settings, history, playlists, favourites and listening statistics |
| `anime_watchlist` | AnimeWatchlistDataStore | `features.json` | Per-user anime watchlists |

## Optional Windows extension stores

These IDs are written by the Windows adapter as optional archive entries. The current Android reader may skip unknown optional stores until its native adapter implements them; the five shared core stores remain independently restorable.

| Logical store | Windows source | Portable data | Explicitly excluded |
| --- | --- | --- | --- |
| `server_integrations` | `advanced.json` | RSS/GitHub feed definitions, AniList/MAL subscriptions and channels, level-reward role configuration | Polling keys/cursors, sent maps, runtime state |
| `social_subscriptions` | `advanced.json` `guilds.social` | YouTube, Twitch and GitHub source, target channel and optional role | `lastKey`, timestamps/checkpoints, errors, caches |
| `telegram_bridges` | `telegram.json` | Bridge-to-chat/channel mappings, title, type, enabled state and role | Telegram token, pending updates, seen chats, delivery cursors, attachments and errors |
| `notification_preferences` | `notification-center.json` | Quiet Hours enabled/start/end/timezone | Pending messages, retry queue, delivery history and attachment files |
| `presence_preferences` | `presence.json` | Manual activity, Auto mode and rotation interval | Discord Gateway/session/runtime state |

## Windows persistence ownership audit

| Native file / path | Owner module | Portable handling |
| --- | --- | --- |
| `settings.json`, `warnings.json` | `window-nodejs/src/store.js` | Shared `bot` store |
| `features.json` | `window-nodejs/src/feature-store.js` | Shared `community` and `anime_watchlist` stores |
| `advanced.json` | `window-nodejs/src/advanced-store.js` | Shared `leveling` plus optional server/social configuration |
| `music.json` | `window-nodejs/src/music-store.js` | Shared `music` store; active sessions are filtered |
| `telegram.json` | `window-nodejs/src/telegram-bridge.js` | Optional bridge configuration; queues/cursors remain local |
| `notification-center.json` | `window-nodejs/src/notification-center.js` | Optional Quiet Hours only; queue/history/attachments remain local |
| `notification-feed.json` | `window-nodejs/src/notification-feed.js` | Local event history; not portable |
| `presence.json` | `window-nodejs/src/presence.js` | Optional Manual/Auto preferences; runtime state is excluded |
| `.kirin-runtime.lock` | `window-nodejs/src/runtime-lock.js` | Ephemeral process safety lock; never portable |
| `notification-pending/` | Notification delivery runtime | Attachment files; local-only and excluded |

This inventory is based on the Windows source modules that create/read/write persistent data. Feature modules that delegate to `advanced-store.js`, `feature-store.js` or `music-store.js` do not create separate independent stores. Re-audit whenever a module adds a new persistent writer.

## Platform mapping and exclusions

The adapters translate different native shapes (Android playlist buckets under `playlists.users`, Windows playlist buckets at `guild.playlists`, Android watchlists as arrays and Windows watchlists as maps). Native filenames are not part of the public archive contract.

Never export Discord/OAuth tokens, API keys, passwords, `.env`, Android Keystore material, Windows Credential Manager data or OS-bound secrets. Active Music/Voice sessions, current queues, voice checkpoints, caches, logs, downloaded media, notification attachment files and temporary files remain local. `notification-feed.json` is local event history and is intentionally excluded.

Credentials must be re-entered through the existing secure credential interface after moving data to another device.

## Not registered

| Area | Known persistence/source | Current handling |
| --- | --- | --- |
| Notification event history | Windows `notification-feed.json` and Android social notification history | Local-only history; not portable |
| Notification pending/retry queues | Windows `notification-center.json`, `notification-pending/` | Local-only; excluded |
| Telegram pending update/media queue | Windows `telegram.json` | Local-only; excluded |
| Windows feature runtime state | Temporary role grants, pending deletes, AniList/MAL sent maps, feed cursors | Local-only; excluded |
| Android-specific stores beyond the shared five | Android notification, Telegram bridge, social/feed state, Presence | Audit/native mapping remains separate |

Legacy Windows ZIP v1 conversion is implemented as a read-only migration into `.kbu`; it imports only the explicitly allowlisted Windows JSON files. Legacy Android ZIP and server-scoped archive import remain separate work.

## Validation status

- Windows NodeJS adapter, ten-store create/inspect/restore, Windows legacy ZIP conversion, safety snapshots and rollback: passing in [Windows CI run #50238414084](https://github.com/Lanzkila/Kirin-Bots/actions/runs/50238414084).
- Android Kotlin writer/reader/restore and UI integration: source verification passed; immutable cross-platform fixtures and physical-device acceptance remain open.
- Windows Desktop uses the same Windows NodeJS adapter through the existing Tauri-managed runtime; physical-PC acceptance remains open.
