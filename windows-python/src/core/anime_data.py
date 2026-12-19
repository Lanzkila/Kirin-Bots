"""Pure AniList anime-data normalization and safe text helpers."""
from __future__ import annotations

import math
import re
from collections.abc import Mapping
from typing import Any
from urllib.parse import urlsplit

_ENTITY_PATTERN = re.compile(
    r"&(#x[0-9a-f]+|#\d+|amp|quot|apos|lt|gt|nbsp|ndash|mdash|hellip);",
    re.IGNORECASE,
)
_SCRIPT_STYLE_PATTERN = re.compile(r"<(script|style)\b[^>]*>[\s\S]*?</\1>", re.IGNORECASE)
_BREAK_PATTERN = re.compile(r"<br\s*/?\s*>|</p>", re.IGNORECASE)
_TAG_PATTERN = re.compile(r"<[^>]*>")
_LABEL_PATTERN = re.compile(r"\b\w", re.ASCII)
_MARKDOWN_ESCAPE = set("\\") | {chr(96)} | set("*_{}[]()<>#+-.!|~")

_FORMAT_LABELS = {
    "TV": "TV",
    "TV_SHORT": "TV Short",
    "OVA": "OVA",
    "ONA": "ONA",
}
_STATUS_LABELS = {
    "FINISHED": "Tamat",
    "RELEASING": "Sedang ditayangkan",
    "NOT_YET_RELEASED": "Belum ditayangkan",
    "CANCELLED": "Dibatalkan",
    "HIATUS": "Ditangguhkan",
}


def _js_string(value: object) -> str:
    if value is None:
        return ""
    if value is True:
        return "true"
    if value is False:
        return "false"
    return str(value)


def _utf16_length(value: str) -> int:
    return len(value.encode("utf-16-le", errors="surrogatepass")) // 2


def _utf16_prefix(value: str, code_units: int) -> str:
    encoded = value.encode("utf-16-le", errors="surrogatepass")
    return encoded[: max(0, code_units) * 2].decode("utf-16-le", errors="surrogatepass")


def crop(value: object, maximum: int) -> str:
    """Truncate by JavaScript UTF-16 string length without dangling surrogates."""
    if maximum < 1:
        return ""
    text = _js_string(value)
    if _utf16_length(text) <= maximum:
        return text
    prefix = _utf16_prefix(text, maximum - 1)
    if prefix and 0xD800 <= ord(prefix[-1]) <= 0xDBFF:
        prefix = prefix[:-1]
    if prefix.endswith("\\"):
        prefix = prefix[:-1]
    return prefix + "…"


def _decode_entity(match: re.Match[str]) -> str:
    key = match.group(1)
    lowered = key.lower()
    if lowered.startswith("#"):
        try:
            point = int(lowered[2:], 16) if lowered.startswith("#x") else int(lowered[1:], 10)
        except ValueError:
            return ""
        if point <= 0 or point > 0x10FFFF or 0xD800 <= point <= 0xDFFF:
            return ""
        return chr(point)
    return {
        "amp": "&",
        "quot": '"',
        "apos": "'",
        "lt": "<",
        "gt": ">",
        "nbsp": " ",
        "ndash": "–",
        "mdash": "—",
        "hellip": "…",
    }.get(lowered, match.group(0))


def plain(value: object = "") -> str:
    """Decode the supported HTML entities and remove lightweight HTML markup."""
    text = _js_string(value)
    text = _ENTITY_PATTERN.sub(_decode_entity, text)
    text = _SCRIPT_STYLE_PATTERN.sub("", text)
    text = _BREAK_PATTERN.sub("\n", text)
    text = _TAG_PATTERN.sub("", text)
    text = text.replace("\r", "")
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def safe(value: object, maximum: int = 180) -> str:
    """Return plain text with mentions and Markdown syntax escaped."""
    text = plain(value).replace("@", "@\u200b")
    text = "".join("\\" + char if char in _MARKDOWN_ESCAPE else char for char in text)
    return crop(text, maximum)


def valid_id(value: object) -> int | None:
    """Match the positive signed 32-bit integer ID contract used by AniList."""
    if value is None:
        number = 0.0
    elif isinstance(value, bool):
        number = float(value)
    else:
        try:
            number = float(value)
        except (TypeError, ValueError, OverflowError):
            return None
    if not math.isfinite(number) or not number.is_integer() or not 0 < number <= 2_147_483_647:
        return None
    return int(number)


def https_url(value: object) -> str | None:
    """Accept HTTPS URLs only, rejecting credentials and malformed ports."""
    text = _js_string(value).strip()
    if not text:
        return None
    try:
        parsed = urlsplit(text)
        _ = parsed.port
    except ValueError:
        return None
    if parsed.scheme.lower() != "https" or not parsed.hostname:
        return None
    if parsed.username is not None or parsed.password is not None:
        return None
    return text


def anime_title(media: object) -> str:
    """Get the preferred English / romaji / native title with an ID fallback."""
    item = media if isinstance(media, Mapping) else {}
    titles = item.get("title") if isinstance(item.get("title"), Mapping) else {}
    candidate = titles.get("english") or titles.get("romaji") or titles.get("native")
    result = plain(candidate)
    if result:
        return result
    identifier = valid_id(item.get("id"))
    return f"AniList #{identifier}" if identifier is not None else "Anime"


def label(value: object) -> str:
    if value is None or value == "":
        return "Belum diketahui"
    raw = _js_string(value).replace("_", " ").lower()
    raw = _LABEL_PATTERN.sub(lambda match: match.group(0).upper(), raw)
    return safe(raw, 80)


def format_label(value: object) -> str:
    raw = _js_string(value)
    if raw in _FORMAT_LABELS:
        return _FORMAT_LABELS[raw]
    return label(raw)


def status_label(value: object) -> str:
    raw = _js_string(value)
    return _STATUS_LABELS.get(raw, label(raw))


def season_label(media: object) -> str:
    item = media if isinstance(media, Mapping) else {}
    season = item.get("season")
    year = item.get("seasonYear")
    if not season or not year:
        return "Belum diketahui"
    return f"{label(season)} {year}"


def format_number(value: object) -> str:
    """Format non-negative finite numeric values with en-US grouping."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return "—"
    number = float(value)
    if not math.isfinite(number) or number < 0:
        return "—"
    if number.is_integer():
        return f"{int(number):,}"
    return f"{number:,}"


def anime_url(media: object) -> str | None:
    item = media if isinstance(media, Mapping) else {}
    identifier = valid_id(item.get("id"))
    return f"https://anilist.co/anime/{identifier}/" if identifier else None


def entity_url(kind: object, identifier: object) -> str | None:
    safe_kind = _js_string(kind)
    if not re.fullmatch(r"[a-z][a-z0-9-]{0,31}", safe_kind):
        return None
    parsed_id = valid_id(identifier)
    return f"https://anilist.co/{safe_kind}/{parsed_id}/" if parsed_id else None


def is_final_episode(schedule: object) -> bool:
    """Return whether a valid airing schedule points at the final known episode."""
    if not isinstance(schedule, Mapping):
        return False
    media = schedule.get("media")
    if not isinstance(media, Mapping):
        return False
    try:
        total = float(media.get("episodes"))
        episode = float(schedule.get("episode"))
    except (TypeError, ValueError, OverflowError):
        return False
    return math.isfinite(total) and math.isfinite(episode) and total > 0 and episode >= total
