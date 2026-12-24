"""Adapter-independent lyric matching, LRC formatting and page splitting rules."""
from __future__ import annotations

import math
import re
import unicodedata
from collections.abc import Mapping, Sequence
from typing import Any
from urllib.parse import parse_qs, urlsplit

PAGE_CHAR_LIMIT = 3500
_LYRIC_SUFFIX = re.compile(
    r"\s*(?:[-–—|:]?\s*)?[\[(]?(?:official\s+)?"
    r"(?:lyric(?:s)?(?:\s+video)?|audio|music\s+video|visuali[sz]er|karaoke|"
    r"remaster(?:ed)?|album\s+version|radio\s+edit|acoustic(?:\s+version)?|"
    r"live(?:\s+version)?|sped\s+up|slowed(?:\s+and\s+reverb)?)[\]\)]?\s*$",
    re.IGNORECASE,
)
_FEATURING_SUFFIX = re.compile(r"\s+(?:feat(?:uring)?|ft)\.?\s+.+$", re.IGNORECASE)
_JAPANESE_SCRIPT = re.compile(r"[\u3040-\u30ff\u3400-\u9fff]")
_VIDEO_ID = re.compile(r"^[A-Za-z0-9_-]{11}$")
_PROVIDER_NAMES = {
    "apple_music_liriqo": "Apple Music",
    "unison_community": "Unison",
    "netease": "NetEase Cloud Music",
    "petitlyrics": "PetitLyrics",
    "kugou_legato": "KuGou",
    "kuwo": "Kuwo",
    "migu": "Migu",
    "qq_portato": "QQ Music",
    "lrclib": "LRCLIB",
    "ytm_line": "YouTube Music",
    "musixmatch": "Musixmatch",
}


def _js_string(value: object) -> str:
    if value is None or value is False:
        return ""
    if value is True:
        return "true"
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if value == 0 or (isinstance(value, float) and math.isnan(value)):
            return ""
    return str(value)


def _js_truthy(value: object) -> bool:
    if value is None or value is False:
        return False
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return value != 0 and not (isinstance(value, float) and math.isnan(value))
    if isinstance(value, str):
        return bool(value)
    return True


def _number(value: object, fallback: float = 0.0) -> float:
    if value is None:
        return 0.0
    if isinstance(value, bool):
        return float(value)
    if isinstance(value, str) and not value.strip():
        return 0.0
    try:
        result = float(value)
    except (TypeError, ValueError, OverflowError):
        return fallback
    return result if math.isfinite(result) else fallback


def _first_truthy(*values: object) -> object:
    for value in values:
        if _js_truthy(value):
            return value
    return None


def normalize(value: object) -> str:
    """NFKC-normalize metadata and retain only Unicode letters and numbers."""
    text = unicodedata.normalize("NFKC", _js_string(value)).lower().replace("&", " and ")
    output: list[str] = []
    for character in text:
        if unicodedata.category(character)[0] in {"L", "N"}:
            output.append(character)
        else:
            output.append(" ")
    return " ".join("".join(output).split())


def contains_japanese_script(value: object) -> bool:
    return bool(_JAPANESE_SCRIPT.search(_js_string(value)))


def similarity(left: object, right: object) -> float:
    a, b = normalize(left), normalize(right)
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0

    if contains_japanese_script(a + b):
        compact_a = list(a.replace(" ", ""))
        compact_b = list(b.replace(" ", ""))
        if len(compact_a) < 2 or len(compact_b) < 2:
            return 0.0
        grams_a = {compact_a[index] + compact_a[index + 1] for index in range(len(compact_a) - 1)}
        grams_b = {compact_b[index] + compact_b[index + 1] for index in range(len(compact_b) - 1)}
    else:
        grams_a, grams_b = set(a.split()), set(b.split())
    overlap = len(grams_a.intersection(grams_b))
    denominator = len(grams_a) + len(grams_b)
    return (2.0 * overlap / denominator) if denominator else 0.0


def normalize_title_for_match(value: object) -> str:
    return normalize(_LYRIC_SUFFIX.sub("", _js_string(value)))


def normalize_artist_for_match(value: object) -> str:
    return normalize(_FEATURING_SUFFIX.sub("", _js_string(value)))


def title_similarity(left: object, right: object) -> float:
    return similarity(normalize_title_for_match(left), normalize_title_for_match(right))


def artist_similarity(left: object, right: object) -> float:
    return similarity(normalize_artist_for_match(left), normalize_artist_for_match(right))


def best_match(records: object, track: Mapping[str, Any]) -> Mapping[str, Any] | None:
    """Rank LRCLIB search records and reject weak title or artist matches."""
    if not isinstance(records, list):
        return None
    target_title = _js_string(track.get("title")).strip()
    target_artist = _js_string(track.get("author")).strip()
    if not target_title or not target_artist or re.fullmatch(r"unknown", target_artist, re.IGNORECASE):
        return None

    ranked: list[tuple[float, int, Mapping[str, Any]]] = []
    for index, record in enumerate(records):
        if not isinstance(record, Mapping):
            continue
        title = _first_truthy(record.get("trackName"), record.get("name"))
        title_score = title_similarity(target_title, title)
        artist_score = artist_similarity(target_artist, record.get("artistName"))
        target_duration = _number(_first_truthy(track.get("duration"), 0))
        record_duration = _number(_first_truthy(record.get("duration"), 0))
        duration_score = (
            max(0.0, 1.0 - abs(target_duration - record_duration) / 90.0)
            if target_duration > 0 and record_duration > 0 else 0.5
        )
        score = title_score * 0.68 + artist_score * 0.27 + duration_score * 0.05
        ranked.append((score, -index, record))

    if not ranked:
        return None
    _score, _stable_order, record = max(ranked, key=lambda item: (item[0], item[1]))
    title = _first_truthy(record.get("trackName"), record.get("name"))
    if title_similarity(target_title, title) < 0.72:
        return None
    if artist_similarity(target_artist, record.get("artistName")) < 0.72:
        return None
    return record


def to_record(raw: object) -> dict[str, Any] | None:
    """Normalize an LRCLIB response into the bot's music-lyrics record shape."""
    if not isinstance(raw, Mapping):
        return None
    title = _js_string(_first_truthy(raw.get("trackName"), raw.get("name"))).strip()
    artist = _js_string(raw.get("artistName")).strip()
    if not title or not artist:
        return None

    raw_id = raw.get("id", float("nan"))
    parsed_id = _number(raw_id, float("nan"))
    record_id: int | float | None = None
    if math.isfinite(parsed_id):
        record_id = int(parsed_id) if parsed_id.is_integer() else parsed_id

    plain = raw.get("plainLyrics")
    synced = raw.get("syncedLyrics")
    return {
        "id": record_id,
        "title": title,
        "artist": artist,
        "album": _js_string(raw.get("albumName")).strip(),
        "duration": _number(raw.get("duration")),
        "instrumental": _js_truthy(raw.get("instrumental")),
        "plainLyrics": plain.strip() if isinstance(plain, str) else "",
        "syncedLyrics": synced.strip() if isinstance(synced, str) else "",
    }


def format_lrc_timestamp(milliseconds: object) -> str:
    centiseconds = max(0, math.floor(_number(milliseconds) / 10.0))
    minutes, remainder = divmod(centiseconds, 6000)
    seconds, fraction = divmod(remainder, 100)
    return f"[{minutes:02d}:{seconds:02d}.{fraction:02d}]"


def has_liriqo_lyrics(candidate: object) -> bool:
    if not isinstance(candidate, Mapping):
        return False
    if _js_string(candidate.get("plain")).strip() or _js_string(candidate.get("lrc")).strip():
        return True
    timed = candidate.get("timed")
    return isinstance(timed, list) and any(
        isinstance(line, Mapping) and _js_string(line.get("text")).strip()
        for line in timed
    )


def liriqo_provider_order(track: Mapping[str, Any]) -> list[str]:
    if contains_japanese_script(track.get("title")) or contains_japanese_script(track.get("author")):
        return [
            "petitlyrics", "apple_music_liriqo", "ytm_line", "netease",
            "qq_portato", "kuwo", "migu", "unison_community", "lrclib",
        ]
    return [
        "ytm_line", "apple_music_liriqo", "unison_community", "netease",
        "lrclib", "qq_portato", "kuwo", "migu", "kugou_legato", "petitlyrics",
    ]


def youtube_video_id(value: object) -> str | None:
    """Extract a canonical 11-character YouTube video ID from supported URL forms."""
    try:
        parsed = urlsplit(_js_string(value))
        if parsed.scheme.lower() not in {"http", "https"}:
            return None
        host = (parsed.hostname or "").lower().rstrip(".")
        video_id: str | None = None
        if host in {"youtu.be", "www.youtu.be"}:
            video_id = next((part for part in parsed.path.split("/") if part), None)
        elif host in {
            "youtube.com", "www.youtube.com", "music.youtube.com", "m.youtube.com",
            "youtube-nocookie.com", "www.youtube-nocookie.com",
        }:
            query = parse_qs(parsed.query, keep_blank_values=True)
            values = query.get("v", [])
            video_id = values[0] if values else None
            if not video_id:
                parts = [part for part in parsed.path.split("/") if part]
                if parts and parts[0] in {"embed", "shorts", "live", "v"} and len(parts) > 1:
                    video_id = parts[1]
        return video_id if video_id and _VIDEO_ID.fullmatch(video_id) else None
    except (TypeError, ValueError):
        return None


def choose_liriqo_candidate(
    data: object, track: Mapping[str, Any]
) -> Mapping[str, Any] | None:
    """Keep LiriQo's authoritative primary choice, with deduplicated ranked fallbacks."""
    if not isinstance(data, Mapping):
        return None
    candidates: list[Mapping[str, Any]] = []
    seen: set[str] = set()

    def add(candidate: object) -> None:
        if not isinstance(candidate, Mapping) or not has_liriqo_lyrics(candidate):
            return
        provider = _js_string(candidate.get("provider"))
        upstream = _first_truthy(candidate.get("upstreamProvider"), candidate.get("lyricsSource"))
        key = provider + "|" + _js_string(upstream)
        if key not in seen:
            seen.add(key)
            candidates.append(candidate)

    add(data.get("primary"))
    tracks = data.get("tracks")
    if isinstance(tracks, list):
        for candidate in tracks:
            add(candidate)
    if not candidates:
        return None

    metadata = data.get("metadata")
    metadata = metadata if isinstance(metadata, Mapping) else {}
    metadata_title = _js_string(_first_truthy(metadata.get("title"), metadata.get("trackName"))).strip()
    metadata_artist = _js_string(_first_truthy(metadata.get("artist"), metadata.get("artistName"))).strip()
    has_video_identity = bool(youtube_video_id(track.get("url")))

    if metadata_title and title_similarity(track.get("title"), metadata_title) < 0.72:
        cross_script = contains_japanese_script(track.get("title")) != contains_japanese_script(metadata_title)
        if not cross_script or not has_video_identity:
            return None
    if metadata_artist and artist_similarity(track.get("author"), metadata_artist) < 0.72:
        cross_script = contains_japanese_script(track.get("author")) != contains_japanese_script(metadata_artist)
        if not cross_script or not has_video_identity:
            return None
    return candidates[0]


def to_liriqo_record(data: object, track: Mapping[str, Any]) -> dict[str, Any] | None:
    raw = choose_liriqo_candidate(data, track)
    if raw is None:
        return None
    metadata = data.get("metadata") if isinstance(data, Mapping) else {}
    metadata = metadata if isinstance(metadata, Mapping) else {}
    timed = raw.get("timed") if isinstance(raw.get("timed"), list) else []
    generated_lines: list[str] = []
    plain_lines: list[str] = []
    for line in timed:
        if not isinstance(line, Mapping):
            continue
        text = _js_string(line.get("text")).strip()
        if not text:
            continue
        plain_lines.append(text)
        start = _number(line.get("start"), float("nan"))
        if math.isfinite(start):
            generated_lines.append(format_lrc_timestamp(start) + text)
    generated_lrc = "\n".join(generated_lines)

    provider = _js_string(raw.get("provider") or "LiriQo")
    upstream = _js_string(_first_truthy(raw.get("upstreamProvider"), raw.get("lyricsSource"))).strip()
    plain = _js_string(_first_truthy(raw.get("plain"), "\n".join(plain_lines))).strip()
    synced = _js_string(_first_truthy(raw.get("lrc"), generated_lrc)).strip()
    if not plain and not synced:
        return None

    display_provider = _PROVIDER_NAMES.get(provider, provider)
    provider_name = (
        f"{display_provider} / {upstream} (LiriQo)"
        if upstream and upstream.casefold() != display_provider.casefold()
        else f"{display_provider} (LiriQo)"
    )
    raw_id = raw.get("id", float("nan"))
    parsed_id = _number(raw_id, float("nan"))
    record_id: int | float | None = None
    if math.isfinite(parsed_id):
        record_id = int(parsed_id) if parsed_id.is_integer() else parsed_id

    title = _first_truthy(metadata.get("title"), metadata.get("trackName"), track.get("title"))
    artist = _first_truthy(metadata.get("artist"), metadata.get("artistName"), track.get("author"))
    album = _first_truthy(metadata.get("album"), metadata.get("albumName"), track.get("album"))
    duration = _first_truthy(metadata.get("duration"), track.get("duration"))
    instrumental = (
        _js_truthy(raw.get("isInstrumental"))
        or _js_truthy(raw.get("instrumental"))
        or _js_truthy(metadata.get("instrumental"))
    )
    return {
        "id": record_id,
        "title": _js_string(title).strip(),
        "artist": _js_string(artist).strip(),
        "album": _js_string(album).strip(),
        "duration": _number(duration),
        "instrumental": instrumental,
        "plainLyrics": plain,
        "syncedLyrics": synced,
        "providerId": provider,
        "providerName": provider_name,
        "sourceUrl": "https://github.com/AlFarrizi-Studio/LiriQo",
    }


def parse_lyrics_search_query(value: object) -> dict[str, Any] | None:
    """Parse the Node-compatible 'Title - Artist' manual lyrics query."""
    query = str(value or "").strip()
    if not query:
        return None
    if len(query) > 240:
        raise ValueError("Carian lirik maksimum 240 aksara.")
    match = re.search(r"\s+(?:-|–|—|\|)\s+|\s+by\s+|^[-–—|]\s+", query, re.IGNORECASE)
    if not match:
        raise ValueError("Gunakan format carian: Tajuk Lagu - Nama Artis.")
    title = query[:match.start()].strip()
    artist = query[match.end():].strip()
    if not title or not artist:
        raise ValueError("Tajuk lagu dan nama artis mesti diisi.")
    if len(title) > 120 or len(artist) > 100:
        raise ValueError("Tajuk maksimum 120 aksara dan nama artis maksimum 100 aksara.")
    return {"title": title, "author": artist, "album": "", "duration": 0, "url": None}


def _utf16_length(value: str) -> int:
    return len(value.encode("utf-16-le")) // 2


def _take_utf16_prefix(value: str, limit: int) -> tuple[str, str]:
    used = 0
    index = 0
    while index < len(value):
        width = 2 if ord(value[index]) > 0xFFFF else 1
        if used + width > limit:
            break
        used += width
        index += 1
    return value[:index], value[index:]


def split_pages(value: object, limit: int = PAGE_CHAR_LIMIT) -> list[str]:
    """Split text into bounded pages without dropping line content."""
    if limit <= 0:
        raise ValueError("limit mesti lebih besar daripada sifar.")
    source = _js_string(value).replace("\r\n", "\n").strip()
    if not source:
        return []
    pages: list[str] = []
    page = ""

    for line in source.split("\n"):
        if _utf16_length(line) > limit:
            if page:
                pages.append(page)
                page = ""
            remaining = line
            while _utf16_length(remaining) > limit:
                prefix, remainder = _take_utf16_prefix(remaining, limit)
                cut = prefix.rfind(" ")
                if cut < math.floor(limit * 0.5):
                    cut = len(prefix)
                pages.append(remaining[:cut])
                remaining = remaining[cut:].lstrip()
            if remaining:
                page = remaining
            continue

        next_page = f"{page}\n{line}" if page else line
        if _utf16_length(next_page) > limit:
            pages.append(page)
            page = line
        else:
            page = next_page
    if page:
        pages.append(page)
    return pages if pages else ["Lirik tidak tersedia."]


def lyrics_pages(record: object) -> list[str]:
    if not isinstance(record, Mapping) or _js_truthy(record.get("instrumental")):
        return []
    synced = _js_string(record.get("syncedLyrics")).strip()
    plain = _js_string(record.get("plainLyrics")).strip()
    return split_pages(synced or plain)
