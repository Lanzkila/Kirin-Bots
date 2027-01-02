# Kirin Bots Android port map

## Reference repository

- Laptop source: `Lanzkila/Kirin-Bots/window-nodejs/src/`
- Android APK: `Lanzkila/Kirin-Bots/android/app/`
- The laptop source defines expected bot behavior. The APK is a separate Android implementation.
- Keep the two runtimes independent: Android work belongs in Kirin Bots and must not rewrite the Windows bot source.

Source-port note: this file describes the features and mapping recorded in the BotsApp source repository. It is an inventory for this transfer, not proof that the Kirin Bots Android project has passed independent build, device or Discord tests.

## Architecture decision

The APK is ported to Kotlin/JVM rather than embedding the Windows Node.js runtime. The laptop package uses Discord.js, and the laptop's video and diagnostic modules assume desktop child-process support. Those assumptions are not a safe drop-in Android runtime.

Selected direction:
- Discord Gateway and REST: Kord 0.19.0-SNAPSHOT; validate each gateway feature on Android.
- Lifecycle: Android foreground service owns one local bot client.
- Configuration/data: app-private persistence; encrypt the bot token with Android Keystore.
- yt-dlp: native `youtubedl-android` runtime. Keep the active downloader and updater on the same `YoutubeDL` instance; do not introduce a parallel Python or Windows executable.
- FFmpeg: Android-native library with pinned version, ABI coverage, codec verification and license notices.
- Voice: Koe/DAVE is used for the Android voice transport; real audible playback and device-specific behavior still require controlled-server/physical-device acceptance.

## Current Android implementation status

Ported in the source set (independent verification in this repository remains pending):
- Local Kord runtime, ON/OFF owner and foreground-service notification.
- Encrypted local bot-token storage.
- Unified Android notification-feed port in progress on a separate feature branch: one /notify add|list|remove|test family, 11 isolated providers, shared RSS/Atom reader, bounded public-HTTPS fetching, one five-minute poller and app-private notification-feeds.json. Existing social-data.json and rss-feed-data.json are migrated without deleting the source files; role IDs and TikTok video/LIVE checkpoints are retained. Build and Discord acceptance remain pending.
- READY-based slash-command registration. The runtime reads existing global and guild command names and creates only missing guild definitions, preserving the laptop bot's existing global command set.
- Core command handlers: `/ping`, `/help`, `/userinfo`, `/serverinfo`.
- YouTube parity: `/yt` sends the canonical native Discord preview URL plus a separate metadata embed, selects the highest-quality trusted thumbnail from available metadata, and exposes a `BUKA YOUTUBE` link button; `~yt` and `~youtube` use each server's configured prefix. `/video` remains separate.
- Global Presence parity: owner-verified `/presence set`, `/presence auto`, `/presence status` and `/presence reset`, backed by the Android Presence manager and persisted settings.
- Utility parity in progress: Kotlin scientific calculator, seven-category unit converter, percentage operations, IANA timezone conversion, adult BMI reference, random number/dice/coin tools and Frankfurter currency rates with a bounded 15-minute cache; `/utility` plus Node.js text-prefix aliases. Fresh Android CI and Discord acceptance are pending.
- Internet Radio parity in progress: `/radio` and prefix controls, per-server Station ID store, public-address URL validation, raw FFmpegKit Opus streaming, independent live panel, Pause/Vol −/Vol +/Mute/Stop in one action row, Reconnect command, `SESSION ENDED` panel with disabled controls, last-track/station/history data and trusted thumbnail, ICY `StreamTitle`, station metadata and exact-match iTunes artwork restricted to HTTPS `mzstatic.com`. Android source/unit verification and live station acceptance remain open.
- Member and channel moderation ports.
- AutoMod and temporary-role expiry.
- Suggestions and private tickets with app-private persistent state.
- Native `YoutubeDL` runtime, `YoutubeDLRequest` adapter and KirinDL-compatible Stable/Nightly updater; retain the FFmpegKit Kotlin adapter for Opus/live conversion.
- Adaptive video/audio selection and muxing through the youtubedl-android FFmpeg runtime; the existing `/video` command remains metadata-only.
- Progressive music source port: yt-dlp resolves a direct audio-only URL and request headers; Android FFmpegKit streams Ogg/Opus packets incrementally to the Koe/DAVE voice transport.
- Music compatibility: nine short slash aliases, legacy text-prefix commands and configurable per-guild prefix, multi-result search selection, queue/player commands and an interactive persistent player panel.
- Music library and administration: playlists, favourites, history, per-user/server statistics, request owner cancellation, moderator/DJ queue removal, DJ mode/role/idle, request channel, 24/7, vote skip, volume, filters, EQ and karaoke.
- Music lifecycle: persisted session position, resume, automatic 24/7 restore, voice-empty idle disconnect, bounded reconnect attempts, active-stream filter/volume restart and serialized queue advancement.

Not yet accepted as fully working:
- Live slash-command visibility and response behavior on a controlled Discord server.
- Self-role menu interactions.
- Welcome/leave event handlers and auto-role assignment.
- Moderation audit-log and error-log delivery.
- Controlled-server and physical-device acceptance tests for leveling, reminders, AniList/MAL, unified YouTube/Twitch/GitHub/TikTok/Instagram/Bluesky/Mastodon/Medium/Tumblr/Substack/RSS feeds and Telegram notifications.
- Physical-device verification of adaptive video/audio downloads, codec compatibility and merged output.
- Audible Discord voice output, packet timing, real-world reconnect, Bluetooth/audio-route changes, audio focus and long-session stability on a physical device and controlled Discord server.
- Verify streaming latency and supported source/protocol behavior on the actual supported Android devices.
- Telegram text/caption and media bridge with separately encrypted Bot API token, chat discovery, 48-hour queue, 20 MiB attachment transfer cap, temporary cache cleanup and optional whitelisted role pings.
- Physical-device lifecycle, download, codec and audio-route behavior.

## Laptop module mapping

| Laptop source | Android treatment |
| --- | --- |
| `index.js` | Rebuild startup/shutdown and event routing around the Android foreground service and Kotlin coroutines. |
| `commands.js`, `feature-commands.js` | Re-declare slash commands in Kotlin; preserve names, descriptions, permissions and option semantics. Existing global definitions must be checked before adding a guild-scoped definition with the same name. |
| `store.js`, `advanced-store.js`, `feature-store.js`, `music-store.js` | Replace direct JSON filesystem access with app-private persistence and schema/version migrations. |
| `advanced.js`, `community.js` | Port reminder, moderation, AutoMod, tickets, suggestions and community rules as isolated Kotlin services. |
| `level-rewards.js`, `rank-card.js` | Port XP rules and rank calculations; rebuild image rendering with Android-compatible graphics. |
| `anilist.js`, `anilist-feed.js`, `mal-news.js`, `anime-tools.js`, `anime-compare.js`, `anime-cards.js` | Reuse API contracts and user-visible behavior; implement networking and rendering with Android-compatible libraries. |
| `social.js`, `telegram-bridge.js`, `notification-center.js`, `health-watch.js` | Port only supported source integrations; use cancellable coroutine jobs, backoff and notification channels instead of unmanaged Node timers. |
| `music.js`, `music-panel.js` | Progressive Kotlin stream/player, prefix commands, selection menu, panel controls, queue cancellation, library/stats, DJ settings and session lifecycle are implemented in source; audible voice and device acceptance remain open. |
| `video.js` | Keep URL validation, metadata fields and cache behavior; route Android extraction and downloads through the native `YoutubeDL` adapter. |
| `utility.js` | Port to `UtilityCommandPort.kt` and `UtilityCalculator.kt`; retain parser-based safe evaluation, conversion semantics, currency-rate source/cache and prefix aliases. Android CI and Discord acceptance remain pending. |
| `auto-link-publisher.js` | Ported to `AutoLinkPublisherPort.kt`: paste-to-embed Adult Cosplay/Manga/Hentai Anime and L4D2 Steam Workshop/GameMaps links; keeps the existing `VideoCommandPort` separate and unchanged. |
| `system.js` | Replace executable/version checks and process/memory diagnostics with Android runtime diagnostics. |
| `full-backup.js` | Rebuild backup/restore using Android app-private files and Storage Access Framework. |
| `error-log.js`, `help.js` | Port behavior to Android-compatible logging and command help. |
| `prefix.js` | Ported: per-guild text prefix, legacy aliases such as `~p`/`~ps` and `/prefix show|set|reset`; live server acceptance remains open. |
| `deploy-commands.js` | Integrate slash-command registration into the local Kotlin Discord runtime; expose registration status in the app. |

## Planned implementation order

1. Server automation: self-role buttons, welcome/leave events, auto-role assignment, audit-log and error-log delivery.
2. Leveling and restart-safe reminders.
3. AniList/MAL, anime tools, YouTube/GitHub/Twitch social feeds and Telegram text/media bridge.
4. Adaptive video/audio merging and on-device media validation.
5. Discord voice, Opus and the music queue/player.

## Android-specific rules

1. Only one bot client may be active at once.
2. The foreground service owns the bot client. UI screens observe service state and never create a second client.
3. ON starts the service only after config and runtime prerequisites are validated. OFF cancels jobs, closes any voice connections and logs out cleanly.
4. A persistent notification is shown while the bot is active. Android may still restrict background work; do not promise 24/7 uptime.
5. Secrets must never appear in logs, crash reports, exported backups by default or source control.
6. Each ABI-specific native dependency must be checked against the APK's supported ABIs.
7. Keep the legacy `bot-server/` prototype untouched until the on-device replacement passes tests.

## Feature acceptance gates

- Discord core: real bot login, READY event, command visibility, command replies and reconnect behavior on a controlled server.
- Command compatibility: verify global laptop commands and Android guild commands do not conflict by name or option schema; confirm unported commands explain that they are not yet supported.
- Storage: restart persistence, migration, encryption and no plaintext token leakage.
- Server automation: test role assignment/removal, join/leave events and audit/error-log permissions.
- Community: test suggestion votes/status and ticket access isolation, close and restart cleanup.
- yt-dlp: metadata and download tests on an actual Android device.
- FFmpeg: version, codec and audio/video execution tests on each supported ABI.
- Voice/music: join, play, pause, resume, skip, stop, reconnect, audio focus and Bluetooth-route tests on device.

Source-port handoff (2026-11-25): Windows parity source changes listed above are now in `main`. The next phase is automated and device/Discord verification. APK packaging is intentionally skipped for this source-only verification trigger; do not treat the ported features as tested until those checks finish.
