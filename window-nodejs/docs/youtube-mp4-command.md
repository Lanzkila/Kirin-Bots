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
6. Send the MP4 through the bot's existing Discord client as a channel attachment. Discord can then display its native video attachment player when the file and client support it.

The upload limit defaults to 20 MiB. Set \`KIRIN_YOUTUBE_MAX_UPLOAD_BYTES\` in \`.env\` to a value from 1 MiB through 24 MiB. The bot needs View Channel, Send Messages and Attach Files in the destination channel. yt-dlp must be installed and available through PATH or \`YTDLP_PATH\`.

## YouTube Live links

- A direct `https://www.youtube.com/live/VIDEO_ID` URL is handled as a live-link request. The bot posts the canonical YouTube watch URL in the destination text channel so Discord can generate its normal link preview.
- A regular watch URL is also recognized as live when yt-dlp metadata explicitly reports `is_live`. In that case the bot posts the link instead of trying to create a short MP4 attachment.
- Link previews require the bot's `Embed Links` permission and depend on Discord/YouTube preview availability. Members can still open the YouTube link if a preview is not shown.
- This sends a link and lets Discord render its preview; it does not make the bot broadcast video frames as a Discord Go Live stream.

## Expected limitations

- An owner-disabled embed, age/account restriction, private/deleted video or unavailable oEmbed check stops the process. The bot does not bypass those restrictions.
- Many high-resolution or long videos exceed the Discord attachment size limit. The command selects a progressive MP4 that fits when yt-dlp reports its size; otherwise it stops without uploading.
- A successful \`ATTACHMENT_SENT\` response means Discord accepted the message and file. Verify actual inline playback in the Discord clients being used; it is not guaranteed by extraction alone.
- This command is separate from \`src/video.js\`, the existing \`/video\` command, music playback and voice state.
