# Kirin Bots — Windows Python

Status: **WIP — major Python ports are now wired for Music, Community/Moderation/Tickets, Advanced XP/Voice/AI, KirinBackup, Notification Center, AniList/MAL, Social, Video/YouTube, Telegram Bridge, Health Watch, L4D2/Adult publishers, Auto-Link, Anime Tools/Compare and Rank Cards. Automated CI is green; live Discord/API acceptance remains. Desktop parity is deferred.**

This is an isolated Python implementation under `windows-python/`. Its `src/` root mirrors the source-directory boundary used by `window-nodejs/src/`; Python modules live directly under `src/` without an extra package wrapper. It does not replace `window-nodejs/`, and it is not connected to `desktop/`. The existing Node.js bot remains the working runtime and the Desktop app continues to package that runtime.

<p align="center">
  <img src="https://img.shields.io/badge/Python-3.14.11%20(Voice)-3776AB?logo=python&logoColor=white" alt="Recommended Python 3.14.11 patch for Discord voice runtime">
  <img src="https://img.shields.io/badge/Core%20CI-3.11--3.15.3-3776AB?logo=python&logoColor=white" alt="Core test matrix Python 3.11 through 3.15.3">
</p>

<details>
<summary>Quick start — Windows PowerShell</summary>

Use **Python 3.14** for the full Discord and voice runtime. Pycord 2.8.1 supports Python 3.11–3.14; Python 3.15.3 is currently only suitable for the core test matrix, not the voice runtime.

### One-time setup

Run these commands from the repository root:

```powershell
Set-Location .\windows-python
py -3.14 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -e ".[voice]"
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
notepad .env
```

In `.env`, set `DISCORD_TOKEN` to your Discord bot token, then save the file. Keep `.env` private; it is ignored by Git. The other keys are optional unless you enable their related integrations.

If PowerShell blocks the activation script, allow it for the current terminal only, then activate again:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\.venv\Scripts\Activate.ps1
```

### Start the bot

Whenever you open a new PowerShell terminal, go to `windows-python`, activate the environment and run the bot:

```powershell
Set-Location .\windows-python
.\.venv\Scripts\Activate.ps1
kirin-bots
```

You can also start it with **one command without activating the environment** (run it from the `windows-python` folder):

```powershell
.\.venv\Scripts\python.exe -m runtime
```

That direct command is the closest Python equivalent to Node.js `npm start`. Press `Ctrl+C` to stop the bot; type `deactivate` after stopping if you activated the environment.

The setup above is required only once per checkout. Keep using the same `.venv`; do not recreate it every time. If dependencies change after a repository update, activate the environment and rerun `python -m pip install -e ".[voice]"`.

**Media tools:** Music playback also needs external `ffmpeg.exe` and `yt-dlp.exe`. On Windows, the runtime checks `D:\\MPCHC` and its common `bin` subfolders first, then searches `PATH`. You can override their locations with `FFMPEG_PATH` and `YTDLP_PATH` in `.env`.

</details>

<details>
<summary>Source layout</summary>

```text
src/
├── config.py
├── runtime_lock.py
├── backup/
├── core/
├── runtime/
├── services/
└── storage/
```

The four folders are Python packages. `config.py` and `runtime_lock.py` are top-level modules and are included in the built wheel.

</details>

<details>
<summary>Node.js module names</summary>

The Python module filenames follow the Node.js feature names where a direct counterpart exists. See the [Node.js → Python module map](docs/node-python-module-map.md) for the full file-by-file index.

</details>

<details>
<summary>Ported modules</summary>

- **YouTube playlist core:** validates YouTube / YouTube Music finite playlist URLs, excludes generated Mix/radio lists, and normalizes flat-playlist metadata while preserving order and intentional duplicates.
- **Dedicated YouTube player:** `/yt`, prefix `~yt` and `~youtube` validate one HTTPS YouTube video URL, normalize YouTube Music share links, post the original URL for Discord's native video preview, and place a separate Kirin metadata panel underneath. The panel includes channel, duration, maximum source resolution and a bot-owned REFRESH button. Live URLs keep the same native preview route; the separate Live Player panel remains disabled to match Node.js.
- **YouTube media policy:** the core module validates googlevideo CDN URLs, selects progressive MP4 formats with audio and video, enforces configurable source/upload limits, selects compression sources, maps Live lifecycle states and validates thumbnails/attachment filenames. The raw yt-dlp metadata adapter uses bounded process execution; generic `/video` remains separate.
- **YouTube MP4 compatibility sender:** `YouTubeRuntime.send_to_channel()` inspects oEmbed access and yt-dlp metadata, chooses a progressive MP4 format, downloads through a redirect-restricted googlevideo client, falls back to a bounded yt-dlp format download when a temporary CDN URL fails, and sends the file with a metadata panel. If the selected MP4 is over the upload limit, it uses a size-capped source download and four bounded FFmpeg compression attempts. The sender requires Attach Files; the existing `/video` and `/vid` commands remain independent.
- **YouTube Live compatibility helpers:** Live/upcoming/ended classification, viewer count and release-time metadata, a separate Live panel, and bot-owned REFRESH controls remain available through `send_live_link_to_channel()` and `refresh_live_panel()`. They are retained compatibility helpers; `/yt` continues using the native Discord preview path for every accepted YouTube URL, matching Node.js.


- **yt-dlp async adapter:** launches yt-dlp without a shell, applies a 90-second timeout and 32 MiB stdout cap, bounds captured stderr, validates JSON, and terminates the process tree on timeout, output overflow or cancellation (Windows uses a kill-on-close Job Object with bounded `taskkill /T /F` fallback; POSIX uses a new process group). Native async subprocess tests launch real Python child processes and verify success, timeout, output limits, task cancellation and parent/child cleanup on Windows and Linux. It also fetches bounded flat-playlist metadata, preserves the Node.js queue-card fields (title, URL, thumbnail and track count), resolves a single best-audio URL, fetches direct-track metadata and ranks up to 25 audio-only search candidates with the original Node scoring policy.
- **Presence core and manager:** preserves Manual/Auto rules, Voice reconnect > music request > playback > chat priority, typing/message durations, idle rotation, persisted settings, task cancellation and serialized activity callbacks. The Pycord adapter maps typing/message events, music queue snapshots and music-request activity into Presence updates. Owner-only `/presence set`, `/presence auto`, `/presence status` and `/presence reset` are registered; mode and optional interval are saved in one rollback-safe update, and use is limited to Discord servers.
- **Configuration:** typed immutable settings and a restricted `.env` parser. Process environment variables override `.env`; command substitution, variable interpolation and shell evaluation are not supported. The token and Gemini key are excluded from the settings representation. `BOT_TIMEZONE` validates the default IANA timezone used for Quiet Hours.
- **JSON storage:** atomic writes, fsync, thread and cross-process locks, size limits, validation and fail-closed handling of corrupt data.
- **Music store:** ports the existing `music.json` data shape for guild settings, legacy color-mode migration, history, favorites, saved playlists, request/play statistics and current/last sessions.
- **Node prefix router parity:** Music `favorite`, Anime `char`, `randomanime`, `compare`, and Video `vid` are regular prefix commands. They reuse the existing handlers and do not register duplicate slash commands.
- **Music prefix compatibility:** preserves Node.js prefix-only shortcuts `ps`, `pl`, `hist`, `fav`, `mstats`, `b`, `v`, `eq`, `playercolor`, `color`, `lyric` and `lirik`. Prefix `p` plays directly and rejects ambiguous search results like Node; slash `/p` still presents the ranked selection menu. These aliases do not create extra slash commands.
- **Music command compatibility:** Node.js `/playlist` and `/dj` groups are available alongside existing Python root commands. Short aliases `/j`, `/p`, `/u`, `/r`, `/k`, `/s`, `/q`, `/l` and `/n` delegate to the same playback handlers; `/loop` toggles when no state is supplied.
- **Music queue and voice runtime:** a per-guild asyncio queue manager provides atomic playlist insertion, a 100-track waiting cap, loop/shuffle/volume/AutoPlay, playback checkpoints, history/stat recording and Node-compatible session snapshots. The Pycord player connects to voice, extracts best-audio URLs with yt-dlp, starts FFmpeg Opus streams, advances or skips failed tracks, and supports pause/resume/skip/stop/volume restart. AutoPlay performs a bounded five-result search after the queue drains, rejects the completed/recent tracks and yields safely to a manual request that arrives during the search.
- **Music search core:** filters music-video/live/cover results, ranks Topic and Official Audio results, normalizes direct-track metadata and resolves one best-audio media URL without a shell. Search selection and playback are wired into the initial command bridge.
- **Pycord audio source factory:** builds a reconnect-aware FFmpeg Opus source with validated media URLs, legacy bass/nightcore/vaporwave/karaoke filters, 3-band EQ, bounded seek and 10–150% volume.
- **Per-guild voice controller:** `runtime/music_player.py` connects/moves voice channels, starts the queue head, hands the Pycord audio-thread callback back to asyncio, advances or skips failed tracks, supports pause/resume/skip/stop and restarts the active stream at its checkpoint after volume changes. The initial voice commands are registered and fake-voice lifecycle tests pass; live Discord playback/reconnect acceptance remains open.
- **Advanced runtime:** ports chat/voice XP, levels, leaderboard/rank views, persistent reminders, temporary voice channels and Gemini AI command/message handling. Voice session checkpointing and batch XP updates use the existing `guilds`, `users` and `voiceSessions` JSON contract; external Gemini live acceptance and reward-role synchronization remain open.
- **Feature store and Community runtime:** ports guild/user settings, AutoMod options, watchlists, suggestions/votes, tickets, moderation cases, role menus, temporary roles, pending channel deletions and guild settings export/import. Pycord wires moderation commands, AutoMod message checks, ticket/suggestion views, role menus, temporary roles and member lifecycle events.
- **Settings and warnings store:** ports the original per-guild `settings.json` merge and per-user `warnings.json` add/read/clear operations while retaining two independent data files.
- **Music colors:** ports the immutable 14-color RGB palette, six-color legacy order, index rotation, HEX normalization and cancelled-queue accent color.
- **Lyrics lookup:** LiriQo-first lookup with LRCLIB fallback, Unicode-aware track/artist matching, Japanese provider preference, YouTube ID extraction, bounded cache, LRC timestamps and Discord-safe lyric pagination.
- **Interactive lyrics panel:** page navigation, forced refresh, Auto Follow for the next track, original/translated/romanized views, download as a UTF-8 `.txt` file, and automatic movement below a replacement public Music Panel. Slash-command lyrics remain ephemeral; prefix lyrics are public.
- **Lyrics translation and romanization:** MyMemory translation to Bahasa Melayu or English with bounded chunks, timeout and cache. Japanese kana uses Hepburn-style romanization, Korean Hangul uses Revised Romanization, and Han-only text uses Pinyin through the `pypinyin` dependency in the `[voice]` extra. Manual lookup accepts `Tajuk Lagu - Nama Artis` from slash or prefix commands.
- **Level reward runtime:** `src/runtime/level_rewards.py` ports Discord role setup for all 20 tiers, adoption of the eight existing Rank E–SSS roles, Manage Roles and hierarchy checks, highest-tier-only assignment, preservation of unrelated roles, one-time non-pinging notices, per-member serialization, five-minute retry and a bounded ten-member recovery sweep. `/levelrewards` provides status/view/setup/channel/silent/pause controls. CI #50644577101 passed all eight Windows/Linux/Python 3.11–3.13/Pycord voice jobs; controlled live guild acceptance remains open.
- **Config and owner console:** `src/runtime/feature_commands.py` ports `/config export/import`, `/changelog` and `/bot diagnostics|cleanup|cache|reload`. Config files retain the Node.js `kirin-bot-config` version-1 envelope, target the current guild, validate JSON/duplicate keys and omit credential-like fields; owner-only maintenance uses the existing FeatureStore/MusicStore.
- **Error Log:** `src/runtime/error_log.py` sends unexpected Bridge command errors to each guild's configured Error Log channel, with duplicate throttling, bounded stack text and disabled mentions. Expected command-input and permission errors are excluded.
- **System and profile commands:** `src/runtime/system.py` exposes `/system status`, `/system userinfo`, `/system serverinfo` and `/system avatar` as a grouped Slash Command; the original prefix commands (`status`, `userinfo`, `serverinfo`, `avatar`) remain available. Status uses OS-native resident-memory reporting and cached Health Watch results without blocking commands on fresh dependency probes. Moderation Slash Commands are grouped under `/moderation` while their original prefix names remain available.
- **Interactive Help Center:** `src/runtime/help.py` ports the Node.js help panel with live Bridge command discovery, seven feature categories, six-entry pagination, owner-scoped controls, prefix-aware examples and private More Info. New top-level commands are automatically surfaced under Utility.
- **Prefix message shortcut:** admins can change a guild prefix directly with `<prefix> ke <symbol>` (for example `~ ke !!`). The message adapter checks Manage Server, validates the 1–3-symbol prefix and persists through the existing advanced store before command dispatch.
- **Prefix parser:** ports 1–3 symbol validation and escaped custom-prefix command parsing, including JavaScript-compatible UTF-16 length checks.
- **KirinBackup:** creates and inspects portable `.kbu` archives, validates manifests/checksums and allowlists, applies safe staging, rollback and legacy Windows ZIP import/export. Real Node.js and Android archive fixtures remain necessary for cross-runtime acceptance.
- **Unified Notify feeds:** `src/runtime/feeds/manager.py` composes the single `/notify add/list/remove` command family; polling, delivery, subscriptions and checkpoints are split across `runtime/feeds/`, while `runtime/legacy_notify.py` remains a compatibility import. `/notify add` keeps the Source dropdown → URL flow and uses the current channel as the destination. Provider adapters are isolated under `src/services/feeds/<provider>/` for YouTube, Twitch, GitHub, TikTok, Instagram, Bluesky, Mastodon, Medium, Tumblr, Substack and RSS/Atom. Feed subscriptions and checkpoints remain in `advanced.json` → `guilds[].feeds[]`; old `guilds[].social[]` records are merged once, including TikTok's independent video and LIVE checkpoints. Catch-up is bounded to seven days, delivery uses Quiet Hours, and history is recorded in the existing `notification-feed.json`. Public HTTPS redirects, private/local destinations, credentials and custom ports are checked before fetching.
- **Notification Center:** stores per-guild quiet hours, validates IANA timezones, persists a 48-hour offline queue and bounded attachment files, logs delivery attempts, retries missing/failed channels, expires stale entries, records heartbeat/offline duration and restores up to 30 successful sends per flush. Pycord registers `/quiet`, `/notiftest`, `/sources`, `/backup` and `/owner`; non-portable interactive Views are explicitly rejected instead of silently stripped.
- **Upcoming Anime Airing:** `/animeairing` lists Japanese non-adult episodes scheduled in the next 1–168 hours (24 by default), sorted by airing time and rendered with Discord relative timestamps. It shares AniList's bounded, deduplicated GraphQL pagination.
- **AniList runtime and data helpers:** adds bounded GraphQL access for airing schedules, Seasonal, Schedule, Studio, Manga, Staff and Trending; Discord commands use paginated embeds, safe mentions and validated links. The feed polls Japanese non-adult airing schedules, supports server subscriptions and personal follow/unfollow reminders, removes subscriptions after known final episodes and persists de-duplication checkpoints.
- **MyAnimeList News:** polls the MAL RSS feed, establishes a no-spam initial baseline, catches up recent articles within 48 hours, parses grouped tags, enriches article tags with a bounded HTML cache and persists a checkpoint after each sent item. Both feed runtimes restart with the Gateway and isolate source failures.
- **Single-instance lock:** ports the `.kirin-runtime.lock` PID-file contract used by the Node.js runtime. It only coordinates with Node.js when both runtimes are intentionally pointed at the same data directory.
- **L4D2 Publisher:** `/l4d2 map` and `/l4d2 addon` create manual community cards with metadata, optional image, safe external source links, target-channel permission checks and Manage Server authorization.
- **Adult Publisher:** `/adult cosplay`, `/adult manga` and `/adult video` create 18+ cards only in NSFW channels. Open Graph preview uses a fixed source allowlist, same-host redirect checks, DNS/IP validation, response-size caps and timeouts; manual image upload takes precedence.
- **Auto-Link Publisher:** Gateway messages are scanned for at most five unique URLs. Adult cards are emitted only in NSFW channels; L4D2 Workshop/GameMaps cards are limited to channels named for L4D2. Unknown hosts are never fetched and automated posts suppress mentions.
- **Anime Tools and Compare:** `/character`, `/seiyuu`, `/animerandom`, `/countdown`, `/animecompare` and `/watchlist` use AniList GraphQL and the rate-limited Jikan v4 API. Comparisons use AniList's linked MAL ID before any title fallback; per-user watchlists reuse the existing `features.json` store contract.
- **Rank Cards:** `/rank` and `/leaderboard` now render PNG cards with Pillow, including level progress, tier, XP totals and paginated rankings. A text/embed fallback is retained if image rendering fails.

The new stores accept explicit paths and use atomic, process-safe JSON updates. `read()` returns a detached snapshot; pass an edited object to `write(value)` rather than mutating a live cache.

The Python process currently uses `windows-python/data` by default. It must not read or mutate `window-nodejs/data` until a tested migration plan is approved.

</details>

<details>
<summary>Discord runtime dependency decision</summary>

The Discord adapter is pinned to **Pycord 2.8.1**. The Python core CI matrix targets CPython 3.11, 3.12, 3.13, 3.14 and 3.15.3. [Pycord's upstream project](https://github.com/Pycord-Development/pycord#readme) currently lists support through Python 3.14; the blocking voice dependency contract therefore runs on Python 3.12 and 3.14, while Python 3.15.3 voice compatibility runs separately as a non-blocking experiment. Slash commands, prefixed commands and the application-command bridge are provided by the same adapter. Install only the text/Gateway layer with `python -m pip install -e ".[discord]"`; install voice support with `python -m pip install -e ".[voice]"`.

Voice remains optional so storage and core tests do not pull in audio/crypto dependencies. The voice extra pins `davey==0.1.5`: Pycord 2.8.1's published voice range also accepts davey 0.2.0, but that version has a DAVE handshake regression with Pycord 2.8.1 that leaves outgoing audio inaudible. Pycord maintainers marked the issue fixed by pinning davey and planned to update the dependency constraint later. Pycord's voice extra currently requires PyNaCl 1.6.2 or newer in the 1.6 line. FFmpeg and yt-dlp remain external executables, not Python packages. On Windows the Python config probes D:\\MPCHC (flat and common bin subfolders) before PATH; FFMPEG_PATH and YTDLP_PATH can override the detected paths.

References: [Pycord installation and voice extra](https://docs.pycord.dev/en/v2.8.1/installing.html), [prefix command API](https://docs.pycord.dev/en/v2.8.1/ext/commands/api.html), [prefix/slash bridge](https://docs.pycord.dev/en/v2.8.1/ext/bridge/index.html), [Pycord DAVE regression #3442](https://github.com/Pycord-Development/pycord/issues/3442).

</details>

<details>
<summary>Dedicated automation</summary>

- CI: [Windows Python CI](../.github/workflows/windows-python.yml) runs the core compile, wheel and unit-test matrix on Python 3.11, 3.12, 3.13, 3.14 and 3.15.3 across Windows and Ubuntu. The blocking Pycord voice contract runs on Python 3.12 and 3.14; Python 3.15.3 voice checks are explicitly experimental and non-blocking.
- Auto changelog: [Windows Python Changelog](../.github/workflows/changelog-windows-python.yml) writes to [CHANGELOG.md](CHANGELOG.md).
- Neither workflow runs Node.js Windows tests or updates `window-nodejs/CHANGELOG.md`.

</details>

<details>
<summary>Start the Discord Gateway</summary>

The Windows quick-start above installs the project in editable mode with the full `.[voice]` extra and starts the same `runtime.cli:main` entry point exposed as `kirin-bots`. Editable installation also exposes the separate `kirin-backup` command for `.kbu` file operations. The Discord adapter requests the same Guilds, GuildMembers, GuildMessages, GuildMessageTyping, MessageContent and GuildVoiceStates intents as the Node.js runtime; privileged Members and Message Content intents must also be enabled in the Discord Developer Portal.

The cross-runtime backup tests also verify Node.js writer → Python reader and Python writer → Node.js reader using the shared KirinBackup core. The Android test payload follows the Android store contract; a binary generated by the Android application is still required for final fixture parity.

The `kirin-backup` command supports `create`, `inspect`, `restore <file.kbu> --yes` and `import <legacy.zip> <destination.kbu>`. Create/restore/import refuse to run while the bot runtime lock is active; restore writes a pre-restore snapshot and rolls back on a failed write. Legacy import validates the original Windows ZIP manifest and only converts allowlisted persistent JSON stores.

The current milestone includes Discord login, Gateway intents, Presence, Music commands including AutoPlay, Community moderation/tickets/AutoMod, Advanced rank/reminders/voice/AI and Notification Center commands. Notification Center commands include `/quiet status|set|off|flush`, `/notiftest`, `/sources`, `/backup` and `/owner`. Owner authorization accepts BOT_OWNER_ID from .env or the process environment, then falls back to Discord application owner/team information. Prefix and guild quiet-hour settings require Manage Server. Live Discord voice playback, real API acceptance and reconnect/session recovery remain open.

</details>

<details>
<summary>Not ready yet</summary>

The Python Gateway remains WIP. Automated tests cover the Music, Community, Advanced, Backup, Notification Center and AniList/MAL adapters, but controlled live Discord acceptance, real Gemini/API checks, Node.js/Android `.kbu` fixtures, real Discord voice playback, external feed/API acceptance, publisher permissions and preview behavior, real Jikan/AniList discovery, rank-card image delivery, Telegram permissions and attachment delivery, Health Watch Error Log routing, Social/Video source compatibility and Desktop control bridge remain incomplete. Do not point Desktop at this project or use it as a production replacement.

The port boundary is documented in [`docs/porting-matrix.md`](docs/porting-matrix.md), and progress is tracked in [`docs/roadmap.txt`](docs/roadmap.txt).

</details>

<details>
<summary>Run checks</summary>

From this directory with Python 3.11 or newer (the Windows/Linux CI matrix currently covers Python 3.11, 3.12, 3.13, 3.14 and 3.15.3):

```bash
python -m compileall -q src tests
# Windows PowerShell
$env:PYTHONPATH = "src"
python -m unittest discover -s tests -v

# Linux / macOS
PYTHONPATH=src python -m unittest discover -s tests -v
```

Core tests use the Python standard library. Install `.[discord]` for Gateway, command adapters and Pillow rank cards, or `.[voice]` for voice playback and Pillow rendering. YouTube playback requires external `yt-dlp` and FFmpeg executables. On Windows, Python checks `D:\\MPCHC` (including common `bin` subfolders) first, then falls back to PATH. `YTDLP_PATH` and `FFMPEG_PATH` can override the detected executable paths in `.env`.

</details>

<details>
<summary>Migration rule</summary>

Keep `window-nodejs/` unchanged while this port is developed. Port one bounded feature at a time, preserve data contracts, test concurrency and failure behavior, and only consider runtime parity after Discord, voice, backup and Desktop integration layers have been implemented and verified separately.

</details>

<details>
<summary>Telegram Bridge and Health Watch</summary>

Set TELEGRAM_BOT_TOKEN in the local .env file to enable the Telegram bridge. Never commit .env. The bot must be able to read the source channel/group and the Discord bot must have permission to send messages and attachments in the target channel.

Telegram commands: /telegram, /telegram add, /telegram remove, /telegram discover, /telegram test and /telegram status. The bridge keeps its state in telegram.json, establishes a no-replay baseline, retains pending posts for 48 hours, forwards media up to 20 MiB and checkpoints successful deliveries.

Health Watch checks yt-dlp, FFmpeg, AniList GraphQL and MyAnimeList RSS every 10 minutes. It alerts configured Error Log channels after two consecutive failures, and sends one recovery notification when the check becomes healthy. Use /healthwatch and /healthwatch test to inspect or run checks.

These integrations remain WIP until real Telegram credentials, Discord permissions, media delivery, Error Log routing and Windows executable paths pass local acceptance.

</details>
