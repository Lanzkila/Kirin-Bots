# Kirin Bots for Android

Native Android implementation of Kirin Bots, adapted from the Kotlin runtime and UI in BotsApp.

<p align="center">
  <img src="../branding/kirinbots-brand.png" alt="Kirin Bots mascot logo" width="256">
</p>

The app uses the shared transparent Kirin Bots mascot logo shown above. The canonical PNG master and cross-platform asset notes are in the repository-level [branding](../branding/README.md); Android launcher-safe and monochrome variants are stored in `app/src/main/res/drawable-nodpi/`.

<p align="center">
  <img src="https://img.shields.io/badge/Android-API%2026%2B-3DDC84?logo=android&logoColor=white" alt="Minimum Android API 26 or newer">
  <img src="https://img.shields.io/badge/Target%20SDK-36-3DDC84?logo=android&logoColor=white" alt="Android target SDK 36">
  <img src="https://img.shields.io/badge/JDK-17-ED8B00?logo=openjdk&logoColor=white" alt="JDK 17 build toolchain">
</p>

<details>
<summary>Architecture</summary>

- Kotlin + Jetpack Compose interface.
- Kord handles the Discord Gateway and REST API.
- A single Android foreground service owns the local Discord bot client.
- Discord, Telegram, Twitch and Gemini credentials are stored using Android Keystore-backed encryption.
- Notification feeds use one native Kotlin feed runtime with isolated YouTube, Twitch, GitHub, TikTok, Instagram, Bluesky, Mastodon, Medium, Tumblr, Substack and RSS providers; legacy Android social/RSS subscriptions are migrated into one app-private feed store.
- yt-dlp uses the native `youtubedl-android` runtime and KirinDL's Stable/Nightly updater; FFmpegKit remains the Opus/live and post-processing engine.
- The Android project is isolated inside this directory. The Windows Node.js bot remains under `../window-nodejs/` and is not bundled into this app.
- Cross-runtime Discord commands: `/yt` posts a native YouTube preview and a separate metadata panel with best-quality trusted thumbnail and `BUKA YOUTUBE` link (`~yt`, `~youtube` prefix aliases); `/radio` supports saved per-server Station IDs, HTTP(S) streams, ICY track/station metadata, exact-match album artwork and a separate live control panel; owner-only `/presence` controls the global Discord Activity.
- Music lyrics panel uses LiriQo's multi-provider gateway (Apple Music, YouTube Music, PetitLyrics, NetEase, Unison, QQ Music, Kuwo, Migu and KuGou), with LRCLIB as an independent fallback. Japanese-script metadata prioritizes PetitLyrics; other sources are tried for Malay, Indonesian and English songs. The panel displays provider attribution, supports plain/timestamped LRC lyrics, pagination and in-memory caching. Coverage depends on each song's upstream catalog.

</details>

<details>
<summary>Platform configuration</summary>

- Minimum Android: API 26 (Android 8.0).
- Compile SDK: API 37.
- Target SDK: API 36.
- Java/Kotlin target: JVM 17.
- Native ABIs: `armeabi-v7a`, `arm64-v8a`, `x86` and `x86_64`; the full package produces four ABI APKs plus one universal APK.
- Native DAVE dependency: Android NDK 27.2.12479018, CMake and Ninja.
- Native yt-dlp/FFmpeg runtime pack: `io.github.junkfood02.youtubedl-android:0.18.1`; updates use `YoutubeDL.updateYoutubeDL()`.
- FFmpegKit 8.1.9 is source-built for all four ABIs for the complete five-APK package; DAVE JNI is built for the same ABI set.

</details>

<details>
<summary>Project layout</summary>

- `app/src/main/java/com/lanzkila/kirinbots/ui/` — Compose screens, state and theme.
- `app/src/main/java/com/lanzkila/kirinbots/runtime/` — Discord bot lifecycle, commands, data stores and integrations.
- `app/src/main/java/com/lanzkila/kirinbots/runtime/feeds/providers/` — isolated native provider implementations for unified notification feeds.
- `app/src/main/java/com/lanzkila/kirinbots/runtime/feeds/shared/` — shared public-HTTPS and RSS/Atom parsing.
- `app/src/main/java/com/lanzkila/kirinbots/media/` — yt-dlp, FFmpeg and Opus/media adapters.
- `app/src/main/java/com/lanzkila/kirinbots/media/YtDlpRuntime.kt` and `YtDlpUpdateManager.kt` — shared native runtime and KirinDL-style updater.
- `app/src/test/` — Kotlin runtime, media and policy tests.
- `tools/build-dave-android.sh` — Android libdave JNI build helper for the selected ABI set.
- `tools/build-ffmpeg-android.sh` — builds and checks the four-ABI LGPL FFmpegKit AAR.

</details>

<details>
<summary>Current state</summary>

The Android source, Gradle configuration, media bridges and tests are maintained in this directory. The package/application ID is `com.lanzkila.kirinbots`. The current prepared source version is `0.3.28` (version code 55, PRE_RELEASE channel). It is not a published release until the unified App Release workflow completes.

The push verification workflow runs unit tests and assembles debug APKs for validation; it does not publish releases or upload APK artifacts. The separate manual Build APKs workflow uploads debug APK artifacts. The unified App Release workflow builds and publishes signed APK assets when dispatched for Android or when the dedicated Android release trigger file is changed.

A successful source transfer or unit-test run is not proof of live Discord functionality. Physical-device tests, bot login, foreground-service lifecycle, voice/audio playback, media codec coverage and controlled-server acceptance tests are still required before treating every feature as production-ready.

</details>

<details>
<summary>Application updates</summary>

Open **Settings → Advanced & About → About → App Updates** to manage application update checks.

- **Check for updates** performs a manual check using the currently selected channel. Manual and automatic checks share the same `AppUpdateManager` release discovery, version comparison and checksum selection.
- **Stable** checks published stable releases and excludes GitHub drafts and prereleases.
- **Pre-release** checks published prereleases and excludes drafts. Version tags are compared numerically, including development suffixes such as `-dev-1`; the first development build can update a Stable build with the same major/minor/patch baseline.
- **Automatically check updates** is enabled by default. It checks once when the app starts if no successful check exists for the installed version/channel, then observes a 24-hour cooldown. Failed network checks do not advance that cooldown.
- A previously detected update is restored from the local cache when it still matches the installed version and selected channel. Changing channels or installing a newer app version invalidates the old cached candidate and check cooldown.
- When an update is found, Kirin Bots opens an in-app update dialog with the release notes. Selecting **Update sekarang** downloads the matching ABI APK (or Universal APK), verifies its SHA-256 checksum, package ID, higher version code and signing certificate, then opens Android's package installer.
- Android still requires the user to allow installation from Kirin Bots and confirm the system installation prompt. The updater never installs an APK silently.
- This GitHub sideload updater is intended for builds signed with the same release key. It is not Google Play In-App Updates; Play-distributed builds should use the Google Play update flow instead.

The release workflow attaches `SHA256SUMS-ANDROID.txt` with the APK assets. On Android 8 and newer, allow Kirin Bots to request package installs once; Android still asks the user to confirm each installation.

</details>

<details>
<summary>Changelog</summary>

See [Android Changelog](CHANGELOG.md) for the automatically generated history of changes from the last month.

</details>

<details>
<summary>Build and release tools</summary>

Fastlane is pinned in the Android workspace Gemfile. To stage the complete five-APK set (Universal, armeabi-v7a, arm64-v8a, x86 and x86_64), install Ruby 3.3, Bundler, Java 17, Python 3.11, Android SDK 35 and 37.0, NDK 27.2.12479018, CMake 3.31.0, Ninja and the FFmpeg source-build prerequisites. The FFmpeg source build runs on Linux/macOS; on Windows use WSL2 Ubuntu. Run from this directory:

```bash
bundle install
bash tools/build-ffmpeg-android.sh
bundle exec fastlane android build_apks
```

The FFmpeg build script creates `app/libs/ffmpeg-kit-full-4abi.aar` (ignored by Git) from the pinned 8.1.9 source tag. It verifies that all four ABI directories are present before Gradle selects the five-output package. Without that local AAR, Gradle deliberately falls back to the published 64-bit FFmpegKit dependency and builds only the existing 64-bit pair plus Universal. Generated APKs are staged in `dist/apk/` with `SHA256SUMS.txt`.

GitHub Actions keeps source verification separate from packaging and publishing. The Android source verification workflow tests the code and checks all five debug APK variants. The manual Build Kirin Bots Android APKs workflow uploads five debug APKs and checksums as an artifact. The unified Kirin Bots App Release workflow can be dispatched with Android or Windows selected, or triggered by the dedicated Android release trigger file. For Android it stages VERSION_NAME and VERSION_CODE, builds five signed ABI APKs, requires matching release notes, and publishes tag `vX.Y.Z` as a prerelease for testing. Promote the prerelease to stable only after device and Discord acceptance. Ordinary source pushes and version bumps do not publish releases.

Before a release, update buildsrc/version.kt and create the matching release notes/<version>.md file. See [Android Changelog](CHANGELOG.md) for the last-month history.

</details>

<details>
<summary>Legacy hosted controller</summary>

The old BotsApp hosted API prototype is retained separately in [legacy-server](legacy-server/README.md) for reference and tests. It is not a dependency of the current Android app. The Android runtime is local and does not require a VPS, Docker service or remote manager API.

</details>
