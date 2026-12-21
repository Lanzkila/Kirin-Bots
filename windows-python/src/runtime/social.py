"""Persistent YouTube, Twitch and GitHub feed runtime for Pycord."""
from __future__ import annotations

import asyncio
import copy
import logging
import time
from collections.abc import Mapping
from typing import Any

from runtime.commands import _is_manage_guild, _respond
from services.social_sources import SocialSourcesClient, parse_social_link
from storage.notification_feed_store import NotificationFeedStore

POLL_INTERVAL_SECONDS = 5 * 60.0
CATCHUP_WINDOW_MS = 48 * 60 * 60 * 1000
MAX_SOURCES_PER_GUILD = 50
MAX_DESCRIPTION = 1200


def _short(value: object, maximum: int) -> str:
    text = " ".join(str(value or "").split())
    return text if len(text) <= maximum else text[: maximum - 1].rstrip() + "…"


def _positive_int(value: object) -> int | None:
    if isinstance(value, bool):
        return None
    try:
        number = int(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return number if number > 0 else None


def normalize_social_sources(value: object) -> list[dict[str, Any]]:
    """Retain valid fields and normalize the legacy guild.social array."""
    if not isinstance(value, list):
        return []
    result: list[dict[str, Any]] = []
    identities: set[tuple[str, str]] = set()
    for raw in value[:MAX_SOURCES_PER_GUILD]:
        if not isinstance(raw, Mapping):
            continue
        kind = str(raw.get("type") or "").lower()
        source = _short(raw.get("source"), 160)
        channel_id = _positive_int(raw.get("channelId"))
        role_id = _positive_int(raw.get("roleId"))
        if kind not in {"youtube", "twitch", "github"} or not source or channel_id is None:
            continue
        if kind == "twitch" and not source.replace("_", "").isalnum():
            continue
        if kind == "github" and (
            len(source.split("/")) != 2
            or any(not part.replace(".", "").replace("-", "").replace("_", "").isalnum() for part in source.split("/"))
        ):
            continue
        if kind == "youtube" and not source.startswith("UC"):
            continue
        identity = (kind, source.lower())
        if identity in identities:
            continue
        last_key = raw.get("lastKey")
        last_seen = raw.get("lastSeenAt")
        try:
            last_seen = int(last_seen) if last_seen is not None else None
        except (TypeError, ValueError, OverflowError):
            last_seen = None
        result.append({
            "type": kind,
            "source": source,
            "url": _short(raw.get("url"), 2048),
            "channelId": str(channel_id),
            "roleId": str(role_id) if role_id else None,
            "lastKey": _short(last_key, 240) or None,
            "lastSeenAt": last_seen if last_seen and last_seen > 0 else None,
            "lastCheckedAt": _positive_int(raw.get("lastCheckedAt")),
            "lastError": _short(raw.get("lastError"), 300) or None,
        })
        identities.add(identity)
    return result


def unseen_social_items(
    source: Mapping[str, Any],
    items: list[Mapping[str, Any]],
    *,
    now_ms: int,
    catchup_ms: int = CATCHUP_WINDOW_MS,
) -> list[dict[str, Any]]:
    """Return unseen feed items oldest-first, bounded by the catch-up window."""
    if not items:
        return []
    last_key = str(source.get("lastKey") or "")
    cutoff = now_ms - max(0, int(catchup_ms))
    position = next((index for index, item in enumerate(items) if str(item.get("key") or "") == last_key), -1)
    if position >= 0:
        candidates = items[:position]
    elif source.get("lastSeenAt"):
        try:
            last_seen = int(source["lastSeenAt"])
        except (TypeError, ValueError, OverflowError):
            last_seen = 0
        candidates = [
            item for item in items
            if isinstance(item.get("date"), int)
            and item["date"] > last_seen
        ]
    else:
        candidates = []
    fresh = [
        dict(item) for item in candidates
        if isinstance(item.get("date"), int)
        and cutoff <= item["date"] <= now_ms + 5 * 60 * 1000
    ]
    fresh.reverse()
    return fresh


def _text_channel(channel: Any) -> bool:
    return channel is not None and callable(getattr(channel, "send", None))


class SocialIntegrationsRuntime:
    """Poll supported sources and persist checkpoints after delivery."""

    def __init__(
        self,
        store: Any,
        feed_store: NotificationFeedStore,
        settings: Any,
        logger: logging.Logger,
        *,
        discord_module: Any,
        client_adapter: SocialSourcesClient | None = None,
        notification_runtime: Any = None,
        poll_interval: float = POLL_INTERVAL_SECONDS,
    ) -> None:
        self.store = store
        self.feed_store = feed_store
        self.settings = settings
        self.logger = logger
        self.discord = discord_module
        self.sources = client_adapter or SocialSourcesClient(
            twitch_client_id=getattr(settings, "twitch_client_id", ""),
            twitch_client_secret=getattr(settings, "twitch_client_secret", ""),
        )
        self.notifications = notification_runtime
        self.poll_interval = max(30.0, float(poll_interval))
        self.client: Any = None
        self.bot: Any = None
        self._task: asyncio.Task[None] | None = None
        self._lock = asyncio.Lock()
        self._closing = False

    async def _state(self, guild_id: object) -> list[dict[str, Any]]:
        data = await asyncio.to_thread(self.store.guild, guild_id)
        return normalize_social_sources(data.get("social"))

    async def _save(self, guild_id: object, items: list[Mapping[str, Any]]) -> None:
        await asyncio.to_thread(
            self.store.update_guild_fields,
            guild_id,
            {"social": copy.deepcopy([dict(item) for item in items])},
        )

    async def on_ready(self, client: Any) -> None:
        self.client = client
        self._closing = False
        if self._task is None or self._task.done():
            self._task = asyncio.create_task(self._poll_loop(), name="kirin-social-poller")

    async def on_resumed(self) -> None:
        if self.client is not None and (self._task is None or self._task.done()):
            await self.on_ready(self.client)

    async def shutdown(self) -> None:
        self._closing = True
        task = self._task
        self._task = None
        if task is not None and not task.done():
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    async def _poll_loop(self) -> None:
        try:
            while not self._closing:
                try:
                    await self.poll_once()
                except asyncio.CancelledError:
                    raise
                except Exception:
                    self.logger.exception("[Social] Poll loop gagal.")
                await asyncio.sleep(self.poll_interval)
        except asyncio.CancelledError:
            raise

    async def poll_once(self) -> None:
        if self.client is None or self._lock.locked():
            return
        async with self._lock:
            root = await asyncio.to_thread(self.store.read)
            guilds = root.get("guilds") if isinstance(root, Mapping) else {}
            if not isinstance(guilds, Mapping):
                return
            for guild_id, guild_state in list(guilds.items()):
                if not isinstance(guild_state, Mapping):
                    continue
                current = normalize_social_sources(guild_state.get("social"))
                if not current:
                    continue
                for source in current:
                    try:
                        await self._poll_source(str(guild_id), source, current)
                    except asyncio.CancelledError:
                        raise
                    except Exception as error:
                        source["lastCheckedAt"] = int(time.time() * 1000)
                        source["lastError"] = _short(error, 300)
                        await self._save(guild_id, current)
                        self.logger.exception(
                            "[Social] Poll %s %s gagal untuk guild %s.",
                            source["type"], source["source"], guild_id,
                        )

    async def _get_channel(self, guild_id: object, channel_id: object) -> Any:
        try:
            identifier = int(channel_id)
            guild_identifier = int(guild_id)
        except (TypeError, ValueError, OverflowError):
            return None
        getter = getattr(self.client, "get_guild", None)
        guild = getter(guild_identifier) if callable(getter) else None
        if guild is None:
            return None
        channel_getter = getattr(self.client, "get_channel", None)
        channel = channel_getter(identifier) if callable(channel_getter) else None
        if channel is None:
            channel_getter = getattr(guild, "get_channel", None)
            channel = channel_getter(identifier) if callable(channel_getter) else None
        return channel if _text_channel(channel) else None

    @staticmethod
    def _is_components_v2(view: Any) -> bool:
        checker = getattr(view, "is_components_v2", None)
        if callable(checker):
            return bool(checker())
        return bool(getattr(view, "components_v2", False))

    def _social_view(self, source: Mapping[str, Any], item: Mapping[str, Any], *, test: bool = False) -> Any:
        """Build the Node.js Components V2 social notification card."""
        ui = getattr(self.discord, "ui", None)
        designer = getattr(ui, "DesignerView", None)
        container_type = getattr(ui, "Container", None)
        text_type = getattr(ui, "TextDisplay", None)
        row_type = getattr(ui, "ActionRow", None)
        button_type = getattr(ui, "Button", None)
        styles = getattr(self.discord, "ButtonStyle", None)
        if not all(callable(value) for value in (designer, container_type, text_type, row_type, button_type)) or styles is None:
            return self._legacy_social_view(source, item)
        kind = str(source.get("type") or "").lower()
        link = str(item.get("link") or source.get("url") or "")
        if not link.startswith("https://"): return None
        names = {"youtube": "YouTube", "twitch": "Twitch", "github": "GitHub"}
        labels = {"youtube": "Tonton Video", "twitch": "Tonton Live", "github": "Buka Release"}
        colors = {"youtube": 0xFF0000, "twitch": 0x9146FF, "github": 0x24292F}
        title = _short(item.get("title") or "Kemas kini baru", 220)
        author = _short(item.get("author") or source.get("source"), 160)
        description = _short(item.get("description") or "Tiada penerangan disediakan.", 700)
        published = item.get("date")
        date_text = f"<t:{published // 1000}:f>" if isinstance(published, int) and published > 0 else "Tarikh tidak tersedia"
        image_url = item.get("image")
        if not isinstance(image_url, str) or not image_url.startswith("https://"): image_url = None
        role_id = str(source.get("roleId") or "")
        button = button_type(style=styles.link, label=labels.get(kind, "Buka Sumber"), url=link)
        info = button_type(style=styles.secondary, label="More Info", emoji="ℹ️", custom_id=f"social_info:open:{kind}:{int(published or 0)}")
        async def show_info(interaction: Any) -> None:
            body = (f"### {title}\n**{('Repository' if kind == 'github' else 'Streamer' if kind == 'twitch' else 'Channel')}** · {author or 'Tidak tersedia'}\n"
                    f"**{'Mula live' if kind == 'twitch' else 'Diterbitkan'}** · {date_text}\n\n**{'Strim' if kind == 'twitch' else 'Ringkasan'}**\n{description}\n\n**Pautan asal**\n[{names.get(kind, 'Social')}]({link})")[:3900]
            modal_type = getattr(ui, "DesignerModal", None)
            if callable(modal_type):
                owner_id = str(getattr(getattr(interaction, "user", None), "id", ""))
                class SocialInfoModal(modal_type):
                    async def on_submit(self, modal_interaction: Any) -> None:
                        if str(getattr(getattr(modal_interaction, "user", None), "id", "")) != owner_id:
                            await modal_interaction.response.send_message("❌ Popup ini bukan untuk pengguna ini.", ephemeral=True)
                        else:
                            await modal_interaction.response.defer()
                await interaction.response.send_modal(SocialInfoModal(
                    text_type(body), title=f"{names.get(kind, 'Social')} · More Info", timeout=120
                ))
            else:
                embed = self.discord.Embed(title=title, url=link, description=description, colour=colors.get(kind, 0x5865F2))
                embed.set_author(name=f"{names.get(kind, 'Social')} · More Info")
                embed.add_field(name="Sumber", value=author or "Tidak tersedia", inline=False)
                embed.add_field(name="Diterbitkan", value=date_text, inline=False)
                await interaction.response.send_message(embed=embed, ephemeral=True, allowed_mentions=self.discord.AllowedMentions.none())
        info.callback = show_info
        class SocialDesignerView(designer):
            def __init__(self) -> None:
                super().__init__(timeout=180)
                if role_id.isdigit(): self.add_item(text_type(f"<@&{role_id}>"))
                container = container_type(color=colors.get(kind, 0x5865F2))
                icon = {"youtube": "▶️", "twitch": "📺", "github": "📦"}.get(kind, "🔔")
                event = {"youtube": "Video baharu", "twitch": "Live baharu", "github": "Release baharu"}.get(kind, "Kemas kini")
                container.add_text(f"-# {icon} {names.get(kind, 'Social')} · {event}{' · UJIAN' if test else ''}")
                heading = text_type(f"### [{title}]({link})\n{author or 'Sumber tidak diketahui'}")
                if image_url and callable(getattr(ui, "Thumbnail", None)) and callable(getattr(ui, "Section", None)):
                    container.add_item(ui.Section(heading, accessory=ui.Thumbnail(image_url, description=title[:100])))
                else: container.add_item(heading)
                if description: container.add_text(f"**{'Strim' if kind == 'twitch' else 'Ringkasan'}**\n{description}")
                container.add_text(f"-# {'Mula strim' if kind == 'twitch' else 'Diterbitkan'}: {date_text}")
                container.add_separator()
                container.add_item(row_type(button, info))
                self.add_item(container)
                self.components_v2 = True
        try: return SocialDesignerView()
        except (AttributeError, TypeError, ValueError):
            self.logger.exception("[Social] Components V2 builder gagal; embed fallback digunakan.")
            return self._legacy_social_view(source, item)

    def _legacy_social_view(self, source: Mapping[str, Any], item: Mapping[str, Any]) -> Any:
        ui = getattr(self.discord, "ui", None)
        view_type, button_type = getattr(ui, "View", None), getattr(ui, "Button", None)
        styles = getattr(self.discord, "ButtonStyle", None)
        if not callable(view_type) or not callable(button_type) or styles is None: return None
        kind = str(source.get("type") or "").lower()
        link = str(item.get("link") or source.get("url") or "")
        if not link.startswith("https://"): return None
        labels = {"youtube": "Tonton Video", "twitch": "Tonton Live", "github": "Buka Release"}
        names = {"youtube": "YouTube", "twitch": "Twitch", "github": "GitHub"}
        view = view_type(timeout=180)
        view.add_item(button_type(style=styles.link, label=labels.get(kind, "Buka Sumber"), url=link))
        info = button_type(style=styles.secondary, label="More Info", emoji="ℹ️")
        async def show_info(interaction: Any) -> None:
            embed = self.discord.Embed(title=_short(item.get("title"), 220), url=link, description=_short(item.get("description"), 1700))
            embed.set_author(name=f"{names.get(kind, 'Social')} · More Info")
            embed.add_field(name="Sumber", value=_short(item.get("author") or source.get("source"), 160), inline=False)
            await interaction.response.send_message(embed=embed, ephemeral=True, allowed_mentions=self.discord.AllowedMentions.none())
        info.callback = show_info
        view.add_item(info)
        return view
    async def _deliver(self, channel: Any, payload: Mapping[str, Any], fallback: Mapping[str, Any] | None = None) -> Any:
        body = dict(payload)
        if self.notifications is None:
            try: return await channel.send(**body)
            except ValueError as error:
                if fallback is None or "interaktif" not in str(error).lower(): raise
                return await channel.send(**dict(fallback))
        try: return await self.notifications.send_or_queue(channel, body, "Social")
        except ValueError as error:
            if fallback is None or "interaktif" not in str(error).lower(): raise
            return await self.notifications.send_or_queue(channel, dict(fallback), "Social")
    def _embed_payload(
        self,
        source: Mapping[str, Any],
        item: Mapping[str, Any],
        *,
        test: bool = False,
    ) -> dict[str, Any]:
        kind = str(source.get("type") or "").lower()
        palette = {"youtube": 0xFF0000, "twitch": 0x9146FF, "github": 0x24292F}
        names = {"youtube": "YouTube", "twitch": "Twitch", "github": "GitHub"}
        title = _short(item.get("title") or "Kemas kini baru", 240)
        author = _short(item.get("author") or source.get("source"), 180)
        description = _short(item.get("description") or author, MAX_DESCRIPTION)
        embed = self.discord.Embed(
            title=title,
            url=str(item.get("link") or source.get("url") or ""),
            description=description or "Tiada penerangan disediakan.",
            colour=palette.get(kind, 0x5865F2),
        )
        embed.set_author(name=f"{names.get(kind, 'Social')} Feed{' · TEST' if test else ''}")
        if item.get("date"):
            from datetime import datetime, timezone
            embed.timestamp = datetime.fromtimestamp(int(item["date"]) / 1000, tz=timezone.utc)
        image = item.get("image")
        if isinstance(image, str) and image.startswith("https://"):
            embed.set_thumbnail(url=image)
        embed.set_footer(text=f"{names.get(kind, 'Social')} · {author}")
        content = f"<@&{source['roleId']}>" if source.get("roleId") else None
        allowed = {"parse": [], "roles": [str(source["roleId"])] if source.get("roleId") else []}
        return {"content": content, "embed": embed, "allowed_mentions": allowed}

    async def _send_item(
        self,
        guild_id: object,
        source: Mapping[str, Any],
        item: Mapping[str, Any],
        *,
        test: bool = False,
    ) -> Any:
        channel = await self._get_channel(guild_id, source.get("channelId"))
        if channel is None:
            raise RuntimeError("Discord channel tujuan sumber sosial tidak dijumpai.")
        fallback = self._embed_payload(source, item, test=test)
        view = self._social_view(source, item, test=test)
        if view is not None and self._is_components_v2(view):
            payload = {"view": view, "allowed_mentions": fallback["allowed_mentions"]}
            result = await self._deliver(channel, payload, fallback)
        else:
            if view is not None: fallback["view"] = view
            result = await self._deliver(channel, fallback)
        if not test:
            self.feed_store.record({
                "platform": source["type"],
                "title": item.get("title"),
                "body": item.get("description") or item.get("author") or "",
                "source": item.get("author") or source.get("source") or source.get("url"),
                "url": item.get("link"),
                "imageUrl": item.get("image"),
                "publishedAt": item.get("date"),
                "key": item.get("key"),
                "guildId": str(guild_id),
                "channelId": str(source.get("channelId") or ""),
                "status": "queued" if isinstance(result, Mapping) and result.get("queued") else "sent",
            })
        return result

    async def _poll_source(
        self,
        guild_id: str,
        source: dict[str, Any],
        all_sources: list[dict[str, Any]],
    ) -> None:
        items = await self.sources.get_items(source)
        now_ms = int(time.time() * 1000)
        source["lastCheckedAt"] = now_ms
        source["lastError"] = None
        if not items:
            if source["type"] == "twitch":
                source["lastKey"] = "offline"
                source["lastSeenAt"] = now_ms
                await self._save(guild_id, all_sources)
            else:
                await self._save(guild_id, all_sources)
            return

        newest = items[0]
        newest_key = str(newest.get("key") or "")
        newest_time = newest.get("date") if isinstance(newest.get("date"), int) else now_ms
        if not source.get("lastKey"):
            source["lastKey"] = newest_key
            source["lastSeenAt"] = newest_time
            await self._save(guild_id, all_sources)
            return

        unseen: list[dict[str, Any]]
        if source["type"] == "twitch":
            cutoff = now_ms - CATCHUP_WINDOW_MS
            started = newest.get("date")
            unseen = (
                [dict(newest)]
                if source.get("lastKey") != newest_key
                and isinstance(started, int)
                and started >= cutoff
                and (not source.get("lastSeenAt") or started > int(source["lastSeenAt"]))
                else []
            )
        else:
            unseen = unseen_social_items(source, items, now_ms=now_ms)

        if not unseen:
            if source.get("lastKey") != newest_key:
                source["lastKey"] = newest_key
                source["lastSeenAt"] = newest_time
                await self._save(guild_id, all_sources)
            else:
                await self._save(guild_id, all_sources)
            return

        for item in unseen:
            await self._send_item(guild_id, source, item)
            source["lastKey"] = str(item.get("key") or "")
            source["lastSeenAt"] = item.get("date") if isinstance(item.get("date"), int) else now_ms
            await self._save(guild_id, all_sources)
            await asyncio.sleep(0.75)

    async def _admin(self, ctx: Any) -> bool:
        if getattr(ctx, "guild", None) is None:
            await _respond(ctx, "❌ Command hanya tersedia dalam server.")
            return False
        if not _is_manage_guild(ctx):
            await _respond(ctx, "❌ Command ini memerlukan permission Manage Server.")
            return False
        return True

    def register_commands(self, bot: Any, bridge: Any) -> None:
        self.bot = bot
        discord = self.discord

        @bot.bridge_group(
            name="social",
            description="Notifikasi YouTube, Twitch dan GitHub melalui link",
            invoke_without_command=True,
        )
        @bridge.map_to("list")
        async def social_list(ctx: Any) -> None:
            if not await self._admin(ctx):
                return
            guild_id = ctx.guild.id
            sources = await self._state(guild_id)
            rows = [
                f"{index}. **{item['type'].upper()}** — {item['url'] or item['source']} → <#{item['channelId']}>"
                + (f" • <@&{item['roleId']}>" if item.get("roleId") else "")
                + (" • ⚠️" if item.get("lastError") else "")
                for index, item in enumerate(sources, 1)
            ]
            await _respond(ctx, "\n".join(rows[:30])[:1900] or "Tiada sumber sosial.")

        @social_list.command(name="add", description="Tambah channel, profil atau repository")
        @bridge.bridge_option("link", str, description="Link YouTube, Twitch atau GitHub", min_length=8, max_length=2048)
        @bridge.bridge_option("channel", discord.TextChannel, description="Channel notifikasi")
        @bridge.bridge_option("role", discord.Role, description="Role untuk di-ping (pilihan)", required=False)
        async def social_add(ctx: Any, link: str, channel: Any, role: Any = None) -> None:
            if not await self._admin(ctx):
                return
            await self._defer(ctx)
            try:
                parsed = parse_social_link(link)
                if parsed["type"] == "youtube":
                    parsed = await self.sources.resolve_youtube(parsed["url"])
                current = await self._state(ctx.guild.id)
                if any(
                    row["type"] == parsed["type"] and row["source"].lower() == parsed["source"].lower()
                    for row in current
                ):
                    raise ValueError("Sumber itu sudah ditambah.")
                if len(current) >= MAX_SOURCES_PER_GUILD:
                    raise ValueError("Had sumber sosial bagi satu server ialah 50.")
                source = {
                    **parsed,
                    "channelId": str(channel.id),
                    "roleId": str(role.id) if role is not None else None,
                    "lastKey": None,
                    "lastSeenAt": None,
                    "lastCheckedAt": None,
                    "lastError": None,
                }
                items = await self.sources.get_items(source)
                if items:
                    source["lastKey"] = str(items[0].get("key") or "")
                    source["lastSeenAt"] = items[0].get("date") if isinstance(items[0].get("date"), int) else int(time.time() * 1000)
                elif source["type"] == "twitch":
                    source["lastKey"] = "offline"
                    source["lastSeenAt"] = int(time.time() * 1000)
                current.append(source)
                await self._save(ctx.guild.id, current)
                await self._edit(ctx, f"✅ **{source['type'].upper()}** berjaya ditambah. Kandungan lama direkod sebagai baseline tanpa dihantar.")
            except Exception as error:
                self.logger.exception("[Social] Gagal tambah sumber.")
                await self._edit(ctx, f"❌ {_short(error, 220)}")

        @social_list.command(name="remove", description="Buang sumber sosial")
        @bridge.bridge_option("id", int, description="ID daripada /social list", min_value=1)
        async def social_remove(ctx: Any, id: int) -> None:
            if not await self._admin(ctx):
                return
            current = await self._state(ctx.guild.id)
            index = id - 1
            if index < 0 or index >= len(current):
                await _respond(ctx, "❌ ID sumber tidak dijumpai.")
                return
            current.pop(index)
            await self._save(ctx.guild.id, current)
            await _respond(ctx, "✅ Sumber sosial dibuang.")

        @social_list.command(name="test", description="Uji sumber sosial")
        @bridge.bridge_option("id", int, description="ID daripada /social list", min_value=1)
        async def social_test(ctx: Any, id: int) -> None:
            if not await self._admin(ctx):
                return
            await self._defer(ctx)
            current = await self._state(ctx.guild.id)
            index = id - 1
            if index < 0 or index >= len(current):
                await self._edit(ctx, "❌ ID sumber tidak dijumpai.")
                return
            source = current[index]
            try:
                items = await self.sources.get_items(source)
                if not items:
                    await self._edit(ctx, "ℹ️ Channel Twitch sedang offline; tiada kad LIVE untuk diuji.")
                    return
                await self._send_item(ctx.guild.id, source, items[0], test=True)
                await self._edit(ctx, "✅ Notifikasi ujian dihantar.")
            except Exception as error:
                self.logger.exception("[Social] Ujian sumber gagal.")
                await self._edit(ctx, f"❌ {_short(error, 220)}")

    async def _defer(self, ctx: Any) -> None:
        if getattr(ctx, "is_app", False):
            defer = getattr(ctx, "defer", None)
            if callable(defer):
                await defer(ephemeral=True)

    async def _edit(self, ctx: Any, content: str) -> None:
        edit = getattr(ctx, "edit", None)
        if getattr(ctx, "is_app", False) and callable(edit):
            await edit(content)
        else:
            await _respond(ctx, content)


def register_social_commands(
    bot: Any,
    bridge: Any,
    store: Any,
    feed_store: NotificationFeedStore,
    settings: Any,
    logger: logging.Logger,
    *,
    discord_module: Any,
    notification_runtime: Any = None,
) -> SocialIntegrationsRuntime:
    runtime = SocialIntegrationsRuntime(
        store,
        feed_store,
        settings,
        logger,
        discord_module=discord_module,
        notification_runtime=notification_runtime,
    )
    runtime.register_commands(bot, bridge)
    return runtime
