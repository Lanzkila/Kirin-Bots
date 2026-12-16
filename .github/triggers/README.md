# Unified release workflow

Both applications use the single workflow: `.github/workflows/release.yml`.

## Current trigger mode

- `workflow_dispatch` is enabled and exposes one platform selector: Android or Windows.
- Automatic push publishing is intentionally paused. The `push` trigger block in `.github/workflows/release.yml` remains commented out.
- Changing either trigger file does **not** start a release while push publishing is paused.
- Keep release runs on the `main` branch.

## Android APK

The source of truth is `android/buildsrc/version.kt`.

The workflow compares its version with published stable Android tags matching `vX.Y.Z` (drafts and prereleases are excluded):

- If the source version is newer, it uses that version and its `VERSION_CODE`.
- Otherwise, it advances the latest stable patch version and advances `VERSION_CODE` by the same patch distance.
- Auto-versioning stops before crossing the source major/minor line. Update `VERSION_NAME` and `VERSION_CODE` manually for a major/minor change.
- The matching release note `android/release notes/X.Y.Z.md` must exist before dispatching an Android build.

The current unified workflow sets Android releases as prereleases. Do not treat this workflow as the stable publishing path until that policy is deliberately changed.

## Windows desktop

The Windows build uses the `desktop/` project:

- Version sources: `desktop/package.json` and `desktop/src-tauri/tauri.conf.json`.
- The workflow stages the matching Cargo version in `desktop/src-tauri/Cargo.toml`.
- Release notes: `desktop/release notes/X.Y.Z.md`.
- Current trigger placeholder: `.github/triggers/windows-release.trigger`, with `enabled: false`.
- Current expected next desktop tag: `desktop-v0.1.9`; required notes: `desktop/release notes/0.1.9.md`.

Windows desktop releases remain prereleases. The trigger placeholder is not active while push publishing is paused.

## Duplicate protection

- A push may change only one platform trigger. If push publishing is re-enabled, a commit changing both trigger files fails validation rather than starting two releases.
- Android and Windows tags are versioned independently.
- The `workflow_dispatch` menu remains available and resolves the selected platform through the same versioning logic.
- Do not arm a trigger until its matching release notes are present and the push trigger has intentionally been re-enabled.
