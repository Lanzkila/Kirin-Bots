# Kirin Bots Desktop

Windows desktop shell for the existing Kirin-Bots Node.js application.

The desktop app is deliberately separate from \`windows/src\`. It starts the existing bot as a child process, displays its logs, stores the Discord token in Windows Credential Manager, and asks the bot to shut down through its existing SIGINT/graceful-shutdown path.

## Desktop UI

The desktop dashboard includes the following views:

- **Overview** — bot status, Start / Stop / Restart controls, runtime component detection, credential status, and recent output.
- **Runtime Console** — read-only output from the bot process with automatic refresh.
- **Notifications** — the existing local notification inbox and source filters.
- **Presence** — live Discord activity preview with Manual and Auto controls.
- **Backup & Restore** — workspace for the planned universal `.kbu` backup format. Create and Restore remain disabled until the Windows adapter and restore pipeline are ready.
- **Settings** — Discord token management and desktop data locations.

The UI is built locally with HTML, CSS, and JavaScript. It does not load remote assets or rely on a web service.

The **Presence** page controls the activity of the existing running Discord bot. It supports Manual and Auto modes, a live activity preview, idle rotation and Reset. The page sends requests over the desktop's loopback control bridge to the same bot process; it never starts a second Discord client or bot process. Presence is global to the bot account, so a change is visible across all servers where that bot is present. Presence controls become available after the bot process and Discord client are ready.

The **Backup & Restore** page is currently a workspace shell for the shared `KirinBots.KirinBackup` (`.kbu`) format. Its Create Backup and Restore Backup actions remain disabled until the Windows NodeJS adapter and safe restore pipeline are complete. The Desktop app will delegate backup operations to its existing bot process rather than maintain a separate backup engine or data store.

## Current desktop scope

- Tauri 2 desktop window with responsive Kirin Bots dashboard.
- Bot status, process ID, and rolling console log with bounded display and log rotation.
- Discord token stored with Windows Credential Manager (not a plaintext config file).
- Slash commands can be registered from Settings using the Discord Application ID and an optional test server ID.
- FFmpeg and yt-dlp executable paths can be configured from Settings or resolved from Windows PATH.
- Node.js 24.17.0 x64 runtime is downloaded and checksum-verified during packaging.
- Existing bot source and production npm dependencies are copied into the installer resources.
- FFmpeg and yt-dlp availability is detected from Windows PATH. They are not bundled yet.
- Bot data is written to the current Windows user's application data directory, not into the install folder.
- The bot's original \`windows/src\` handlers are not rewritten.


## Application updates

Open **Settings → App Updates** to check the latest stable Windows desktop release. The updater reads the `desktop-vMAJOR.MINOR.PATCH` release and verifies the installer checksum before starting the in-app installer.

- **Check now** checks published, non-draft, non-prerelease Windows releases using the \`desktop-vMAJOR.MINOR.PATCH\` tag format.
- **Automatic update checks** is enabled by default and checks at startup, then every 24 hours while the desktop app remains open.
- When a stable update is found, the popup shows the version and release notes. Selecting **Download and update** downloads \`Kirin-Bots-Desktop-Setup.exe\`, verifies its size and SHA-256 against \`SHA256SUMS-WINDOWS.txt\`, gracefully stops the bot, runs the NSIS installer after the app exits, and reopens Kirin Bots.
- The update is never installed before the user accepts the popup. The bot is stopped only after the installer has downloaded and passed verification.
- The checksum is supplied by the same GitHub Release over HTTPS; this implementation does not use a separate Tauri updater signing key.

Windows release workflow builds are currently published as prereleases for testing. They will not be offered by this updater until the release is promoted to a stable release on GitHub.

Not included in this desktop update:

- FFmpeg and yt-dlp are not bundled. They must already be available through Windows PATH for music/media commands to work.
- The existing terminal installation's \`windows/data\` files are not automatically imported. Desktop data is stored separately under the app data directory.
- APK bundling is intentionally deferred until the desktop app is stable.
- A custom installer wizard theme is separate from the in-app dashboard and is not part of this update.

## Versioned Windows desktop prerelease

The Windows desktop 0.1.6 installer is published as the [Kirin Bots Desktop v0.1.6 prerelease](https://github.com/Lanzkila/Kirin-Bots/releases/tag/desktop-v0.1.6). This is a testing prerelease; complete the real-Windows-PC acceptance checks below before treating it as stable.

- The versioned release contains `Kirin-Bots-Desktop-Setup.exe` and `SHA256SUMS-WINDOWS.txt`.
- The duplicate rolling test release has been retired; use the versioned release only.
- Versioned desktop builds remain prereleases until the app has been tested on a real Windows PC.
- Android APK assets remain separate from the Windows installer.

## Requirements

**To run the installed app:**

- Windows 10/11 x64.
- Microsoft Edge WebView2 Runtime.
- FFmpeg and yt-dlp available on Windows PATH or configured with their executable paths in Settings for music/video features.

**To build the desktop app from source:**

- Node.js 22.12 or newer.
- Rust stable and the Visual Studio C++ Build Tools.
- WebView2 Runtime.

Install the matching Tauri CLI wrapper once from \`desktop\`:

~~~powershell
npm install --no-save --no-package-lock @tauri-apps/cli@2.12.6
~~~

## First-run setup

1. Use your existing bot application in the [Discord Developer Portal](https://discord.com/developers/applications). Check Server Members Intent and Message Content Intent, and make sure the bot is already invited to your server with the permissions required by the commands you plan to use. A second bot or token is not required.
2. Open **Settings**, paste the bot token and save it. The token is stored in Windows Credential Manager.
3. Enter the Discord **Application ID**. Optionally enter a **Test Server ID** to register commands to one server while testing. Save the desktop settings.
4. Select **Sync slash commands**. With a Test Server ID, commands are registered to that server; without one, commands are registered globally.
5. Add the full paths to `ffmpeg.exe` and `yt-dlp.exe` when they are not already available through Windows PATH. Save settings, then start the bot from Overview.

The Application ID and Test Server ID are not secrets. They are saved in `%APPDATA%\com.lanzkila.kirinbots.desktop\desktop-settings.json`. If the Test Server ID is left blank, global slash-command propagation may take time.

To reuse your existing terminal bot integrations, open **Settings** and choose **Import existing .env**. Select the `.env` file you already use with the Windows bot. The app copies it into `%APPDATA%\com.lanzkila.kirinbots.desktop\bot\.env`; the source file is left untouched. Values such as `GEMINI_API_KEY`, `TWITCH_CLIENT_ID`, `TWITCH_CLIENT_SECRET`, `TELEGRAM_BOT_TOKEN`, `BOT_TIMEZONE`, and `BOT_OWNER_ID` are preserved. `DISCORD_TOKEN`, `CLIENT_ID`, and `GUILD_ID` entries are excluded during import because the token is stored in Windows Credential Manager and the Discord IDs are managed in Desktop Settings. Existing `FFMPEG_PATH` and `YTDLP_PATH` entries are preserved; non-empty Settings fields take precedence. The imported file stays in this Windows user profile and is never added to the GitHub repository. Stop the bot before importing, then start it again to load the updated configuration.

## Development

Install the production dependencies for the existing bot first:

~~~powershell
cd windows
npm ci --omit=dev
cd ..
~~~

Then prepare and run the desktop application from the repository root:

~~~powershell
cd desktop
npm run dev
~~~

The first runtime preparation downloads the official Node.js Windows x64 archive and verifies it against the official SHA256 checksum list before extracting \`node.exe\`.

## Build the Windows installer

From \`desktop\`:

~~~powershell
npm run build
~~~

The NSIS installer is generated under:

~~~
src-tauri/target/release/bundle/nsis/
~~~

The installer contains the desktop application, its own Node.js runtime, the existing bot source, and production dependencies. It is not a single-file portable binary; the installer places the required runtime resources next to the app.

## Data and credentials

- Discord token: Windows Credential Manager, service \`com.lanzkila.kirinbots.desktop\`.
- Bot files and persistent bot data: \`%APPDATA%\com.lanzkila.kirinbots.desktop\bot\\`.
- Desktop log: \`%APPDATA%\com.lanzkila.kirinbots.desktop\logs\bot.log\`.

Use **Stop** before closing only if you want to stop the bot manually. Closing the desktop window also requests graceful shutdown so the existing Music Player checkpoint and other SIGINT cleanup can run.

## Branch policy

The Windows desktop app is maintained on `main` under the repository-root `desktop/` directory. The original Node.js bot source remains isolated in `windows/` (`windows/src/`, `windows/package.json` and its lockfile). Desktop source changes and relevant Windows bot changes trigger the Windows desktop CI workflow from `main`. The versioned desktop installer remains a prerelease until the installer, process shutdown, token storage, music playback, and data persistence have been tested on a real Windows machine.

## Credential and process safety

The desktop controller serializes Start, Stop, and Restart actions, validates the token before storing it, and stores the token in Windows Credential Manager. Token removal is disabled while the bot is running. The packaged runtime fingerprint includes the desktop shutdown bridge and pinned Node.js version, so a changed bridge is refreshed during the next launch.

## Version 0.1.6 testing notes

- The desktop version is synchronized across the npm package, Rust package, Tauri bundle and UI.
- Import an existing Windows bot `.env` from Settings to reuse Gemini, Twitch, Telegram and other integration settings. The original file is left untouched, desktop-managed Discord values are filtered out, and an existing desktop `.env` is backed up before replacement.
- Reuse your own existing Discord bot application, token and server. No second bot is needed.
- Stop the terminal instance before starting the desktop instance with the same token.
- This 0.1.6 release is a testing prerelease. Real Windows installation, Discord login, command sync, Presence updates, voice playback and persistence still require manual acceptance. The successful CI build confirms compilation and installer packaging, not those live runtime behaviors.
