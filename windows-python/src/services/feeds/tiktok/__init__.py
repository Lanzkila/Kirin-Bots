"""Public TikTok profile video and LIVE status feeds via RSSHub."""
from __future__ import annotations

import asyncio
import re
from typing import Any
from urllib.parse import quote, urlsplit

from ..shared.urls import validated_public_url
from ..shared.rss import read


def normalize_username(value: object) -> str:
    name = str(value or "").strip().lstrip("@")
    if not re.fullmatch(r"[A-Za-z0-9._]{2,24}", name):
        raise ValueError("Nama pengguna TikTok tidak sah. Gunakan profil awam https://www.tiktok.com/@nama.")
    return name


async def resolve(value: object, client: Any = None) -> dict[str, str]:
    safe = await validated_public_url(value)
    parts = urlsplit(safe)
    segments = [part for part in parts.path.split("/") if part]
    if (parts.hostname or "").lower() not in {"tiktok.com", "www.tiktok.com", "m.tiktok.com"} or len(segments) != 1 or not segments[0].startswith("@"):
        raise ValueError("Masukkan URL profil TikTok awam, bukan URL video.")
    username = normalize_username(segments[0])
    profile = f"https://www.tiktok.com/@{username}"
    return {
        "type": "tiktok", "source": username, "url": profile,
        "videoFeedUrl": f"https://rsshub.app/tiktok/user/@{quote(username)}",
        "liveFeedUrl": f"https://rsshub.app/tiktok/live/@{quote(username)}",
    }


def live_status(item: dict[str, Any]) -> str:
    key = str(item.get("key") or item.get("id") or "")
    status = re.search(r":(\d+)$", key)
    if status and status.group(1) == "2":
        return "live"
    if status and status.group(1) == "4":
        return "offline"
    title = str(item.get("title") or "").lower()
    if "going live now" in title or "is live" in title:
        return "live"
    if "not live currently" in title or "is not live" in title:
        return "offline"
    return "unknown"


async def fetch(feed: dict[str, Any], client: Any = None) -> dict[str, Any]:
    name = normalize_username(feed.get("source"))
    video_url = feed.get("videoFeedUrl") or f"https://rsshub.app/tiktok/user/@{quote(name)}"
    live_url = feed.get("liveFeedUrl") or f"https://rsshub.app/tiktok/live/@{quote(name)}"
    results = await asyncio.gather(read(video_url, author="@" + name), read(live_url, author="@" + name), return_exceptions=True)
    videos = results[0] if isinstance(results[0], list) else []
    live_items = results[1] if isinstance(results[1], list) else []
    errors = []
    if isinstance(results[0], BaseException):
        errors.append("Video: " + str(results[0]))
    if isinstance(results[1], BaseException):
        errors.append("LIVE: " + str(results[1]))
    if errors and not videos and not live_items:
        raise RuntimeError(" | ".join(errors))
    live = None
    if live_items:
        candidate = dict(live_items[0])
        state = live_status(candidate)
        if state == "unknown":
            errors.append("Status TikTok LIVE tidak dikenali daripada feed RSSHub.")
        else:
            link = str(candidate.get("link") or f"https://www.tiktok.com/@{name}/live")
            parsed = urlsplit(link)
            if parsed.scheme != "https" or parsed.hostname not in {"tiktok.com", "www.tiktok.com", "m.tiktok.com"}:
                errors.append("Pautan TikTok LIVE daripada feed tidak sah.")
            else:
                candidate["kind"] = "live"
                candidate["liveStatus"] = state
                candidate["link"] = link
                candidate["key"] = str(candidate.get("key") or state)
                live = candidate
    safe_videos = []
    for item in videos:
        link = str(item.get("link") or "")
        parsed = urlsplit(link)
        if parsed.scheme == "https" and parsed.hostname in {"tiktok.com", "www.tiktok.com", "m.tiktok.com"} and re.search(r"/@[^/]+/video/\d+", parsed.path):
            item["kind"] = "video"
            image_host = (urlsplit(str(item.get("image") or "")).hostname or "").lower()
            if item.get("image") and not (image_host == "tiktokcdn.com" or image_host.endswith(".tiktokcdn.com")):
                item["image"] = None
            safe_videos.append(item)
    safe_videos.sort(key=lambda item: int(item.get("date") or 0), reverse=True)
    return {"videos": safe_videos[:100], "live": live, "errors": errors}
