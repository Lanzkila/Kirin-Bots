Build and publish Kirin Bots Android v0.3.23 Pre-release.
Release notes: android/release notes/0.3.23.md
Scope: Android only. Do not build, modify, or republish Windows bot or Windows Desktop assets.
Purpose: Build, sign, verify and publish all five Android APK ABI variants plus the SHA-256 manifest to the v0.3.23 GitHub Pre-release.
Source version: VERSION_NAME=0.3.23 and VERSION_CODE=38; resolve the plain v0.3.23 tag using the Android release resolver.
Channel: Pre-release
Acceptance: Physical-device and controlled Discord acceptance remain open for playlist playback, queue transitions, chat-aware Presence, Gateway typing, reconnect recovery and sustained voice playback. Keep this as a testing pre-release; do not promote to Stable until those checks pass.
Workflow: Final APKs must be signed with the configured persistent release keystore before checksum verification.
Release scope: Android Kotlin/Kord app only; leave Windows Node.js bot and Desktop assets unchanged.
