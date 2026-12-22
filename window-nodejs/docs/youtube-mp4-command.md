# YouTube MP4 upload command

The Windows Node.js bot has a separate \`/yt\` command for posting a YouTube video as a Discord MP4 attachment. It does not replace or modify the existing \`/video\` command.

## Commands

Slash command:

\`\`\`
/yt link:<YouTube video URL>
\`\`\`

Prefix command (replace \`~\` with the server's configured prefix):

\`\`\`
~yt https://youtu.be/VIDEO_ID
\`\`\`


## Processing

1. Accept one HTTPS YouTube video URL (watch, youtu.be, live, shorts or embed). Channel and playlist URLs are rejected.
2. Check YouTube oEmbed first. Stop when access is denied, unavailable or cannot be verified.
3. Run yt-dlp in metadata-only mode. Do not use cookies, account login, proxies or alternate player clients.
4. Select one progressive HTTPS MP4 from googlevideo.com containing both audio and video. HLS/DASH and split audio/video streams are excluded.
5. Download with bounded redirects, MIME and MP4 signature checks, a 45-second timeout and a strict byte limit.
6. Send the MP4 through the bot's existing Discord client as a channel attachment. When `Embed Links` is available, the same message also contains a separate YouTube Video panel with a large thumbnail, title, channel, duration, MP4 resolution and **TONTON VIDEO** / **REFRESH** buttons.
7. The native Discord attachment player remains the actual uploaded MP4. The panel's TONTON VIDEO button opens the original YouTube page; REFRESH updates panel metadata without replacing the attached MP4.

The safe upload target defaults to 19,000,000 bytes (19 MB), leaving headroom below Discord's 20 MB free upload limit. Set `KIRIN_YOUTUBE_MAX_UPLOAD_BYTES` in `.env` to a value from 1 MiB through 24 MiB only when the destination channel supports that larger file size. If every progressive MP4 exceeds that limit, the bot selects the smallest progressive source within a bounded source cap and re-encodes it to H.264/AAC with FFmpeg. The source cap defaults to 256 MiB; configure `KIRIN_YOUTUBE_MAX_SOURCE_BYTES` from 16 MiB through 512 MiB. Install FFmpeg in PATH or set `FFMPEG_PATH`. The bot needs View Channel, Send Messages and Attach Files in the destination channel. yt-dlp must be installed and available through PATH or `YTDLP_PATH`.

## YouTube Live panel

- A direct `https://www.youtube.com/live/VIDEO_ID` URL is handled separately from MP4 uploads. A regular `/watch` URL is also routed to the Live panel when yt-dlp identifies an active, upcoming or archived live broadcast.
- The message keeps a clean `https://www.youtube.com/live/VIDEO_ID` URL in its content so Discord can generate its native YouTube link preview/player. The metadata embed deliberately has no duplicate URL and no external **TONTON LIVE** link button; playback is started from Discord's native preview instead of a panel button that opens the YouTube app.
- The separate metadata panel shows the title, channel, LIVE/UPCOMING/ENDED state, concurrent viewer count, duration and scheduled start time where available. It selects the highest-resolution valid YouTube thumbnail returned by yt-dlp.
- **REFRESH** re-reads metadata and updates the existing panel message without removing the native preview URL or creating another message.
- The panel identifies LIVE, UPCOMING, ENDED, NOT LIVE and UNKNOWN states without inventing viewer counts or guessing when metadata is missing. If metadata lookup fails, the native preview link remains in the message and the panel explains that status is unknown.
- The bot needs `View Channel`, `Send Messages` and `Embed Links` for the full panel and Discord-generated link preview. Without `Embed Links`, it sends the plain YouTube Live URL; Discord may not generate the inline preview.
- Discord controls the preview/player dimensions. The bot can provide a 16:9 high-resolution thumbnail and preserve the native player, but cannot force an embed to exceed Discord's client width or guarantee playback for every YouTube stream.
- This is a Discord-native YouTube link preview with a separate status panel, not a bot-broadcast video player or Discord Go Live stream.

## Expected limitations

- An owner-disabled embed, age/account restriction, private/deleted video or unavailable oEmbed check stops the process. The bot does not bypass those restrictions.
- Many high-resolution or long videos exceed the Discord attachment size limit. The command first selects a progressive MP4 that fits; if none fits, it attempts bounded FFmpeg compression. Very long videos may still exceed the target or need a shorter clip.
- A successful \`ATTACHMENT_SENT\` response means Discord accepted the message and file. Verify actual inline playback in the Discord clients being used; it is not guaranteed by extraction alone.
- When `Embed Links` is missing, the bot still sends the MP4 attachment with a plain title and a YouTube link button, but the metadata panel is omitted.
- This command is separate from \`src/video.js\`, the existing \`/video\` command, music playback and voice state.
