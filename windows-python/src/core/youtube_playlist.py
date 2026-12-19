"""YouTube playlist URL and yt-dlp metadata normalization.

This module deliberately has no Discord, yt-dlp, subprocess, or queue dependency.
It translates the stable playlist rules from the Node.js implementation into
Python so the Discord adapter can be built and tested separately.
"""

from __future__ import annotations

import math
import re
from collections.abc import Mapping
from typing import Any
from urllib.parse import SplitResult, parse_qs, quote, urlsplit

_YOUTUBE_HOSTS = frozenset(
    {
        "youtube.com",
        "www.youtube.com",
        "music.youtube.com",
        "m.youtube.com",
        "youtu.be",
        "www.youtu.be",
    }
)
_VIDEO_ID_PATTERN = re.compile(r"^[A-Za-z0-9_-]{6,}$")
_MIX_ID_PATTERN = re.compile(r"^RD[A-Z0-9_-]*$", re.IGNORECASE)
_DELETED_PRIVATE_TITLE = re.compile(r"^(private|deleted) video$", re.IGNORECASE)
_YEAR_PATTERN = re.compile(r"^(\d{4})")


def _is_youtube_host(hostname: str | None) -> bool:
    host = (hostname or "").lower().rstrip(".")
    return (
        host in _YOUTUBE_HOSTS
        or host.endswith(".youtube.com")
        or host.endswith(".youtu.be")
    )


def _youtube_url(value: object) -> SplitResult | None:
    """Return a parsed HTTP(S) YouTube URL, or None for invalid input."""
    if value is None:
        return None
    try:
        parsed = urlsplit(str(value).strip())
        # Accessing .port validates malformed port syntax in urllib.
        _ = parsed.port
        if parsed.scheme.lower() not in {"http", "https"}:
            return None
        if not _is_youtube_host(parsed.hostname):
            return None
        return parsed
    except (TypeError, ValueError):
        return None


def is_playlist_url(value: object) -> bool:
    """Return True for finite YouTube / YouTube Music playlist URLs.

    Generated Mix/radio lists (IDs beginning with ``RD``) are intentionally
    excluded because they are not finite user-provided playlists.
    """
    parsed = _youtube_url(value)
    if parsed is None:
        return False

    list_ids = parse_qs(parsed.query, keep_blank_values=True).get("list", [])
    list_id = (list_ids[0] if list_ids else "").strip()
    return bool(list_id) and not _MIX_ID_PATTERN.fullmatch(list_id)


def _entry_video_url(entry: Mapping[str, Any]) -> str | None:
    video_id = str(entry.get("id") or "").strip()
    if _VIDEO_ID_PATTERN.fullmatch(video_id):
        return f"https://www.youtube.com/watch?v={quote(video_id, safe='')}"

    for candidate in (
        entry.get("webpage_url"),
        entry.get("original_url"),
        entry.get("url"),
    ):
        parsed = _youtube_url(candidate)
        if parsed is None:
            continue

        hostname = (parsed.hostname or "").lower()
        if hostname == "youtu.be" or hostname.endswith(".youtu.be"):
            video_id = next((part for part in parsed.path.split("/") if part), "")
            if video_id:
                return f"https://www.youtube.com/watch?v={quote(video_id, safe='')}"

        query = parse_qs(parsed.query, keep_blank_values=True)
        video_ids = query.get("v", [])
        if video_ids and video_ids[0]:
            return f"https://www.youtube.com/watch?v={quote(video_ids[0], safe='')}"

        if parsed.path.startswith("/watch/"):
            video_id = next(
                (part for part in reversed(parsed.path.split("/")) if part), ""
            )
            if video_id:
                return f"https://www.youtube.com/watch?v={quote(video_id, safe='')}"

    return None


def _number(value: object, fallback: float = 0.0) -> float:
    try:
        if value is None or value == "":
            return fallback
        result = float(value)
        return result if math.isfinite(result) else fallback
    except (TypeError, ValueError, OverflowError):
        return fallback


def _text(value: object) -> str:
    return str(value).strip() if value is not None else ""


def playlist_tracks_from_metadata(
    metadata: object, requester: object
) -> list[dict[str, Any]]:
    """Normalize yt-dlp flat-playlist entries into queue-ready track records.

    Entry order and intentional duplicates are preserved. Invalid, private,
    deleted, and non-YouTube entries are skipped without sorting the remainder.
    """
    if not isinstance(metadata, Mapping):
        return []
    entries = metadata.get("entries")
    if not isinstance(entries, list):
        return []

    tracks: list[dict[str, Any]] = []
    for raw_entry in entries:
        if not isinstance(raw_entry, Mapping):
            continue
        if raw_entry.get("availability") == "private" or bool(
            raw_entry.get("is_private")
        ):
            continue

        title = _text(raw_entry.get("track") or raw_entry.get("title"))
        if not title or _DELETED_PRIVATE_TITLE.fullmatch(title):
            continue

        url = _entry_video_url(raw_entry)
        if not url:
            continue

        duration_value = _number(raw_entry.get("duration"), 0.0)
        duration = duration_value if duration_value > 0 else 0

        thumbnails = raw_entry.get("thumbnails")
        thumbnail = _text(raw_entry.get("thumbnail")) or None
        if thumbnail is None and isinstance(thumbnails, list):
            for item in reversed(thumbnails):
                if isinstance(item, Mapping) and item.get("url"):
                    thumbnail = _text(item["url"]) or None
                    if thumbnail:
                        break

        year_source = _text(raw_entry.get("release_date") or raw_entry.get("upload_date"))
        year_match = _YEAR_PATTERN.match(year_source)
        year = raw_entry.get("release_year") or (year_match.group(1) if year_match else None)

        bitrate_value = _number(raw_entry.get("abr"), 0.0)
        bitrate = math.floor(bitrate_value + 0.5) if bitrate_value > 0 else None

        author = (
            raw_entry.get("artist")
            or raw_entry.get("creator")
            or raw_entry.get("uploader")
            or raw_entry.get("channel")
            or "Tidak diketahui"
        )

        tracks.append(
            {
                "url": url,
                "title": title,
                "duration": duration,
                "thumbnail": thumbnail,
                "author": str(author),
                "source": "YouTube Playlist",
                "album": raw_entry.get("album") or None,
                "year": year,
                "bitrate": bitrate,
                "requester": requester,
            }
        )

    return tracks
