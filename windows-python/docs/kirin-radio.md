# Kirin Radio — Windows Python

Kirin Radio is a separate Python runtime from the Music Player. It owns its station store, FFmpeg stream source, ICY metadata reader, session state and radio panel.

## Commands

Slash and prefix group commands:

- /radio list — show this server's saved stations.
- /radio add name url — save a station (Manage Server).
- /radio remove station_id — remove a saved station (Manage Server).
- /radio play source — play an HTTP/HTTPS stream URL directly, or play a saved Station ID.
- /radio nowplaying — show the active station status.
- /radio reconnect — restart the active stream without changing stations.
- /radio stop — stop radio and release its voice session when Radio opened the connection.

Prefix examples use the server's configured prefix, such as ~radio play https://host/live, ~radio play ID, ~radio reconnect and ~radio stop.

Use /radio add name url for a station intended for ongoing reuse. Saved station data is stored in data/radio-stations.json, separately for each guild. Direct stream URLs are not automatically saved and appear as Direct Stream in the panel.

## Panel

The panel matches the Node.js layout: the same dark Discord embed content and six station/status fields, NOW PLAYING, optional STATION INFO, and the five most recent distinct ICY track titles. Its five controls are displayed in one action row:

Pause · Vol − · Vol + · Mute · Stop

Reconnect is a command rather than a button, because Discord permits at most five buttons in one action row.

When Radio is stopped, its existing panel changes to a **SESSION ENDED** state, identifies the station and last detected track, reports the voice connection state, and disables playback controls. Use `/radio play` or the prefix equivalent to start a new session.

## Runtime and compatibility

- FFmpeg decodes the HTTP/HTTPS stream to PCM through Pycord's FFmpegPCMAudio; PCMVolumeTransformer provides volume and mute controls.
- An independent aiohttp ICY reader extracts StreamTitle, icy-name, icy-genre, icy-br and icy-description without sharing the FFmpeg audio response.
- Stream URLs and metadata redirects are checked for public HTTP/HTTPS destinations. Private, loopback, link-local and reserved host addresses are rejected.
- Reconnect uses bounded exponential delay and a finite attempt limit. Stop and bot shutdown cancel metadata/reconnect tasks and clean up the FFmpeg source.
- Station storage is atomic and per-guild. A failed save rolls back its in-memory mutation.
- Radio refuses to start while Music Player has a current track or queued tracks. While Radio is active, Music Player commands and player controls that can claim or modify the guild audio session are rejected.

Pycord exposes one VoiceClient per guild, unlike the separate Voice connection used by the Node.js Radio runtime. Python Radio therefore reuses an idle guild voice connection, or opens one if the bot is not connected. When Radio opened that connection, Stop releases it; when it reused an existing idle connection, Stop leaves that connection available for Music Player.

## Validation

Unit tests cover URL policy, ICY metadata parsing, persistent station storage, one-row button layout and Music/Radio control isolation. A live Discord acceptance check is still required for the installed FFmpeg build and each provider's stream format, metadata availability and voice output.
