Build and publish Kirin Bots Android v0.3.24 Pre-release.
Release notes: android/release notes/0.3.24.md
Scope: Android only. Do not build, modify, or republish Windows bot or Windows Desktop assets.
Purpose: Build, sign, verify and publish all five Android APK ABI variants plus the SHA-256 manifest to the v0.3.24 GitHub Pre-release.
Source version: VERSION_NAME=0.3.24 and VERSION_CODE=51; resolve the plain v0.3.24 tag using the Android release resolver.
Channel: Pre-release
Acceptance: Physical-device and controlled Discord acceptance remain open for the animated mascot hug splash, arm alignment, Presence full-page coverage, playlist playback, queue transitions, activity expiry, Gateway typing, reconnect recovery and sustained voice playback. Keep this as a testing pre-release; do not promote to Stable until those checks pass.
Workflow: Final APKs must be signed with the configured persistent release keystore before checksum verification.
Release scope: Android Kotlin/Kord app only; leave Windows Node.js bot and Desktop assets unchanged.
