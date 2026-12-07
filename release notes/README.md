# Kirin Bots Combined Release Notes

This folder contains the release notes used only when **Android and Windows** are both selected in the **Kirin Bots Unified App Release** workflow.

## Filename format

Create one Markdown file for each exact pair of app versions:

`<android-version>-<windows-version>.md`

Current version pair:

`0.3.14-0.1.5.md`

The workflow selects the matching file automatically. It fails validation when the combined note for the selected version pair is missing.

## Single-platform releases

Do not place single-platform notes here.

- Android only: `android/release notes/<android-version>.md`
- Windows only: `windows/desktop/release notes/<windows-version>.md`

Single-platform releases retain their existing versioned tags and normal platform-specific release notes.
