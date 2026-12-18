Build and publish Kirin Bots Android v0.3.20 Pre-release.
Release notes: android/release notes/0.3.20.md
Scope: Android only. Do not build, modify, or republish Windows bot or Windows Desktop assets.
Purpose: Build, sign, verify and publish all five Android APK ABI variants plus the SHA-256 manifest to the v0.3.20 GitHub Pre-release.
Source version: VERSION_NAME=0.3.20 and VERSION_CODE=23; resolve the plain v0.3.20 tag using the Android release resolver.
Channel: Pre-release
Acceptance: Physical-device and controlled Discord acceptance are required. Do not promote to Stable until those tests pass.
Workflow: Final APKs must be signed with the configured persistent release keystore before checksum verification.
Rebuild reason: publish the CI-verified Android music-streaming optimization from work/android-music-streaming-optimization as the existing v0.3.20 Pre-release; retain VERSION_NAME=0.3.20 and VERSION_CODE=23.
