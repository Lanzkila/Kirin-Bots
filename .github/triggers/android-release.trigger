Build and publish Kirin Bots Android v0.3.26 Pre-release.
Release notes: android/release notes/0.3.26.md
Scope: Android only. Do not build, modify, or republish Windows bot or Windows Desktop assets.
Purpose: Build, sign, verify and publish all five Android APK ABI variants plus the SHA-256 manifest directly to the v0.3.26 GitHub Pre-release.
Source version: VERSION_NAME=0.3.26 and VERSION_CODE=53; resolve the plain v0.3.26 tag using the Android release resolver.
Channel: Pre-release
Acceptance: Android source verification #51004135777 passed, including Kotlin unit tests, Android debug APK assembly and DAVE/FFmpeg native-library checks. Android changelog workflow #51004135942 passed. The dedicated release workflow must still complete signing, package identity/version, checksum and five-ABI verification before publishing.
Workflow: Final APKs must be signed with the configured persistent release keystore before checksum verification. Publish exactly five APK variants and SHA256SUMS-ANDROID.txt directly to GitHub Releases; do not upload APKs as Actions artifacts.
Release scope: Android Kotlin/Kord app only; leave Windows Node.js bot, Python bot and Windows Desktop assets unchanged.
