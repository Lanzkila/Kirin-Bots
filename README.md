# Kirin Bots

The repository contains two independent implementations:

- **`windows/`** — the original Kirin Bots Discord bot using Node.js and discord.js.
- **`android/`** — the native Android implementation using Kotlin, Jetpack Compose and Kord.

## Android implementation

The Android app runs its own local Discord bot through an Android foreground service. It stores the Discord token with Android Keystore encryption and uses Android-compatible media adapters.

The Android implementation is a separate Kotlin port. It does **not** package or execute the Windows Node.js runtime. The Windows source remains under `windows/` and is not rewritten by Android changes.

The Android source has been transferred and adapted from the BotsApp implementation. APK packaging and physical-device/Discord acceptance testing have not been performed as part of this source transfer.

See [Android README](android/README.md), [compatibility notes](android/COMPATIBILITY.md) and [port map](android/PORT_MAP.md).
