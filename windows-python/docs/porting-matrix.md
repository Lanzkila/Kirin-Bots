# Windows Node.js → Python porting matrix

This audit is based on the current `windows/src/` modules, `windows/package.json`, the existing Windows roadmap, and the Desktop runtime packager.

## Ported as Python core logic

| Existing Node.js source | What can carry over | Python status |
|---|---|---|
| `music-playlist.js` | YouTube host rules, finite-playlist detection, Mix/radio exclusion, metadata filtering, track field mapping, order and duplicate behavior | **PORTED** to `src/kirin_bot/core/youtube_playlist.py`; covered by unit tests |
| `presence.js` | Activity types, text/interval validation, default config shape, chat activity labels/durations, activity priority and idle rotation selection | **PORTED** as pure rules to `src/kirin_bot/core/presence_policy.py`; covered by unit tests |
| `music.js` playlist integration | Playlist entries are added in order, invalid items are skipped, requester statistics/session state are updated once | **RULES AUDITED; ADAPTER TODO** — queue mutation, statistics and session persistence must be implemented around the Python core |
| `presence.js` runtime manager | Manual/Auto behavior, priority rules, reconnect/playback/chat states | **RULES PORTED; MANAGER TODO** — Gateway updates, timer lifecycle, serialization and persistence must be rewritten |

## Reusable without copying JavaScript code

| Area | Reusable contract or behavior | Work still required |
|---|---|---|
| JSON stores (`store.js`, `advanced-store.js`, `feature-store.js`, `music-store.js`, and feature-owned stores) | Existing JSON field names, reviewed schemas, defaults and migration expectations | Implement Python validation, atomic writes, locking, backups and migration tests. Do not blindly share live session or queue files. |
| KirinBackup (`kirin-backup.js`, `full-backup.js`, root `backup/`) | `.kbu` archive format, manifest shape, allowlisted data fields, exclusions and restore safety requirements | Implement a Python reader/writer and cross-runtime fixtures. JavaScript implementation is not directly importable. |
| External APIs and feeds | Existing API endpoints, request parameters, mapping rules, deduplication keys and output semantics | Replace Node SDKs and `rss-parser` with Python HTTP/feed clients, retries, timeouts and async-safe scheduling. |
| Feature behavior | Moderation rules, XP calculations, rank ordering, quiet-hour rules, notification retention and Telegram bridge mappings | Port as domain services, then connect them to Python Discord objects and persistent stores. |
| YouTube tooling | Existing yt-dlp command options and normalized metadata contract | Keep yt-dlp as an external tool if still suitable; rewrite subprocess execution, cancellation, timeout and process cleanup in Python. |

## Must be rewritten for Python

| Node.js implementation | Why it cannot be reused directly | Python replacement boundary |
|---|---|---|
| `index.js`, `commands.js`, `deploy-commands.js`, `help.js`, `prefix.js` | Discord.js client, Gateway intents, events, interactions, cache and command APIs are Node-specific | New Discord client lifecycle, event listeners, slash/prefix commands, permissions, embeds, components and error handling |
| `music.js` voice runtime and `music-panel.js` | `@discordjs/voice`, Discord.js voice states, collectors, message components and Node child-process handling | New async voice adapter/player, queue/session manager, interaction views, FFmpeg source lifecycle and safe cancellation |
| `presence.js` manager | Discord.js `ClientUser.setActivity`, Node timers and Promise queue are not Python APIs | Python Discord Gateway adapter, `asyncio` tasks, serialized activity updates, shutdown cancellation and config store |
| Node file/process utilities | `fs`, `path`, `process`, `WeakMap`, Node streams and child-process handles are runtime-specific | `pathlib`, `json`, `os`, `asyncio`, Python subprocess/stream handling and cross-platform file locking |
| `rank-card.js`, `anime-cards.js`, `music-colors.js` rendering | `@napi-rs/canvas` and JavaScript canvas APIs cannot be imported into Python | Rebuild rendering with a selected Python image/vector library and pixel/layout tests |
| `advanced.js`, `anilist.js`, `mal-news.js`, `social.js`, `video.js`, `telegram-bridge.js`, `notification-center.js`, `health-watch.js` | These modules combine Node dependencies, Discord payloads, polling loops, mutable state and process lifecycle | Split each into domain logic, API adapter, Discord adapter and persistent store; port feature by feature |
| Desktop control integration | Current Desktop controller injects hooks into the Node runtime; `globalThis` contracts do not exist in Python | Define a versioned local IPC contract and implement it on both sides only after the Python runtime is ready |
| Packaging and release | Current Desktop packaging downloads Node and copies `windows/src/` plus `node_modules` | Separate Python packaging/build/release workflow; keep existing Desktop installer workflow unchanged until migration acceptance |

## Recommended implementation order

1. Finish tested pure-core ports and record behavior parity.
2. Add Python configuration/storage primitives and compatibility fixtures for existing JSON data.
3. Implement the Discord client, command routing and permission adapters.
4. Implement voice playback, yt-dlp/FFmpeg process management, queue persistence and playlist integration.
5. Implement Presence Gateway adapter and lifecycle management.
6. Port remaining features in bounded groups, with isolated tests for every service.
7. Implement `.kbu` compatibility and rollback tests.
8. Design Desktop IPC and packaging only after the Python bot can pass runtime parity tests.

## Safety boundary

`windows/` is still the production Node.js source used by the current Desktop packager. Do not delete it, redirect Desktop to Python, or declare the Python bot production-ready while any adapter/runtime section above remains incomplete.
