<div align="center">
  <img src="branding/kirinbots-brand.png" alt="Kirin Bots mascot and wordmark" width="256">

  <p><strong>Four platforms: Android · Windows Desktop · Windows Node.js · Windows Python</strong></p>

  <!-- PLATFORM_VERSION_BADGES_START -->
  <p>
    <a href="android/README.md"><img src="https://img.shields.io/static/v1?label=Android&message=0.3.28&color=3DDC84&logo=android&logoColor=white" alt="Android latest notes version 0.3.28"></a>
    <a href="desktop/README.md"><img src="https://img.shields.io/static/v1?label=Windows+Desktop&message=0.1.14&color=0078D4&logo=windows&logoColor=white" alt="Windows Desktop latest notes version 0.1.14"></a>
    <a href="window-nodejs/README.md"><img src="https://img.shields.io/static/v1?label=Windows+Node.js&message=2.2.3&color=339933&logo=nodedotjs&logoColor=white" alt="Windows Node.js latest notes version 2.2.3"></a>
    <a href="windows-python/README.md"><img src="https://img.shields.io/static/v1?label=Windows+Python&message=0.1.0&color=3776AB&logo=python&logoColor=white" alt="Windows Python latest notes version 0.1.0"></a>
  </p>
  <!-- PLATFORM_VERSION_BADGES_END -->
  <sub>Badges follow the newest versioned release notes for each platform. Windows Python uses its package version until versioned release notes are added. A badge does not mean that a planned version has been published.</sub>
</div>

# Kirin Bots

The repository contains four Kirin Bots platform/runtime projects:

- **`desktop/` — Windows Desktop** — the Tauri desktop application with its UI, Rust controller, packaging and release notes. It launches the existing Node.js bot runtime.
- **`window-nodejs/` — Windows Node.js** — the standalone Node.js/discord.js bot source, runtime dependencies, tests and bot data used by the Desktop app.
- **`windows-python/` — Windows Python** — the separate Python port of the Windows bot runtime, with its own `src/`, dependencies, tests and setup guide. It is not yet the Desktop app's runtime.
- [Utility module guide](docs/utility.md) — shared slash/prefix commands and calculator/unit conversion syntax for Node.js and Python.
- **`android/` — Android** — the native Kotlin, Jetpack Compose and Kord implementation.

Kirin Bots has its own cyber-kirin visual identity. The artwork is original to this repository and is not carried over from BotsApp. See [Android branding assets](android/branding/README.md).

<details>
<summary>Windows desktop app</summary>

The Windows desktop app is a Tauri 2 shell for the existing Node.js bot. It provides an Overview dashboard, runtime console, Start/Stop/Restart controls, secure Discord-token storage through Windows Credential Manager, and first-run settings. It packages the current `window-nodejs/src/` bot and its production dependencies rather than maintaining a second copy of bot handlers. See [Windows desktop README](desktop/README.md). Windows desktop CI builds the installer from `main`; versioned Windows installers remain separate from Android APK releases.

</details>

<details>
<summary>Android implementation</summary>

The Android app runs its own local Discord bot through an Android foreground service. It stores the Discord token with Android Keystore encryption and uses Android-compatible media adapters.

The Android implementation is a separate Kotlin port. It does **not** package or execute the Windows Node.js runtime. The Windows bot source remains isolated under `window-nodejs/src/`; the Tauri desktop application is maintained separately at the repository root under `desktop/`. Android changes do not rewrite either implementation.

The Android source has been transferred and adapted from the BotsApp implementation. APK packaging and physical-device/Discord acceptance testing have not been performed as part of this source transfer.

See [Android README](android/README.md), [compatibility notes](android/COMPATIBILITY.md) and [port map](android/PORT_MAP.md).

</details>

<details>
<summary>Android build and release</summary>

Android source verification is separate from packaging and publishing. The manual **Build Kirin Bots Android APKs** workflow uploads debug APKs as CI artifacts. The unified **Kirin Bots App Release** workflow can be dispatched with Android or Windows selected, or activated by a dedicated platform trigger file; it publishes versioned prereleases for testing. Ordinary source commits and version bumps do not publish releases. See [Android README](android/README.md) for Fastlane setup, ABI outputs and release-note requirements.

The old hosted-controller prototype is archived under [android/legacy-server](android/legacy-server/README.md). It is not required by the local Android bot runtime.

</details>

<details>
<summary>Platform-local data</summary>

The Android and Windows bot runtimes are independent and use their own local data stores. The current architecture does not require a shared Cloudflare Worker, D1 database or cross-platform data-sync service.

</details>
