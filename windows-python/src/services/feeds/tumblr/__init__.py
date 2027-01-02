"""Tumblr public blog RSS provider."""
from __future__ import annotations
from typing import Any
from urllib.parse import urlsplit
from ..shared.urls import validated_public_url, decode_path
from ..shared.rss import read


async def resolve(value: object, client: Any = None) -> dict[str, str]:
    safe = await validated_public_url(value)
    parts = urlsplit(safe)
    host = (parts.hostname or "").lower()
    segments = decode_path(parts.path)
    blog_host = host.endswith(".tumblr.com") and host != "www.tumblr.com"
    if not (blog_host or host in {"tumblr.com", "www.tumblr.com"}):
        raise ValueError("URL Tumblr mesti berupa blog awam seperti https://nama.tumblr.com.")
    if not segments:
        feed_path = "/rss"
    elif segments == ["rss"] or (len(segments) >= 2 and segments[-1] == "rss"):
        feed_path = parts.path
    elif blog_host and len(segments) >= 2 and segments[0] == "tagged":
        feed_path = parts.path.rstrip("/") + "/rss"
    else:
        raise ValueError("URL Tumblr mesti berupa blog atau feed RSS awam.")
    feed_url = f"{parts.scheme}://{parts.netloc}{feed_path}"
    return {"type": "tumblr", "source": f"{parts.scheme}://{parts.netloc}", "url": feed_url, "feedUrl": feed_url}


async def fetch(feed: dict[str, Any], client: Any = None) -> list[dict[str, Any]]:
    return await read(feed.get("feedUrl") or str(feed.get("source") or "").rstrip("/") + "/rss")
