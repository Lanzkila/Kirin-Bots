# UI Specification — Part 2

Status: **Implemented in v0.7.5; physical-device verification pending**  
Depends on: [UI Part 1](ui-part-1.md)  
Scope: App identity assets, full-page runtime console, runtime error detection, and the Settings/navigation structure.

## 1. App identity and logo (deferred)

The new Kirin Bots logo is intentionally not included in this source transfer. Revisit the logo family, splash and launcher assets in a separate design pass.

Create an original Kirin Bots logo/mark. It must be a distinct project identity, not a copied Discord logo or a repackaged generic icon. Use one consistent master design across these surfaces:

- **In-app splash screen:** show the Kirin Bots mark prominently, with the app name beneath or beside it. Keep the splash brief and avoid making it a second loading screen; hand off to the actual app promptly.
- **Android launcher icon:** use the same mark, prepared as a proper adaptive icon with foreground and background layers and safe padding for different launcher masks.
- **Android notification icon:** provide a simple, high-contrast, monochrome silhouette suitable for Android status-bar/notification rendering. Do not reuse a full-colour launcher bitmap as the notification small icon.
- **In-app identity:** reuse the same logo family where an app identity mark is appropriate, without adding decorative logos to every screen.

Asset requirements:
- Prefer vector source assets for clean scaling and small-file rendering.
- Provide light/dark and adaptive-icon treatments where Android requires them.
- Keep the mark recognizable at launcher and small notification sizes.
- Keep the logo, splash screen, launcher icon and notification icon visually consistent.
- Add the generated/approved source artwork and Android resource variants to the repository during implementation. Do not treat this specification as an artwork file.

## 2. Full-page Console tab

- Keep a dedicated **Console** destination in the bottom navigation.
- The current app already has a Console tab; upgrade that destination into the full-page console instead of adding a duplicate tab.
- The page is the expanded version of the one-message mini console specified in Part 1. The home mini notice remains compact; the Console page shows the complete available runtime log stream.
- Display entries in chronological order with clear timestamps and readable severity/source labels.
- Include useful runtime events such as bot start/stop, Gateway connection state, reconnects, command/runtime warnings, integration failures and detected errors.
- Keep the page usable while new entries arrive. Do not let incoming lines unexpectedly pull the user away when they are reading older entries.
- Support scrolling through the available log history and visually distinguish informational, warning, error and fatal entries.
- Clearly show an empty state when there are no entries yet.
- The console must reflect actual runtime events. Never fabricate activity to make the screen look alive.

### Console floating action button (FAB)

- Add one FAB to the full-page Console.
- Proposed default action: **jump to the newest log entry**. It should be especially useful when the user has scrolled upward and new entries have arrived.
- When already at the newest entry, the FAB can be hidden or shown in a subdued state.
- Keep the FAB action non-destructive. Clearing logs, exporting logs or other log-management actions should not be silently attached to this button; specify those separately if required.

## 3. Runtime error detection and handling

Build a central error/event monitor for the local bot runtime so that errors are detected while the bot is running and surfaced consistently in both the Part 1 home mini notice and the full Console page.

Detection coverage:
- Unhandled exceptions in the bot runtime and foreground service.
- Coroutine/task failures that would otherwise disappear without a visible status.
- Discord Gateway disconnects, reconnect attempts, failed authentication and terminal connection failures.
- Failed external integration/API operations when the app receives a real error response or exception.
- yt-dlp/FFmpeg engine failures when invoked by a bot command or runtime task.

Classification and display:
- Classify entries as INFO, WARNING, ERROR or FATAL.
- Distinguish a temporary disconnect/retry from a terminal failure; do not label every reconnect as fatal.
- Include a timestamp, source/component and concise human-readable message.
- Attach diagnostic details or stack traces only when useful, and keep them expandable in the full console.
- Deduplicate repeated identical failures and apply rate limiting so a loop cannot flood the console.
- Update the actual bot status and Part 1 pulse/ON indicator when a fatal error stops the runtime. Do not display ON simply because the service process still exists.

Security and reliability:
- Never write Discord, Telegram, Twitch or other secrets, authorization headers, manager keys, or complete token values to logs.
- Redact sensitive values from exception text and diagnostic output before storing or displaying them.
- Avoid logging private message contents or unrelated personal data.
- Error reporting must not crash the runtime or recursively generate more errors.
- Preserve the current single-runtime ownership model; the monitor observes the existing runtime and must not create a second bot instance.
- Keep the mini notice and full console backed by the same event source so their statuses cannot contradict each other.

## 4. Hamburger menu and Settings

- Add the icon-only hamburger control in the header as specified in Part 1.
- The hamburger opens the app navigation menu. Add **Settings** as a menu destination.
- Selecting Settings opens a Settings area with these subpages:

### About
- Show Kirin Bots identity/logo, app name, installed version/build information, author/project credit and relevant project links or acknowledgements.
- Keep this informational; do not mix token editing or runtime controls into About.

### Tokens
- Provide one dedicated page for all integration credentials, rather than scattering token dialogs across unrelated screens.
- At minimum, represent the credentials already supported by the current app:
  - Discord bot token.
  - Telegram Bot API token.
  - Twitch Client ID and Client Secret.
- Design the page so credentials for future integrations can be added without redesigning the whole page.
- Show whether each credential is configured, missing or invalid without displaying its full value by default.
- Mask saved values. Any reveal action must be deliberate and temporary; saving, replacing and removing credentials must be explicit.
- Continue using Android Keystore-backed encryption for secrets at rest. Never put credentials in console logs, crash diagnostics, backups or exported logs.
- The old hosted-manager API key/URL storage is legacy connection state; include it only if that manager connection remains an intentionally supported feature. Do not present it as a live bot integration credential by default.

### Theme
- Provide System default, Light and Dark appearance choices.
- Apply the selected theme consistently across the home screen, console, menu, dialogs and settings pages.
- Persist the selection across app restarts.

### Engine Updates
- Provide a dedicated page for the yt-dlp and FFmpeg media engines.
- Show the detected/current engine version, update availability/status, last check result and clear progress/failure feedback where an update mechanism is supported.
- Keep yt-dlp and FFmpeg status separate; updating one must not falsely imply the other was updated.
- Investigate the supported update path before implementation. yt-dlp may be updateable as an app-managed Python component if its packaging/runtime permits it. The current FFmpeg native libraries are packaged with the Android app and ABI; they may need to be updated through a new app build/release rather than an in-app binary replacement.
- Verify downloaded/update artifacts before activation, retain a known-good version or provide rollback on failure, and never execute untrusted update content.
- If an engine cannot be updated independently, explain that clearly and provide the app-release update path instead of showing a non-functional Update button.

## 5. Navigation and relationship to Part 1

- Keep Home and the dedicated full-page Console reachable from the bottom navigation.
- Preserve the existing Commands destination unless a later UI part explicitly changes it.
- Move Settings access into the hamburger navigation as specified above; do not leave duplicate Settings destinations in both the hamburger and bottom bar.
- The home mini console remains a one-box, one-message preview. Selecting the Console bottom tab opens the full log history.
- Keep the Part 1 app title, selected Discord server name, central ON/OFF runtime control, real session timer, pulse behavior and author/year footer.

## Acceptance checklist

- [x] One exclusive Kirin Bots logo family is used for splash, launcher and notification identity.
- [x] Splash screen displays the logo and transitions promptly into the app.
- [x] Launcher icon uses proper adaptive icon resources.
- [x] Notification small icon is a clear monochrome Kirin Bots mark.
- [x] Bottom navigation opens one full-page Console destination (no duplicate Console tab).
- [x] Full Console displays timestamped runtime events and log history.
- [x] Console FAB jumps to the newest entry without deleting data.
- [x] Runtime failures are detected, classified, deduplicated and shown in the same event stream.
- [x] Sensitive tokens and private data are redacted from all logs and diagnostics.
- [x] Hamburger menu contains the Settings destination.
- [x] Settings contains About, Tokens, Theme and Engine Updates pages.
- [x] Tokens page covers Discord, Telegram and Twitch credentials and supports future integrations.
- [x] Theme choices include System, Light and Dark and persist after restart.
- [x] Engine update UI reflects the real update capability of yt-dlp and FFmpeg.
- [x] Home mini notice and full Console show consistent runtime state.
- [x] Existing Part 1 layout and single-runtime architecture are preserved.


## v0.7.5 implementation notes

- Console entries are held in memory for the active app process (maximum 500); they are not exported or persisted to disk.
- Diagnostic details retain exception class names and stack frames while excluding throwable messages, which can contain request payloads or credentials.
- Credential cards show configured/missing state. Invalid credentials are surfaced when an actual Discord Gateway or integration request reports an authentication failure; the app does not perform a background credential probe.
- yt-dlp and FFmpeg remain app-release managed. No inactive or non-functional in-app Update control is displayed.


Implementation refinement: Discord authentication and privileged-intent close codes are classified separately, and `/video` yt-dlp metadata errors are recorded in the shared Console.
