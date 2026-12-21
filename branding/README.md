# Kirin Bots brand assets

This folder contains the canonical transparent mascot artwork shared by the Windows Desktop and Android applications.

<details>
<summary>Source of truth</summary>

- [`kirinbots-brand.png`](kirinbots-brand.png) — full chibi kirin-dragon mascot with the “Kirin Bots” wordmark on a transparent background.
- `desktop/ui/assets/kirinbots-icon.png` — byte-identical Desktop/Tauri icon source.
- `desktop/ui/assets/kirinbots-brand.png` — byte-identical full logo used in the Desktop overview.
- `android/app/src/main/res/drawable-nodpi/kirinbots_brand.png` — byte-identical Android full logo resource.

Android also keeps dedicated transparent safe-area and monochrome variants for adaptive launcher/system surfaces. Windows Desktop CI and the Windows release workflow generate the multi-resolution ICO from the same transparent PNG source.

Keep the canonical master and the three platform copies synchronized. Update the Desktop UI check whenever the required shared asset paths change.

</details>
