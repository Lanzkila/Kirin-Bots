"""GitHub repository release Atom provider."""
from __future__ import annotations

import re
from typing import Any
from services.social_sources import parse_social_link


async def resolve(value: object, client: Any = None) -> dict[str, str]:
    raw = str(value or "").strip()
    if "://" in raw:
        parsed = parse_social_link(raw)
        if parsed.get("type") != "github":
            raise ValueError("Untuk source GitHub, masukkan URL repository.")
        return parsed
    parts = raw.split("/")
    if len(parts) != 2 or any(not re.fullmatch(r"[A-Za-z0-9_.-]{1,100}", part) for part in parts):
        raise ValueError("GitHub source mesti berupa URL repository atau owner/repository.")
    slug = "/".join(parts)
    return {"type": "github", "source": slug, "url": f"https://github.com/{slug}"}


async def fetch(feed: dict[str, Any], client: Any = None) -> list[dict[str, Any]]:
    if client is None:
        raise RuntimeError("Adapter GitHub belum tersedia.")
    return await client.github_items(str(feed.get("source") or ""))
