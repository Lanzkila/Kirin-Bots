# UI Specification — Part 1

Status: **Implemented in v0.7.3; physical-device verification pending**  
Scope: First-pass home screen structure only. Do not change bot features, command behavior, runtime ownership, or backend architecture as part of this UI step.

## 1. Header

- Add a hamburger menu control in the header.
- Show the hamburger icon only. Do not add a visible "Menu" label or text beside it.
- Keep the icon easy to tap and provide an accessibility description such as "Open menu".
- The drawer/menu contents are outside this part and will be specified separately.

## 2. Main body hierarchy

Place the main elements in this order, with a clean vertical hierarchy:

1. **App title** — the Kirin Bots title is the primary heading in the body.
2. **Discord server name** — show the name of the first accessible Discord server (guild) returned by the connected bot directly below the app title. Do not substitute the bot account username. When no server is available yet, show a clear empty/selection state rather than invented server text.
3. **Circular ON/OFF control** — place one prominent circular button below the server name.
4. **Console mini-notice** — place one compact console status box below the circular control.
5. **Footer** — place the author credit and current year at the bottom of the screen.

Note: When the bot is connected to multiple servers, Home displays the first accessible guild and a server count. A selectable server picker is not implemented.

## 3. Circular ON/OFF control and runtime

- The circle is the primary control for starting and stopping the local bot runtime.
- Make the current state unambiguous (ON or OFF), including a suitable visual state treatment.
- When the bot is **ON**, use a gentle, continuous pulse/ripple animation around the circle.
- When the bot is **OFF**, stop the pulse animation and show a calm, static state.
- Display a runtime label inside the circle, formatted as `RUNTIME HH:MM:SS`.
- Runtime measures the elapsed time of the current active bot session. It must be derived from the real runtime start state, not from the animation timer.
- While ON, update the elapsed time accurately, including when the app is backgrounded. When OFF, stop the counter and show `RUNTIME 00:00:00`; a new ON session starts a new elapsed-time count.
- The displayed state and animation must follow the actual foreground-service/bot runtime state. Never show a successful ON state or pulse just because the button was tapped if startup failed.

## 4. Console mini-notice

- Use a single small, fixed-size/position box directly below the circle.
- Show only one short console/status message at a time.
- New messages replace the previous text inside the same box. Rotate/cycle recent console entries in that box with a subtle transition (for example, a short fade or slide).
- Do not create multiple notification cards, a growing stack, or a scrolling console panel in this location.
- Use real runtime/console events and meaningful status messages; do not generate fake activity merely to keep the box moving.
- Keep the box dimensions stable so changing message lengths do not shift the page layout.

## 5. Footer

- Show the project author name and year together in a compact footer, for example: `© [Author] • [Year]`.
- Resolve the author label from the project's chosen author/credit value; do not invent a new identity.
- Calculate the year dynamically from the device's current local date so it updates automatically when the calendar year changes. Do not hard-code the year.

## 6. Layout and interaction notes

- Keep the main content visually centered and vertically ordered, with responsive spacing for phone and tablet widths.
- Preserve readable contrast and clear ON/OFF affordance in both light and dark themes.
- Respect system font scaling and provide accessible descriptions for icon-only and circular controls.
- Keep the footer at the end of the screen content without overlapping the console box or the system navigation area.
- This part covers only the header icon, body hierarchy, central runtime control, one-box console notice, and footer. Do not introduce unrelated panels or redesign other screens yet.

## Acceptance checklist

- [x] Header shows a hamburger icon with no visible text label.
- [x] App title appears above the selected Discord server/guild name.
- [x] One circular control starts/stops the local bot and clearly shows ON/OFF.
- [x] Gentle pulse runs only while the actual bot runtime is ON.
- [x] Runtime inside the circle reflects the current session elapsed time.
- [x] One compact console box replaces/cycles one message at a time without stacking.
- [x] Footer shows the project author and automatically updates the year.
- [x] Layout remains usable on phone/tablet and in light/dark themes.
