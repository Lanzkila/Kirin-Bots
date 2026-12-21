# GitHub Actions workflows

<details>
<summary>Android</summary>

| Workflow | Purpose | Trigger |
| --- | --- | --- |
| `android-ci.yml` | Android source verification, native FFmpeg/DAVE checks, unit tests and debug APK build | Android source/build files |
| `android-build-apk.yml` | Package and upload the five Android ABI APKs as a workflow artifact | Manual only |
| `android-release.yml` | Resolve Android version, build, sign, verify and publish five APKs plus checksum | Manual or Android release trigger |
| `changelog-android.yml` | Update Android changelog | Android implementation changes |
| `android-legacy-controller-ci.yml` | Test the legacy hosted controller separately from the Android app | `android/legacy-server/**` |

</details>

<details>
<summary>Windows Desktop</summary>

| Workflow | Purpose | Trigger |
| --- | --- | --- |
| `windows-desktop-ci.yml` | Test bundled Node.js runtime, Desktop JavaScript and Rust controller; build installer for verification | Desktop files or bundled Node.js runtime changes |
| `windows-desktop-release.yml` | Build and publish only the Windows Desktop installer and checksum | Manual or enabled Windows release trigger |
| `changelog-windows-desktop.yml` | Maintain Desktop-only changelog at `desktop/CHANGELOG.md` | Desktop files |

</details>

<details>
<summary>Windows Node.js</summary>

| Workflow | Purpose | Trigger |
| --- | --- | --- |
| `windows-nodejs-ci.yml` | Install dependencies, check syntax and run Node.js bot tests | Node.js source, tests or package manifests |
| `changelog-windows-nodejs.yml` | Maintain Node.js-only changelog at `window-nodejs/CHANGELOG.md` | Node.js files |

</details>

<details>
<summary>Windows Python</summary>

| Workflow | Purpose | Trigger |
| --- | --- | --- |
| `windows-python-ci.yml` | Python core matrix, Pycord voice contract, wheel build and unit tests | Python source, tests or package configuration |
| `windows-python-music-live-voice.yml` | Real Discord voice smoke test using Python Music runtime | Manual only; requires dedicated test-server inputs and token |
| `changelog-windows-python.yml` | Maintain Python-only changelog | Python project files |

</details>

<details>
<summary>KirinBackup</summary>

| Workflow | Purpose | Trigger |
| --- | --- | --- |
| `kirinbackup-core-ci.yml` | Syntax and unit tests for shared backup core | `backup/**` |

</details>

<details>
<summary>Shared repository automation</summary>

| Workflow | Purpose | Trigger |
| --- | --- | --- |
| `workflow-lint.yml` | Validate all GitHub Actions workflow definitions with actionlint | Workflow configuration changes |

</details>

## Isolation rules

- Source/test workflows are scoped to their own project paths. Documentation-only edits do not run application test matrices.
- Desktop CI may run alongside Node.js CI when the runtime packaged by Desktop changes; this dependency is intentional.
- Changelog workflows are separate and do not invoke source/test matrices.
- Android and Windows Desktop releases are independent and can publish only their own platform assets.
- Manual smoke tests and release workflows do not start on ordinary source pushes.
