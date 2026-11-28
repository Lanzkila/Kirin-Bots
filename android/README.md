# Kirin Bots for Android

Native Android implementation of Kirin Bots, adapted from the Kotlin runtime and UI in BotsApp.

## Architecture

- Kotlin + Jetpack Compose interface.
- Kord handles the Discord Gateway and REST API.
- A single Android foreground service owns the local Discord bot client.
- Discord, Telegram, Twitch and Gemini credentials are stored using Android Keystore-backed encryption.
- yt-dlp is integrated through Chaquopy/Python; media processing uses Android-compatible FFmpegKit adapters.
- The Android project is isolated inside this directory. The Windows Node.js bot remains under `../windows/` and is not bundled into this app.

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

The Android source files, Gradle configuration, media bridges and tests have been ported into this directory. The package/application ID is `com.lanzkila.kirinbots`, and the initial Kirin Bots Android version remains `0.1.0 (version code 1)`.

No APK has been assembled or published during this transfer. The workflow is source-verification only and runs unit tests; it does not assemble or publish APKs.

A successful source transfer or unit-test run is not proof of live Discord functionality. Physical-device tests, bot login, foreground-service lifecycle, voice/audio playback, media codec coverage and controlled-server acceptance tests are still required before treating every feature as production-ready.
## Changelog

See [Android Changelog](CHANGELOG.md) for the automatically generated history of changes from the last month.
