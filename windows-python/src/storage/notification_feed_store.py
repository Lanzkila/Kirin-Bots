"""Persistent notification history feed for Social and Telegram deliveries."""
from __future__ import annotations

import hashlib
import ipaddress
import re
import time
from collections.abc import Mapping
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from .json_store import JsonStore

MAX_ENTRIES = 120
MAX_TEXT = 1600
PLATFORM_HOSTS = {
    "youtube": {"youtube.com", "www.youtube.com", "m.youtube.com", "youtu.be"},
    "twitch": {"twitch.tv", "www.twitch.tv", "m.twitch.tv"},
    "github": {"github.com", "www.github.com"},
    "telegram": {"t.me", "www.t.me", "telegram.me", "www.telegram.me"},
    "tiktok": {"tiktok.com", "www.tiktok.com", "m.tiktok.com"},
    "instagram": {"instagram.com", "www.instagram.com"},
    "bluesky": {"bsky.app"},
    "mastodon": set(),
    "medium": set(),
    "tumblr": set(),
    "substack": set(),
    "rss": set(),
}
DYNAMIC_LINK_PLATFORMS = {"mastodon", "medium", "tumblr", "substack", "rss"}
DYNAMIC_IMAGE_PLATFORMS = {"tiktok", "instagram", "bluesky", "mastodon", "medium", "tumblr", "substack", "rss"}
IMAGE_HOSTS = {
    "i.ytimg.com",
    "static-cdn.jtvnw.net",
    "avatars.githubusercontent.com",
    "user-images.githubusercontent.com",
    "cdn.bsky.app",
    "miro.medium.com",
    "media.tumblr.com",
}


def _clean(value: object, maximum: int) -> str:
    text = re.sub(r"<[^>]*>", " ", str(value or ""))
    text = re.sub(r"[\x00-\x1f\x7f]", " ", text)
    return " ".join(text.split())[:maximum]


def _safe_url(
    value: object,
    hosts: set[str],
    *,
    allow_any_public_host: bool = False,
    allow_tiktok_cdn: bool = False,
) -> str | None:
    if not isinstance(value, str) or len(value) > 2048:
        return None
    try:
        parsed = urlsplit(value.strip())
        if parsed.scheme.lower() != "https" or not parsed.hostname:
            return None
        if parsed.username or parsed.password or parsed.port is not None:
            return None
        hostname = parsed.hostname.lower().rstrip(".")
        if hostname == "localhost" or hostname.endswith((".localhost", ".local", ".localdomain", ".internal", ".lan", ".home", ".test")):
            return None
        try:
            address = ipaddress.ip_address(hostname)
        except ValueError:
            address = None
        if address is not None and not address.is_global:
            return None
        tiktok_cdn = allow_tiktok_cdn and (hostname == "tiktokcdn.com" or hostname.endswith(".tiktokcdn.com"))
        if not (hostname in hosts or tiktok_cdn or allow_any_public_host):
            return None
        return value.strip()
    except ValueError:
        return None



def _timestamp(value: object, now: int) -> int:
    if isinstance(value, bool):
        return now
    try:
        number = int(value) if value is not None else now
    except (TypeError, ValueError, OverflowError):
        return now
    return now if number <= 0 else min(number, now + 300_000)


class NotificationFeedStore:
    """Process-safe 120-row history store retaining notification-feed.json schema."""

    def __init__(self, path: Path | str) -> None:
        self._store: JsonStore[dict[str, Any]] = JsonStore(
            path,
            lambda: {"version": 1, "notifications": []},
            validator=self._validate,
            max_bytes=16 * 1024 * 1024,
        )

    @staticmethod
    def _validate(value: object) -> dict[str, Any]:
        if not isinstance(value, Mapping):
            raise ValueError("Notification feed mesti berupa objek JSON.")
        entries = value.get("notifications", [])
        if not isinstance(entries, list):
            raise ValueError("notifications mesti berupa senarai.")
        return {
            "version": 1,
            "notifications": [dict(item) for item in entries[:MAX_ENTRIES] if isinstance(item, Mapping)],
        }

    def record(self, entry: Mapping[str, Any], *, now: int | None = None) -> dict[str, Any]:
        if not isinstance(entry, Mapping):
            raise TypeError("entry notifikasi mesti berupa mapping.")
        platform = str(entry.get("platform") or "").lower()
        if platform not in PLATFORM_HOSTS:
            raise ValueError("Platform notifikasi tidak disokong.")
        title = _clean(entry.get("title"), 180)
        if not title:
            raise ValueError("Tajuk notifikasi tidak boleh kosong.")
        current = int(time.time() * 1000) if now is None else int(now)
        source = _clean(entry.get("source"), 180)
        key = _clean(entry.get("key"), 240)
        dynamic_links = platform in DYNAMIC_LINK_PLATFORMS
        dynamic_images = platform in DYNAMIC_IMAGE_PLATFORMS
        url = _safe_url(entry.get("url"), PLATFORM_HOSTS[platform], allow_any_public_host=dynamic_links)
        image = _safe_url(
            entry.get("imageUrl"),
            IMAGE_HOSTS,
            allow_any_public_host=dynamic_images,
            allow_tiktok_cdn=platform == "tiktok",
        )
        published = _timestamp(entry.get("publishedAt"), current)
        identity = "|".join((platform, source, key or url or title, str(published if not key else "")))
        identifier = hashlib.sha256(identity.encode("utf-8")).hexdigest()[:32]
        item = {
            "id": identifier,
            "platform": platform,
            "title": title,
            "body": _clean(entry.get("body"), MAX_TEXT),
            "source": source,
            "url": url,
            "imageUrl": image,
            "publishedAt": published,
            "recordedAt": current,
            "guildId": _clean(entry.get("guildId"), 24),
            "channelId": _clean(entry.get("channelId"), 24),
            "status": "queued" if entry.get("status") == "queued" else "sent",
        }

        def mutate(root: dict[str, Any]) -> dict[str, Any]:
            notifications = root["notifications"]
            old = next((row for row in notifications if row.get("id") == identifier), None)
            if old and old.get("status") == "sent":
                item["status"] = "sent"
            notifications[:] = [row for row in notifications if row.get("id") != identifier]
            notifications.append(item)
            notifications.sort(
                key=lambda row: int(row.get("recordedAt") or row.get("publishedAt") or 0),
                reverse=True,
            )
            del notifications[MAX_ENTRIES:]
            return root

        self._store.update(mutate)
        return dict(item)

    def list(self, limit: int = MAX_ENTRIES) -> list[dict[str, Any]]:
        count = max(1, min(MAX_ENTRIES, int(limit)))
        state = self._store.load()
        return [
            dict(item)
            for item in sorted(
                state["notifications"],
                key=lambda row: int(row.get("recordedAt") or row.get("publishedAt") or 0),
                reverse=True,
            )[:count]
        ]
