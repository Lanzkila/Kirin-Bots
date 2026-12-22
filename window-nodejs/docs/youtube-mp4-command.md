# YouTube Video Player — Windows NodeJS

The `/yt` slash command and `~yt` prefix command open the Kirin Video Player Activity for ordinary YouTube videos. The Activity uses YouTube's official IFrame Player in a large responsive 16:9 layout inside Discord. It does not upload an MP4 attachment and does not download temporary `googlevideo` CDN URLs.

## Commands

Slash command:

```text
/yt link:<YouTube video URL>
```

Prefix command:

```text
~yt https://youtu.be/VIDEO_ID
```

The bot posts a KIRIN VIDEO PLAYER panel. Press **BUKA KIRIN VIDEO PLAYER** to launch the Activity. The panel has a separate **BUKA YOUTUBE** fallback. The YouTube player itself provides play/pause, seek, volume, quality and fullscreen controls.

## Setup

1. In `window-nodejs/activity/config.js`, replace the Application ID placeholder with the public `CLIENT_ID` used by the bot. Never put a Bot Token or Client Secret in this file.
2. In repository Settings → Pages, set Build and deployment source to GitHub Actions.
3. Run or re-run the **Kirin Video Player Activity Pages** workflow. The site root is `https://lanzkila.github.io/Kirin-Bots/`.
4. In the same Discord application, enable Activities.
5. Add these Discord Activities URL mappings:
   - `/` → `lanzkila.github.io/Kirin-Bots`
   - `/discord-sdk` → `cdn.jsdelivr.net`
   - `/youtube` → `www.youtube.com`
6. Restart the bot and test `/yt link:` in a channel where it can view and send messages.

## Live and existing video commands

- Direct YouTube `/live/` URLs and regular watch URLs detected as active/upcoming/archived live streams continue through the existing KIRIN LIVE PLAYER flow. It still sends the clean native YouTube URL first and the separate status panel second.
- `/video` and `src/video.js` are unchanged.
- Music Player remains audio-only and is not connected to this Video Player Activity.
- Legacy MP4 download/FFmpeg helpers and refresh handlers remain in `src/youtube.js` for compatibility with older panel messages. They are not used by `/yt` or `~yt` now.

## Limitations

- GitHub Pages must be enabled once by a repository administrator; the initial Pages workflow currently fails when the Pages site has not been created.
- Activity launch requires Activities enabled and a correct URL Mapping in Discord Developer Portal.
- YouTube playback may be blocked for private, age-restricted, deleted or embedding-disabled videos. No restrictions are bypassed.
- Autoplay may be blocked by the Discord/browser client; use the YouTube Play button if required.
- The official YouTube IFrame Player controls resolution selection according to the source and client. Kirin does not transcode or upload the video in this mode.
- Real Discord playback on desktop and mobile remains an acceptance test; successful CI does not prove external YouTube playback.
