<div align="center">
  <img src="android/branding/kirin-bots-wordmark.svg" alt="Kirin Bots — Automation Companion" width="860">
</div>

# Kirin Bots

The repository contains the Windows and Android versions of Kirin Bots:

- **`windows/`** — the original Kirin Bots Discord bot using Node.js and discord.js, with its Tauri desktop app in `windows/desktop/`.
- **`android/`** — the native Android implementation using Kotlin, Jetpack Compose and Kord.

Kirin Bots has its own cyber-kirin visual identity. The artwork is original to this repository and is not carried over from BotsApp. See [Android branding assets](android/branding/README.md).

## Windows desktop app

The Windows desktop app is a Tauri 2 shell for the existing Node.js bot. It provides an Overview dashboard, runtime console, Start/Stop/Restart controls, secure Discord-token storage through Windows Credential Manager, and first-run settings. It packages the current `windows/src/` bot and its production dependencies rather than maintaining a second copy of bot handlers. See [Windows desktop README](windows/desktop/README.md). Windows desktop CI builds the installer from `main`; versioned Windows installers remain separate from Android APK releases.

## Android implementation

The Android app runs its own local Discord bot through an Android foreground service. It stores the Discord token with Android Keystore encryption and uses Android-compatible media adapters.

The Android implementation is a separate Kotlin port. It does **not** package or execute the Windows Node.js runtime. The Windows bot source remains under `windows/src/`; its Tauri desktop launcher is maintained separately under `windows/desktop/`. Android changes do not rewrite either implementation.

The Android source has been transferred and adapted from the BotsApp implementation. APK packaging and physical-device/Discord acceptance testing have not been performed as part of this source transfer.

See [Android README](android/README.md), [compatibility notes](android/COMPATIBILITY.md) and [port map](android/PORT_MAP.md).

## Android build and release

Android source verification is separate from APK packaging. The workflows **Build Kirin Bots Android APKs** and **Release Kirin Bots Android APK** are manual-only; normal commits and version bumps do not trigger APK packaging or GitHub Releases. See [Android README](android/README.md) for Fastlane setup, ABI outputs and the release-note rule.

The old hosted-controller prototype is archived under [android/legacy-server](android/legacy-server/README.md). It is not required by the local Android bot runtime.

## Cross-platform data storage

The Windows and Android bot runtimes remain platform-specific, but the shared sync service in sync-service/README.md provides common Cloudflare D1 storage. The first connected feature is MAL News: one platform loads the RSS snapshot and the other consumes the same stored result. Other persistent bot stores can be migrated to the generic namespaced API in later steps.
