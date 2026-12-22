# Universal same-version Android APK replacement trigger.
# Edit these values for a repair to an already-published Android release.
# Set ENABLED=true only after the exact Android source CI run is green.
# Smoke-tested with ENABLED=false; this default must never build or upload APKs.
# The workflow replaces existing APK/checksum assets only; it never creates a release or tag.
ENABLED=false
RELEASE_VERSION=0.3.26
RELEASE_VERSION_CODE=53
RELEASE_TAG=v0.3.26
SOURCE_SHA=c640c61c60c472a4cf0fd618e971154a33bcd069
SOURCE_CI_RUN_ID=51044287687
NOTES_PATH=android/release notes/0.3.26.md
