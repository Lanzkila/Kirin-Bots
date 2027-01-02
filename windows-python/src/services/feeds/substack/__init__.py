"""Substack public publication RSS provider."""
from __future__ import annotations
from typing import Any
from urllib.parse import urlsplit
from ..shared.urls import validated_public_url
from ..shared.rss import read


async def resolve(value: object, client: Any = None) -> dict[str, str]:
    safe = await validated_public_url(value)
    parts = urlsplit(safe)
    host = (parts.hostname or "").lower()
    if not (host.endswith(".substack.com") or host in {"substack.com", "www.substack.com"}):
        raise ValueError("URL Substack mesti berupa publication awam.")
    feed_url = f"{parts.scheme}://{parts.netloc}/feed"
    return {"type": "substack", "source": f"{parts.scheme}://{parts.netloc}", "url": feed_url, "feedUrl": feed_url}


async def fetch(feed: dict[str, Any], client: Any = None) -> list[dict[str, Any]]:
    return await read(feed.get("feedUrl") or str(feed.get("source") or "").rstrip("/") + "/feed")
