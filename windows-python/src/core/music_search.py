"""Pure track mapping and audio-only search ranking ported from windows/src/music.js."""
from __future__ import annotations

import math
import re
from collections.abc import Mapping
from typing import Any
from urllib.parse import urlsplit

_VIDEO_LIKE = re.compile(
    r"\b(lyrics?|lyric video|music video|official video|mv|m v|live|concert|"
    r"performance|cover|karaoke|reaction|amv|visualizer|teaser|trailer|shorts?|"
    r"dance practice|behind the scenes|making of|sped up|slowed|reverb|nightcore)\b",
    re.IGNORECASE,
)
_AUDIO_LABEL = re.compile(r"\b(official\s+audio|audio\s+only|audio)\b", re.IGNORECASE)
_TOPIC_LABEL = re.compile(r"\s-\sTopic$|\bTopic$", re.IGNORECASE)


def _text(value: object) -> str:
    return str(value or "").strip()


def _finite_number(value: object) -> float:
    try:
        number = float(value or 0)
    except (TypeError, ValueError, OverflowError):
        return 0.0
    return number if math.isfinite(number) else 0.0


def _web_url(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    candidate = value.strip()
    if not candidate or any(ord(char) < 32 for char in candidate):
        return None
    try:
        parsed = urlsplit(candidate)
        if parsed.scheme.lower() not in {"http", "https"} or not parsed.hostname:
            return None
        _ = parsed.port
    except ValueError:
        return None
    return candidate


def normalize_search_text(value: object) -> str:
    text = _text(value).lower()
    text = re.sub(r"[\[\](){}]", " ", text)
    text = re.sub(r"[^a-z0-9\u00c0-\u024f\u3040-\u30ff\u3400-\u9fff]+", " ", text, flags=re.IGNORECASE)
    return re.sub(r"\s+", " ", text).strip()


def video_like_title(item: object) -> bool:
    if not isinstance(item, Mapping):
        return True
    text = normalize_search_text(f"{item.get('title') or ''} {item.get('description') or ''}")
    return bool(text and _VIDEO_LIKE.search(text))


def topic_upload(item: object) -> bool:
    if not isinstance(item, Mapping):
        return False
    channel = _text(
        item.get("uploader") or item.get("channel") or item.get("channel_url")
    )
    return bool(_TOPIC_LABEL.search(channel))


def audio_only_candidate(item: object) -> bool:
    if not isinstance(item, Mapping) or video_like_title(item):
        return False
    if topic_upload(item):
        return True
    has_track_metadata = bool(item.get("track") and item.get("artist"))
    return has_track_metadata or bool(_AUDIO_LABEL.search(_text(item.get("title"))))


def search_score(item: Mapping[str, Any], query: object) -> int:
    score = 0
    title = _text(item.get("title"))
    if topic_upload(item):
        score += 1000
    if item.get("track") and item.get("artist"):
        score += 500
    if re.search(r"\bofficial\s+audio\b", title, re.IGNORECASE):
        score += 300
    elif re.search(r"\baudio\b", title, re.IGNORECASE):
        score += 150

    wanted = {
        word for word in normalize_search_text(query).split()
        if len(word) > 1
    }
    got = set(normalize_search_text(
        f"{item.get('title') or ''} {item.get('artist') or ''} {item.get('uploader') or ''}"
    ).split())
    score += 10 * len(wanted.intersection(got))

    duration = _finite_number(item.get("duration"))
    if 0 < duration < 30:
        score -= 25
    if duration > 60 * 20:
        score -= 50
    return score


def track_from_metadata(
    item: object,
    requester: object,
    *,
    direct: bool = False,
) -> dict[str, Any] | None:
    if not isinstance(item, Mapping):
        return None
    url = _web_url(item.get("webpage_url") or item.get("original_url") or item.get("url"))
    if not url:
        return None

    title = _text(item.get("track") or item.get("title")) or "Unknown"
    thumbnails = item.get("thumbnails")
    thumbnail = _text(item.get("thumbnail"))
    if not thumbnail and isinstance(thumbnails, list):
        thumbnail = next(
            (_text(row.get("url")) for row in reversed(thumbnails)
             if isinstance(row, Mapping) and _text(row.get("url"))),
            "",
        )

    release_date = _text(item.get("release_date") or item.get("upload_date"))
    year_match = re.match(r"^(\d{4})", release_date)
    year = item.get("release_year") or (year_match.group(1) if year_match else None)
    bitrate = _finite_number(item.get("abr"))
    author = (
        _text(item.get("artist") or item.get("uploader") or item.get("channel"))
        or "Tidak diketahui"
    )

    return {
        "url": url,
        "title": title[:512],
        "duration": max(0.0, _finite_number(item.get("duration"))),
        "thumbnail": thumbnail or None,
        "author": author[:256],
        "source": "Direct Link" if direct else "YouTube Topic" if topic_upload(item) else "Audio Only",
        "album": _text(item.get("album")) or None,
        "year": year,
        "bitrate": int(math.floor(bitrate + 0.5)) if bitrate > 0 else None,
        "requester": str(requester) if requester is not None else None,
    }


def search_candidates_from_metadata(
    metadata: object,
    query: object,
    requester: object,
    limit: int = 5,
) -> list[dict[str, Any]]:
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 25:
        raise ValueError("Had carian mesti antara 1 hingga 25.")
    if not isinstance(metadata, Mapping) or not isinstance(metadata.get("entries"), list):
        return []

    candidates = [
        item for item in metadata["entries"]
        if audio_only_candidate(item)
    ]
    candidates.sort(key=lambda item: search_score(item, query), reverse=True)
    tracks = [
        track for item in candidates
        if (track := track_from_metadata(item, requester, direct=False)) is not None
    ]
    return tracks[:limit]


def single_track_from_metadata(
    metadata: object,
    requester: object,
) -> dict[str, Any] | None:
    if not isinstance(metadata, Mapping):
        return None
    entries = metadata.get("entries")
    item = entries[0] if isinstance(entries, list) and entries else metadata
    return track_from_metadata(item, requester, direct=True)
