# GitHub release and asset-replacement workflows

Standard publishing and same-version asset replacement are separate workflows. Each platform has its own trigger so a Desktop operation cannot start or modify the Android release pipeline.

## Standard releases

| Platform | Workflow | Trigger |
|---|---|---|
| Android | `.github/workflows/release.yml` | `.github/triggers/android-release.trigger` |
| Windows Desktop | `.github/workflows/desktop-release.yml` | `.github/triggers/windows-release.trigger` |

- `.github/workflows/windows-desktop.yml` is the Windows Desktop CI validation workflow.
- Keep Android and Windows release tags, assets and build paths independent.
- Standard release workflows publish only after their own validation and release checks.

## Replace assets on an already-published release

| Platform | Workflow | Dedicated trigger |
|---|---|---|
| Android APK | `.github/workflows/android-replace-apk.yml` | `.github/triggers/android-replace-apk.trigger` |
| Windows Desktop | `.github/workflows/desktop-replace-installer.yml` | `.github/triggers/desktop-replace-installer.trigger` |

These repair workflows do not create a tag or GitHub Release.

- The referenced release tag and the exact target assets must already exist.
- The trigger must identify the exact source commit and a successful platform CI run for that commit.
- Only the configured platform assets may be replaced. Release ID, tag, title, notes, draft/prerelease state and unrelated assets must remain unchanged.
- Post-upload verification checks the new asset IDs, sizes and SHA-256 digests.
- Set `ENABLED=false` after a one-shot replacement. The Desktop replacement trigger is currently disabled.
- APK and Desktop installer files are uploaded directly to GitHub Releases, not as Actions artifacts.

## Platform boundaries

- A Desktop replacement must use only the Desktop workflow and `.github/triggers/desktop-replace-installer.trigger`.
- Do not change `.github/workflows/release.yml`, `.github/workflows/android-replace-apk.yml` or the Android triggers during a Desktop replacement.
- An Android replacement must use only the Android workflow and `.github/triggers/android-replace-apk.trigger`.
