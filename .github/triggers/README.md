# Unified release workflow

Both applications use the single workflow: `.github/workflows/release.yml`.

<details>
<summary>Current trigger mode</summary>

- `workflow_dispatch` is enabled and exposes one platform selector: Android or Windows.
- Push publishing is enabled on `main` for commits that change exactly one platform trigger file.
- Android publishing is activated through `.github/triggers/android-release.trigger`.
- Windows publishing remains gated by `enabled: true` in `.github/triggers/windows-release.trigger`.
- Keep release runs on the `main` branch.

</details>

<details>
<summary>Android APK</summary>

The source of truth is `android/buildsrc/version.kt`.

The workflow resolves the Android release from published `vX.Y.Z` tags:

- If the source version is newer than the latest published version on the same major/minor line, it uses the source version and its `VERSION_CODE`.
- Otherwise, it advances the latest same-line release version according to the resolver and advances `VERSION_CODE) consistently.
- The matching release note `android/release notes/X.Y.Z.md` must exist before publishing.
- Current Android publishing is Pre-release only. Stable promotion remains a deliberate manual action after device acceptance.

</details>

<details>
<summary>Windows desktop</summary>

The Windows build uses the `desktop/` project:

- Version sources: `desktop/package.json` and `desktop/src-tauri/tauri.conf.json`.
- The workflow stages the matching Cargo version in `desktop/src-tauri/Cargo.toml`.
- Release notes: `desktop/release notes/X.Y.Z.md`.
- Windows trigger placeholder: `.github/triggers/windows-release.trigger`, currently `enabled: false`.
- Windows releases remain manual and prerelease-only through the guarded workflow.

</details>

<details>
<summary>Duplicate protection</summary>

- A push may change only one platform trigger. A commit changing both trigger files fails validation instead of starting two platform releases.
- Android and Windows tags are versioned independently.
- The `workflow_dispatch` menu uses the same validation and version resolver.
- Do not enable the Windows trigger as part of an Android release.

</details>
