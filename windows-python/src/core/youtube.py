"""YouTube URL, format-selection and presentation policies ported from Node.js."""
from __future__ import annotations

import math
import re
import unicodedata
from collections.abc import Mapping, Sequence
from pathlib import PurePath
from urllib.parse import parse_qs, urlsplit, urlunsplit
from typing import Any


DEFAULT_MAX_SOURCE_BYTES = 256 * 1024 * 1024
MIN_MAX_SOURCE_BYTES = 16 * 1024 * 1024
MAX_CONFIGURED_SOURCE_BYTES = 512 * 1024 * 1024
DEFAULT_MAX_UPLOAD_BYTES = 19_000_000
MIN_MAX_UPLOAD_BYTES = 1024 * 1024
MAX_CONFIGURED_UPLOAD_BYTES = 24 * 1024 * 1024
VIDEO_ID_PATTERN = re.compile(r"^[A-Za-z0-9_-]{11}$")
YOUTUBE_HOSTS = frozenset({
    "youtube.com",
    "www.youtube.com",
    "m.youtube.com",
    "music.youtube.com",
    "youtu.be",
})
GOOGLEVIDEO_SUFFIX = ".googlevideo.com"


class YouTubeError(ValueError):
    """A validated YouTube operation failed with a stable machine-readable code."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = str(code)


def _strict_integer(value: object, *, name: str) -> int:
    if isinstance(value, bool):
        raise YouTubeError("INVALID_CONFIGURATION", f"{name} mesti nombor bulat.")
    try:
        text = str(value).strip()
        if not re.fullmatch(r"[0-9]+", text):
            raise ValueError
        return int(text)
    except (TypeError, ValueError, OverflowError) as error:
        raise YouTubeError("INVALID_CONFIGURATION", f"{name} mesti nombor bulat.") from error


def parse_upload_limit(value: object = None) -> int:
    if value is None or value == "":
        return DEFAULT_MAX_UPLOAD_BYTES
    limit = _strict_integer(value, name="KIRIN_YOUTUBE_MAX_UPLOAD_BYTES")
    if not MIN_MAX_UPLOAD_BYTES <= limit <= MAX_CONFIGURED_UPLOAD_BYTES:
        raise YouTubeError(
            "INVALID_UPLOAD_LIMIT",
            "KIRIN_YOUTUBE_MAX_UPLOAD_BYTES mesti antara 1 MiB hingga 24 MiB.",
        )
    return limit


def parse_source_limit(value: object = None) -> int:
    if value is None or value == "":
        return DEFAULT_MAX_SOURCE_BYTES
    limit = _strict_integer(value, name="KIRIN_YOUTUBE_MAX_SOURCE_BYTES")
    if not MIN_MAX_SOURCE_BYTES <= limit <= MAX_CONFIGURED_SOURCE_BYTES:
        raise YouTubeError(
            "INVALID_SOURCE_LIMIT",
            "KIRIN_YOUTUBE_MAX_SOURCE_BYTES mesti antara 16 MiB hingga 512 MiB.",
        )
    return limit


def parse_youtube_url(value: object) -> dict[str, str]:
    try:
        source = str(value or "").strip()
        parsed = urlsplit(source)
        hostname = (parsed.hostname or "").lower()
        port = parsed.port
    except (TypeError, ValueError) as error:
        raise YouTubeError("INVALID_YOUTUBE_URL", "Masukkan pautan video YouTube yang sah.") from error

    if (
        parsed.scheme.lower() != "https"
        or hostname not in YOUTUBE_HOSTS
        or parsed.username is not None
        or parsed.password is not None
        or port is not None
        or any(ord(character) < 32 for character in source)
    ):
        raise YouTubeError(
            "INVALID_YOUTUBE_URL",
            "Command /yt hanya menerima pautan HTTPS YouTube.",
        )

    segments = [segment for segment in parsed.path.split("/") if segment]
    video_id = ""
    if hostname == "youtu.be":
        video_id = segments[0] if segments else ""
    elif parsed.path.rstrip("/") == "/watch":
        video_id = (parse_qs(parsed.query).get("v") or [""])[0]
    elif segments and segments[0] in {"live", "shorts", "embed", "v"}:
        video_id = segments[1] if len(segments) > 1 else ""

    if not VIDEO_ID_PATTERN.fullmatch(str(video_id)):
        raise YouTubeError(
            "INVALID_VIDEO_ID",
            "Pautan mesti menuju kepada satu video, bukan channel atau playlist.",
        )
    return {
        "videoId": video_id,
        "canonicalUrl": f"https://www.youtube.com/watch?v={video_id}",
    }


def is_youtube_live_url(value: object) -> bool:
    try:
        parsed = urlsplit(str(value or "").strip())
        result = parse_youtube_url(value)
        del result
        segments = [segment for segment in parsed.path.split("/") if segment]
        return (parsed.hostname or "").lower() != "youtu.be" and bool(segments) and segments[0] == "live"
    except (ValueError, YouTubeError):
        return False


def validate_media_url(value: object) -> str:
    try:
        parsed = urlsplit(str(value or ""))
        hostname = (parsed.hostname or "").lower()
        port = parsed.port
    except (TypeError, ValueError) as error:
        raise YouTubeError("INVALID_MEDIA_URL", "URL media tidak sah.") from error
    if (
        parsed.scheme.lower() != "https"
        or not hostname.endswith(GOOGLEVIDEO_SUFFIX)
        or hostname == "googlevideo.com"
        or parsed.username is not None
        or parsed.password is not None
        or port is not None
    ):
        raise YouTubeError(
            "INVALID_MEDIA_URL",
            "Sumber media mesti HTTPS daripada googlevideo.com.",
        )
    return str(value)


def progressive_formats(formats: object) -> list[Mapping[str, Any]]:
    if not isinstance(formats, Sequence) or isinstance(formats, (str, bytes, bytearray)):
        return []
    accepted: list[Mapping[str, Any]] = []
    for item in formats:
        if not isinstance(item, Mapping):
            continue
        protocol = str(item.get("protocol") or "").lower()
        extension = str(item.get("ext") or "").lower()
        audio_codec = str(item.get("acodec") or "").lower()
        video_codec = str(item.get("vcodec") or "").lower()
        if (
            extension != "mp4"
            or protocol != "https"
            or not audio_codec
            or audio_codec == "none"
            or not video_codec
            or video_codec == "none"
            or item.get("has_drm") is True
        ):
            continue
        try:
            validate_media_url(item.get("url"))
        except YouTubeError:
            continue
        accepted.append(item)
    return accepted


def format_size(format_data: Mapping[str, Any]) -> int | None:
    for key in ("filesize", "filesize_approx"):
        value = format_data.get(key)
        if isinstance(value, bool):
            continue
        try:
            size = float(value)
        except (TypeError, ValueError, OverflowError):
            continue
        if math.isfinite(size) and size.is_integer() and 0 < size <= 2**53 - 1:
            return int(size)
    return None


def _number(value: object, *, default: float = 0.0) -> float:
    try:
        result = float(value)
        return result if math.isfinite(result) else default
    except (TypeError, ValueError, OverflowError):
        return default


def _selected_format(item: Mapping[str, Any]) -> dict[str, Any]:
    height = _number(item.get("height"), default=-1)
    width = _number(item.get("width"), default=-1)
    return {
        "formatId": str(item.get("format_id") or ""),
        "url": str(item.get("url") or ""),
        "videoCodec": str(item.get("vcodec") or ""),
        "audioCodec": str(item.get("acodec") or ""),
        "height": int(height) if height > 0 else None,
        "width": int(width) if width > 0 else None,
        "filesize": format_size(item),
    }


def select_progressive_mp4(
    formats: object,
    max_bytes: int = DEFAULT_MAX_UPLOAD_BYTES,
) -> dict[str, Any] | None:
    if isinstance(max_bytes, bool) or not isinstance(max_bytes, int) or max_bytes <= 0:
        raise YouTubeError("INVALID_UPLOAD_LIMIT", "Had muat turun MP4 tidak sah.")
    eligible = progressive_formats(formats)
    fits = [
        item for item in eligible
        if format_size(item) is None or int(format_size(item) or 0) <= max_bytes
    ]
    if not fits:
        return None

    def key(item: Mapping[str, Any]) -> tuple[float, float, int]:
        size = format_size(item)
        return (
            -_number(item.get("height")),
            -_number(item.get("fps")),
            size if size is not None else 2**53 - 1,
        )

    return _selected_format(sorted(fits, key=key)[0])


def select_compression_source(
    formats: object,
    max_source_bytes: int = DEFAULT_MAX_SOURCE_BYTES,
) -> dict[str, Any] | None:
    if (
        isinstance(max_source_bytes, bool)
        or not isinstance(max_source_bytes, int)
        or max_source_bytes <= 0
    ):
        raise YouTubeError("INVALID_SOURCE_LIMIT", "Had sumber pemampatan tidak sah.")
    eligible = [
        item for item in progressive_formats(formats)
        if format_size(item) is None or int(format_size(item) or 0) <= max_source_bytes
    ]
    if not eligible:
        return None

    def key(item: Mapping[str, Any]) -> tuple[int, float]:
        size = format_size(item)
        return (
            size if size is not None else 2**53 - 1,
            _number(item.get("height"), default=float(2**53 - 1)),
        )

    return _selected_format(sorted(eligible, key=key)[0])


def highest_video_resolution(metadata: Mapping[str, Any] | None) -> int | None:
    if not isinstance(metadata, Mapping):
        return None
    heights: list[int] = []
    direct = _number(metadata.get("height"), default=-1)
    if direct > 0:
        heights.append(int(direct))
    formats = metadata.get("formats")
    if isinstance(formats, list):
        for item in formats:
            if isinstance(item, Mapping):
                height = _number(item.get("height"), default=-1)
                if height > 0:
                    heights.append(int(height))
    return max(heights) if heights else None


def resolve_live_state(metadata: Mapping[str, Any] | None = None) -> dict[str, Any]:
    source = metadata if isinstance(metadata, Mapping) else {}
    status = str(source.get("live_status") or "").lower()
    if source.get("is_live") is True or status == "is_live":
        return {"key": "LIVE", "label": "🔴 LIVE NOW", "color": 0xED4245}
    if source.get("is_upcoming") is True or status == "is_upcoming":
        return {"key": "UPCOMING", "label": "🟡 AKAN BERMULA", "color": 0xF1C40F}
    if source.get("was_live") is True or status in {"was_live", "post_live", "is_post_live", "ended"}:
        return {"key": "ENDED", "label": "⚪ SIARAN TAMAT", "color": 0x747F8D}
    if source.get("is_live") is False or status == "not_live":
        return {"key": "NOT_LIVE", "label": "BUKAN SIARAN LIVE", "color": 0x5865F2}
    return {"key": "UNKNOWN", "label": "STATUS TIDAK DIKETAHUI", "color": 0x747F8D}


def format_viewer_count(value: object) -> str:
    if value is None or value == "":
        return "Tidak tersedia"
    try:
        count = int(value)
    except (TypeError, ValueError, OverflowError):
        return "Tidak tersedia"
    if isinstance(value, bool) or count < 0 or str(value).strip() not in {str(count), f"{count:,}"}:
        return "Tidak tersedia"
    return f"{count:,}"


def format_live_duration(value: object) -> str | None:
    seconds = _number(value, default=-1)
    if seconds < 0:
        return None
    total = int(seconds)
    hours, remainder = divmod(total, 3600)
    minutes, remaining = divmod(remainder, 60)
    return f"{hours}:{minutes:02d}:{remaining:02d}" if hours else f"{minutes}:{remaining:02d}"


def safe_youtube_message(value: object, maximum: int = 1800) -> str:
    text = str(value or "Video YouTube")
    text = "".join(" " if ord(character) < 32 or ord(character) == 127 else character for character in text)
    text = " ".join(text.split()).strip()
    return text[:maximum] or "Video YouTube"


def safe_youtube_filename(title: object) -> str:
    text = unicodedata.normalize("NFKC", str(title or "youtube-video"))
    text = re.sub(r'[\\/:*?"<>|\x00-\x1f]', " ", text)
    text = " ".join(text.split()).strip().lstrip(".").strip()
    text = re.sub(r"\.mp4$", "", text, flags=re.IGNORECASE)
    text = text[:90].strip() or "youtube-video"
    return text + ".mp4"


def live_thumbnail(metadata: Mapping[str, Any] | None, video_id: str) -> str:
    source = metadata if isinstance(metadata, Mapping) else {}
    candidates: list[Mapping[str, Any]] = []
    thumbnails = source.get("thumbnails")
    if isinstance(thumbnails, list):
        candidates.extend(item for item in thumbnails if isinstance(item, Mapping))
    thumbnail = source.get("thumbnail")
    if isinstance(thumbnail, str):
        candidates.append({
            "url": thumbnail,
            "width": source.get("thumbnail_width"),
            "height": source.get("thumbnail_height"),
        })

    def score(candidate: Mapping[str, Any]) -> int:
        area = int(max(0, _number(candidate.get("width"))) * max(0, _number(candidate.get("height"))))
        url = str(candidate.get("url") or "")
        for pattern, dimensions in (
            (r"/maxresdefault(?:_live)?\.", (1280, 720)),
            (r"/sddefault\.", (640, 480)),
            (r"/hqdefault\.", (480, 360)),
            (r"/mqdefault\.", (320, 180)),
            (r"/default\.", (120, 90)),
        ):
            if re.search(pattern, url, flags=re.IGNORECASE):
                area = max(area, dimensions[0] * dimensions[1])
                break
        return area

    candidates.sort(key=score, reverse=True)
    for candidate in candidates:
        url = candidate.get("url")
        if not isinstance(url, str) or len(url) > 2048:
            continue
        try:
            parsed = urlsplit(url)
            if (
                parsed.scheme.lower() == "https"
                and (parsed.hostname or "").lower() in {"i.ytimg.com", "img.youtube.com"}
                and parsed.username is None
                and parsed.password is None
                and parsed.port is None
            ):
                return url
        except ValueError:
            continue
    return f"https://i.ytimg.com/vi/{video_id}/maxresdefault.jpg"
