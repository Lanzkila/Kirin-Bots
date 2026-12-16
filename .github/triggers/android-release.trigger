Build and publish Kirin Bots Android v0.3.17 prerelease.
Release notes: android/release notes/0.3.17.md
Scope: Android only. Do not build, modify, or republish Windows bot or Windows desktop assets.
Purpose: Build, sign, verify and publish all five Android APK ABI variants plus SHA-256 manifest to the v0.3.17 GitHub prerelease.
Source version: VERSION_NAME=0.3.16 and VERSION_CODE=19; release workflow resolves v0.3.17 (versionCode 20) from the latest stable Android release.
Channel: prerelease for physical-device and controlled Discord acceptance. Do not promote to stable until those tests pass.
