# Android compatibility assessment

Last checked: 2026-11-12

## Decision

Keep **Plan A: Node.js embedded in the APK**. Do not port the bot to Python at this stage.

The native Android app is Kotlin + Jetpack Compose. The existing JavaScript bot remains in `../windows/`; Android-specific runtime and process integration must live under this directory.

## Findings from the current Windows bot

The Windows package declares Node.js `>=22.12.0` and currently depends on:

| Package / feature | Android assessment | Work needed |
| --- | --- | --- |
| `discord.js` | JavaScript runtime dependency; no direct Windows-only API seen in the entry file | Validate WebSocket, TLS, intents and long-running connection on the embedded Node build |
| `@google/genai` | Node package; exact runtime behavior still needs testing | Run API smoke test on Android |
| `dotenv`, `rss-parser` | JavaScript packages | Expected to be lower risk; validate filesystem paths and networking |
| `@napi-rs/canvas` | An Android ARM64 package exists for this native addon | Test the exact lockfile resolution and N-API ABI inside the selected Node runtime; do not assume all Android ABIs are covered |
| `@discordjs/voice` + `opusscript` | Voice package supports Opus playback, but still needs an Android-compatible audio path | Test native UDP/network behavior, audio output and FFmpeg integration |
| `yt-dlp` | Called as an external executable by `src/video.js` | Package a compatible Android executable/runtime and invoke it from app-private storage |
| `ffmpeg` | Checked and launched as an external executable by `src/system.js` and music code | Bundle an Android build, manage executable permissions and validate codecs |
| `node:child_process` | Used by `src/video.js` and `src/system.js` | Verify it works with app-private executable paths and Android linker restrictions |

## Runtime blocker

The upstream `nodejs-mobile` release page currently lists Node.js 18.20.4 as its latest Android-capable packaged release. That is below the Windows bot's declared minimum of 22.12.0, so that prebuilt runtime cannot be dropped into this project unchanged.

The upstream Node.js build guide describes Android as an unsupported/experimental platform with no Android CI testing. It documents an Android NDK build path, but a custom build would need to be maintained and tested by this project.

A community Node 24 Android build may be investigated as an experiment, but it is not treated as a trusted production runtime until its source, build provenance, ABI coverage, security updates and native-addon compatibility are verified.

## Proposed validation order

1. Build and smoke-test a Node.js 22.12+ (preferably a maintained Node 24 LTS line) Android runtime for `arm64-v8a`.
2. Start a trivial JS file from Kotlin and verify `process.version`, HTTPS, TLS, WebSocket and DNS.
3. Load the existing bot's dependency tree from an Android-only copy; do not edit `../windows/`.
4. Test `discord.js` login and reconnect behavior with a test bot.
5. Test `@napi-rs/canvas` image generation.
6. Test `@discordjs/voice`, `opusscript`, Android audio output and UDP voice connections.
7. Package and test Android builds of FFmpeg and yt-dlp; replace Windows-only executable assumptions through an Android adapter.
8. Only after those checks, connect the runtime to an Android foreground service and enable Start/Stop controls in the UI.

## Current implementation status

- Android application module: scaffolded.
- Minimum Android API: 29 (Android 10).
- Kotlin / Compose interface: scaffolded.
- Unit tests: added for platform and runtime-readiness contract.
- Embedded Node.js runtime: not bundled.
- Discord connection: not implemented.
- Voice, FFmpeg and yt-dlp: not integrated.
- APK: a scaffold/debug APK may be built by CI; it is not a working bot APK.

Python remains a fallback only if the Node.js runtime or critical native dependencies prove impractical after the compatibility tests.
