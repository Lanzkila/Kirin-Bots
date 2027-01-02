"""Shared feed checkpoints, normalization and legacy migrations."""
from __future__ import annotations

import copy
import ipaddress
import re
import time
from collections.abc import Mapping
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Any
from urllib.parse import urlsplit, urlunsplit

from services.feeds import PROVIDERS, resolve_source
from services.notification_feed import normalize_public_feed_url

POLL_SECONDS = 300.0
CATCHUP_MS = 7 * 24 * 60 * 60 * 1000
LEGACY_CHECKPOINT_MS = CATCHUP_MS
MAX_FEEDS = 50
FEED_TYPES = frozenset(PROVIDERS)
TIKTOK_DELAY_SECONDS = 0.35


def _short(value: object, limit: int = 180) -> str:
    text = " ".join(str(value or "").replace("@", "@\u200b").split())
    return text if len(text) <= limit else text[: max(0, limit - 1)].rstrip() + "…"


def _timestamp(value: object) -> int | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        number = int(value)
        if number > 0:
            return number
    except (TypeError, ValueError, OverflowError):
        pass
    if isinstance(value, str):
        try:
            parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=timezone.utc)
            return int(parsed.timestamp() * 1000)
        except (TypeError, ValueError, OverflowError):
            try:
                return int(parsedate_to_datetime(value).timestamp() * 1000)
            except (TypeError, ValueError, OverflowError):
                return None
    return None


def _safe_https(value: object) -> str | None:
    from urllib.parse import urlsplit, urlunsplit

    if not isinstance(value, str) or not value.strip() or len(value) > 2048:
        return None
    try:
        parts = urlsplit(value.strip())
        host = (parts.hostname or "").lower().rstrip(".")
        if parts.scheme.lower() != "https" or not host or parts.username or parts.password or parts.port is not None:
            return None
        if host == "localhost" or host.endswith((".localhost", ".local", ".internal", ".test", ".lan", ".home")):
            return None
        try:
            address = ipaddress.ip_address(host)
        except ValueError:
            address = None
        if address is not None and not address.is_global:
            return None
        return urlunsplit(("https", parts.netloc, parts.path or "/", parts.query, ""))
    except ValueError:
        return None


def normalize_notify_source(feed_type: object, source: object) -> dict[str, str]:
    """Synchronous validation kept for callers that validate simple identifiers."""
    kind, value = str(feed_type or "").strip().lower(), str(source or "").strip()
    if kind not in FEED_TYPES or not value or len(value) > 2048:
        raise ValueError("Jenis source atau URL tidak sah.")
    if kind == "youtube":
        if re.fullmatch(r"UC[A-Za-z0-9_-]{22}", value):
            return {"type": kind, "source": value, "url": f"https://www.youtube.com/channel/{value}"}
        if "://" not in value:
            raise ValueError("YouTube source mesti berupa URL channel atau Channel ID bermula dengan UC.")
    elif kind == "twitch":
        if "://" not in value:
            value = value.lstrip("@").lower()
            if not re.fullmatch(r"[a-z0-9_]{4,25}", value):
                raise ValueError("Twitch source mesti berupa URL channel atau username yang sah.")
            return {"type": kind, "source": value, "url": f"https://www.twitch.tv/{value}"}
    elif kind == "github" and "://" not in value:
        parts = value.split("/")
        if len(parts) != 2 or not all(re.fullmatch(r"[A-Za-z0-9_.-]{1,100}", part) for part in parts):
            raise ValueError("GitHub source mesti menggunakan format owner/repository.")
        return {"type": kind, "source": value, "url": f"https://github.com/{value}"}
    elif kind == "rss":
        value = normalize_public_feed_url(value)
        return {"type": kind, "source": value, "url": value, "feedUrl": value}
    return {"type": kind, "source": value, "url": value}


async def resolve_notify_source(feed_type: object, value: object, social_client: Any = None) -> dict[str, Any]:
    return await resolve_source(feed_type, value, social_client)


def unseen_feed_items(
    feed: Mapping[str, Any],
    items: list[Mapping[str, Any]],
    *,
    now_ms: int,
    catchup_ms: int = CATCHUP_MS,
    checkpoint_ms: int = LEGACY_CHECKPOINT_MS,
) -> list[dict[str, Any]]:
    if not items:
        return []
    last_key = str(feed.get("lastKey") or "")
    position = next((i for i, item in enumerate(items) if str(item.get("key") or "") == last_key), -1)
    if position >= 0:
        candidates = items[:position]
    elif feed.get("lastSeenAt"):
        try:
            last_seen = int(feed["lastSeenAt"])
        except (TypeError, ValueError, OverflowError):
            last_seen = 0
        candidates = [item for item in items if isinstance(item.get("date"), int) and item["date"] > last_seen]
    else:
        candidates = []
    cutoff = now_ms - max(0, int(catchup_ms))
    try:
        checked_recently = bool(feed.get("lastCheckedAt") and int(feed["lastCheckedAt"]) >= now_ms - checkpoint_ms)
    except (TypeError, ValueError, OverflowError):
        checked_recently = False
    fresh = []
    for item in candidates:
        date = item.get("date")
        if isinstance(date, int) and cutoff <= date <= now_ms + 300_000:
            fresh.append(dict(item))
        elif date is None and position >= 0 and checked_recently:
            fresh.append(dict(item))
    return list(reversed(fresh))


def migrate_legacy_social(guild_state: dict[str, Any], *, now_ms: int | None = None) -> bool:
    """Merge the previous guild.social subscriptions into guild.feeds exactly once."""
    if guild_state.get("socialMigratedAt"):
        return False
    current = int(now_ms or time.time() * 1000)
    feeds = guild_state.get("feeds")
    if not isinstance(feeds, list):
        feeds = []
        guild_state["feeds"] = feeds
    legacy = guild_state.get("social")
    legacy = legacy if isinstance(legacy, list) else []
    checkpoint_fields = (
        "lastKey", "lastSeenAt", "lastCheckedAt", "lastVideoKey",
        "lastVideoSeenAt", "lastLiveStatus", "lastLiveKey", "lastError", "roleId",
    )
    for raw in legacy:
        if not isinstance(raw, Mapping):
            continue
        kind = str(raw.get("type") or "").lower()
        if kind not in FEED_TYPES or not raw.get("source") or not raw.get("channelId"):
            continue
        identity = str(raw.get("source") or "").casefold()
        channel_id = str(raw.get("channelId") or "")
        existing = next((
            item for item in feeds
            if isinstance(item, dict)
            and str(item.get("type") or "").lower() == kind
            and str(item.get("source") or "").casefold() == identity
            and str(item.get("channelId") or "") == channel_id
        ), None)
        if existing is not None:
            for field in checkpoint_fields:
                if existing.get(field) is None and raw.get(field) is not None:
                    existing[field] = copy.deepcopy(raw[field])
            for field in ("url", "feedUrl", "videoFeedUrl", "liveFeedUrl"):
                if not existing.get(field) and raw.get(field):
                    existing[field] = raw[field]
            continue
        migrated = copy.deepcopy(dict(raw))
        migrated.setdefault("createdAt", raw.get("lastCheckedAt") or current)
        migrated.setdefault("lastCheckedAt", raw.get("lastSeenAt") or current)
        if kind == "tiktok":
            migrated.setdefault("lastVideoKey", None)
            migrated.setdefault("lastVideoSeenAt", migrated.get("lastSeenAt") or current)
            migrated.setdefault("lastLiveStatus", None)
            migrated.setdefault("lastLiveKey", None)
        feeds.append(migrated)
    guild_state["socialMigratedAt"] = current
    # Keep the legacy snapshot for rollback/inspection. It is no longer registered or polled.
    return True


def migrate_feed_state(guild_state: Mapping[str, Any], index: int, feed: dict[str, Any]) -> bool:
    changed = False
    seen = guild_state.get("seen")
    seen = seen if isinstance(seen, Mapping) else {}
    if "lastKey" not in feed:
        prefix = f"{index}:"
        checkpoints = []
        for key, timestamp in seen.items():
            if str(key).startswith(prefix):
                try:
                    checkpoints.append((str(key), int(timestamp or 0)))
                except (TypeError, ValueError, OverflowError):
                    continue
        latest = max(checkpoints, key=lambda row: row[1], default=None)
        feed["lastKey"] = (
            ("legacy-live" if feed.get("type") == "twitch" else latest[0][len(prefix):])
            if latest else None
        )
        if latest and not feed.get("lastSeenAt"):
            feed["lastSeenAt"] = latest[1] or None
        changed = True
    if "lastSeenAt" not in feed:
        feed["lastSeenAt"] = feed.get("createdAt") or None
        changed = True
    if "lastCheckedAt" not in feed:
        feed["lastCheckedAt"] = feed.get("lastSeenAt") or feed.get("createdAt") or None
        changed = True
    return changed
