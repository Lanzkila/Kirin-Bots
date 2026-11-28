# BotsApp

Run one Discord bot directly from your Android phone. BotsApp includes an ON/OFF dashboard, command reference and runtime console. It connects to Discord from your phone, so a VPS or separate hosted bot server is not required.

**v0.7.8** · Android 8.0+ · Debug/testing build

**[Universal APK](https://github.com/lanzmagick/BotsApp/releases/download/v0.7.8/BotsApp-0.7.8-universal-debug.apk)** · [ARM64 APK](https://github.com/lanzmagick/BotsApp/releases/download/v0.7.8/BotsApp-0.7.8-arm64-v8a-debug.apk) · [x86_64 APK](https://github.com/lanzmagick/BotsApp/releases/download/v0.7.8/BotsApp-0.7.8-x86_64-debug.apk) · [All Releases](https://github.com/lanzmagick/BotsApp/releases) · [Changelog](CHANGELOG.md) · [v0.7.8 Release Notes](release%20notes/0.7.8.md)

> The APKs are debug-signed for testing. The Universal APK is the easiest choice for most users; ABI-specific APKs are smaller and should be installed only on matching devices.

<details>
<summary><strong>Build APKs with Fastlane</strong></summary>

BotsApp uses the **Fastlane Ruby gem** to automate Android APK builds. The pinned Fastlane version is `2.242.0` and the project uses Bundler to keep the tool version consistent.

```bash
bundle install
bundle exec fastlane android build_apks
```

The lane runs Gradle `assembleDebug`, reads the Android output metadata, checks that all expected APKs exist, then stages these files under `dist/apk/`:

- `BotsApp-<version>-universal-debug.apk`
- `BotsApp-<version>-arm64-v8a-debug.apk`
- `BotsApp-<version>-x86_64-debug.apk`
- `SHA256SUMS.txt`

The Android build currently targets **arm64-v8a** and **x86_64**. The Universal APK contains both supported ABIs. 32-bit ABIs are not included because the current Python 3.13 and native FFmpeg dependencies are configured for the supported 64-bit targets.

</details>

<details>
<summary><strong>Install and connect your Discord bot</strong></summary>

1. Download the [latest BotsApp APK](https://github.com/lanzmagick/BotsApp/releases/latest) and install it on your Android phone. Allow your browser or file manager to install APK files when Android asks.
2. Open the [Discord Developer Portal](https://discord.com/developers/applications).
3. Create or select your Discord application, open **Bot**, and copy its **Bot Token**. Do not use your personal Discord account token.
4. Invite the bot to your Discord server using OAuth2 URL Generator. Select the `bot` and `applications.commands` scopes and grant only the permissions needed by the features you will use.
5. Open BotsApp and go to **Settings**.
6. Tap **Add bot token**, paste the Bot Token and choose **Save securely**.
7. Return to **Home** and tap **ON**. Wait for the bot status to show that it is connected.
8. Open **Commands** in BotsApp or use `/help` in your Discord server.

The token is encrypted on the phone using Android Keystore. Never share it in chat, screenshots, issue reports or source code. If a token is exposed, reset it in the Discord Developer Portal.

### Two separate Discord token methods

**1. Save the token inside BotsApp (phone runtime)**

Open **Settings → Discord Bot Token**, paste the Discord Bot Token and save it. BotsApp encrypts the token with Android Keystore. This local copy is used when the phone starts its one bot runtime and is excluded from app-data backups.

**2. Save a separate token as a GitHub Actions Secret (CI validation)**

Open the repository **Settings → Secrets and variables → Actions → New repository secret** and create **`DISCORD_TOKEN`**. Paste the Discord Bot Token as the secret value. The CI workflow reads it only in the backend token-validation step on pushes to `main`. It is not printed, passed to the Android build job or bundled into the APK. Pull-request builds skip the live token check. This secret is stored by GitHub Actions, not by the app.

These methods are independent: adding `DISCORD_TOKEN` in GitHub does **not** log BotsApp in on your phone. To run the local bot, save its token separately in BotsApp Settings. The Actions secret is optional and only validates the CI credential.

</details>

<details>
<summary><strong>App navigation</strong></summary>

| Section | What it does |
| --- | --- |
| **Home** | Shows bot connection status, server count and ON/OFF controls. |
| **Commands** | Lists the slash commands included in the Android build. |
| **Console** | Shows runtime messages from the local bot process. |
| **Settings** | Saves, updates or removes the Discord Bot Token and controls the bot service. |

BotsApp runs one bot instance locally on the phone. The foreground service displays an ongoing notification while the bot is active. Keep notifications enabled and review battery restrictions on your device for longer sessions.

</details>

<details>
<summary><strong>Commands available in BotsApp</strong></summary>

The commands below have Android-side definitions and handlers in v0.7.2. Their results still depend on the bot's Discord permissions, role hierarchy, channel permissions and server configuration.

<details>
<summary><strong>General and server setup</strong></summary>

| Command | Purpose |
| --- | --- |
| `/ping` | Check whether the bot responds. |
| `/help` | Show the available Android command list. |
| `/userinfo` | Show basic information about a Discord user. |
| `/serverinfo` | Show basic information about the current server. |
| `/setup` | Save welcome, leave, moderation-log, error-log and auto-role settings. |

**Setup note:** `/setup` saves these destinations and the optional auto-role. BotsApp sends welcome/leave messages, applies the configured role when a member joins, and sends moderation/error logs to their selected channels.

**Member event requirement:** Enable **Server Members Intent** under **Bot → Privileged Gateway Intents** in the Discord Developer Portal. The bot also needs **Manage Roles** for auto-role assignment.

</details>

<details>
<summary><strong>Member moderation</strong></summary>

| Command | Purpose |
| --- | --- |
| `/warn` | Give a member a warning. |
| `/warnings` | View a member's warning records. |
| `/clearwarnings` | Clear a member's warning records. |
| `/timeout` | Timeout a member for a selected duration. |
| `/kick` | Remove a member from the server. |
| `/ban` | Ban a member from the server. |
| `/unban` | Remove a ban using the Discord User ID. |
| `/case` | View one moderation case. |
| `/cases` | View a member's moderation cases. |

</details>

<details>
<summary><strong>Channel management</strong></summary>

| Command | Purpose |
| --- | --- |
| `/purge` | Delete 2–100 recent messages. |
| `/lock` | Prevent members covered by the channel's @everyone overwrite from sending messages. |
| `/unlock` | Restore the saved @everyone channel permissions. |
| `/slowmode` | Set channel slowmode from 0 to 21,600 seconds. |

</details>

<details>
<summary><strong>Automation</strong></summary>

| Command | Purpose |
| --- | --- |
| `/automod` | Enable or disable spam, duplicate-message, mention-spam, invite and excessive-caps filters. Use `filter:status` to view current settings. |
| `/temprole` | Give a member a role for 1–525,600 minutes; the bot checks and removes expired grants. |
| `/rolemenu create` | Create a panel with up to five buttons that let members add or remove their own roles. |

**AutoMod requirement:** Enable **Message Content Intent** under **Bot → Privileged Gateway Intents** in the Discord Developer Portal. The bot also needs permission to view and manage messages in channels where AutoMod should work.

</details>

<details>
<summary><strong>Suggestions and support tickets</strong></summary>

| Command | Purpose |
| --- | --- |
| `/suggestconfig setchannel` | Choose the channel where suggestions are posted. |
| `/suggestconfig removechannel` | Send new suggestions to the channel where the command is used. |
| `/suggest` | Submit a suggestion with 👍 and 👎 voting buttons. |
| `/suggeststatus` | Set a suggestion to pending, accepted or rejected. |
| `/ticket panel` | Create an Open Ticket panel, optionally choosing a text channel and ticket category. |
| `/ticket close` | Close the current ticket. |

Suggestions and ticket records are stored locally by the app. Ticket creation requires the bot to create channels and edit channel permissions. The requester, bot and eligible moderator roles receive access; @everyone is denied access to the private ticket channel.

</details>
</details>

<details>
<summary><strong>Social feeds on the current main branch</strong></summary>

The unreleased Android source on `main` adds YouTube channel, GitHub release and Twitch LIVE notifications. To use Twitch, first save a Twitch Client ID and Client Secret under **Settings → Twitch API credentials**; the credentials are encrypted with Android Keystore and excluded from backups:

| Command | Purpose |
| --- | --- |
| `/social add link channel` | Subscribe a YouTube channel, Twitch profile or GitHub repository and choose its Discord destination. |
| `/social list` | View saved feeds and recent polling errors. |
| `/social remove id` | Remove a saved feed by its list number. |
| `/social test id` | Send the newest item as a test notification. |

New subscriptions record the latest item as a baseline, so old posts are not sent immediately. Feeds poll every five minutes and recover eligible missed items from the previous 48 hours. Twitch sources notify when a stream goes live and do not repeat the same stream notification on each poll. Delivery uses the shared Quiet Hours queue. The optional role field pings only the selected role. Its allowed-mention whitelist is retained when a notification waits in the Quiet Hours queue.

**This source work is included in the published v0.7.1 and v0.7.2 APKs.**

</details>

<details>
<summary><strong>Telegram Bridge on the current main branch</strong></summary>

The unreleased Android source adds a Telegram-to-Discord text bridge. Save a Telegram Bot API token under **Settings → Telegram bot token**; it is stored separately with Android Keystore and is not included in data backups.

| Command | Purpose |
| --- | --- |
| `/telegram add source channel` | Connect a Telegram public username, public t.me link or numeric Chat ID to a Discord text channel. |
| `/telegram list` | List bridges configured for the current server. |
| `/telegram remove id` | Remove a bridge and its queued deliveries. |
| `/telegram test id` | Send a test through the shared Quiet Hours queue. |
| `/telegram discover` | Show Telegram channels/groups seen by the bot. |
| `/telegram status` | Check the Telegram bot account, queue and last poll. |

Add the Telegram bot to the source channel/group and grant it access to receive posts. New bridge setup uses the current update cursor as a baseline, so old posts are not replayed. The Telegram Bot API retains upstream updates for a limited period (up to 24 hours); accepted Android deliveries are kept locally for up to 48 hours. Text-only updates use the shared Quiet Hours queue. Media updates remain in the Telegram queue during Quiet Hours so attachments are not silently dropped.

Photos, videos, animations, documents, audio, voice messages, video notes and stickers are transferred as Discord attachments when the Telegram Bot API allows the file to be downloaded and Discord accepts the upload. The current limit is **20 MiB per file**. Larger or unavailable media falls back to a text notification explaining the reason. Attachments are cached temporarily, deleted after delivery and excluded from data backups.

The optional role ping is limited to the role selected for the bridge. This is source work on `main`, not included in the published v0.7.2 APK; a new APK requires a version bump, matching release notes and a successful release build.

</details>

<details>
<summary><strong>Discord permissions and setup</strong></summary>

Grant only the permissions needed for the commands you intend to use. Depending on the enabled features, the bot may need:

- **View Channels**, **Send Messages** and **Read Message History**.
- **Embed Links** to send formatted responses.
- **Manage Messages** for purge and suggestion moderation.
- **Moderate Members** for timeout and warning-related moderation.
- **Kick Members** and **Ban Members** for member removal and bans.
- **Manage Channels** to lock channels and create private ticket channels.
- **Manage Roles** for temporary roles, self-role menus and auto-role assignment. The bot's highest role must be above every role it manages.
- **Manage Server** to change server setup and AutoMod settings.

The person using a moderation command must also have the corresponding Discord permission. Discord role hierarchy and channel overwrites still apply. Welcome/leave and automatic role assignment also require **Server Members Intent** enabled in the Developer Portal.

</details>

<details>
<summary><strong>Privacy and local data</strong></summary>

- The Discord Bot Token is encrypted using Android Keystore and stored locally by the app.
- Bot state and feature records are kept in app-private storage on the phone.
- The bot connects directly from the phone to Discord.
- Do not share your Bot Token. BotsApp support does not need your token.
- Removing the app may remove its local token and feature data. Save your token securely before reinstalling.

</details>

<details>
<summary><strong>Media support and current limitations</strong></summary>

BotsApp includes an Android Python bridge for yt-dlp and an FFmpeg-compatible media component. Metadata inspection, single-stream downloads and media conversion adapters are present.

The current unreleased `main` source also includes `/video` metadata inspection for supported yt-dlp links. It displays the title, source, uploader, duration or LIVE status, view count and original link.

The current `main` source also contains an internal adaptive video-download engine: it selects an available muxed format or downloads separate video/audio streams and merges them with Android FFmpegKit (MP4 first, MKV fallback; default resolution ceiling 2160p). The existing `/video` slash command remains a metadata-inspection command; the adaptive download method is an engine capability, not yet a user-facing download command. This source work is included in the published v0.7.1 and v0.7.2 APKs and still needs physical-device validation.

The Android source includes an **experimental** music/voice port: yt-dlp music search and full-track download, FFmpeg Ogg/Opus conversion, Kord Voice connection, queue/player controls, DJ settings, EQ, karaoke, playlists, favourites and music stats. v0.7.8 also includes the original short slash aliases: `/j`, `/p`, `/u`, `/r`, `/k`, `/s`, `/q`, `/l` and `/n`. The first track is marked as preparing while yt-dlp downloads the complete audio file and FFmpeg converts it; this is not progressive streaming. The text-prefix form such as `~p song` and custom `/prefix` settings are not ported yet. Kord Voice remains experimental, and audible playback has not been accepted as working until it is tested on a physical phone and controlled Discord server.

The following still need completion or device-level verification:

- Real audible Discord voice playback, reconnect and multiple-server sessions.
- Bluetooth/route changes, audio focus and long-playback stability.
- Physical-device verification of adaptive video/audio stream downloading and FFmpeg merge output.
- Live Discord tests for leveling, XP, rank rewards and reminders.
- Twitch live notifications and the Telegram bridge.
- Physical-device/live-server acceptance tests for YouTube and GitHub social feeds.

BotsApp is not a 24/7 hosting replacement. The bot may disconnect when the phone loses internet access, Android stops the app or its foreground service is interrupted.

</details>

<details>
<summary><strong>Troubleshooting</strong></summary>

**Bot does not come online**
- Check the phone's internet connection.
- Confirm you copied the Bot Token from **Developer Portal → Bot**.
- Reset the token in the Developer Portal if it was regenerated, then update it in BotsApp Settings.
- Check the runtime message in **Console**.

**Slash commands do not appear**
- Confirm the bot was invited with the `applications.commands` scope.
- Turn the bot OFF and ON again so it reconnects and registers commands for joined servers.
- Check the bot's application and server permissions.

**AutoMod does not react to messages**
- Enable Message Content Intent in the Developer Portal.
- Give the bot permission to view and manage messages in the target channel.

**Welcome, leave or auto-role does not run**
- Enable Server Members Intent in the Developer Portal.
- Run `/setup` and select the relevant channels and role.
- Give the bot Manage Roles and move its highest role above the auto-role.

**Self-role button does not work**
- Give the bot Manage Roles and move its highest role above every role in the panel.
- Recreate the panel after changing or deleting the selected roles.

**Ticket channel cannot be created**
- Give the bot Manage Channels permission.
- Confirm the bot can edit channel overwrites and that its role is positioned correctly.

Test moderation, AutoMod, suggestions and tickets in a private test server before using them in a production community.

</details>

<details>
<summary><strong>Version, release and changelog</strong></summary>

- Current version: **v0.7.2**
- [Universal APK](https://github.com/lanzmagick/BotsApp/releases/download/v0.7.8/BotsApp-0.7.8-universal-debug.apk)
- [ARM64 APK](https://github.com/lanzmagick/BotsApp/releases/download/v0.7.8/BotsApp-0.7.8-arm64-v8a-debug.apk)
- [x86_64 APK](https://github.com/lanzmagick/BotsApp/releases/download/v0.7.8/BotsApp-0.7.8-x86_64-debug.apk)
- [Version 0.7.2 release notes](release%20notes/0.7.2.md)
- [All GitHub Releases](https://github.com/lanzmagick/BotsApp/releases)
- [Automatic commit changelog](CHANGELOG.md)

The changelog lists the current month's Git commits in Malaysia time (MYT), with commit links and changed-file summaries. It refreshes automatically when changes are pushed to `main`; the previous month's entries are cleared at the start of a new month.

</details>

**Support:** [Report an issue](https://github.com/lanzmagick/BotsApp/issues).
