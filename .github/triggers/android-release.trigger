Build and publish Kirin Bots Android v0.3.27 Pre-release.
Release notes: android/release notes/0.3.27.md
Scope: Android only. Do not build, modify, or republish Windows bot or Windows Desktop assets.
Purpose: Build, sign, verify and publish all five Android APK ABI variants plus the SHA-256 manifest directly to the v0.3.27 GitHub Pre-release.
Source version: VERSION_NAME=0.3.27 and VERSION_CODE=54; resolve the plain v0.3.27 tag using the Android release resolver.
Channel: Pre-release
Acceptance: Android source verification #51381695255 passed source-contract tests, release resolver tests, Kotlin unit tests and FFmpegKit native build; the run also builds debug APKs and verifies DAVE/FFmpeg native libraries. The dedicated release workflow must complete signing, package identity/version, checksum and five-ABI verification before publishing.
Workflow: Final APKs must be signed with the configured persistent release keystore before checksum verification. Publish exactly five APK variants and SHA256SUMS-ANDROID.txt directly to GitHub Releases; do not upload APKs as Actions artifacts.
Release scope: Android Kotlin/Kord app only; leave Windows Node.js bot, Python bot and Windows Desktop assets unchanged.
