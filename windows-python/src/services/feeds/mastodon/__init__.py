"""Mastodon public profile RSS provider; instance domains are user-selected."""
from __future__ import annotations
from typing import Any
from urllib.parse import quote, urlsplit
from ..shared.urls import validated_public_url, decode_path
from ..shared.rss import read


async def resolve(value: object, client: Any = None) -> dict[str, str]:
    safe = await validated_public_url(value)
    parts = urlsplit(safe)
    paths = decode_path(parts.path)
    name = ""
    if len(paths) == 1 and paths[0].startswith("@"):
        name = paths[0][1:]
    elif len(paths) == 2 and paths[0] == "users":
        name = paths[1].removesuffix(".rss")
    if not name or len(name) > 64:
        raise ValueError("URL Mastodon mesti berupa profil awam /@nama pada instance.")
    feed_url = f"{parts.scheme}://{parts.netloc}/users/{quote(name, safe='')}.rss"
    profile_url = f"{parts.scheme}://{parts.netloc}/@{quote(name, safe='')}"
    return {"type": "mastodon", "source": profile_url, "url": profile_url, "feedUrl": feed_url}


async def fetch(feed: dict[str, Any], client: Any = None) -> list[dict[str, Any]]:
    source = str(feed.get("source") or feed.get("url") or "")
    parsed = urlsplit(await validated_public_url(source))
    handle = parsed.path.rsplit("@", 1)[-1].strip("/")
    url = feed.get("feedUrl") or f"{parsed.scheme}://{parsed.netloc}/users/{quote(handle)}.rss"
    return await read(url, author=source)
