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

- A direct `https://www.youtube.com/live/VIDEO_ID` URL is handled separately from MP4 uploads. The bot performs a metadata-only yt-dlp lookup and posts a dedicated Discord embed panel.
- A regular watch URL is also routed to the same panel when yt-dlp explicitly reports `is_live`.
- The panel uses a large 16:9 YouTube thumbnail, title, channel, live state, concurrent viewer count (when exposed by YouTube), duration and scheduled start time (when available).
- **TONTON LIVE** opens the canonical YouTube watch URL. **REFRESH** re-reads metadata and updates the existing panel; it does not create another message.
- The panel identifies LIVE, UPCOMING, ENDED, NOT LIVE and UNKNOWN states without guessing when YouTube metadata is missing. If metadata lookup fails, the panel still provides the watch link and a refresh control.
- The bot needs `View Channel`, `Send Messages` and `Embed Links` to render the full panel. Without `Embed Links`, it sends a plain link with a TONTON LIVE button.
- This is a Discord information panel with a thumbnail and YouTube link, not a bot-broadcast video player or Discord Go Live stream.

## Expected limitations

- An owner-disabled embed, age/account restriction, private/deleted video or unavailable oEmbed check stops the process. The bot does not bypass those restrictions.
- Many high-resolution or long videos exceed the Discord attachment size limit. The command first selects a progressive MP4 that fits; if none fits, it attempts bounded FFmpeg compression. Very long videos may still exceed the target or need a shorter clip.
- A successful \`ATTACHMENT_SENT\` response means Discord accepted the message and file. Verify actual inline playback in the Discord clients being used; it is not guaranteed by extraction alone.
- When `Embed Links` is missing, the bot still sends the MP4 attachment with a plain title and a YouTube link button, but the metadata panel is omitted.
- This command is separate from \`src/video.js\`, the existing \`/video\` command, music playback and voice state.
