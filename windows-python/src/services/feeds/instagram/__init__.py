"""Best-effort Instagram public profile feeds via RSSHub scraper routes."""
from __future__ import annotations
import re
from typing import Any
from urllib.parse import quote
from ..shared.urls import host_path
from ..shared.rss import read

RESERVED = {"about", "accounts", "api", "developer", "direct", "explore", "legal", "p", "press", "reel", "reels", "stories", "web"}


async def resolve(value: object, client: Any = None) -> dict[str, str]:
    host, path, _ = await host_path(value)
    parts = [part for part in path.split("/") if part]
    if host not in {"instagram.com", "www.instagram.com"} or len(parts) != 1:
        raise ValueError("Instagram hanya menerima URL profil awam.")
    name = parts[0]
    if not re.fullmatch(r"[A-Za-z0-9._]{1,30}", name) or name.lower() in RESERVED:
        raise ValueError("Username Instagram tidak sah.")
    profile = f"https://www.instagram.com/{quote(name)}/"
    feed_url = f"https://rsshub.app/picnob/user/{quote(name.lower())}"
    return {"type": "instagram", "source": name.lower(), "url": profile, "feedUrl": feed_url}


async def fetch(feed: dict[str, Any], client: Any = None) -> list[dict[str, Any]]:
    name = str(feed.get("source") or "")
    candidates = [
        str(feed.get("feedUrl") or f"https://rsshub.app/picnob/user/{quote(name)}"),
        f"https://rsshub.app/picuki/profile/{quote(name)}",
    ]
    last_error: Exception | None = None
    for url in dict.fromkeys(candidates):
        try:
            items = await read(url, author="@" + name)
            if items:
                return items
            last_error = RuntimeError("Feed Instagram kosong.")
        except Exception as error:
            last_error = error
    raise RuntimeError(f"Instagram tidak dapat dibaca melalui feed awam: {last_error or 'tiada data'}")
