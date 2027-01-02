"""Bounded public RSS/Atom access shared by feed providers."""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from services.notification_feed import fetch_rss_items, normalize_public_feed_url


async def read(url: object, *, author: str = "") -> list[dict[str, Any]]:
    safe_url = normalize_public_feed_url(str(url or ""))
    items = await fetch_rss_items(safe_url)
    result: list[dict[str, Any]] = []
    for raw in items:
        if not isinstance(raw, Mapping):
            continue
        item = dict(raw)
        item["author"] = str(item.get("author") or author or "").strip()
        item["title"] = str(item.get("title") or item.get("description") or "Kemas kini baru").strip()
        item["link"] = str(item.get("link") or "").strip()
        result.append(item)
    result.sort(key=lambda item: int(item.get("date") or 0), reverse=True)
    return result[:100]
