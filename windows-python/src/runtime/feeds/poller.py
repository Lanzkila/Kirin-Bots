"""Feed polling, provider checkpoints and Gateway lifecycle."""
from __future__ import annotations

import asyncio
import copy
import logging
import time
from collections.abc import Mapping
from typing import Any

from services.feeds import fetch_source, LABELS
from .common import (
    FEED_TYPES, MAX_FEEDS, TIKTOK_DELAY_SECONDS, _short, _timestamp, _safe_https,
    migrate_feed_state, migrate_legacy_social, unseen_feed_items,
)


class FeedPollerMixin:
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
        migrated = migrate_legacy_social(state)
        raw = state.get("feeds")
        feeds = [copy.deepcopy(dict(item)) for item in raw if isinstance(item, Mapping)] if isinstance(raw, list) else []
        dirty = not isinstance(raw, list) or len(feeds) != len(raw) or migrated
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
                await self.poll_once()
                await asyncio.sleep(self.poll_interval)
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


