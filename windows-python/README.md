# Kirin Bots — Windows Python

Status: **WIP — reusable core, stores, Gateway Presence, music queue, yt-dlp, FFmpeg voice controller and the first shared music command set are ported. Live Discord playback and the remaining large feature families are still in progress.**

This is an isolated Python implementation under `windows-python/`. Its `src/` root mirrors the source-directory boundary used by `windows/src/`; Python modules live directly under `src/` without an extra package wrapper. It does not replace `windows/`, and it is not connected to `desktop/`. The existing Node.js bot remains the working runtime and the Desktop app continues to package that runtime.

## Source layout

```text
src/
├── config.py
├── runtime_lock.py
├── core/
├── runtime/
├── services/
└── storage/
```

The four folders are Python packages. `config.py` and `runtime_lock.py` are top-level modules and are included in the built wheel.

## Ported modules

- **YouTube playlist core:** validates YouTube / YouTube Music finite playlist URLs, excludes generated Mix/radio lists, and normalizes flat-playlist metadata while preserving order and intentional duplicates.
- **yt-dlp async adapter:** launches yt-dlp without a shell, applies a 90-second timeout and 32 MiB stdout cap, bounds captured stderr, validates JSON, and terminates the process tree on timeout or output overflow (Windows uses a kill-on-close Job Object; POSIX uses a new process group). It now resolves a single best-audio URL, fetches direct-track metadata and ranks up to 25 audio-only search candidates with the original Node scoring policy. The complete Popen/reader-thread integration is covered on Linux; the hosted Windows runner currently injects Ctrl-C when that native test starts, so Windows CI verifies compilation, packaging and the async wrapper instead.
- **Presence core and manager:** preserves Manual/Auto rules, Voice reconnect > music request > playback > chat priority, typing/message durations, idle rotation, persisted settings, task cancellation and serialized activity callbacks. The Pycord adapter starts Presence on Gateway READY/RESUMED and maps typing/message events to the manager; actual music state and music-request events await the Python player adapter.
- **Configuration:** typed immutable settings and a restricted `.env` parser. Process environment variables override `.env`; command substitution, variable interpolation and shell evaluation are not supported. The token is excluded from the settings representation.
- **JSON storage:** atomic writes, fsync, thread and cross-process locks, size limits, validation and fail-closed handling of corrupt data.
- **Music store:** ports the existing `music.json` data shape for guild settings, legacy color-mode migration, history, favorites, saved playlists, request/play statistics and current/last sessions.
- **Music queue and voice runtime:** a per-guild asyncio queue manager provides atomic playlist insertion, a 100-track waiting cap, loop/shuffle/volume, playback checkpoints, history/stat recording and Node-compatible session snapshots. The Pycord player now connects to voice, extracts best-audio URLs with yt-dlp, starts FFmpeg Opus streams, advances or skips failed tracks and supports pause/resume/skip/stop/volume restart.
- **Music search core:** filters music-video/live/cover results, ranks Topic and Official Audio results, normalizes direct-track metadata and resolves one best-audio media URL without a shell. Command selection and playback integration remain pending.
- **Pycord audio source factory:** builds a reconnect-aware FFmpeg Opus source with validated media URLs, legacy bass/nightcore/vaporwave/karaoke filters, 3-band EQ, bounded seek and 10–150% volume.
- **Per-guild voice controller:** `runtime/music_player.py` connects/moves voice channels, starts the queue head, hands the Pycord audio-thread callback back to asyncio, advances or skips failed tracks, supports pause/resume/skip/stop and restarts the active stream at its checkpoint after volume changes. The controller is tested with fake voice clients; it is not registered as a Gateway command or live-tested against Discord yet.
- **Advanced store:** ports XP totals, chat/voice statistics, level calculation and voice-session start/checkpoint/update/end behavior while preserving `guilds`, `users` and `voiceSessions` JSON fields.
- **Feature store:** ports guild/user settings, AutoMod options, watchlists, suggestions/votes, tickets, moderation cases, role menus, temporary roles, pending channel deletions and guild settings export/import.
- **Settings and warnings store:** ports the original per-guild `settings.json` merge and per-user `warnings.json` add/read/clear operations while retaining two independent data files.
- **Music colors:** ports the immutable 14-color RGB palette, six-color legacy order, index rotation, HEX normalization and cancelled-queue accent color.
- **Lyrics core:** ports Unicode-aware track/artist matching, LRCLIB record normalization, LiriQo candidate selection, Japanese provider preference, YouTube ID extraction, LRC timestamps and Discord-safe lyric pagination. Network lookup/cache adapters remain separate work.
- **Level reward rules:** ports the 20 reward thresholds, eight legacy role names, XP-to-level formula, tier lookup and five-item pagination. Discord role creation, permission checks, member synchronization and notifications still require a separate adapter.
- **Prefix parser:** ports 1–3 symbol validation and escaped custom-prefix command parsing, including JavaScript-compatible UTF-16 length checks.
- **AniList data helpers:** ports the reusable pure text / metadata helpers for HTML cleanup, Discord-safe Markdown escaping, UTF-16 truncation, ID and HTTPS validation, title/label formatting and final-episode detection.
- **Single-instance lock:** ports the `.kirin-runtime.lock` PID-file contract used by the Node.js runtime. It only coordinates with Node.js when both runtimes are intentionally pointed at the same data directory.

The new stores accept explicit paths and use atomic, process-safe JSON updates. `read()` returns a detached snapshot; pass an edited object to `write(value)` rather than mutating a live cache.

The Python process currently uses `windows-python/data` by default. It must not read or mutate `windows/data` until a tested migration plan is approved.

## Discord runtime dependency decision

The planned Discord adapter uses **Pycord 2.8.1**. It supports this project's Python 3.11–3.13 targets, slash commands, prefixed commands and the application-command bridge. Install only the text/Gateway layer with `python -m pip install -e ".[discord]"`; install voice support with `python -m pip install -e ".[voice]"`.

Voice remains optional so storage and core tests do not pull in audio/crypto dependencies. The voice extra pins `davey==0.1.5`: Pycord 2.8.1's published voice range also accepts davey 0.2.0, but that version has a DAVE handshake regression with Pycord 2.8.1 that leaves outgoing audio inaudible. Pycord maintainers marked the issue fixed by pinning davey and planned to update the dependency constraint later. Pycord's voice extra currently requires PyNaCl 1.6.2 or newer in the 1.6 line. FFmpeg remains an external executable used by the future player, not a Python package dependency.

References: [Pycord installation and voice extra](https://docs.pycord.dev/en/v2.8.1/installing.html), [prefix command API](https://docs.pycord.dev/en/v2.8.1/ext/commands/api.html), [prefix/slash bridge](https://docs.pycord.dev/en/v2.8.1/ext/bridge/index.html), [Pycord DAVE regression #3442](https://github.com/Pycord-Development/pycord/issues/3442).

## Dedicated automation

- CI: [Windows Python CI](../.github/workflows/windows-python.yml) validates Python 3.11, 3.12 and 3.13 only.
- Auto changelog: [Windows Python Changelog](../.github/workflows/changelog-windows-python.yml) writes to [CHANGELOG.md](CHANGELOG.md).
- Neither workflow runs Node.js Windows tests or updates `windows/CHANGELOG.md`.

## Start the Discord Gateway

Install the Discord layer with python -m pip install -e ".[discord]" and start the bot with kirin-bots or python -m runtime. Set DISCORD_TOKEN in the .env file or process environment. The adapter requests the same Guilds, GuildMembers, GuildMessages, GuildMessageTyping, MessageContent and GuildVoiceStates intents as the Node.js runtime; privileged Members and Message Content intents must also be enabled in the Discord Developer Portal.

The current milestone includes Discord login, Gateway intents, Manual/Auto Presence, chat typing/message events, per-guild prefix resolution, ping/prefix/Presence commands and a first music command set: join, play, queue, nowplaying, pause, resume, skip, stop, volume, loop, shuffle, clear and remove. Playlist and search requests use the existing yt-dlp service; search results are bound to the requesting user. Owner authorization accepts BOT_OWNER_ID from .env or the process environment, then falls back to Discord application owner/team information. Presence controls remain owner-only; prefix changes require Manage Server. Live Discord playback, reconnect/session recovery and the full music panel are not yet accepted.

## Not ready yet

The Discord Gateway and first music command bridge are registered. The queue, yt-dlp metadata/extraction, FFmpeg Opus source and Pycord voice controller have automated contract tests, but live Discord voice playback/reconnect acceptance, full player UI, autoplay, backup reader/writer, other large command families and Desktop control bridge remain incomplete. Do not point Desktop at this project or use it as a production replacement.

The port boundary is documented in [`docs/porting-matrix.md`](docs/porting-matrix.md), and progress is tracked in [`docs/roadmap.txt`](docs/roadmap.txt).

## Run checks

From this directory with Python 3.11 or newer:

```bash
python -m compileall -q src tests
# Windows PowerShell
$env:PYTHONPATH = "src"
python -m unittest discover -s tests -v

# Linux / macOS
PYTHONPATH=src python -m unittest discover -s tests -v
```

No Python package dependencies are required for the current modules. YouTube playlist import requires an installed `yt-dlp` executable and its configured JavaScript runtime. FFmpeg is not used until the voice player is implemented.

## Migration rule

Keep `windows/` unchanged while this port is developed. Port one bounded feature at a time, preserve data contracts, test concurrency and failure behavior, and only consider runtime parity after Discord, voice, backup and Desktop integration layers have been implemented and verified separately.
