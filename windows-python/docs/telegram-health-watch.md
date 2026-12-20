# Telegram Bridge and Health Watch

## Telegram Bridge

Configure TELEGRAM_BOT_TOKEN in windows-python/.env. Keep the token private and never commit the local .env file. Add the bot to each source channel or group and grant it permission to read posts.

| Command | Purpose |
|---|---|
| /telegram | List bridges configured in the current Discord server. |
| /telegram add | Connect an @username, public t.me link or numeric Chat ID to a Discord text channel. |
| /telegram remove | Remove a bridge and its pending deliveries. |
| /telegram discover | Show Telegram chats recently seen by the bot. |
| /telegram test | Send a test card to the selected Discord destination. |
| /telegram status | Show bot identity, bridge/pending counts and the last polling time. |

The runtime polls message and channel_post updates every 15 seconds. Its first poll records a no-replay baseline. Later polls request updates after the persisted offset. Pending entries remain for 48 hours; at most 20 are delivered per poll. Successful delivery advances the bridge checkpoint.

Media forwarding is limited to 20 MiB per file. API JSON is limited to 2 MiB. Telegram file paths are validated and the bot token is redacted from errors. The state is stored separately in telegram.json, using the same top-level data shape as the Node bridge.

## Health Watch

Health Watch starts with the Discord Gateway and checks yt-dlp, FFmpeg, AniList public GraphQL and MyAnimeList News RSS every 10 minutes. Each external check has a timeout and bounded response handling.

A notification is sent to configured Error Log channels after two consecutive failures. When the dependency becomes healthy again, Health Watch sends one recovery notification. Use /healthwatch for the current state and /healthwatch test to force a check. Manage Server permission is required.

## Local acceptance still required

Automated tests cover API/source parsing, durable state, update deduplication, attachment payloads, command registration and failure/recovery transitions. Local acceptance is still required for Telegram bot permissions, actual source posts/media, Discord attachment delivery, role mentions, quiet-hours queueing, Error Log routing and the real D:/MPCHC executable paths.