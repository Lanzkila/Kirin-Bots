"""Single /notify add/list/remove command registration."""
from __future__ import annotations

import time
from collections.abc import Mapping
from typing import Any

from runtime.commands import _is_manage_guild, _respond
from services.feeds import LABELS
from .common import MAX_FEEDS, migrate_legacy_social, resolve_notify_source, _short


class FeedSubscriptionsMixin:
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
        @bridge.bridge_option("url", str, description="URL channel, profil, repository atau RSS/Atom", min_length=3, max_length=2048)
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


