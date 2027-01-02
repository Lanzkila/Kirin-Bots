"""Unified /notify runtime for isolated public feed providers."""
from __future__ import annotations

import asyncio
import copy
import ipaddress
import logging
import re
import time
from collections.abc import Mapping
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Any

from runtime.commands import _is_manage_guild, _respond
from services.feeds import LABELS, PROVIDERS, fetch_source, resolve_source
from services.notification_feed import fetch_rss_items, normalize_public_feed_url
from storage.notification_feed_store import NotificationFeedStore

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
        if parts.scheme.lower() != "https" or not host or parts.username or parts.password or parts.port:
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


class LegacyNotifyRuntime:
    def __init__(
        self,
        store: Any,
        logger: logging.Logger,
        *,
        discord_module: Any,
        social_sources: Any = None,
        notification_runtime: Any = None,
        feed_store: NotificationFeedStore | None = None,
        rss_fetcher: Any = fetch_rss_items,
        poll_interval: float = POLL_SECONDS,
    ) -> None:
        self.store = store
        self.logger = logger
        self.discord = discord_module
        self.social_sources = social_sources
        self.notifications = notification_runtime
        self.feed_store = feed_store
        self.rss_fetcher = rss_fetcher
        self.poll_interval = max(60.0, min(float(poll_interval), 3600.0))
        self.client: Any = None
        self._task: asyncio.Task[None] | None = None
        self._lock = asyncio.Lock()
        self._closing = False

    async def _guild_state(self, guild_id: object) -> dict[str, Any]:
        value = await asyncio.to_thread(self.store.guild, guild_id)
        return value if isinstance(value, dict) else {}

    async def _save(
        self,
        guild_id: object,
        feeds: list[Mapping[str, Any]],
        *,
        social_migrated_at: object | None = None,
    ) -> None:
        patch: dict[str, Any] = {"feeds": copy.deepcopy([dict(item) for item in feeds])}
        if social_migrated_at is not None:
            patch["socialMigratedAt"] = int(social_migrated_at)
        await asyncio.to_thread(self.store.update_guild_fields, guild_id, patch)

    async def _items(self, feed: Mapping[str, Any]) -> Any:
        kind = str(feed.get("type") or "").lower()
        if kind == "rss":
            result = await self.rss_fetcher(str(feed.get("feedUrl") or feed.get("source") or ""))
        elif kind in {"youtube", "twitch", "github"} and self.social_sources is not None:
            result = await self.social_sources.get_items({"type": kind, "source": feed.get("source")})
        else:
            result = await fetch_source(feed, self.social_sources)
        if str(feed.get("type")) == "tiktok":
            return result
        if not isinstance(result, list):
            return []
        items: list[dict[str, Any]] = []
        for raw in result:
            if not isinstance(raw, Mapping):
                continue
            key = str(raw.get("key") or raw.get("id") or raw.get("link") or "").strip()
            if not key:
                continue
            items.append({
                **dict(raw),
                "key": key[:500],
                "title": _short(raw.get("title") or raw.get("description") or "Kemas kini baru", 320),
                "author": _short(raw.get("author") or feed.get("source") or LABELS.get(str(feed.get("type")), ""), 180),
                "description": _short(raw.get("description") or "", 1500),
                "link": _safe_https(raw.get("link")) or "",
                "image": _safe_https(raw.get("image")),
                "date": _timestamp(raw.get("date") or raw.get("dateIso")),
            })
        items.sort(key=lambda item: int(item.get("date") or 0), reverse=True)
        return items[:100]

    async def _channel(self, guild: Any, channel_id: str) -> Any:
        channel = None
        getter = getattr(guild, "get_channel", None)
        if callable(getter) and channel_id.isdigit():
            channel = getter(int(channel_id))
        if channel is None and self.client is not None:
            getter = getattr(self.client, "get_channel", None)
            if callable(getter) and channel_id.isdigit():
                channel = getter(int(channel_id))
        if channel is None and self.client is not None:
            fetcher = getattr(self.client, "fetch_channel", None)
            if callable(fetcher) and channel_id.isdigit():
                try:
                    channel = await fetcher(int(channel_id))
                except Exception:
                    return None
        if channel is None or not callable(getattr(channel, "send", None)):
            return None
        check = getattr(channel, "is_text_based", None)
        return channel if not callable(check) or check() else None

    def _embed(self, feed: Mapping[str, Any], item: Mapping[str, Any], *, test: bool = False) -> Any:
        kind = str(feed.get("type") or "").lower()
        label = LABELS.get(kind, kind.upper())
        title = _short(item.get("title") or "Kemas kini baru", 240)
        author = _short(item.get("author") or feed.get("source") or label, 180)
        description = _short(item.get("description") or "", 2800)
        link = _safe_https(item.get("link")) or _safe_https(feed.get("url"))
        palette = {
            "youtube": 0xFF0000, "twitch": 0x9146FF, "github": 0x24292F,
            "tiktok": 0x111111, "instagram": 0xE1306C, "bluesky": 0x1185FE,
            "mastodon": 0x6364FF, "medium": 0x292929, "tumblr": 0x36465D,
            "substack": 0xFF6719, "rss": 0xF26522,
        }
        if kind == "tiktok" and item.get("kind") == "live":
            status = str(item.get("liveStatus") or "")
            event = str(item.get("liveEvent") or "")
            title = "LIVE BERMULA" if status == "live" and event == "started" else (
                "LIVE TAMAT" if status == "offline" and event == "ended" else title
            )
        embed_factory = getattr(self.discord, "Embed", None)
        if not callable(embed_factory):
            return {"title": title, "url": link, "description": description}
        embed = embed_factory(
            title=title,
            url=link,
            description=description or "Tiada penerangan disediakan.",
            colour=palette.get(kind, 0x5865F2),
        )
        embed.set_author(name=f"{label}{' • TEST' if test else ''} — {author}")
        date = _timestamp(item.get("date"))
        if date:
            embed.timestamp = datetime.fromtimestamp(date / 1000, tz=timezone.utc)
        image = _safe_https(item.get("image"))
        avatar = _safe_https(item.get("avatar"))
        if image:
            embed.set_image(url=image)
        if avatar and avatar != image:
            embed.set_thumbnail(url=avatar)
        embed.set_footer(text=f"{label} • {'UJIAN' if test else 'Kirin Notify'}")
        return embed

    async def _deliver(
        self,
        channel: Any,
        feed: Mapping[str, Any],
        item: Mapping[str, Any],
        *,
        guild_id: object | None = None,
        test: bool = False,
    ) -> Any:
        payload = {"embed": self._embed(feed, item, test=test), "allowed_mentions": {"parse": []}}
        source = f"Notify/{str(feed.get('type') or 'feed').upper()}"
        if self.notifications is not None:
            sent = await self.notifications.send_or_queue(channel, payload, source=source)
        else:
            sent = await channel.send(**payload)
        if not test and self.feed_store is not None and guild_id is not None:
            try:
                self.feed_store.record({
                    "platform": feed.get("type"),
                    "title": item.get("title") or "Kemas kini baru",
                    "body": item.get("description") or item.get("author") or "",
                    "source": item.get("author") or feed.get("source") or feed.get("url"),
                    "url": item.get("link"),
                    "imageUrl": item.get("image") or item.get("avatar"),
                    "publishedAt": item.get("date"),
                    "key": item.get("key"),
                    "guildId": str(guild_id),
                    "channelId": str(feed.get("channelId") or ""),
                    "status": "queued" if isinstance(sent, Mapping) and sent.get("queued") else "sent",
                })
            except Exception:
                self.logger.exception("[Notify] Sejarah feed gagal disimpan.")
        return sent

    async def _poll_tiktok(
        self,
        guild_id: str,
        feed: dict[str, Any],
        channel: Any,
        feeds: list[Mapping[str, Any]],
        migration_marker: object | None,
    ) -> None:
        snapshot = await self._items(feed)
        errors = list(snapshot.get("errors") or [])
        videos = list(snapshot.get("videos") or [])
        videos.sort(key=lambda item: int(item.get("date") or 0), reverse=True)
        now_ms = int(time.time() * 1000)

        if videos:
            newest = videos[0]
            if not feed.get("lastVideoKey"):
                feed["lastVideoKey"] = newest.get("key")
                feed["lastVideoSeenAt"] = newest.get("date") or now_ms
            else:
                video_state = {
                    "lastKey": feed.get("lastVideoKey"),
                    "lastSeenAt": feed.get("lastVideoSeenAt"),
                    "lastCheckedAt": feed.get("lastCheckedAt"),
                }
                unseen = unseen_feed_items(video_state, videos, now_ms=now_ms)
                for item in unseen:
                    await self._deliver(channel, feed, item, guild_id=guild_id)
                    feed["lastVideoKey"] = item["key"]
                    feed["lastVideoSeenAt"] = item.get("date") or now_ms
                    feed["lastKey"] = feed["lastVideoKey"]
                    feed["lastSeenAt"] = feed["lastVideoSeenAt"]
                    await asyncio.sleep(TIKTOK_DELAY_SECONDS)
                if not unseen and feed.get("lastVideoKey") != newest.get("key"):
                    feed["lastVideoKey"] = newest.get("key")
                    feed["lastVideoSeenAt"] = newest.get("date") or now_ms
            feed["lastKey"] = feed.get("lastVideoKey")
            feed["lastSeenAt"] = feed.get("lastVideoSeenAt")

        live = snapshot.get("live")
        if isinstance(live, Mapping):
            status = str(live.get("liveStatus") or "unknown")
            if feed.get("lastLiveStatus") is None:
                feed["lastLiveStatus"] = status
                feed["lastLiveKey"] = live.get("key")
            else:
                old_status = str(feed.get("lastLiveStatus") or "unknown")
                new_session = (
                    status == "live" and old_status == "live"
                    and feed.get("lastLiveKey") and feed.get("lastLiveKey") != live.get("key")
                )
                if status != "unknown" and (old_status != status or new_session):
                    event = dict(live)
                    event["kind"] = "live"
                    event["liveEvent"] = "started" if status == "live" else "ended"
                    if status == "offline":
                        event["title"] = "Siaran LIVE telah tamat"
                        event["date"] = None
                    await self._deliver(channel, feed, event, guild_id=guild_id)
                    await asyncio.sleep(TIKTOK_DELAY_SECONDS)
                if status != "unknown":
                    feed["lastLiveStatus"] = status
                    feed["lastLiveKey"] = live.get("key")

        feed["lastError"] = " | ".join(str(error) for error in errors)[:300] if errors else None
        feed["lastCheckedAt"] = now_ms
        await self._save(guild_id, feeds, social_migrated_at=migration_marker)

    async def _poll_guild(self, guild: Any) -> None:
        guild_id = str(getattr(guild, "id", "") or "")
        if not guild_id:
            return
        state = await self._guild_state(guild_id)
        raw = state.get("feeds")
        feeds = [copy.deepcopy(dict(item)) for item in raw if isinstance(item, Mapping)] if isinstance(raw, list) else []
        dirty = not isinstance(raw, list) or len(feeds) != len(raw)
        migrated = migrate_legacy_social(state)
        dirty = dirty or migrated
        migration_marker = state.get("socialMigratedAt")
        for index, feed in enumerate(feeds[:MAX_FEEDS]):
            dirty = migrate_feed_state(state, index, feed) or dirty
            kind = str(feed.get("type") or "").lower()
            source = str(feed.get("source") or "")
            channel_id = str(feed.get("channelId") or "")
            if kind not in FEED_TYPES or not source or not channel_id.isdigit():
                continue
            try:
                channel = await self._channel(guild, channel_id)
                if channel is None:
                    if dirty:
                        await self._save(guild_id, feeds, social_migrated_at=migration_marker if migrated else None)
                        dirty = False
                    continue
                if kind == "tiktok":
                    # TikTok maintains independent video and LIVE checkpoints.
                    await self._poll_tiktok(guild_id, feed, channel, feeds, migration_marker if migrated else None)
                    dirty = False
                    continue
                items = await self._items(feed)
                now_ms = int(time.time() * 1000)
                feed["lastError"] = None
                if kind == "twitch" and not items:
                    feed.update(lastKey="offline", lastSeenAt=now_ms, lastCheckedAt=now_ms)
                    dirty = True
                elif not items:
                    feed["lastCheckedAt"] = now_ms
                    dirty = True
                else:
                    newest = items[0]
                    if not feed.get("lastKey") and not feed.get("lastSeenAt"):
                        feed.update(lastKey=newest["key"], lastSeenAt=newest.get("date") or now_ms, lastCheckedAt=now_ms)
                        dirty = True
                    else:
                        unseen = unseen_feed_items(feed, items, now_ms=now_ms)
                        for item in unseen:
                            await self._deliver(channel, feed, item, guild_id=guild_id)
                            feed.update(
                                lastKey=item["key"],
                                lastSeenAt=item.get("date") or now_ms,
                                lastCheckedAt=int(time.time() * 1000),
                            )
                            dirty = True
                            await asyncio.sleep(TIKTOK_DELAY_SECONDS)
                        feed["lastCheckedAt"] = now_ms
                        if not unseen and feed.get("lastKey") != newest["key"]:
                            feed.update(lastKey=newest["key"], lastSeenAt=newest.get("date") or now_ms)
                        dirty = True
            except asyncio.CancelledError:
                raise
            except Exception as error:
                feed["lastError"] = _short(error, 300)
                feed["lastCheckedAt"] = int(time.time() * 1000)
                dirty = True
                self.logger.warning("[Notify] Poll %s (%s) gagal: %s", kind, source[:100], _short(error, 180))
            if dirty:
                await self._save(guild_id, feeds, social_migrated_at=migration_marker if migrated else None)
                dirty = False
        if dirty:
            await self._save(guild_id, feeds, social_migrated_at=migration_marker if migrated else None)
    async def poll_once(self) -> None:
        if self.client is None or self._lock.locked():
            return
        async with self._lock:
            for guild in list(getattr(self.client, "guilds", ()) or ()):
                if self._closing:
                    break
                try:
                    await self._poll_guild(guild)
                except asyncio.CancelledError:
                    raise
                except Exception:
                    self.logger.exception("[Notify] Guild feed poll gagal.")

    async def _poll_loop(self) -> None:
        try:
            while not self._closing:
                await asyncio.sleep(self.poll_interval)
                await self.poll_once()
        except asyncio.CancelledError:
            raise
        except Exception:
            self.logger.exception("[Notify] Poll loop berhenti.")
            if not self._closing:
                self._task = asyncio.create_task(self._poll_loop(), name="kirin-notify-poll")

    async def on_ready(self, client: Any) -> None:
        self.client = client
        self._closing = False
        if self._task is None or self._task.done():
            self._task = asyncio.create_task(self._poll_loop(), name="kirin-notify-poll")

    async def on_resumed(self) -> None:
        if self.client is not None:
            await self.poll_once()
            if self._task is None or self._task.done():
                self._closing = False
                self._task = asyncio.create_task(self._poll_loop(), name="kirin-notify-poll")

    async def shutdown(self) -> None:
        self._closing = True
        task = self._task
        self._task = None
        if task is not None and not task.done():
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass

    def register_commands(self, bot: Any, bridge: Any) -> None:
        discord = self.discord

        def admin(ctx: Any) -> bool:
            return getattr(ctx, "guild", None) is not None and _is_manage_guild(ctx)

        @bot.bridge_group(name="notify", description="Urus semua sumber feed melalui satu command", invoke_without_command=True)
        @bridge.map_to("list")
        async def notify_list(ctx: Any) -> None:
            if not admin(ctx):
                await _respond(ctx, "Command ini memerlukan permission Manage Server.")
                return
            state = await self._guild_state(ctx.guild.id)
            migrated = migrate_legacy_social(state)
            feeds = state.get("feeds") if isinstance(state.get("feeds"), list) else []
            if migrated:
                await self._save(ctx.guild.id, feeds, social_migrated_at=state.get("socialMigratedAt"))
            rows = [
                f"{index}. **{LABELS.get(str(item.get('type')), str(item.get('type')).upper())}** — "
                f"{_short(item.get('url') or item.get('source'), 180)} → <#{item.get('channelId')}>"
                + (f" • ⚠️ {_short(item.get('lastError'), 100)}" if item.get("lastError") else "")
                for index, item in enumerate(feeds, 1) if isinstance(item, Mapping)
            ]
            await _respond(ctx, "\n".join(rows[:30])[:1900] or "Tiada sumber.")

        @notify_list.command(name="add", description="Tambah feed daripada platform yang dipilih")
        @bridge.bridge_option(
            "source", str, description="Platform feed",
            choices=["youtube", "twitch", "github", "tiktok", "instagram", "bluesky", "mastodon", "medium", "tumblr", "substack", "rss"],
        )
        @bridge.bridge_option("url", str, description="URL channel, profil, repository atau RSS/Atom", min_length=8, max_length=2048)
        async def notify_add(ctx: Any, source: str, url: str) -> None:
            if not admin(ctx):
                await _respond(ctx, "Command ini memerlukan permission Manage Server.")
                return
            channel = getattr(ctx, "channel", None)
            if channel is None or not callable(getattr(channel, "send", None)):
                await _respond(ctx, "Jalankan /notify add dalam channel teks yang boleh menerima notifikasi.")
                return
            try:
                resolved = await resolve_notify_source(source, url, self.social_sources)
                state = await self._guild_state(ctx.guild.id)
                migrate_legacy_social(state)
                feeds = state.get("feeds") if isinstance(state.get("feeds"), list) else []
                duplicate = any(
                    isinstance(item, Mapping)
                    and str(item.get("type") or "").lower() == resolved["type"]
                    and str(item.get("source") or "").casefold() == str(resolved["source"]).casefold()
                    and str(item.get("channelId") or "") == str(channel.id)
                    for item in feeds
                )
                if duplicate:
                    await _respond(ctx, "Source itu sudah didaftarkan dalam channel tersebut.")
                    return
                if len(feeds) >= MAX_FEEDS:
                    await _respond(ctx, f"Had Notify ialah {MAX_FEEDS} sumber setiap server.")
                    return
                now_ms = int(time.time() * 1000)
                new_feed = {
                    **resolved,
                    "channelId": str(channel.id),
                    "lastKey": None,
                    "lastSeenAt": now_ms,
                    "createdAt": now_ms,
                    "lastCheckedAt": now_ms,
                    "lastError": None,
                }
                if resolved["type"] == "tiktok":
                    new_feed.update({
                        "lastVideoKey": None,
                        "lastVideoSeenAt": now_ms,
                        "lastLiveStatus": None,
                        "lastLiveKey": None,
                    })
                feeds.append(new_feed)
                await self._save(ctx.guild.id, feeds, social_migrated_at=state.get("socialMigratedAt"))
                await _respond(
                    ctx,
                    f"Source **{LABELS.get(resolved['type'], resolved['type'])}** berjaya ditambah.\n"
                    f"URL: {resolved.get('url') or resolved['source']}\n"
                    f"Notifikasi akan dihantar ke <#{channel.id}>.",
                )
            except (ValueError, RuntimeError) as error:
                await _respond(ctx, f"❌ {_short(error, 220)}")
            except Exception as error:
                self.logger.exception("[Notify] Gagal menambah source.")
                await _respond(ctx, f"❌ {_short(error, 180)}")

        @notify_list.command(name="remove", description="Buang sumber Notify")
        @bridge.bridge_option("id", int, description="ID daripada /notify list", min_value=1)
        async def notify_remove(ctx: Any, id: int) -> None:
            if not admin(ctx):
                await _respond(ctx, "Command ini memerlukan permission Manage Server.")
                return
            state = await self._guild_state(ctx.guild.id)
            migrate_legacy_social(state)
            feeds = state.get("feeds") if isinstance(state.get("feeds"), list) else []
            index = id - 1
            if index < 0 or index >= len(feeds):
                await _respond(ctx, "ID sumber tidak dijumpai.")
                return
            feeds.pop(index)
            await self._save(ctx.guild.id, feeds, social_migrated_at=state.get("socialMigratedAt"))
            await _respond(ctx, "Source berjaya dibuang.")


def register_legacy_notify_commands(
    bot: Any,
    bridge: Any,
    store: Any,
    logger: logging.Logger,
    *,
    discord_module: Any,
    social_sources: Any = None,
    notification_runtime: Any = None,
    feed_store: NotificationFeedStore | None = None,
    rss_fetcher: Any = fetch_rss_items,
    poll_interval: float = POLL_SECONDS,
) -> LegacyNotifyRuntime:
    runtime = LegacyNotifyRuntime(
        store, logger, discord_module=discord_module,
        social_sources=social_sources,
        notification_runtime=notification_runtime,
        feed_store=feed_store,
        rss_fetcher=rss_fetcher,
        poll_interval=poll_interval,
    )
    runtime.register_commands(bot, bridge)
    return runtime
