"""Strict provider URL parsing helpers."""
from __future__ import annotations

import asyncio
import re
from urllib.parse import urlsplit

from services.notification_feed import normalize_public_feed_url


def public_url(value: object) -> str:
    return normalize_public_feed_url(str(value or "").strip())


async def validated_public_url(value: object) -> str:
    return await asyncio.to_thread(public_url, value)


async def host_path(value: object) -> tuple[str, str, str]:
    safe = await validated_public_url(value)
    parts = urlsplit(safe)
    return parts.hostname or "", parts.path or "/", parts.scheme


def decode_path(value: str) -> list[str]:
    from urllib.parse import unquote
    try:
        return [unquote(part) for part in value.split("/") if part]
    except Exception as error:
        raise ValueError("URL mengandungi path yang tidak sah.") from error


def valid_segment(value: str, pattern: str, message: str) -> str:
    if not re.fullmatch(pattern, value):
        raise ValueError(message)
    return value
