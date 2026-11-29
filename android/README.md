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

The Android source, Gradle configuration, media bridges and tests are maintained in this directory. The package/application ID is `com.lanzkila.kirinbots`. The current source version is `0.3.8` (version code 11); it becomes a published release only after the versioned APK release workflow succeeds.

No APK has been assembled or published during this transfer. The workflow is source-verification only and runs unit tests; it does not assemble or publish APKs.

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

GitHub Actions keeps source verification separate from packaging. The Build Kirin Bots Android APKs workflow is manual-only and uploads Universal, arm64-v8a and x86_64 debug APK artifacts. The Release Kirin Bots Android APK workflow is also manual-only and builds then publishes the matching APKs, checksums and versioned release notes to GitHub Releases. Normal pushes and version bumps do not trigger APK builds or releases. Version `0.2.0` is not considered released until that release workflow completes successfully.

Before a release, update buildsrc/version.kt and create the matching release notes/<version>.md file. See [Android Changelog](CHANGELOG.md) for the last-month history.

## Cross-platform MAL News Sync

Cloud Sync connects this Kotlin runtime to the Windows Node.js bot through the shared Worker documented in ../sync-service/README.md.

1. Deploy the Worker and D1 database using the sync-service instructions.
2. Open Settings → Data Management → Cloud Sync.
3. Enter the Worker URL and the same shared sync token configured in the Windows .env.
4. Save the settings and keep Automatic Sync enabled.
5. Use Sync Now in Settings or /malnews sync in Discord whenever you want to synchronize immediately.

The shared snapshot has one producer at a time. A consumer uses the stored RSS result rather than fetching the feed itself; it can take over only after the producer lease expires. When Cloud Sync is configured but Automatic Sync is paused, scheduled MAL News polling also pauses to avoid creating an independent feed. The Discord bot token and other API credentials remain local and are never uploaded to this service.

Only one platform should run the same Discord bot token at a time. Stop the Windows bot before starting the Android bot, or vice versa.

The current shared-storage integration covers MAL News settings and its RSS snapshot. The generic namespaced sync API is a foundation for migrating other persistent bot data; other modules are not automatically synchronized yet.

## Legacy hosted controller

The old BotsApp hosted API prototype is retained separately in [legacy-server](legacy-server/README.md) for reference and tests. It is not a dependency of the current Android app. The Android runtime is local and does not require a VPS, Docker service or remote manager API.
