"""Generic public RSS/Atom provider."""
from __future__ import annotations
from typing import Any
from ..shared.urls import validated_public_url
from ..shared.rss import read


async def resolve(value: object, client: Any = None) -> dict[str, str]:
    url = await validated_public_url(value)
    return {"type": "rss", "source": url, "url": url, "feedUrl": url}


async def fetch(feed: dict[str, Any], client: Any = None) -> list[dict[str, Any]]:
    return await read(feed.get("feedUrl") or feed.get("url") or feed.get("source"))
