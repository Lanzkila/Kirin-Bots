"""Composition root for the Python Notify feed runtime."""
from __future__ import annotations

import asyncio
import copy
import logging
from collections.abc import Mapping
from typing import Any

from services.notification_feed import fetch_rss_items
from storage.notification_feed_store import NotificationFeedStore
from .delivery import FeedDeliveryMixin
from .poller import FeedPollerMixin
from .subscriptions import FeedSubscriptionsMixin
from .common import POLL_SECONDS


class LegacyNotifyRuntime(FeedPollerMixin, FeedDeliveryMixin, FeedSubscriptionsMixin):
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
