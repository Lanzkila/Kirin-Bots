# Kirin Bots for Android

Standalone Android application workspace for Kirin Bots.

## Project boundaries

- Keep Android app code, Gradle files, resources, runtime adapters and Android-only dependency copies inside this directory.
- Keep the original Windows bot under `../windows/`. Android work must not rewrite or move the Windows source.
- Plan A is to embed Node.js in the APK. Python is only a fallback if a tested Node.js Android runtime cannot support the required bot features.

## Platform

- Minimum Android version: Android 10 (API 29).
- Android 11 and newer are included.
- Compile SDK: Android API 36.
- Native UI: Kotlin + Jetpack Compose.
- Goal: no separate Termux installation; the required runtime and command-line tools must be packaged by the APK.

## Current status

The Android Studio/Gradle app scaffold and initial Compose status screen are in place. The Node.js runtime is **not bundled**, so this is not yet a working bot APK.

Read [COMPATIBILITY.md](COMPATIBILITY.md) for dependency findings and the ordered runtime test plan.

## Build and test

From this directory, with JDK 17, Android SDK API 36 and Gradle 8.14.7 installed:

```bash
gradle testDebugUnitTest
gradle assembleDebug
```

The GitHub Actions workflow runs both tasks when Android files change. The resulting debug APK is only a scaffold until the Node.js engine and bot integrations are implemented.
