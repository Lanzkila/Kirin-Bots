# Fastlane

Kirin Bots uses Fastlane to build and stage Android debug APKs. The Fastlane setup is limited to local and GitHub Actions build automation; publishing is handled separately by the manual-only GitHub Actions release workflow.

<details>
<summary>Files</summary>

- `Appfile` — declares `com.lanzkila.kirinbots`.
- `Fastfile` — defines the `android build_apks` lane.
- `../Gemfile` — pins Fastlane to `2.242.0`.

</details>

<details>
<summary>Requirements</summary>

- Ruby 3.3
- Bundler
- Android SDK and Gradle 9.6.0
- Java 17 and Python 3.13
- Android NDK 27.2.12479018, CMake 3.31.0 and Ninja for DAVE native libraries

</details>

<details>
<summary>Install dependencies</summary>

Run from the `android/` directory:

```bash
bundle install
```

</details>

<details>
<summary>Build APKs manually</summary>

```bash
bundle exec fastlane android build_apks
```

The lane runs Gradle `assembleDebug`, checks Gradle's output metadata, and stages the expected APKs under `android/dist/apk/`:

- `KirinBots-<version>-universal-debug.apk`
- `KirinBots-<version>-arm64-v8a-debug.apk`
- `KirinBots-<version>-x86_64-debug.apk`
- `SHA256SUMS.txt`

The Universal APK combines the supported `arm64-v8a` and `x86_64` ABIs. 32-bit ABIs are not included because the current Python and native media dependencies target these 64-bit ABIs.

</details>

<details>
<summary>Release workflow</summary>

`.github/workflows/release.yml` is manual-only. It builds the same ABI APK set, verifies the release notes for the version in `android/buildsrc/version.kt`, and uploads the APKs plus checksums to GitHub Releases. It does not publish to Google Play.

APK output is debug-signed for validation. A production-signed release requires a separate signing configuration.

</details>
