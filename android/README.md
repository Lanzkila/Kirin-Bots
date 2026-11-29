# Kirin Bots for Android

Native Android implementation of Kirin Bots, adapted from the Kotlin runtime and UI in BotsApp.

<p align="center">
  <img src="branding/kirin-bots-wordmark.svg" alt="Kirin Bots logo" width="720">
</p>

The app uses the standalone Kirin Bots cyber-kirin identity. Source SVGs, palette and usage notes are in [branding](branding/README.md).

## Architecture

- Kotlin + Jetpack Compose interface.
- Kord handles the Discord Gateway and REST API.
- A single Android foreground service owns the local Discord bot client.
- Discord, Telegram, Twitch and Gemini credentials are stored using Android Keystore-backed encryption.
- yt-dlp is integrated through Chaquopy/Python; media processing uses Android-compatible FFmpegKit adapters.
- The Android project is isolated inside this directory. The Windows Node.js bot remains under `../windows/` and is not bundled into this app.
- Music lyrics panel uses LiriQo's multi-provider gateway (Apple Music, YouTube Music, PetitLyrics, NetEase, Unison, QQ Music, Kuwo, Migu and KuGou), with LRCLIB as an independent fallback. Japanese-script metadata prioritizes PetitLyrics; other sources are tried for Malay, Indonesian and English songs. The panel displays provider attribution, supports plain/timestamped LRC lyrics, pagination and in-memory caching. Coverage depends on each song's upstream catalog.

## Platform configuration

- Minimum Android: API 26 (Android 8.0).
- Compile SDK: API 37.
- Target SDK: API 36.
- Java/Kotlin target: JVM 17.
- Native ABIs: `arm64-v8a` and `x86_64`.
- Native DAVE dependency: Android NDK 27.2.12479018, CMake and Ninja.
- Embedded Python: Python 3.13 through Chaquopy.

## Project layout

- `app/src/main/java/com/lanzkila/kirinbots/ui/` — Compose screens, state and theme.
- `app/src/main/java/com/lanzkila/kirinbots/runtime/` — Discord bot lifecycle, commands, data stores and integrations.
- `app/src/main/java/com/lanzkila/kirinbots/media/` — yt-dlp, FFmpeg and Opus/media adapters.
- `app/src/main/python/` — Python media bridge.
- `app/src/test/` — Kotlin and Python tests.
- `tools/build-dave-android.sh` — Android libdave JNI build helper.

## Current state

The Android source, Gradle configuration, media bridges and tests are maintained in this directory. The package/application ID is `com.lanzkila.kirinbots`. The current source version is `0.3.10` (version code 13); it becomes a published release only after the versioned APK release workflow succeeds.

The push verification workflow runs unit tests and assembles a debug APK for validation. It does not publish a release or upload a user-facing APK artifact. The separate manual Build APKs and Release APK workflows handle those actions.

A successful source transfer or unit-test run is not proof of live Discord functionality. Physical-device tests, bot login, foreground-service lifecycle, voice/audio playback, media codec coverage and controlled-server acceptance tests are still required before treating every feature as production-ready.

## Changelog

See [Android Changelog](CHANGELOG.md) for the automatically generated history of changes from the last month.

## Build and release tools

Fastlane is pinned in the Android workspace Gemfile. To stage Universal, arm64-v8a and x86_64 debug APKs locally, install Ruby 3.3, Bundler, Java 17, Python 3.13, Android SDK 37.0, NDK 27.2.12479018, CMake 3.31.0 and Ninja, then run from this directory:

```bash
bundle install
bundle exec fastlane android build_apks
```

Generated files are staged in dist/apk/ with SHA256SUMS.txt.

GitHub Actions keeps source verification separate from packaging. The Build Kirin Bots Android APKs workflow is manual-only and uploads Universal, arm64-v8a and x86_64 debug APK artifacts. The Release Kirin Bots Android APK workflow is also manual-only and builds then publishes the matching APKs, checksums and versioned release notes to GitHub Releases. Normal pushes and version bumps do not trigger APK builds or releases. Version `0.3.10` is not considered released until that release workflow completes successfully.

Before a release, update buildsrc/version.kt and create the matching release notes/<version>.md file. See [Android Changelog](CHANGELOG.md) for the last-month history.

## Cross-platform Data Sync

Cloud Sync connects the Android Kotlin runtime to the Windows Node.js bot through the shared Cloudflare Worker documented in ../sync-service/README.md. It synchronizes per-server settings, moderation warnings/cases, community features, leveling XP/rank and rewards, music settings/history/queue/playlists, AniList subscriptions/reminders, social and RSS feed cursors, Telegram bridges, notification settings/queues, personal watchlists and music favourites.

1. Deploy the Worker and D1 database using the sync-service instructions.
2. Open Settings → Data Management → Cloud Sync.
3. Enter the Worker URL and the same shared sync token configured in the Windows .env.
4. Save the settings and keep Automatic Sync enabled.
5. Use Sync Now in Settings or /malnews sync in Discord whenever you want to synchronize immediately.

MAL News keeps a separate single-producer lease: only the lease holder fetches RSS, while the other platform reads the stored snapshot. Revision-aware snapshots use a local baseline so edits made while one device is offline can be reconciled without replaying the same changes. Cloud Sync never uploads Discord, Telegram, Gemini, Twitch or Worker credentials. Local media and notification attachments remain on their original device.

Only one platform should run the same Discord bot token at a time. Stop the Windows bot before starting the Android bot, or vice versa.

Automatic sync runs while the bot is active; the Settings Sync Now action and Discord `/malnews sync` command also synchronize the wider data package immediately. Keep the same Worker URL and sync token on both platforms. The same Discord bot token must not be connected from Windows and Android at the same time.

## Legacy hosted controller

The old BotsApp hosted API prototype is retained separately in [legacy-server](legacy-server/README.md) for reference and tests. It is not a dependency of the current Android app. The Android runtime is local and does not require a VPS, Docker service or remote manager API.
