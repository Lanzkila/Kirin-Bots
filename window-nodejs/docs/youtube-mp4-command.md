# YouTube Video Player — Windows NodeJS

The `/yt` slash command and `~yt` prefix command download one eligible progressive MP4 from YouTube and send it as a Discord file attachment. Discord renders that attachment in its native video player inside the channel.

The bot first checks YouTube metadata and eligible MP4 formats. It downloads the selected format, verifies the MP4 signature and size, then posts the video attachment with the Kirin metadata panel. If a temporary `googlevideo` CDN URL is rejected or expires, the bot retries that selected format through yt-dlp's own download engine. Oversized sources use the existing bounded FFmpeg compression path.

## Commands

Slash command:

```text
/yt link:<YouTube video URL>
```

Prefix command:

```text
~yt https://youtu.be/VIDEO_ID
```

For a normal video, the bot posts one message containing:
- The MP4 attachment, displayed by Discord's native video player.
- The **KIRIN VIDEO PLAYER** metadata panel with title, channel, duration, selected resolution, **TONTON VIDEO** and **REFRESH** actions.

## Permissions and dependencies

- **View Channel**, **Send Messages** and **Attach Files** are required.
- **Embed Links** enables the full metadata panel. Without it, the MP4 attachment is still sent with a compact text fallback.
- yt-dlp is required for metadata extraction and the direct-download retry.
- FFmpeg is required only when a source is larger than the configured attachment limit and needs compression.
- The default attachment target is 19,000,000 bytes. Configure `KIRIN_YOUTUBE_MAX_UPLOAD_BYTES` between 1 MiB and 24 MiB. The default source-processing cap is 256 MiB; configure `KIRIN_YOUTUBE_MAX_SOURCE_BYTES` between 16 MiB and 512 MiB.

## Live and existing video commands

- Direct YouTube `/live/` URLs and regular watch URLs detected as active/upcoming/archived live streams continue through the existing KIRIN LIVE PLAYER link-and-status flow. They are not treated as downloadable MP4 files.
- `/video` and `src/video.js` are unchanged.
- Music Player remains audio-only and is not connected to this Video Player.
- No Discord Activity, GitHub Pages, external web hosting, bot token or user-account token is required.

## Limitations

- The video must expose an eligible progressive MP4 containing both audio and video. Videos that require sign-in, are private, unavailable or do not expose a suitable MP4 cannot be attached.
- Discord's attachment limit still applies. The FFmpeg fallback compresses a supported source; it does not bypass Discord limits or YouTube access restrictions.
- Live playback and the native MP4 player still require a real Discord-client test on desktop and Android. Automated tests cover the file pipeline and message payload, not the final client rendering.
