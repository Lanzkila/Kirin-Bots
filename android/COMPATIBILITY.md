# Kirin Bots Android runtime compatibility

This file records the platform compatibility decisions for the Kotlin Android port transferred from BotsApp.

## Runtime architecture

The Android app runs a local Kotlin/Kord bot. It does not embed the Windows Node.js process. One Android foreground service owns the single Discord client, starts and stops it, maintains its persistent notification, and reports runtime state to the Compose UI.

The Discord bot token is encrypted with Android Keystore AES-GCM. Telegram, Twitch and Gemini credentials use their own encrypted stores. Secrets must not be written to logs, exported backups or source control.

## Platform and build dependencies

- Minimum SDK: API 26.
- Compile SDK: API 37; target SDK: API 36.
- Java/Kotlin bytecode target: JVM 17.
- Kotlin Compose compiler plugin: 2.4.21.
- Android Gradle Plugin: 9.4.0.
- Gradle distribution: 9.6.0.
- Native yt-dlp/FFmpeg runtime: `io.github.junkfood02.youtubedl-android:0.18.1`.
- Kord: 0.19.0-SNAPSHOT.
- Koe voice transport: 3.1.0.
- libdave JNI: 0.2.0, built for `arm64-v8a` and `x86_64`.
- Android FFmpegKit-compatible dependency: `dev.ffmpegkit-maintained:ffmpeg-kit-full:8.1.9`.

The DAVE JNI helper requires Android NDK 27.2.12479018, CMake 3.26 or newer and Ninja. Python 3.11 is used only by native-source build tooling; it is not the Android yt-dlp runtime.

## Discord runtime

The foreground service owns one Kord client and requests the gateway intents needed by the implemented features:

- `Guilds` for server and command context.
- `GuildMessages` and `MessageContent` for message events and AutoMod inspection.
- `GuildMembers` for member join/leave events and configured auto-role assignment.

Message Content and Server Members are privileged intents and must be enabled for the bot in the Discord Developer Portal.

Slash-command registration runs after READY. The Android runtime checks existing global and guild command names and creates only missing guild-scoped definitions to avoid duplicate names alongside commands deployed by the Windows bot. Command options and behavior still need controlled-server compatibility tests.

## Media and voice

The Android app uses the native `youtubedl-android` runtime. The Engine Manager checks the official Stable/Nightly GitHub release channel and updates the active downloader through `YoutubeDL.updateYoutubeDL()`. FFmpegKit 8.1.9 remains the separate Opus/live and post-processing engine; both runtime paths still require physical-device acceptance.

The music path uses Koe/DAVE and progressive Opus packet delivery. Voice support is not considered fully accepted until audible playback, reconnect, packet timing, audio focus, Bluetooth routing and long-session stability are verified on physical devices and a controlled Discord server.

### Node.js parity additions (still WIP)

- `/yt` is a preview command, not a replacement for `/video` or the music player. It validates a single HTTPS YouTube video URL, posts the canonical watch URL for Discord's native player, then posts a metadata embed with the highest-quality trusted YouTube thumbnail available and a `BUKA YOUTUBE` link button. Prefix aliases are `~yt` and `~youtube`, subject to each guild's configured prefix.
- `/presence` is owner-only and reuses the Android global Presence settings and manager. Owner verification uses the Discord application record and fails closed when the owner cannot be confirmed.
- `/radio` uses per-server saved station IDs or a validated temporary HTTP(S) stream URL. FFmpegKit converts the live stream to Opus for the existing Koe voice transport in bounded five-minute segments, with reconnect backoff and a dedicated control panel. A separate HTTP reader requests ICY metadata, parses `StreamTitle`, station name/genre/bitrate and maintains recent-track history. Exact artist/title matches are queried through iTunes; only HTTPS artwork hosted on `mzstatic.com` is accepted and cached. Metadata read is separately cancellable and does not modify the FFmpeg audio pipeline. Radio playback redirects and actual stream servers still require security/compatibility acceptance; public-DNS validation alone is not proof of a safe final playback destination.
- The Radio panel refreshes connection state independently of the Music panel. Playback must still be tested on a real Discord server/device; no source-only CI result proves audible output.

## Platform lifecycle

- The user starts and stops the bot from the app.
- Android 13+ notification permission is required for the persistent notification experience.
- Android battery management may still restrict a long-running service; 24/7 operation is not guaranteed.
- Secrets must not appear in intents, logs, crash reports or source control.
- Only the supported 64-bit native ABIs are included.

## Acceptance still required

1. Real Discord login, slash-command visibility/replies and reconnect behavior.
2. Foreground-service start/stop, notification permission, screen-off and process-death behavior.
3. Moderation, AutoMod, suggestions, tickets, welcome/leave and role workflows on a controlled server.
4. Social feeds, Telegram delivery and notification retry behavior on physical devices.
5. yt-dlp source coverage, adaptive stream downloads, FFmpeg codecs and file storage on each supported ABI.
6. Audible Discord voice/music, Opus timing, reconnect, audio focus and Bluetooth-route behavior.
7. Verify FFmpeg licensing notices and source obligations before broad APK distribution.

A source-only transfer is not an acceptance test. No APK was built or published during this port.
