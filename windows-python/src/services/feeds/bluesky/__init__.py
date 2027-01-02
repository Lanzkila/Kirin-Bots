"""Bluesky public profile RSS provider."""
from __future__ import annotations
import re
from typing import Any
from urllib.parse import quote
from ..shared.urls import host_path, decode_path
from ..shared.rss import read


async def resolve(value: object, client: Any = None) -> dict[str, str]:
    host, path, _ = await host_path(value)
    parts = decode_path(path)
    if host != "bsky.app" or len(parts) not in {2, 3} or parts[0] != "profile" or (len(parts) == 3 and parts[2] != "rss"):
        raise ValueError("URL Bluesky mesti berupa profil bsky.app/profile/handle.")
    handle = parts[1].lower()
    if not re.fullmatch(r"[a-z0-9.-]{1,253}", handle):
        raise ValueError("Handle Bluesky tidak sah.")
    feed_url = f"https://bsky.app/profile/{quote(handle, safe='.')}/rss"
    return {"type": "bluesky", "source": handle, "url": feed_url, "feedUrl": feed_url}


async def fetch(feed: dict[str, Any], client: Any = None) -> list[dict[str, Any]]:
    handle = str(feed.get("source") or "")
    url = feed.get("feedUrl") or f"https://bsky.app/profile/{quote(handle, safe='.')}/rss"
    return await read(url, author=handle)
