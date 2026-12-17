# KirinBackup v1 — Portable Store Matrix

Date: 2026-12-17  
Status: Initial five-store registry implemented; full persistent-store audit remains WIP.

This matrix defines exactly what the current .kbu v1 adapter exports. "Full" means all stores registered in this v1 allowlist; it does not mean every persistent feature module in Kirin Bots is included yet.

## Registered in v1

| Logical store | Android source | Windows source | Portable data |
| --- | --- | --- | --- |
| bot | bot-data.json via BotDataStore | settings.json + warnings.json | Approved guild setup fields and moderation warnings |
| community | community-data.json + cases/role menus in bot-data.json | features.json | AutoMod, suggestions/votes, tickets, moderation cases, role menus and channel/category settings |
| leveling | leveling-data.json | advanced.json | XP, chat/voice XP, last chat, reward roles, counters and queued reminders |
| music | music-data.json | music.json | Persistent player settings, history, playlists, favourites and listening statistics |
| anime_watchlist | anime-watchlist-data.json | features.json | Per-user anime watchlists |

The platform adapters translate different native shapes (Android playlist buckets under playlists.users, Windows playlist buckets at guild.playlists, Android watchlists as arrays and Windows watchlists as maps). Those native filenames/shapes are not part of the public archive contract.

## Explicit exclusions

- Discord bot tokens, OAuth credentials, API keys, passwords, .env values and OS-bound secure storage.
- Active Music/Voice sessions, current queues, voice checkpoints/session maps and temporary runtime state.
- Cache, logs, downloaded media, transient notification payload files and temporary files.
- Windows temporary role grants and pending deletion queues.
- Local-only fields not included in the store allowlists.

Credentials must be entered again through the existing secure credential interface after moving data to another device.

## Not in v1 — audit and mapping pending

These stores/features are deliberately not exported until their source schemas, credential boundaries and cross-platform counterparts are audited:

| Area | Known persistence/source | Current status |
| --- | --- | --- |
| Notifications and retry queues | Android notification stores; Windows notification-center.json and pending attachments | Not registered |
| Telegram bridge | Android Telegram bridge store; Windows telegram.json | Not registered; token/config fields require explicit secret filtering |
| AniList feed subscriptions/reminders | Android anilist-data.json; Windows feed logic and existing advanced feed state | Not registered |
| RSS / advanced feeds and deduplication | Windows advanced.json guild feeds / seen fields | Not registered |
| Social/feed event history | Android social feed store and Windows notification/social modules | Not registered |
| Presence settings and other feature-local state | Android and Windows platform stores | Audit pending |

A future store must have a stable ID, schema version, explicit portable-field allowlist, explicit exclusions, both platform mappings (or a documented unsupported platform result), tests and a restore migration before it is added to the registry.

## Validation status

- Windows NodeJS .kbu create/inspect/restore, safety snapshot and rollback tests: passing in [Windows CI run #50055768675](https://github.com/Lanzkila/Kirin-Bots/actions/runs/50055768675).
- Android Kotlin writer/reader/restore and UI integration: CI verification is running; cross-platform fixtures and physical-device acceptance remain open.
- Windows Desktop uses the Windows NodeJS adapter through the existing Tauri-managed bot runtime; Desktop CI and device acceptance remain open.
