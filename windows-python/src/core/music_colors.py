"""Pure music-player and queue color rules ported from music-colors.js."""
from __future__ import annotations

import math
import re
from collections.abc import Mapping
from typing import Any

DEFAULT_PLAYER_COLOR = "#5865F2"
CANCELLED_QUEUE_COLOR = 0xED4245

# Keep the original six RGB colors first; the remaining eight extend the palette.
RGB_COLORS: tuple[int, ...] = (
    0xFF5C8A,
    0xFFB347,
    0xF5E663,
    0x59D98E,
    0x45C8FF,
    0xB16CFF,
    0xFF6B6B,
    0xFF8A65,
    0xA3E635,
    0x2DD4BF,
    0x3B82F6,
    0x6366F1,
    0x8B5CF6,
    0xE879F9,
)
_HEX_COLOR = re.compile(r"^#?([0-9a-f]{6})$", re.IGNORECASE)


def normalize_hex_color(value: object) -> str:
    """Normalize a six-digit HEX skin, or use the default player color."""
    raw = str(value or "").strip()
    if not raw or raw.casefold() == "default":
        return DEFAULT_PLAYER_COLOR
    match = _HEX_COLOR.fullmatch(raw)
    if not match:
        raise ValueError(
            "Gunakan HEX 6 digit, contoh #7C5CFF, atau rgb / default untuk warna RGB."
        )
    return f"#{match.group(1).upper()}"


def normalized_accent_index(index: object = 0) -> int:
    """Convert any finite numeric index to a safe, wrapped palette index."""
    try:
        number = float(index if index is not None else 0)
    except (TypeError, ValueError, OverflowError):
        number = 0.0
    if not math.isfinite(number):
        number = 0.0
    integer = math.trunc(number)
    return integer % len(RGB_COLORS)


def resolve_player_color(
    settings: Mapping[str, Any] | None = None, accent_index: object = 0
) -> int:
    """Return the effective player color as an integer RGB value."""
    values = settings if isinstance(settings, Mapping) else {}
    if values.get("playerColorMode") == "rgb":
        return RGB_COLORS[normalized_accent_index(accent_index)]
    color = normalize_hex_color(values.get("playerColor") or DEFAULT_PLAYER_COLOR)
    return int(color[1:], 16)


def resolve_queue_color(
    settings: Mapping[str, Any] | None = None,
    accent_index: object = 0,
    cancelled: bool = False,
) -> int:
    """Use the dedicated error red for cancelled requests, otherwise player skin."""
    if cancelled:
        return CANCELLED_QUEUE_COLOR
    return resolve_player_color(settings, accent_index)
