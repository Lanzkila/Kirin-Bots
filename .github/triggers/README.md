# Automatic versioned releases

Both applications use the single workflow: `.github/workflows/release.yml`.

## Android stable APK

Add or update `.github/triggers/android-release.trigger` on `main` to start an Android-only release. The workflow compares `android/buildsrc/version.kt` with published stable `vX.Y.Z` releases:

- If the source version is newer, that source version and its VERSION_CODE are used.
- Otherwise, the workflow advances the latest stable patch version and advances VERSION_CODE by the same patch distance.
- Android auto-versioning stops if it would cross the source major/minor line; update VERSION_NAME and VERSION_CODE explicitly for a major/minor change.
- The matching file `android/release notes/X.Y.Z.md` must exist before the trigger is pushed.

## Windows desktop

Add or update `.github/triggers/windows-release.trigger` on `main` to start a Windows-only release. The workflow compares `windows/desktop/package.json` and `windows/desktop/src-tauri/tauri.conf.json` against published `desktop-vX.Y.Z` releases, including prereleases. It uses the newer source version or advances the latest desktop patch version. Both version files are staged consistently before building.

The matching file `windows/desktop/release notes/X.Y.Z.md` must exist before the trigger is pushed. Desktop releases remain prereleases, matching the existing desktop release policy.

## Duplicate protection

- Only one platform trigger may change in a single push. A push modifying both trigger files fails validation rather than creating two releases accidentally.
- Android stable tags and Windows desktop tags are checked independently.
- Existing Windows desktop `desktop-v0.1.5` is already published. Do not add or update the Windows trigger for that version; the next Windows trigger resolves a newer patch version.
- The workflow_dispatch menu remains available and uses the same next-version resolver for the selected platform.

Do not add a trigger file until its matching release notes are ready.
