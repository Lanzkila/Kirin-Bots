# Desktop-only replacement for the already-published desktop-v0.1.13 prerelease.
# This workflow replaces only the existing NSIS installer and SHA-256 manifest.
# It never creates a tag/release, edits release notes, changes release metadata, or touches Android.
# Source verification: Windows Desktop CI #254 passed for the exact source SHA below.
# One-shot replacement succeeded on Desktop workflow run #51063277184; trigger revalidated disabled.
# Keep ENABLED=false; set it true only for an intentional future replacement after a new green Desktop CI run.
ENABLED=false
RELEASE_VERSION=0.1.13
RELEASE_TAG=desktop-v0.1.13
SOURCE_SHA=9b5cc4ce13ea60b7b7633bb3f47736601a9ad65d
SOURCE_CI_RUN_ID=51060911453
NOTES_PATH=desktop/release notes/0.1.13.md
