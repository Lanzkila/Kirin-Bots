"""Resolve Android Stable and Pre-release versions for Kirin Bots releases.

Stable tags use vX.Y.Z.
Development tags use vX.Y.Z-dev-1 through vX.Y.Z-dev-12.
Each base version reserves versionCode slots 1-12 for development builds and slot 13
for Stable. Version codes derive from semantic version components to remain monotonic
across future release cycles without depending on manual source-code increments.
"""

from __future__ import annotations

import re
from typing import Any

_BASE_VERSION = re.compile(r"^(\d+)\.(\d+)\.(\d+)$")
_RELEASE_TAG = re.compile(r"^v(\d+)\.(\d+)\.(\d+)(?:-dev-(\d+))?$")
_MAX_DEV_BUILD = 12
_VERSION_CODE_SLOT_COUNT = _MAX_DEV_BUILD + 1
_MAX_ANDROID_VERSION_CODE = 2_100_000_000


def _parse_base_version(value: str, label: str) -> tuple[int, int, int]:
    match = _BASE_VERSION.fullmatch(value.strip())
    if not match:
        raise ValueError(f"Invalid {label} version: {value!r}")
    return tuple(int(part) for part in match.groups())


def _format_version(version: tuple[int, int, int]) -> str:
    return ".".join(str(part) for part in version)


def _android_version_code(
    source_version_code: int,
    source_version: tuple[int, int, int],
    target_version: tuple[int, int, int],
    release_slot: int = 0,
    stable_after_development: bool = False,
) -> int:
    """Allocate sequential versionCodes while reserving dev slots before Stable."""
    patch_delta = target_version[2] - source_version[2]
    if patch_delta < 0:
        raise ValueError(
            "The Android source version is newer than the resolved release line. "
            "Reconcile android/buildsrc/version.kt before publishing."
        )
    if not 0 <= release_slot <= _MAX_DEV_BUILD:
        raise ValueError("Invalid Android development versionCode slot.")

    base_code = source_version_code + patch_delta * _VERSION_CODE_SLOT_COUNT
    if release_slot:
        code = base_code + release_slot
    elif stable_after_development:
        code = base_code + _VERSION_CODE_SLOT_COUNT
    else:
        # A normal Stable release does not jump its versionCode just to reserve
        # development builds that were never published.
        code = base_code

    if code <= 0 or code > _MAX_ANDROID_VERSION_CODE:
        raise ValueError("Resolved Android versionCode exceeds Android's supported limit.")
    return code

def resolve_android_release(
    source_version: str,
    source_version_code: int,
    releases: list[dict[str, Any]],
    channel: str,
) -> dict[str, str]:
    """Return the exact tag, versionName, versionCode and release metadata."""
    if channel not in {"Stable", "Pre-release"}:
        raise ValueError(f"Unsupported Android release channel: {channel!r}")
    if source_version_code <= 0:
        raise ValueError("Android VERSION_CODE must be a positive integer.")

    source = _parse_base_version(source_version, "source")
    same_line_tags: list[tuple[int, int, int]] = []
    completed_bases: list[tuple[int, int, int]] = []
    dev_builds: dict[tuple[int, int, int], set[int]] = {}

    for release in releases:
        if not isinstance(release, dict) or release.get("draft"):
            continue
        tag = str(release.get("tag_name", "")).strip()
        match = _RELEASE_TAG.fullmatch(tag)
        if not match:
            continue

        core = tuple(int(part) for part in match.groups()[:3])
        if core[:2] != source[:2]:
            continue

        same_line_tags.append(core)
        raw_dev_number = match.group(4)
        if raw_dev_number is None:
            # A plain vX.Y.Z tag consumes that base version, including legacy
            # releases whose GitHub prerelease flag was set incorrectly.
            completed_bases.append(core)
            continue

        dev_number = int(raw_dev_number)
        if not 1 <= dev_number <= _MAX_DEV_BUILD:
            raise ValueError(
                f"Invalid development tag {tag!r}; only dev-1 through dev-12 are allowed."
            )
        dev_builds.setdefault(core, set()).add(dev_number)

    latest_completed = max(
        completed_bases,
        default=(source[0], source[1], source[2] - 1),
    )
    active_bases = [
        core
        for core in dev_builds
        if core > latest_completed and core >= source
    ]

    if active_bases:
        # Continue the newest unfinished development line. Older abandoned
        # development lines cannot override a newer source/release baseline.
        base = max(active_bases)
    else:
        latest_used = max(same_line_tags, default=source)
        base = source if source > latest_used else (
            latest_used[0],
            latest_used[1],
            latest_used[2] + 1,
        )

    if channel == "Pre-release":
        next_dev_number = max(dev_builds.get(base, set()), default=0) + 1
        if next_dev_number > _MAX_DEV_BUILD:
            raise ValueError(
                f"{_format_version(base)} has reached dev-12. "
                "Publish the Stable release before starting another development cycle."
            )
        version = f"{_format_version(base)}-dev-{next_dev_number}"
        version_code = _android_version_code(
            source_version_code, source, base, release_slot=next_dev_number
        )
        prerelease = "true"
        title = f"Kirin Bots {version} (Pre-release)"
    else:
        version = _format_version(base)
        version_code = _android_version_code(
            source_version_code,
            source,
            base,
            stable_after_development=bool(dev_builds.get(base)),
        )
        prerelease = "false"
        title = f"Kirin Bots {version}"

    if version_code <= 0 or version_code > _MAX_ANDROID_VERSION_CODE:
        raise ValueError("Resolved Android versionCode is outside the supported range.")

    tag = f"v{version}"
    return {
        "version": version,
        "version_code": str(version_code),
        "tag": tag,
        "title": title,
        "release_notes_path": f"android/release notes/{version}.md",
        "prerelease": prerelease,
        "channel": channel,
    }
