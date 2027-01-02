"""YouTube channel Atom provider."""
from __future__ import annotations

import re
from typing import Any

from services.social_sources import parse_social_link


async def resolve(value: object, client: Any = None) -> dict[str, str]:
    raw = str(value or "").strip()
    if raw.startswith("UC") and len(raw) == 24:
        if not re.fullmatch(r"UC[A-Za-z0-9_-]{22}", raw):
            raise ValueError("YouTube Channel ID tidak sah.")
        return {"type": "youtube", "source": raw, "url": f"https://www.youtube.com/channel/{raw}"}
    parsed = parse_social_link(raw)
    if parsed.get("type") != "youtube":
        raise ValueError("Untuk source YouTube, masukkan URL channel YouTube.")
    if client is None:
        raise ValueError("Adapter YouTube belum tersedia.")
    resolved = await client.resolve_youtube(parsed["url"])
    return {**resolved, "url": resolved.get("url") or parsed["url"]}


async def fetch(feed: dict[str, Any], client: Any = None) -> list[dict[str, Any]]:
    if client is None:
        raise RuntimeError("Adapter YouTube belum tersedia.")
    return await client.youtube_items(str(feed.get("source") or ""))
