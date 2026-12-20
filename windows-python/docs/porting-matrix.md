# Windows Node.js → Python porting matrix

This audit is based on the current `windows/src/` modules, `windows/package.json`, the Windows roadmap, and the Desktop runtime packager.

## Ported into Python

| Existing Node.js source | Carried contract / behavior | Python implementation |
|---|---|---|
| `music-playlist.js` | YouTube host rules, finite playlist detection, Mix/radio exclusion, metadata filtering, track mapping, order and duplicate behavior | `src/core/youtube_playlist.py` — unit tested |
| `music.js` playlist metadata process | Flat playlist options, timeout and size limits, bounded stderr, JSON parsing and process cleanup | `src/services/yt_dlp.py` — async, shell-free subprocess adapter with Windows Job Object / POSIX process-group cleanup; Linux validates the full worker; hosted Windows Popen/reader-thread integration is currently skipped due runner Ctrl-C; the basic Discord queue/player command bridge is now connected; full music panel, autoplay, session recovery and live reconnect acceptance remain TODO |
| `presence.js` activity policy | Activity types, text/interval validation, default config, chat labels/durations, activity priority and idle rotation | `src/core/presence_policy.py` — unit tested |
| `presence.js` runtime manager | Manual/Auto behavior, Voice reconnect > music request > playback > chat priority, chat expiry, idle rotation and serialized updates | `src/runtime/presence.py` plus `src/runtime/discord_client.py` — typing/message hooks, queue snapshot provider, music-request events and Discord activity updates are connected; playback callback refresh and reconnect-state recovery still need live acceptance |
| `music-store.js` | Default guild settings, legacy color migration, history, favorites, saved playlists, statistics and current/last sessions | `src/storage/music_store.py` — retains `guilds` / `users` JSON contract and uses atomic process-safe storage |
| `music-colors.js` | Default HEX skin, RGB palette order, color index wrapping, static HEX parsing and cancelled request red | `src/core/music_colors.py` — pure and adapter-independent color selection functions |
| `music-lyrics.js` (pure core) | Unicode-aware match scores, Japanese text matching, provider ranking, candidate validation, LRC conversion and page splitting | `src/core/music_lyrics.py` — no network or Discord dependency; HTTP/cache integration remains TODO |
| `level-rewards.js` (tier rules only) | Twenty fixed reward tiers, legacy role names, XP-to-level formula, tier threshold selection and five-item pages | `src/core/level_rewards.py` — role creation, permissions, Discord role sync and notifications remain unported |
| `prefix.js` (parser rules only) | Default prefix, 1–3 symbol validation, escaped custom prefix matching and command/argument extraction | `src/core/prefix.py` — guild persistence, permission checks and Discord replies remain unported |
| `anime-cards.js` / `anilist-feed.js` | HTML cleanup, safe text rendering, AniList IDs/URLs, airing-card fields and final-episode detection | `src/core/anime_data.py`, `src/services/anilist.py`, `src/runtime/anime_integrations.py` — feed polling, Discord cards, subscriptions and discovery commands are wired; live guild acceptance remains WIP |
| `runtime-lock.js` | PID file, stale PID cleanup, single-instance acquisition and release | `src/runtime_lock.py` — same `.kirin-runtime.lock` name and PID text contract |
| `store.js` | Per-guild settings merge and per-user warning add/read/clear behavior | `src/storage/settings_warning_store.py` — keeps separate `settings.json` / `warnings.json` files and uses atomic process-safe updates |
| JSON writing patterns | Durable replacement, defaults, validation and serialized read-modify-write behavior | `src/storage/json_store.py` — shared atomic JSON file store |
| Startup configuration | `DISCORD_TOKEN`, `FFMPEG_PATH`, `YTDLP_PATH`, `BOT_TIMEZONE` and data directory settings | `src/config.py` and `.env.example` — safe subset parser, no shell evaluation; token and API key redaction |
| L4D2 Publisher (`l4d2.js`, `l4d2-commands.js`) | Manual map and add-on posts, metadata cards, optional Workshop links and image attachments | `src/runtime/publishers.py` — Pycord `/l4d2 map and /l4d2 addon`, Manage Server guard, safe HTTP(S) links, upload validation and channel permission checks; Discord guild acceptance remains WIP |
| Adult Publisher (`adult-publisher.js`, `adult-link-preview.js`, `adult-commands.js`) | Manual 18+ cosplay/manga/video posts and bounded Open Graph preview | `src/core/publisher_policy.py` and `src/runtime/publishers.py` — allowlisted preview hosts, redirect/DNS checks, body/time limits, NSFW-only destination and Manage Server guard; live acceptance remains WIP |
| Auto-Link Publisher (`auto-link-publisher.js`) | Automatic Adult/L4D2 cards, known-host classification, one-card-per-message and channel restrictions | `src/runtime/auto_link_publisher.py` plus `src/core/publisher_policy.py` — Gateway message hook, NSFW gate, L4D2 channel-name gate, allowlisted preview and mention-safe embeds; live acceptance remains WIP |
| Anime Tools / Compare (`anime-tools.js`, `anime-compare.js`, `anime-cards.js`) | AniList character/staff/anime lookup, random anime, airing countdown, AniList+MAL comparison and per-user watchlist | `src/services/anime_discovery.py`, `src/runtime/anime_tools.py` and existing `src/storage/feature_store.py` — Jikan rate limiting, linked MAL ID matching, bounded cards, user watchlist in compatible `features.json`; external API acceptance remains WIP |
| Rank Card Renderer (`rank-card.js`) | Current polished rank profile image, XP progress, tier label and paginated leaderboard PNG | `src/runtime/rank_cards.py` using Pillow, wired to `/rank` and `/leaderboard`; Discord image delivery and visual parity remain WIP |

## Reusable contracts; implementation still required

| Node.js area | What can be preserved | Remaining work |
|---|---|---|
| `advanced-store.js`, `feature-store.js` and feature-owned stores | Existing JSON field names, defaults, calculations and migration expectations | Port each store to typed services using `JsonStore`; add old-data fixtures and rollback tests |
| `music.js` runtime | Track schema, queue order, session checkpoint shape, playback options, user stats, DJ controls and per-guild player settings | `src/runtime/music_queue.py` ports atomic queue insertion, request IDs, loop/shuffle/volume, pause/resume, played/history statistics and session persistence. `src/core/music_search.py` and `src/services/yt_dlp.py` port audio-only search ranking, direct track metadata, playlists and best-audio URL extraction. `src/runtime/audio_source.py` builds the Pycord FFmpeg Opus source with Node-compatible filters, separate Karaoke Mode, 3-band EQ, seek and volume. `src/runtime/music_player.py` implements per-guild connect/move, callback handoff, bounded failed-track advance, AutoPlay, session checkpoint/restore, reconnect, Vote Skip, queue/voice-empty Idle Disconnect and 24/7-aware timer policy. `src/runtime/music_commands.py` registers playback, back, history/favourites/playlists, lyrics, statistics, DJ/24/7/request-channel settings, Vote Skip, audio filter/EQ/Karaoke and RGB/HEX player-skin controls. `src/runtime/music_panel.py` provides the interactive player, queue and track pickers, playlists, lyrics paging and audio/voice status. Operator command reference: `docs/music-runtime.md`. Full regression CI and controlled live Discord/FFmpeg acceptance remain WIP |
| KirinBackup (`kirin-backup.js`, `full-backup.js`, root `backup/`) | `.kbu` archive structure, manifest shape, allowlists, exclusions and restore rules | `src/backup/` implements portable `.kbu` create/read/inspect, manifest/checksum validation, Windows store adapters, staging, rollback and legacy ZIP conversion. Cross-runtime Node.js/Android fixtures remain outstanding |
| External APIs and feeds | Endpoints, request parameters, response mappings and deduplication keys | Replace Node SDKs / `rss-parser` with Python async HTTP/feed clients, bounded retries and scheduled tasks |
| Notification Center (notification-center.js) | Per-guild quiet-hours policy, timezone conversion, offline queue, attachments, retention, delivery log, heartbeat and operational commands | src/core/notification_policy.py, src/storage/notification_store.py and src/runtime/notifications.py implement the persisted queue, attachment staging, retry/expiry and startup recovery. Interactive Views are excluded from queued payloads because callbacks cannot be restored safely |
| Community and Advanced runtime families | AutoMod/moderation/tickets/suggestions and XP/voice/reminders/AI behaviours | src/runtime/community.py and src/runtime/advanced.py provide Pycord command/event adapters and contract tests; role reward synchronization and external API/live acceptance remain WIP |
| AniList and MyAnimeList (anilist.js, anilist-feed.js, mal-news.js) | AniList GraphQL queries, Japanese airing filters, 48-hour catch-up, personal/server subscriptions, episode dedupe, MAL RSS parsing, tag groups and article checkpoints | src/services/anilist.py, src/services/mal_news.py and src/runtime/anime_integrations.py provide polling, baseline, Discord embeds, pagination, safe mentions and discovery commands; live acceptance remains WIP |
| Social (`social.js`) | YouTube/Twitch/GitHub source registration, polling, deduplication and notifications | `src/services/social_sources.py`, `src/runtime/social_integrations.py`, `src/storage/notification_feed_store.py` — service, poller, commands and history store are wired; CI and live source acceptance remain WIP |

## Must be rewritten for Python

| Node.js implementation | Why it cannot be reused directly | Python boundary |
|---|---|---|
| `index.js`, `commands.js`, `deploy-commands.js`, `help.js`, `prefix.js` | Discord.js client, Gateway intents, events, interactions and cache are Node-specific | Rewrite with Pycord 2.8.1 (`discord.Bot` / `discord.ext.bridge.Bot`), with the client lifecycle, Gateway listeners, command registration, permissions, embeds, components and error handling kept behind Python adapters |
| `music.js` voice player and `music-panel.js` | `@discordjs/voice`, Discord.js collectors/components and Node child-process streams are runtime-specific | Pycord 2.8.1 voice adapter (optional voice extra with davey 0.1.5), async player, queue/session orchestration, FFmpeg lifecycle, interactive panel, AutoPlay and expanded slash/prefix commands are implemented. Regression CI for the full feature batch and controlled live reconnect/voice acceptance remain WIP |
| Node file/process utilities outside the ported contracts | `fs`, `path`, `process`, Node streams and timers are runtime-specific | `pathlib`, `json`, `os`, `asyncio`, subprocess and explicit task lifecycle |
| Legacy Node canvas internals outside active render paths | `@napi-rs/canvas` APIs cannot be imported into Python | Active rank profile and leaderboard PNG rendering are rebuilt with Pillow in `src/runtime/rank_cards.py`; remaining inactive canvas variants are not part of the active Node render path |
| `notification-feed.js` and the remaining portions of external integrations | These combine Discord payloads, Node dependencies, mutable state, polling loops and process lifecycle | Social, Video, Telegram Bridge, Health Watch, Auto-Link, Adult and L4D2 publishers now have Python runtime adapters; continue compatibility, security and live acceptance |
| Desktop control integration | Current Desktop controller injects hooks into Node `globalThis` | Define a versioned local IPC contract and implement it on both sides only after the Python bot runtime is ready |
| Packaging and release | Current Desktop packaging downloads Node and copies `windows/src/` plus `node_modules` | Separate Python package/installer/release workflow; keep current Desktop release workflow unchanged until acceptance |

## Recommended implementation order

1. Finish the Music runtime as one complete user-facing subsystem: playback/panel, history/favourites/playlists, lyrics/statistics, Vote Skip, Idle Disconnect, DJ/24/7 settings, request-channel policy, audio filters/EQ/Karaoke, RGB/HEX skin, AutoPlay, session resume/reconnect, full CI and controlled Discord playback tests.
2. Finish KirinBackup end-to-end, including cross-runtime Node.js/Android fixtures, restore safety and rollback.
3. Finish Community/Moderation/Tickets/AutoMod as a complete guild-tested subsystem.
4. Finish Advanced XP/Voice/AI/Reminders, including reward-role synchronization and live API acceptance.
5. Finish Notification Center end-to-end, including Discord delivery, recovery and failure-path acceptance.
6. Complete CI and live acceptance for AniList/MAL, Social, Video, Telegram and Health Watch; their Python runtime adapters are now wired.
7. Design Desktop IPC, Python packaging and release only after the large bot subsystems are functionally accepted.

Do not schedule additional isolated helper ports, cosmetic rewrites or non-blocking utility work ahead of these phases. Already completed helpers remain untouched unless a major feature exposes a real correctness dependency.

## Safety boundary

`windows/` remains the production Node.js source used by the current Desktop packager. Do not delete it, redirect Desktop to Python, share live data directories, or declare the Python bot production-ready while any runtime adapter above remains incomplete.

| Telegram Bridge (telegram-bridge.js) | Bot API polling, source discovery, queue, media and delivery checkpoints | windows-python/src/services/telegram_api.py, src/storage/telegram_store.py and src/runtime/telegram_bridge.py — ported and covered by regression tests; live bot/channel acceptance remains WIP |
| Health Watch (health-watch.js) | Dependency probes, consecutive failure alerts and recovery notifications | windows-python/src/runtime/health_watch.py — yt-dlp, FFmpeg, AniList GraphQL and MAL RSS checks; live Error Log routing remains WIP |
| Video (`video.js`) | yt-dlp metadata lookup, video card, duration/views, thumbnail and information view | `src/services/yt_dlp.py`, `src/runtime/video.py` — metadata-only lookup and Discord card/control are wired; external source compatibility remains WIP |
