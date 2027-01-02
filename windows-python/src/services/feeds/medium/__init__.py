"""Medium public profile/publication/tag RSS provider."""
from __future__ import annotations
from typing import Any
from urllib.parse import quote, urlsplit
from ..shared.urls import validated_public_url, decode_path
from ..shared.rss import read


async def resolve(value: object, client: Any = None) -> dict[str, str]:
    safe = await validated_public_url(value)
    parts = urlsplit(safe)
    host = (parts.hostname or "").lower()
    path = parts.path.rstrip("/")
    segments = decode_path(path)
    if host not in {"medium.com", "www.medium.com"} and not host.endswith(".medium.com"):
        raise ValueError("Untuk source Medium, masukkan URL profil atau publication Medium.")
    if path.startswith("/feed"):
        feed_path = path
    elif host.endswith(".medium.com") and host not in {"medium.com", "www.medium.com"}:
        feed_path = "/feed" + (path if path else "")
    elif segments and segments[0] == "tag" and len(segments) > 1:
        feed_path = "/feed/tag/" + quote(segments[1], safe="")
    elif segments and segments[0].startswith("@"):
        feed_path = "/feed/" + quote(segments[0], safe="@")
    elif segments and segments[0] not in {"p", "tag"}:
        feed_path = "/feed/" + quote(segments[0], safe="")
    else:
        raise ValueError("URL Medium mesti berupa profil, publication, tag atau feed.")
    feed_url = f"{parts.scheme}://{parts.netloc}{feed_path}"
    return {"type": "medium", "source": f"{parts.scheme}://{parts.netloc}{path}", "url": feed_url, "feedUrl": feed_url}


async def fetch(feed: dict[str, Any], client: Any = None) -> list[dict[str, Any]]:
    return await read(feed.get("feedUrl") or feed.get("url") or feed.get("source"))
