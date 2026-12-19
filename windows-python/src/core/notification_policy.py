"""Timezone-aware quiet-hour policy shared by notification adapters."""
from __future__ import annotations

import re
from datetime import datetime, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

_TIME = re.compile(r"^(\d{1,2}):(\d{2})$")


def validate_time(value: object) -> str:
    match = _TIME.fullmatch(str(value or "").strip())
    if not match:
        raise ValueError("Format masa mesti HH:MM, contoh 23:00 atau 07:30.")
    hour, minute = int(match.group(1)), int(match.group(2))
    if not 0 <= hour <= 23 or not 0 <= minute <= 59:
        raise ValueError("Masa tidak sah. Gunakan 00:00 hingga 23:59.")
    return f"{hour:02d}:{minute:02d}"


def validate_timezone(value: object, default: str = "Asia/Kuala_Lumpur") -> str:
    zone = str(value or "").strip() or str(default or "Asia/Kuala_Lumpur")
    try:
        ZoneInfo(zone)
    except (ZoneInfoNotFoundError, ValueError, TypeError) as error:
        raise ValueError(
            "Timezone tidak sah. Guna nama IANA seperti Asia/Kuala_Lumpur atau Asia/Tokyo."
        ) from error
    return zone


def time_to_minutes(value: str) -> int:
    normalized = validate_time(value)
    hour, minute = normalized.split(":")
    return int(hour) * 60 + int(minute)


def minute_of_day_in_zone(
    time_zone: str,
    current: datetime | None = None,
) -> int:
    zone = ZoneInfo(validate_timezone(time_zone))
    instant = current or datetime.now(timezone.utc)
    if instant.tzinfo is None:
        instant = instant.replace(tzinfo=timezone.utc)
    local = instant.astimezone(zone)
    return local.hour * 60 + local.minute


def is_quiet_hours(
    enabled: object,
    start: str,
    end: str,
    time_zone: str,
    current: datetime | None = None,
) -> bool:
    if not bool(enabled):
        return False
    current_minute = minute_of_day_in_zone(time_zone, current)
    start_minute = time_to_minutes(start)
    end_minute = time_to_minutes(end)
    if start_minute == end_minute:
        return True
    if start_minute < end_minute:
        return start_minute <= current_minute < end_minute
    return current_minute >= start_minute or current_minute < end_minute


def human_duration(milliseconds: object) -> str:
    try:
        value = float(milliseconds)
    except (TypeError, ValueError, OverflowError):
        return "tidak diketahui"
    if value < 0 or not value < float("inf"):
        return "tidak diketahui"
    total_minutes = int(value // 60_000)
    if total_minutes < 1:
        return "<1 minit"
    days, remainder = divmod(total_minutes, 1440)
    hours, minutes = divmod(remainder, 60)
    parts = []
    if days:
        parts.append(f"{days}h")
    if hours:
        parts.append(f"{hours}j")
    if minutes:
        parts.append(f"{minutes}m")
    return " ".join(parts) or "<1 minit"
