# Windows Python Music Runtime

## Status

The Python Music feature port is wired in `windows-python/`. Automated regression CI and controlled live Discord/FFmpeg acceptance are tracked separately; do not treat this document as a production-readiness sign-off. The original Node.js `window-nodejs/` and Desktop package remain unchanged.

## Playback commands

| Command | Purpose |
|---|---|
| `/join` | Join the caller's voice channel and start the idle timer when the player is empty. |
| `/play <query>` | Search or play a direct URL / playlist. Search selection is requester-bound. |
| `/queue`, `/nowplaying` | Show the queue or active track; the player panel is published/refreshed when available. |
| `/pause`, `/resume`, `/skip`, `/back`, `/stop` | Control the active playback session. |
| `/volume <10..150>`, `/loop <on|off>`, `/shuffle`, `/clear`, `/remove <position>` | Adjust the queue and playback modes. |
| `/autoplay` | Toggle queue-empty AutoPlay. Manual requests win over an in-flight AutoPlay result. |
| `/voteskip` | Submit one vote for the active track when Vote Skip is enabled. |
| Request receipt buttons | The requester can cancel their own current/queued track; a member with Manage Messages can cancel or delete the receipt. Cancelling the active track advances without adding it to play history. |

## Library and statistics

| Command | Purpose |
|---|---|
| `/history`, `/favorites` | Open a paginated track picker; track selection adds it to the queue. |
| `/playlistsave <name>` | Save the active track and waiting queue (up to the store cap) as a personal playlist. |
| `/playlistload <name>`, `/playlistlist`, `/playlistdelete <name>` | Load, list or delete a personal playlist. |
| `/lyrics` | Fetch and display paginated lyrics for the active track. |
| `/mystats`, `/musicstats` | Show personal or server-wide music request/playback statistics. |

## DJ and voice settings

| Command | Purpose |
|---|---|
| `/djstatus`, `/musicconfig` | Inspect guild Music settings. |
| `/djmode <on|off>` | Enable or disable DJ-only playback controls. |
| `/djrole <role_id>`, `/djremoverole` | Configure the DJ role. |
| `/djidle <0..30>` | Configure Idle Disconnect; `0` disables it. |
| `/music247 <on|off>` | Keep the bot in voice and enable automatic session restoration after restart. |
| `/voteskiptoggle <on|off>` | Enable or disable Vote Skip. |
| `/musicrequestchannel <channel_id>`, `/musicremovechannel` | Restrict music requests to one text channel or allow all channels. |
| `/musicresume` | Manually restore the last saved music session. |

DJ configuration commands require Manage Server. When DJ Mode is enabled, player settings and playback controls are limited to the configured DJ role or moderators with the supported management permissions.

## Audio and player appearance

| Command | Purpose |
|---|---|
| `/musicfilter <off|bass|nightcore|vaporwave|karaoke>` | Select an audio filter preset. |
| `/equalizer <flat|bass|vocal|bright|vshape|custom> [bass] [mid] [treble]` | Configure three EQ bands, each clamped to -12..+12 dB. |
| `/karaoke <on|off>` | Toggle separate Karaoke Mode. |
| `/skin [rgb|default|#RRGGBB]` | Select the RGB palette or a static HEX player skin. |

Filter, equalizer and Karaoke changes are applied to the next track; they do not abruptly restart the track already playing. RGB uses the shared Kirin palette, while HEX is normalized and validated before storage.

## Runtime rules

- Vote Skip counts unique human members in the bot's voice channel; the threshold is half the humans rounded up. DJ/moderators can skip immediately.
- Idle Disconnect starts when the queue drains or the voice channel becomes empty. A returning human cancels the voice-empty timer. 24/7 mode suppresses both idle timers.
- In 24/7 mode, `/stop` clears playback but leaves the bot connected. Outside 24/7 mode, it disconnects. Stop also resets transient loop/autoplay/history state without deleting saved music history; an empty 24/7 player remains connected when stopped.
- Loop repeats the current track without adding it to History, while still incrementing playback statistics, matching the Node.js runtime.
- `/join` may be used outside the configured music request channel; actual song requests remain restricted to the configured channel. Joining/playback moves an existing bot voice connection to the caller's voice channel.
- Music settings are normalized when read from the legacy `guilds` / `users` JSON store. Invalid filters, colors, IDs, timer values and EQ gains fall back to safe values.
- MusicStore preserves unknown root, guild, settings and `stats` extension fields during normalization; synthetic tests cover history/favourites limits, playlist ordering, statistics, session snapshots and legacy-field retention. A sanitized fixture derived from the real Windows `music.json` retains 28 anonymized History rows plus legacy settings and statistics. The round-trip test verifies settings migration, data preservation and failed-write rollback without modifying `window-nodejs/data/music.json`.
- YouTube and YouTube Music playlist requests use bounded yt-dlp flat-playlist metadata; private, deleted and malformed entries are skipped, valid tracks keep their original order, and the queue confirmation card shows the playlist title, canonical URL, thumbnail and accepted track count.
- Current sessions are checkpointed and restored according to the 24/7 setting. Normal sessions remain available for a manual `/musicresume`.


## Manual Discord voice acceptance

A manual, non-destructive live voice smoke workflow is available at `.github/workflows/music-live-voice.yml`.

1. Add the bot token as the repository Actions secret `KIRIN_MUSIC_LIVE_TEST_TOKEN`. Do not put the token in workflow inputs, source files, or chat.
2. Open **Actions → Kirin-Bots Music Live Voice Smoke → Run workflow** and enter a test Guild ID plus a dedicated, empty Voice Channel ID.
3. The workflow connects the bot, serves a generated five-second local test tone, sends it through the real `DiscordMusicPlayer` and Pycord/FFmpeg Opus pipeline, checks that the played statistic increments and that 24/7 keeps the voice connection alive, then shuts the player down and disconnects.
4. This workflow verifies real Discord Gateway/voice transport and the Music player path. It does not call YouTube/yt-dlp or replace the remaining manual checks for real track/playlist requests, Vote Skip, DJ permissions, member leave/join timers and Gateway reconnect.

The workflow is manual only and uses a temporary MusicStore, so it does not edit the bot's production `window-nodejs/data/music.json`.

## Acceptance still required

- Python CI #50748616194 (#225) passed all 8 Windows/Linux/Python 3.11–3.13/Pycord voice jobs. The voice jobs execute a real FFmpeg-to-Opus smoke test on Windows and Ubuntu using a local WAV stream, volume/bass/EQ filters, a real Opus frame read, and a check that FFmpeg terminates after cleanup. Coverage also includes MusicStore fixture round-trip/rollback, queue rendering, live/completed resume, pause-preserving volume rebuild, idle voice tracking, request-channel policy, Stop/24/7 reset, EQ/volume rounding, Loop history and Presence after automatic track advance.
- Test real Discord Gateway/voice joining and playback in a controlled guild, including single-track/playlist imports, voice member leave/join timers, DJ permissions, Vote Skip, FFmpeg filters, 24/7 restart recovery and Gateway reconnect. The local FFmpeg/Opus encoder path and cleanup are now exercised automatically in CI; Discord transport and live playback are not simulated by that smoke test.
- Live Windows data has only been read as a sanitized fixture; the original `window-nodejs/data/music.json` was not modified. Recheck the fixture whenever the Node.js store schema changes.
