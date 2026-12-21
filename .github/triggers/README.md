# Independent platform release workflows

Android and Windows Desktop have separate release workflows. A release run cannot select or publish another platform's assets.

<details>
<summary>Android release</summary>

- Workflow: `.github/workflows/android-release.yml`.
- Source version: `android/buildsrc/version.kt`.
- Manual run: choose Stable or Pre-release in workflow inputs.
- Automatic run: edit `.github/triggers/android-release.trigger` on `main`; its `Channel:` value selects the release channel.
- The resolver checks published `vX.Y.Z` tags and the matching `android/release notes/X.Y.Z.md`.
- The workflow builds, signs and verifies five APK variants, recalculates SHA-256 checksums and publishes only Android APKs plus `SHA256SUMS-ANDROID.txt`.
- Physical-device and controlled Discord acceptance remain separate release gates. Do not promote to Stable until those checks are complete.

</details>

<details>
<summary>Windows Desktop release</summary>

- Workflow: `.github/workflows/windows-desktop-release.yml`.
- Version sources: `desktop/package.json` and `desktop/src-tauri/tauri.conf.json`; the workflow stages the matching Cargo version.
- Manual run: use the workflow on `main`.
- Automatic run: edit `.github/triggers/windows-release.trigger` on `main` while it contains the exact line `enabled: true`.
- The resolver uses `desktop-vX.Y.Z` tags and requires `desktop/release notes/X.Y.Z.md`.
- Windows Desktop publishing is prerelease-only and publishes only the NSIS installer and `SHA256SUMS-WINDOWS.txt`.
- It does not build or upload Android APKs.

</details>

<details>
<summary>Release safety</summary>

- Android and Windows Desktop have independent concurrency groups, version resolvers, jobs and asset directories.
- Keep each trigger change in its own commit.
- Workflow files are not release triggers; only dedicated trigger files or manual dispatch can start a release.
- Do not edit release trigger files as part of ordinary source or documentation updates.

</details>
