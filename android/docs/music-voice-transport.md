# Discord music voice transport migration (Android)

## Target architecture

- Kord remains the main bot Gateway client for commands, interactions, guild/member state and ordinary bot features.
- Koe 3.x owns the separate Discord media voice connection, current voice Gateway protocol handling, DAVE encryption and RTP/UDP delivery.
- yt-dlp continues to resolve the original YouTube / YouTube Music page URL into an audio source.
- FFmpeg continues to encode the source as 48 kHz stereo Opus. Raw Opus packets are passed directly to Koe's AudioFrameProvider.
- No hosted Lavalink node, paid voice server or remote music backend is used.

## Android native DAVE

Koe's DAVE implementation uses libdave-jvm JNI. Kirin Bots packages `libdave-jvm.so` for `arm64-v8a` and `x86_64` by building the upstream libdave-jvm 0.2.0 source with Android NDK 27.2.12479018.

The Gradle task `:app:buildDaveAndroidNatives` stages native libraries into the generated Android jniLibs source set. APK packaging depends on this task, so the app cannot silently ship without its DAVE runtime.

## Connection sequence

1. Subscribe to the main Kord Gateway's voice state and voice server update events.
2. Send the bot's voice channel update through the correct Kord shard.
3. Combine the resulting voice session ID with the voice endpoint and token.
4. Connect Koe to the Discord media voice Gateway and wait for UDP readiness.
5. Deliver raw Opus frames using Koe's audio frame provider.

## Validation boundary

CI must compile the Kotlin integration and build both Android DAVE native ABIs. Actual audible playback still requires a real Discord voice session from the Android app; source compilation alone is not considered proof of playback.
