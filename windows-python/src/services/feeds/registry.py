"""Registry and dispatch for the unified /notify provider family."""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from . import bluesky, github, instagram, mastodon, medium, rss, substack, tiktok, tumblr, twitch, youtube

PROVIDERS = {
    "youtube": youtube,
    "twitch": twitch,
    "github": github,
    "tiktok": tiktok,
    "instagram": instagram,
    "bluesky": bluesky,
    "mastodon": mastodon,
    "medium": medium,
    "tumblr": tumblr,
    "substack": substack,
    "rss": rss,
}
LABELS = {
    "youtube": "YouTube", "twitch": "Twitch", "github": "GitHub",
    "tiktok": "TikTok", "instagram": "Instagram", "bluesky": "Bluesky",
    "mastodon": "Mastodon", "medium": "Medium", "tumblr": "Tumblr",
    "substack": "Substack", "rss": "RSS/Atom",
}


async def resolve_source(kind: object, value: object, social_client: Any = None) -> dict[str, Any]:
    name = str(kind or "").strip().lower()
    provider = PROVIDERS.get(name)
    if provider is None:
        raise ValueError("Source tidak disokong. Pilih platform dalam /notify add.")
    result = await provider.resolve(value, social_client)
    if not isinstance(result, Mapping) or result.get("type") != name or not result.get("source"):
        raise ValueError("Provider memulangkan identiti sumber yang tidak sah.")
    return dict(result)


async def fetch_source(feed: Mapping[str, Any], social_client: Any = None) -> Any:
    kind = str(feed.get("type") or "").lower()
    provider = PROVIDERS.get(kind)
    if provider is None:
        raise ValueError("Jenis feed tidak disokong.")
    return await provider.fetch(feed, social_client)
