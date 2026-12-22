# YouTube MP4 upload command

The Windows Node.js bot has a separate \`/yt\` command for posting a YouTube video as a Discord MP4 attachment. It does not replace or modify the existing \`/video\` command.

## Commands

Slash command:

\`\`\`
/yt link:<YouTube video URL> confirm_rights:true
\`\`\`

Prefix command (replace \`~\` with the server's configured prefix):

\`\`\`
~yt https://youtu.be/VIDEO_ID --confirm-rights
\`\`\`

The confirmation flag means the requester owns the video or has permission to redistribute it as a Discord attachment. The bot refuses the upload when confirmation is absent.

## Processing

1. Accept one HTTPS YouTube video URL (watch, youtu.be, live, shorts or embed). Channel and playlist URLs are rejected.
2. Check YouTube oEmbed first. Stop when access is denied, unavailable or cannot be verified.
3. Run yt-dlp in metadata-only mode. Do not use cookies, account login, proxies or alternate player clients.
4. Select one progressive HTTPS MP4 from googlevideo.com containing both audio and video. HLS/DASH and split audio/video streams are excluded.
5. Download with bounded redirects, MIME and MP4 signature checks, a 45-second timeout and a strict byte limit.
6. Send the MP4 through the bot's existing Discord client as a channel attachment. Discord can then display its native video attachment player when the file and client support it.

The upload limit defaults to 20 MiB. Set \`KIRIN_YOUTUBE_MAX_UPLOAD_BYTES\` in \`.env\` to a value from 1 MiB through 24 MiB. The bot needs View Channel, Send Messages and Attach Files in the destination channel. yt-dlp must be installed and available through PATH or \`YTDLP_PATH\`.

## Expected limitations

- An owner-disabled embed, age/account restriction, private/deleted video or unavailable oEmbed check stops the process. The bot does not bypass those restrictions.
- Many high-resolution or long videos exceed the Discord attachment size limit. The command selects a progressive MP4 that fits when yt-dlp reports its size; otherwise it stops without uploading.
- A successful \`ATTACHMENT_SENT\` response means Discord accepted the message and file. Verify actual inline playback in the Discord clients being used; it is not guaranteed by extraction alone.
- This command is separate from \`src/video.js\`, the existing \`/video\` command, music playback and voice state.
