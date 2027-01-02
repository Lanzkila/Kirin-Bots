"""Twitch LIVE provider using the existing Helix client."""
from __future__ import annotations

import re
from typing import Any
from services.social_sources import parse_social_link


async def resolve(value: object, client: Any = None) -> dict[str, str]:
    raw = str(value or "").strip()
    if "://" in raw:
        parsed = parse_social_link(raw)
        if parsed.get("type") != "twitch":
            raise ValueError("Untuk source Twitch, masukkan URL channel Twitch.")
        return parsed
    login = raw.lstrip("@").lower()
    if not re.fullmatch(r"[a-z0-9_]{4,25}", login):
        raise ValueError("Twitch source mesti berupa URL channel atau username yang sah.")
    return {"type": "twitch", "source": login, "url": f"https://www.twitch.tv/{login}"}


async def fetch(feed: dict[str, Any], client: Any = None) -> list[dict[str, Any]]:
    if client is None:
        raise RuntimeError("Adapter Twitch belum tersedia.")
    return await client.twitch_live(str(feed.get("source") or ""))
