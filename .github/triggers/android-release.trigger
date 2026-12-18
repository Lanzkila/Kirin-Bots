Build and publish Kirin Bots Android v0.3.21 Pre-release.
Release notes: android/release notes/0.3.21.md
Scope: Android only. Do not build, modify, or republish Windows bot or Windows Desktop assets.
Purpose: Build, sign, verify and publish all five Android APK ABI variants plus the SHA-256 manifest to the v0.3.21 GitHub Pre-release.
Source version: VERSION_NAME=0.3.21 and VERSION_CODE=24; resolve the plain v0.3.21 tag using the Android release resolver.
Channel: Pre-release
Acceptance: Physical-device and controlled Discord acceptance are still required. Do not promote to Stable until those tests pass.
Workflow: Final APKs must be signed with the configured persistent release keystore before checksum verification.
Rebuild reason: publish the main-branch Android music-streaming candidate with the GnuTLS + HTTPS FFmpegKit profile and versioned progressive FIFO/Opus path; keep this as Pre-release v0.3.21 for physical-device testing.
