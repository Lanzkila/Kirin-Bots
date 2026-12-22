#!/usr/bin/env python3
"""Synchronize the four root README platform badges with the newest version notes."""

from __future__ import annotations

import html
import re
import tomllib
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlencode


ROOT = Path(__file__).resolve().parents[2]
README_PATH = ROOT / "README.md"
START_MARKER = "  <!-- PLATFORM_VERSION_BADGES_START -->"
END_MARKER = "  <!-- PLATFORM_VERSION_BADGES_END -->"

VERSION_PATTERN = re.compile(
    r"^(?P<numbers>\d+(?:\.\d+){1,3})"
    r"(?:-(?P<prerelease>[0-9A-Za-z.-]+))?"
    r"(?:\+(?P<build>[0-9A-Za-z.-]+))?$"
)


@dataclass(frozen=True)
class Platform:
    key: str
    label: str
    notes_directory: str
    readme_link: str
    color: str
    logo: str
    fallback_project_file: str | None = None


PLATFORMS = (
    Platform("android", "Android", "android/release notes", "android/README.md", "3DDC84", "android"),
    Platform("desktop", "Windows Desktop", "desktop/release notes", "desktop/README.md", "0078D4", "windows"),
    Platform("nodejs", "Windows Node.js", "window-nodejs/release notes", "window-nodejs/README.md", "339933", "nodedotjs"),
    Platform(
        "python",
        "Windows Python",
        "windows-python/release notes",
        "windows-python/README.md",
        "3776AB",
        "python",
        "windows-python/pyproject.toml",
    ),
)


def _version_key(version: str) -> tuple:
    match = VERSION_PATTERN.fullmatch(version)
    if not match:
        raise ValueError(f"Unsupported version format: {version}")

    number_parts = tuple(int(part) for part in match.group("numbers").split("."))
    padded_numbers = number_parts + (0,) * (4 - len(number_parts))

    prerelease = match.group("prerelease")
    if prerelease is None:
        prerelease_key = (1, ())
    else:
        identifiers = []
        for part in prerelease.split("."):
            if part.isdigit():
                identifiers.append((0, int(part)))
            else:
                identifiers.append((1, part.lower()))
        prerelease_key = (0, tuple(identifiers))

    return padded_numbers, prerelease_key


def latest_notes_version(notes_directory: Path) -> str | None:
    """Return the greatest semantic version in direct-child Markdown note files."""
    if not notes_directory.is_dir():
        return None

    candidates: list[str] = []
    for path in notes_directory.iterdir():
        if not path.is_file() or path.suffix.lower() != ".md":
            continue
        version = path.stem
        if VERSION_PATTERN.fullmatch(version) and path.read_text(encoding="utf-8").strip():
            candidates.append(version)

    return max(candidates, key=_version_key) if candidates else None


def project_metadata_version(project_file: Path) -> str:
    if not project_file.is_file():
        raise FileNotFoundError(f"Version metadata file is missing: {project_file}")

    with project_file.open("rb") as stream:
        metadata = tomllib.load(stream)

    version = metadata.get("project", {}).get("version")
    if not isinstance(version, str) or not VERSION_PATTERN.fullmatch(version):
        raise ValueError(f"Missing or invalid project.version in {project_file}")
    return version


def resolve_versions(root: Path = ROOT) -> dict[str, str]:
    versions: dict[str, str] = {}
    for platform in PLATFORMS:
        from_notes = latest_notes_version(root / platform.notes_directory)
        if from_notes:
            versions[platform.key] = from_notes
            continue

        if platform.fallback_project_file:
            versions[platform.key] = project_metadata_version(
                root / platform.fallback_project_file
            )
            continue

        raise FileNotFoundError(
            f"No versioned release notes found in {platform.notes_directory}"
        )

    return versions


def render_badges(versions: dict[str, str]) -> str:
    lines = ["  <p>"]
    for platform in PLATFORMS:
        version = versions[platform.key]
        query = urlencode(
            {
                "label": platform.label,
                "message": version,
                "color": platform.color,
                "logo": platform.logo,
                "logoColor": "white",
            }
        )
        badge_url = f"https://img.shields.io/static/v1?{query}"
        alt = html.escape(f"{platform.label} latest notes version {version}", quote=True)
        lines.append(
            f'    <a href="{platform.readme_link}">'
            f'<img src="{badge_url}" alt="{alt}"></a>'
        )
    lines.append("  </p>")
    return "\n".join(lines)


def update_readme_text(readme: str, versions: dict[str, str]) -> str:
    start_count = readme.count(START_MARKER)
    end_count = readme.count(END_MARKER)
    if start_count != 1 or end_count != 1:
        raise ValueError(
            "README must contain exactly one PLATFORM_VERSION_BADGES_START and "
            "PLATFORM_VERSION_BADGES_END marker."
        )

    start = readme.index(START_MARKER) + len(START_MARKER)
    end = readme.index(END_MARKER)
    if end <= start:
        raise ValueError("README badge markers are in the wrong order.")

    replacement = "\n" + render_badges(versions) + "\n"
    return readme[:start] + replacement + readme[end:]


def main() -> int:
    if not README_PATH.is_file():
        raise FileNotFoundError(f"Root README is missing: {README_PATH}")

    versions = resolve_versions()
    original = README_PATH.read_text(encoding="utf-8")
    updated = update_readme_text(original, versions)

    if updated == original:
        print("Root README platform badges are already current.")
        return 0

    README_PATH.write_text(updated, encoding="utf-8", newline="\n")
    for platform in PLATFORMS:
        print(f"{platform.label}: {versions[platform.key]}")
    print("Updated root README.md platform badges.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
