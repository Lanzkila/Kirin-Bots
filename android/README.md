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
- Native ABIs: `armeabi-v7a`, `arm64-v8a`, `x86` and `x86_64`; the full package produces four ABI APKs plus one universal APK.
- Native DAVE dependency: Android NDK 27.2.12479018, CMake and Ninja.
- Embedded Python: Python 3.11 through Chaquopy, retaining support for the 32-bit ABI targets.
- FFmpegKit 8.1.9 is source-built for all four ABIs for the complete five-APK package; DAVE JNI is built for the same ABI set.

## Project layout

- `app/src/main/java/com/lanzkila/kirinbots/ui/` — Compose screens, state and theme.
- `app/src/main/java/com/lanzkila/kirinbots/runtime/` — Discord bot lifecycle, commands, data stores and integrations.
- `app/src/main/java/com/lanzkila/kirinbots/media/` — yt-dlp, FFmpeg and Opus/media adapters.
- `app/src/main/python/` — Python media bridge.
- `app/src/test/` — Kotlin and Python tests.
- `tools/build-dave-android.sh` — Android libdave JNI build helper for the selected ABI set.
- `tools/build-ffmpeg-android.sh` — builds and checks the four-ABI LGPL FFmpegKit AAR.

## Current state

The Android source, Gradle configuration, media bridges and tests are maintained in this directory. The package/application ID is `com.lanzkila.kirinbots`. The current source version is `0.3.11` (version code 14); it becomes a published release only after the versioned APK release workflow succeeds.

The push verification workflow runs unit tests and assembles a debug APK for validation. It does not publish a release or upload a user-facing APK artifact. The separate manual Build APKs and Release APK workflows handle those actions.

A successful source transfer or unit-test run is not proof of live Discord functionality. Physical-device tests, bot login, foreground-service lifecycle, voice/audio playback, media codec coverage and controlled-server acceptance tests are still required before treating every feature as production-ready.

## Application updates

Open **Settings → Data Management → Cloud Sync** and save the Worker URL plus `SYNC_API_TOKEN` first. The private GitHub release reader must also be configured on Cloudflare as `GITHUB_RELEASES_TOKEN`; this token never goes into the APK. Then open **Settings → Advanced & About → About → App Updates**.

- **Check for updates** performs a manual check against published, non-draft, non-prerelease Android releases tagged `vMAJOR.MINOR.PATCH` through the authenticated Cloud Sync Worker.
- **Automatically check stable updates** is enabled by default and checks at startup, then every 24 hours while the app remains open.
- When an update is found, Kirin Bots opens an in-app update dialog with release notes. Selecting **Update sekarang** downloads the matching ABI APK (or Universal APK), verifies its SHA-256 checksum, package ID, higher version code and signing certificate, then opens Android's package installer.
- Android still requires the user to allow installation from Kirin Bots and confirm the system installation prompt. The updater never installs an APK silently.
- This GitHub sideload updater is intended for builds signed with the same release key. It is not Google Play In-App Updates; Play-distributed builds should use the Google Play update flow instead.

The release workflow attaches `SHA256SUMS-ANDROID.txt` with the APK assets. The updater ignores prereleases and drafts. On Android 8 and newer, allow Kirin Bots to request package installs once; Android still asks the user to confirm each installation.

## Changelog

See [Android Changelog](CHANGELOG.md) for the automatically generated history of changes from the last month.

## Build and release tools

Fastlane is pinned in the Android workspace Gemfile. To stage the complete five-APK set (Universal, armeabi-v7a, arm64-v8a, x86 and x86_64), install Ruby 3.3, Bundler, Java 17, Python 3.11, Android SDK 35 and 37.0, NDK 27.2.12479018, CMake 3.31.0, Ninja and the FFmpeg source-build prerequisites. The FFmpeg source build runs on Linux/macOS; on Windows use WSL2 Ubuntu. Run from this directory:

```bash
bundle install
bash tools/build-ffmpeg-android.sh
bundle exec fastlane android build_apks
```

The FFmpeg build script creates `app/libs/ffmpeg-kit-full-4abi.aar` (ignored by Git) from the pinned 8.1.9 source tag. It verifies that all four ABI directories are present before Gradle selects the five-output package. Without that local AAR, Gradle deliberately falls back to the published 64-bit FFmpegKit dependency and builds only the existing 64-bit pair plus Universal. Generated APKs are staged in `dist/apk/` with `SHA256SUMS.txt`.

GitHub Actions keeps source verification separate from packaging. The Android source verification workflow builds and checks all five debug APK variants. The manual Build Kirin Bots Android APKs workflow uploads the five APKs and checksums as an artifact. The manual Release Kirin Bots Android APK workflow builds and publishes the same five APKs, checksums and versioned release notes to GitHub Releases. Normal pushes and version bumps do not publish APKs. Version `0.3.11` is not considered released until that release workflow completes successfully.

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
