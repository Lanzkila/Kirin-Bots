Build and publish Kirin Bots Android v0.3.19 prerelease.
Release notes: android/release notes/0.3.19.md
Scope: Android only. Do not build, modify, or republish Windows bot or Windows desktop assets.
Purpose: Build, sign, verify and publish all five Android APK ABI variants plus SHA-256 manifest to the v0.3.19 GitHub prerelease.
Source version: VERSION_NAME=0.3.19 and VERSION_CODE=22; release workflow resolves the plain v0.3.19 tag using the Android release resolver.
Channel: Pre-release
Acceptance: Physical-device and controlled Discord acceptance are required. Do not promote to Stable until those tests pass.
Workflow: Final APKs are signed with the configured release keystore before checksum verification.
Retry: parse V3 signer certificate fingerprint.

Retry: normalize signer certificate digest parsing.
Retry: publish only APKs and checksum manifest; exclude idsig sidecars.
