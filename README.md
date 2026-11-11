# Kirin Bots

The repository is split into two independent project folders:

- **`windows/`** — the original Kirin Discord Bot project. Its tracked files are preserved unchanged; the project is simply grouped under this folder.
- **`android/`** — the separate Android application workspace. Android work must stay here and must not modify the Windows bot source.

## Android target

- Minimum supported Android version: Android 10 (API 29).
- Intended runtime: Node.js packaged with the Android app, so users do not need to install Termux separately.
- The Android folder is currently a scaffold; runtime integration and Android compatibility work have not yet been implemented or tested.

See each folder's README for its scope.
