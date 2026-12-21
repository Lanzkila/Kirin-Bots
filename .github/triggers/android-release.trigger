Build and publish Kirin Bots Android v0.3.25 Pre-release.
Release notes: android/release notes/0.3.25.md
Scope: Android only. Do not build, modify, or republish Windows bot or Windows Desktop assets.
Purpose: Build, sign, verify and publish all five Android APK ABI variants plus the SHA-256 manifest to the v0.3.25 GitHub Pre-release.
Source version: VERSION_NAME=0.3.25 and VERSION_CODE=52; resolve the plain v0.3.25 tag using the Android release resolver.
Channel: Pre-release
Acceptance: Android source verification #50621300221 passed, including Kotlin unit tests, five debug APK variants and DAVE/FFmpeg native-library checks. This remains a testing pre-release: physical-device inspection of platform-logo visibility, layout spacing, Light/Dark contrast, splash-to-dashboard transition and header control placement is still outstanding. Do not promote to Stable until those checks and the controlled Discord acceptance are complete.
Workflow: Final APKs must be signed with the configured persistent release keystore before checksum verification. Publish exactly five APK variants and SHA256SUMS-ANDROID.txt directly to GitHub Releases.
Release scope: Android Kotlin/Kord app only; leave Windows Node.js bot and Desktop assets unchanged.
