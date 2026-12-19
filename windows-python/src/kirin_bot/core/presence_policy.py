"""Pure Presence configuration and activity-priority rules.

Discord Gateway calls, persistence, timers, and lifecycle are intentionally
left to a future adapter. This module only decides what activity should show.
"""

from __future__ import annotations

import math
import re
from collections.abc import Mapping
from typing import Any

ACTIVITY_TYPES = {
    "playing": 0,
    "listening": 2,
    "watching": 3,
    "competing": 5,
}
AUTO_ACTIVITIES = (
    {"type": "playing", "text": "/play • /help"},
    {"type": "watching", "text": "Kirin Bots"},
    {"type": "listening", "text": "Music Commands"},
)
DEFAULT_INTERVAL_SECONDS = 45
MIN_INTERVAL_SECONDS = 30
MAX_INTERVAL_SECONDS = 3600
MAX_ACTIVITY_LENGTH = 128
CHAT_ACTIVITY_DURATION_MS = {
    "typing": 8_000,
    "message": 6_000,
    "music_request": 15_000,
}

_WHITESPACE_PATTERN = re.compile(r"[\r\n\t]+")
_CONTROL_PATTERN = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def _clean_text(value: object) -> str:
    text = _WHITESPACE_PATTERN.sub(" ", "" if value is None else str(value))
    return re.sub(r"\s{2,}", " ", text).strip()


def _truncate_activity(value: str) -> str:
    if len(value) <= MAX_ACTIVITY_LENGTH:
        return value
    return value[: MAX_ACTIVITY_LENGTH - 1] + "…"


def normalize_activity(activity_type: object, value: object) -> dict[str, str]:
    normalized_type = str(activity_type or "").strip().lower()
    if normalized_type not in ACTIVITY_TYPES:
        raise ValueError(
            "Jenis Activity tidak sah. Pilih Playing, Listening, Watching atau Competing."
        )

    text = _clean_text(value)
    if not text:
        raise ValueError("Teks Activity tidak boleh kosong.")
    if _CONTROL_PATTERN.search(text):
        raise ValueError("Teks Activity mengandungi aksara kawalan yang tidak dibenarkan.")
    if len(text) > MAX_ACTIVITY_LENGTH:
        raise ValueError(f"Teks Activity maksimum {MAX_ACTIVITY_LENGTH} aksara.")
    return {"type": normalized_type, "text": text}


def normalize_interval(value: object, fallback: int = DEFAULT_INTERVAL_SECONDS) -> int:
    if value is None:
        return fallback
    if isinstance(value, bool):
        number = float(value)
    else:
        try:
            number = float(value)
        except (TypeError, ValueError, OverflowError) as error:
            raise ValueError("Interval Auto mesti berupa nombor bulat.") from error
    if not math.isfinite(number) or not number.is_integer():
        raise ValueError("Interval Auto mesti berupa nombor bulat.")
    seconds = int(number)
    if not MIN_INTERVAL_SECONDS <= seconds <= MAX_INTERVAL_SECONDS:
        raise ValueError(
            f"Interval Auto mesti antara {MIN_INTERVAL_SECONDS} hingga {MAX_INTERVAL_SECONDS} saat."
        )
    return seconds


def default_config() -> dict[str, Any]:
    return {
        "version": 1,
        "mode": "manual",
        "manual": {"type": "playing", "text": "/help"},
        "auto": {"intervalSeconds": DEFAULT_INTERVAL_SECONDS},
    }


def normalize_config(raw: object) -> dict[str, Any]:
    defaults = default_config()
    if not isinstance(raw, Mapping):
        return defaults

    try:
        manual = normalize_activity(
            (raw.get("manual") or {}).get("type"),
            (raw.get("manual") or {}).get("text"),
        )
    except (AttributeError, TypeError, ValueError):
        manual = defaults["manual"].copy()

    auto_raw = raw.get("auto")
    interval_raw = auto_raw.get("intervalSeconds") if isinstance(auto_raw, Mapping) else None
    try:
        interval = normalize_interval(interval_raw, DEFAULT_INTERVAL_SECONDS)
    except ValueError:
        interval = DEFAULT_INTERVAL_SECONDS

    return {
        "version": 1,
        "mode": "auto" if raw.get("mode") == "auto" else "manual",
        "manual": manual,
        "auto": {"intervalSeconds": interval},
    }


def make_chat_activity(
    kind: str, value: object = "", duration_ms: object = None
) -> dict[str, Any] | None:
    """Build a bounded temporary Chat/Play activity record."""
    if kind == "typing":
        activity_type, text = "watching", "Discord Chat"
    elif kind == "message":
        activity_type, text = "playing", "Discord Chat"
    elif kind == "music_request":
        text = _clean_text(value)
        if not text:
            return None
        if re.match(r"^https?://", text, re.IGNORECASE):
            text = "YouTube Playlist" if re.search(r"[?&]list=", text, re.IGNORECASE) else "YouTube Music"
        activity_type = "listening"
        text = _truncate_activity(text)
    else:
        return None

    requested_duration = None
    if duration_ms is not None:
        try:
            requested_duration = float(duration_ms)
        except (TypeError, ValueError, OverflowError):
            requested_duration = None

    if requested_duration is None or not math.isfinite(requested_duration):
        resolved_duration = CHAT_ACTIVITY_DURATION_MS[kind]
    else:
        resolved_duration = int(math.floor(max(50, min(60_000, requested_duration))))

    return {
        "kind": kind,
        "type": activity_type,
        "text": text,
        "duration_ms": resolved_duration,
    }


def effective_activity(
    config: object,
    music_snapshot: object = None,
    chat_activity: object = None,
    rotation_index: int = 0,
) -> dict[str, str]:
    """Resolve the activity using the current Kirin Bots priority order."""
    normalized = normalize_config(config)
    if normalized["mode"] != "auto":
        manual = normalized["manual"]
        return {**manual, "source": "manual", "state": "manual"}

    music: Mapping[str, Any] = music_snapshot if isinstance(music_snapshot, Mapping) else {}
    runtime_state = str(music.get("state") or "idle").lower()
    runtime_title = _clean_text(music.get("title"))
    chat: Mapping[str, Any] = chat_activity if isinstance(chat_activity, Mapping) else {}
    chat_kind = chat.get("kind")

    if runtime_state == "reconnecting":
        return {"type": "watching", "text": "Voice Connection", "source": "runtime", "state": runtime_state}
    if chat_kind == "music_request":
        return {
            "type": str(chat.get("type") or "listening"),
            "text": _truncate_activity(_clean_text(chat.get("text"))),
            "source": "chat",
            "state": "music_request",
        }
    if runtime_state == "playing":
        return {
            "type": "listening",
            "text": _truncate_activity(runtime_title or "Music"),
            "source": "runtime",
            "state": runtime_state,
        }
    if runtime_state == "paused":
        return {"type": "playing", "text": "Music • Paused", "source": "runtime", "state": runtime_state}
    if runtime_state == "buffering":
        return {"type": "playing", "text": "Music • Loading", "source": "runtime", "state": runtime_state}
    if chat:
        return {
            "type": str(chat.get("type") or "playing"),
            "text": _truncate_activity(_clean_text(chat.get("text"))),
            "source": "chat",
            "state": str(chat_kind or "chat"),
        }

    idle = AUTO_ACTIVITIES[rotation_index % len(AUTO_ACTIVITIES)]
    return {**idle, "source": "auto", "state": "idle"}
