"""Node-compatible /notify feed manager using the original guild.feeds store."""
from __future__ import annotations

import asyncio
import copy
import logging
import re
import time
from collections.abc import Mapping
from typing import Any, Callable

from runtime.commands import _is_manage_guild, _respond
from services.notification_feed import fetch_rss_items, normalize_public_feed_url

POLL_SECONDS = 300.0
CATCHUP_MS = 24 * 60 * 60 * 1000
LEGACY_CHECKPOINT_MS = 24 * 60 * 60 * 1000
MAX_FEEDS = 50
FEED_TYPES = frozenset({"youtube", "twitch", "github", "rss"})


def _short(value: object, limit: int = 180) -> str:
    text = " ".join(str(value or "").replace("@", "@\u200b").split())
    return text if len(text) <= limit else text[: max(0, limit - 1)].rstrip() + "…"


def normalize_notify_source(feed_type: object, source: object) -> dict[str, str]:
    kind, value = str(feed_type or "").strip().lower(), str(source or "").strip()
    if kind not in FEED_TYPES or not value or len(value) > 2048:
        raise ValueError("Jenis sumber atau alamat tidak sah.")
    if kind == "youtube":
        if not re.fullmatch(r"UC[A-Za-z0-9_-]{20,30}", value):
            raise ValueError("YouTube source mesti berupa Channel ID bermula dengan UC.")
    elif kind == "twitch":
        value = value.lower()
        if not re.fullmatch(r"[a-z0-9_]{4,25}", value):
            raise ValueError("Twitch source mesti berupa username channel yang sah.")
    elif kind == "github":
        parts = value.split("/")
        if len(parts) != 2 or not all(re.fullmatch(r"[A-Za-z0-9_.-]{1,100}", part) for part in parts):
            raise ValueError("GitHub source mesti menggunakan format owner/repository.")
    else:
        value = normalize_public_feed_url(value)
    return {"type": kind, "source": value}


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
        rss_fetcher: Callable[[str], Any] = fetch_rss_items,
        poll_interval: float = POLL_SECONDS,
    ) -> None:
        self.store = store
        self.logger = logger
        self.discord = discord_module
        self.social_sources = social_sources
        self.notifications = notification_runtime
        self.rss_fetcher = rss_fetcher
        self.poll_interval = max(60.0, min(float(poll_interval), 3600.0))
        self.client: Any = None
        self._task: asyncio.Task[None] | None = None
        self._lock = asyncio.Lock()
        self._closing = False

    async def _guild_state(self, guild_id: object) -> dict[str, Any]:
        value = await asyncio.to_thread(self.store.guild, guild_id)
        return value if isinstance(value, dict) else {}

    async def _save(self, guild_id: object, feeds: list[Mapping[str, Any]]) -> None:
        await asyncio.to_thread(
            self.store.update_guild_fields, guild_id,
            {"feeds": copy.deepcopy([dict(item) for item in feeds])},
        )

    async def _items(self, feed: Mapping[str, Any]) -> list[dict[str, Any]]:
        if feed["type"] == "rss":
            items = await self.rss_fetcher(str(feed["source"]))
        else:
            if self.social_sources is None:
                raise RuntimeError("Social source adapter belum tersedia.")
            items = await self.social_sources.get_items({"type": feed["type"], "source": feed["source"]})
        if not isinstance(items, list):
            return []
        result = []
        for item in items:
            if not isinstance(item, Mapping):
                continue
            key = str(item.get("key") or item.get("id") or item.get("link") or "").strip()
            if not key:
                continue
            try:
                date = int(item["date"]) if item.get("date") is not None else None
            except (TypeError, ValueError, OverflowError):
                date = None
            result.append({
                "key": key[:240],
                "title": _short(item.get("title") or "Kemas kini baru", 300),
                "link": _short(item.get("link"), 1800),
                "date": date,
            })
        result.sort(key=lambda row: row["date"] or 0, reverse=True)
        return result[:100]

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

    async def _deliver(self, channel: Any, message: str, kind: str) -> None:
        source = f"Notify/{kind.upper()}"
        if self.notifications is not None:
            await self.notifications.send_or_queue(channel, message, source=source)
        else:
            await channel.send(message)

    async def _poll_guild(self, guild: Any) -> None:
        guild_id = str(getattr(guild, "id", "") or "")
        if not guild_id:
            return
        state = await self._guild_state(guild_id)
        raw = state.get("feeds")
        if not isinstance(raw, list) or not raw:
            return
        feeds = [copy.deepcopy(dict(item)) for item in raw if isinstance(item, Mapping)]
        dirty = len(feeds) != len(raw)
        # Keep every stored legacy feed; only process the bounded first batch.
        # Never truncate user data when older Node.js versions created more than the current add limit.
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
                        await self._save(guild_id, feeds)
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
                        feed.update(lastKey=newest["key"], lastSeenAt=newest["date"] or now_ms, lastCheckedAt=now_ms)
                        dirty = True
                    else:
                        unseen = unseen_feed_items(feed, items, now_ms=now_ms)
                        for item in unseen:
                            text = f"🔔 **{_short(item.get('title') or 'Kemas kini baru', 260)}**"
                            link = _short(item.get("link"), 1800)
                            await self._deliver(channel, text + (f"\n{link}" if link else ""), kind)
                            feed.update(
                                lastKey=item["key"],
                                lastSeenAt=item["date"] or now_ms,
                                lastCheckedAt=now_ms,
                            )
                            dirty = True
                            await asyncio.sleep(0.35)
                        feed["lastCheckedAt"] = now_ms
                        if not unseen and feed.get("lastKey") != newest["key"]:
                            feed.update(lastKey=newest["key"], lastSeenAt=newest["date"] or now_ms)
                        dirty = True
            except asyncio.CancelledError:
                raise
            except Exception as error:
                feed["lastError"] = _short(error, 300)
                feed["lastCheckedAt"] = int(time.time() * 1000)
                dirty = True
                self.logger.warning("[Notify] Poll %s (%s) gagal: %s", kind, source[:100], _short(error, 180))
            if dirty:
                await self._save(guild_id, feeds)
                dirty = False
        if dirty:
            await self._save(guild_id, feeds)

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

        @bot.bridge_group(name="notify", description="Kelola notifikasi sosial dan RSS", invoke_without_command=True)
        @bridge.map_to("list")
        async def notify_list(ctx: Any) -> None:
            if not admin(ctx):
                await _respond(ctx, "❌ Command ini memerlukan permission Manage Server.")
                return
            state = await self._guild_state(ctx.guild.id)
            feeds = state.get("feeds") if isinstance(state.get("feeds"), list) else []
            rows = [
                f"{i}. **{_short(item.get('type'), 20).upper()}**: "
                f"{_short(item.get('source'), 180)} → <#{item.get('channelId')}>"
                for i, item in enumerate(feeds, 1) if isinstance(item, Mapping)
            ]
            await _respond(ctx, "\n".join(rows[:30])[:1900] or "Tiada sumber.")

        @notify_list.command(name="add", description="Tambah sumber YouTube, Twitch, GitHub atau RSS")
        @bridge.bridge_option("type", str, description="Jenis sumber", choices=["youtube", "twitch", "github", "rss"])
        @bridge.bridge_option("source", str, description="Channel ID, Twitch login, owner/repo atau URL feed", max_length=2048)
        @bridge.bridge_option("channel", discord.TextChannel, description="Channel notifikasi")
        async def notify_add(ctx: Any, type: str, source: str, channel: Any) -> None:
            if not admin(ctx):
                await _respond(ctx, "❌ Command ini memerlukan permission Manage Server.")
                return
            try:
                normalized = await asyncio.to_thread(normalize_notify_source, type, source)
                state = await self._guild_state(ctx.guild.id)
                feeds = state.get("feeds") if isinstance(state.get("feeds"), list) else []
                if any(
                    isinstance(item, Mapping)
                    and str(item.get("type", "")).lower() == normalized["type"]
                    and str(item.get("source", "")).lower() == normalized["source"].lower()
                    for item in feeds
                ):
                    await _respond(ctx, "❌ Sumber itu sudah ditambah.")
                    return
                if len(feeds) >= MAX_FEEDS:
                    await _respond(ctx, f"❌ Had Notify ialah {MAX_FEEDS} sumber setiap server.")
                    return
                now_ms = int(time.time() * 1000)
                feeds.append({
                    **normalized, "channelId": str(channel.id),
                    "lastKey": None, "lastSeenAt": now_ms,
                    "createdAt": now_ms, "lastCheckedAt": now_ms,
                })
                await self._save(ctx.guild.id, feeds)
                await _respond(ctx, f"✅ Sumber **{normalized['type'].upper()}** ditambah. Item lama dijadikan baseline tanpa dihantar.")
            except ValueError as error:
                await _respond(ctx, f"❌ {_short(error, 200)}")
            except Exception as error:
                self.logger.exception("[Notify] Gagal menambah sumber.")
                await _respond(ctx, f"❌ {_short(error, 180)}")

        @notify_list.command(name="remove", description="Buang sumber Notify")
        @bridge.bridge_option("id", int, description="ID daripada /notify list", min_value=1)
        async def notify_remove(ctx: Any, id: int) -> None:
            if not admin(ctx):
                await _respond(ctx, "❌ Command ini memerlukan permission Manage Server.")
                return
            state = await self._guild_state(ctx.guild.id)
            feeds = state.get("feeds") if isinstance(state.get("feeds"), list) else []
            index = id - 1
            if index < 0 or index >= len(feeds):
                await _respond(ctx, "❌ ID sumber tidak dijumpai.")
                return
            feeds.pop(index)
            await self._save(ctx.guild.id, feeds)
            await _respond(ctx, "✅ Sumber dibuang.")


def register_legacy_notify_commands(
    bot: Any,
    bridge: Any,
    store: Any,
    logger: logging.Logger,
    *,
    discord_module: Any,
    social_sources: Any = None,
    notification_runtime: Any = None,
    rss_fetcher: Callable[[str], Any] = fetch_rss_items,
    poll_interval: float = POLL_SECONDS,
) -> LegacyNotifyRuntime:
    runtime = LegacyNotifyRuntime(
        store, logger, discord_module=discord_module,
        social_sources=social_sources,
        notification_runtime=notification_runtime,
        rss_fetcher=rss_fetcher,
        poll_interval=poll_interval,
    )
    runtime.register_commands(bot, bridge)
    return runtime
