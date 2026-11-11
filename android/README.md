# Kirin Bots for Android

This directory is reserved for the standalone Android application.

## Project boundaries

- Keep all Android app code, Gradle files, resources, and Android-specific build configuration inside this directory.
- Do not edit or move the original Windows bot source from `../windows/` as part of Android work.
- Reuse or package the Node.js bot runtime from the Windows project only through an explicit Android integration layer; do not change the Windows implementation just to make it run on Android.

## Platform target

- Minimum Android version: Android 10 (API 29).
- Android 11 and newer are included in the target range.
- Goal: bundle the required Node.js runtime with the APK so a separate Termux installation is not required.

## Current status

This is an initial workspace scaffold, not a working APK yet. The Android project structure, embedded Node.js runtime, native-module compatibility, foreground service, and build/test workflow still need to be implemented and validated.
