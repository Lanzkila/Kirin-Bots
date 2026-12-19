Build and publish Kirin Bots Android v0.3.22 Pre-release.
Release notes: android/release notes/0.3.22.md
Scope: Android only. Do not build, modify, or republish Windows bot or Windows Desktop assets.
Purpose: Build, sign, verify and publish all five Android APK ABI variants plus the SHA-256 manifest to the v0.3.22 GitHub Pre-release.
Source version: VERSION_NAME=0.3.22 and VERSION_CODE=25; resolve the plain v0.3.22 tag using the Android release resolver.
Channel: Pre-release
Acceptance: Physical-device and controlled Discord acceptance are still required. Do not promote to Stable until those tests pass.
Workflow: Final APKs must be signed with the configured persistent release keystore before checksum verification.
Rebuild reason: publish the restored v0.3.16 Python yt-dlp and FFmpeg cache-file Ogg streaming path, retain GnuTLS HTTPS support for all four Android ABIs, and include the lifecycle-safe app-update resume fix.
