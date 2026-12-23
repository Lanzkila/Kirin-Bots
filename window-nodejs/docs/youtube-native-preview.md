# YouTube Native Preview — Windows NodeJS

The `/yt` slash command and `~yt` prefix command accept YouTube links copied from the Share button, including regular YouTube links, `music.youtube.com/watch?v=VIDEO_ID` Share links, `youtu.be/VIDEO_ID` and `youtube.com/live/VIDEO_ID` URLs. The bot normalizes the link to the canonical `https://www.youtube.com/watch?v=VIDEO_ID` URL and sends it as a standalone Discord message. Discord creates the native thumbnail/player preview, including the source thumbnail and play control.

For a normal video, the bot sends:
1. The canonical YouTube watch URL as a standalone message so Discord can render the native preview/player.
2. A separate **KIRIN VIDEO PLAYER** metadata panel with title, channel, duration, source resolution and a direct YouTube link.

## Live panel disabled

- The separate **KIRIN LIVE PLAYER** panel, its **TONTON LIVE** and **REFRESH** actions, and the Live refresh interaction handler are disabled using JavaScript `//` comments, not deleted.
- URLs detected by yt-dlp as Live, upcoming or archived are also sent through the regular native YouTube preview/player path. The bot does not create a second Live status panel.
- The original Live panel builders, refresh function and routing code remain in the source as commented or retained compatibility code so they can be restored later.
- Discord and YouTube still control whether the native preview can play. This change does not bypass private, age-restricted, unavailable or embedding restrictions.

## Commands

Slash command:

```text
/yt link:https://www.youtube.com/watch?v=VIDEO_ID
```

Prefix command:

```text
~yt https://www.youtube.com/watch?v=VIDEO_ID
```

Both accept copied YouTube Share links with extra query parameters such as `si=...`. A YouTube Music track link (`music.youtube.com/watch?v=...`) is normalized to `youtube.com/watch?v=...` using the same video ID, so Discord displays the video thumbnail/player rather than audio. Extra query parameters and playlist context are removed from the single-video preview URL. Playlist-only links without a `v` video ID are not accepted.

## Existing scope

- yt-dlp reads metadata for the Kirin information panel. The original YouTube link is still sent if metadata lookup fails.
- `/video` and `src/video.js` are unchanged.
- The MP4 attachment/compression helper remains in `src/youtube.js` as a compatibility path, but is not used by `/yt` or `~yt`.
- Music Player, Android and Python behavior are unchanged. `/yt` YouTube Music links are video-only and do not call the Music Player or voice audio pipeline.
- Automated tests verify URL normalization, preview-first message order and disabled Live routing. A real Discord client test is still required to confirm the final thumbnail/player rendering.
