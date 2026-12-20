"""AniList airing and MyAnimeList News Discord integration runtime."""
from __future__ import annotations

import asyncio
import copy
import logging
import time
from collections.abc import Mapping
from datetime import datetime, timezone
from typing import Any

from core.anime_data import anime_title, anime_url, is_final_episode, plain, safe
from runtime.commands import _is_manage_guild, _respond
from services.anilist import AniListClient
from services.mal_news import (
    CATCHUP_WINDOW_MS,
    TAG_GROUPS,
    MalNewsClient,
    article_url,
    item_id as mal_item_id,
    normalize_tags,
    tag_text,
)

POLL_INTERVAL_SECONDS = 60.0
MAL_POLL_INTERVAL_SECONDS = 10 * 60.0
DEDUP_RETENTION_MS = 45 * 24 * 60 * 60 * 1000
_SNOWFLAKE_MIN = 10**16
_SNOWFLAKE_MAX = 10**20


def _snowflake(value: object) -> str | None:
    text = str(value or "")
    if not text.isdigit():
        return None
    try:
        numeric = int(text)
    except ValueError:
        return None
    return text if _SNOWFLAKE_MIN <= numeric < _SNOWFLAKE_MAX else None


def _short(value: object, maximum: int) -> str:
    text = str(value or "").strip()
    return text if len(text) <= maximum else text[: maximum - 1].rstrip() + "…"


def _nonnegative_int(value: object, *, maximum: int = 2_147_483_647) -> int:
    if isinstance(value, bool):
        return 0
    try:
        number = int(value)
    except (TypeError, ValueError, OverflowError):
        return 0
    return max(0, min(maximum, number))


def _timestamp_map(value: object, *, maximum: int) -> dict[str, int]:
    if not isinstance(value, Mapping):
        return {}
    cleaned: dict[str, int] = {}
    for raw_key, raw_time in list(value.items())[-maximum:]:
        key = _short(raw_key, 256)
        try:
            timestamp = int(raw_time)
        except (TypeError, ValueError, OverflowError):
            continue
        if key and timestamp > 0:
            cleaned[key] = timestamp
    return cleaned


def normalize_anime_state(value: object) -> dict[str, Any]:
    """Normalize the Node.js guild.anime JSON shape without dropping user data."""
    state = copy.deepcopy(dict(value)) if isinstance(value, Mapping) else {}
    state["channelId"] = _snowflake(state.get("channelId"))
    state["roleId"] = _snowflake(state.get("roleId"))

    subscriptions: list[dict[str, Any]] = []
    seen_ids: set[int] = set()
    raw_subscriptions = state.get("subscriptions")
    if isinstance(raw_subscriptions, list):
        for item in raw_subscriptions[:500]:
            if not isinstance(item, Mapping):
                continue
            raw_id = item.get("id")
            if isinstance(raw_id, bool):
                continue
            try:
                media_id = int(raw_id)
            except (TypeError, ValueError, OverflowError):
                continue
            if media_id <= 0 or media_id in seen_ids:
                continue
            subscriptions.append({
                "id": media_id,
                "title": _short(item.get("title") or f"AniList #{media_id}", 160),
                "addedBy": _snowflake(item.get("addedBy")) or "",
                "addedAt": _nonnegative_int(item.get("addedAt"), maximum=9_223_372_036_854_775_807),
            })
            seen_ids.add(media_id)
    state["subscriptions"] = subscriptions
    state["sent"] = _timestamp_map(state.get("sent"), maximum=5000)

    user_subscriptions: dict[str, list[dict[str, Any]]] = {}
    raw_users = state.get("userSubscriptions")
    if isinstance(raw_users, Mapping):
        for raw_user_id, raw_list in list(raw_users.items())[:1000]:
            user_id = _snowflake(raw_user_id)
            if not user_id or not isinstance(raw_list, list):
                continue
            rows: list[dict[str, Any]] = []
            row_ids: set[int] = set()
            for item in raw_list[:100]:
                if not isinstance(item, Mapping) or not _snowflake(item.get("channelId")):
                    continue
                raw_id = item.get("id")
                if isinstance(raw_id, bool):
                    continue
                try:
                    media_id = int(raw_id)
                except (TypeError, ValueError, OverflowError):
                    continue
                if media_id <= 0 or media_id in row_ids:
                    continue
                rows.append({
                    "id": media_id,
                    "title": _short(item.get("title") or f"AniList #{media_id}", 160),
                    "channelId": str(item["channelId"]),
                    "addedAt": max(0, _nonnegative_int(item.get("addedAt"), maximum=9_223_372_036_854_775_807)),
                })
                row_ids.add(media_id)
            if rows:
                user_subscriptions[user_id] = rows
    state["userSubscriptions"] = user_subscriptions
    state["userSent"] = _timestamp_map(state.get("userSent"), maximum=20_000)
    return state


def normalize_mal_state(value: object) -> dict[str, Any]:
    """Normalize the Node.js guild.malNews checkpoint contract."""
    state = copy.deepcopy(dict(value)) if isinstance(value, Mapping) else {}
    state["channelId"] = _snowflake(state.get("channelId"))
    state["roleId"] = _snowflake(state.get("roleId"))
    raw_guid = state.get("lastGuid")
    state["lastGuid"] = _short(raw_guid, 2048) or None
    try:
        timestamp = int(state.get("lastSeenAt") or 0)
    except (TypeError, ValueError, OverflowError):
        timestamp = 0
    state["lastSeenAt"] = timestamp if timestamp > 0 else None
    return state


def _channel(guild: Any, channel_id: object) -> Any:
    try:
        identifier = int(channel_id)
    except (TypeError, ValueError, OverflowError):
        return None
    getter = getattr(guild, "get_channel", None)
    if callable(getter):
        channel = getter(identifier)
        if channel is not None:
            return channel
    channels = getattr(guild, "channels", None)
    cache = getattr(channels, "cache", None)
    return cache.get(identifier) if cache is not None else None


def _is_text_channel(channel: Any) -> bool:
    if channel is None or not callable(getattr(channel, "send", None)):
        return False
    predicate = getattr(channel, "is_text_based", None)
    return bool(predicate()) if callable(predicate) else not callable(getattr(channel, "connect", None))


def _guild(client: Any, guild_id: object) -> Any:
    getter = getattr(client, "get_guild", None)
    if callable(getter):
        try:
            found = getter(int(guild_id))
        except (TypeError, ValueError, OverflowError):
            found = None
        if found is not None:
            return found
    return next(
        (item for item in getattr(client, "guilds", []) or [] if str(getattr(item, "id", "")) == str(guild_id)),
        None,
    )


def _allowed_mentions(discord: Any, *, user: bool = False, role: bool = False) -> Any:
    allowed = getattr(discord, "AllowedMentions", None)
    if allowed is None:
        return None
    if not user and not role:
        return allowed.none()
    return allowed(everyone=False, users=user, roles=role, replied_user=False)


def _link_view(discord: Any, links: list[tuple[str, str]]) -> Any:
    ui = getattr(discord, "ui", None)
    view_type = getattr(ui, "View", None)
    button_type = getattr(ui, "Button", None)
    styles = getattr(discord, "ButtonStyle", None)
    link_style = getattr(styles, "link", None) if styles is not None else None
    if not callable(view_type) or not callable(button_type) or link_style is None:
        return None
    view = view_type(timeout=180)
    for label, url in links:
        view.add_item(button_type(style=link_style, label=label, url=url))
    return view


def _anime_links(media: Mapping[str, Any]) -> list[tuple[str, str]]:
    links: list[tuple[str, str]] = []
    url = anime_url(media)
    if url:
        links.append(("AniList", url))
    mal_id = media.get("idMal")
    if isinstance(mal_id, int) and not isinstance(mal_id, bool) and mal_id > 0:
        links.append(("MAL", f"https://myanimelist.net/anime/{mal_id}"))
    return links


class AnimeIntegrationsRuntime:
    """Own persistent AniList/MAL feed state, polling and Discord commands."""

    def __init__(
        self,
        store: Any,
        logger: logging.Logger,
        *,
        discord_module: Any,
        anilist_client: AniListClient | None = None,
        mal_client: MalNewsClient | None = None,
        poll_interval: float = POLL_INTERVAL_SECONDS,
        mal_poll_interval: float = MAL_POLL_INTERVAL_SECONDS,
    ) -> None:
        self.store = store
        self.logger = logger
        self.discord = discord_module
        self.anilist = anilist_client or AniListClient()
        self.mal = mal_client or MalNewsClient()
        self.poll_interval = max(15.0, float(poll_interval))
        self.mal_poll_interval = max(60.0, float(mal_poll_interval))
        self.client: Any = None
        self.bot: Any = None
        self._poll_task: asyncio.Task[None] | None = None
        self._poll_lock = asyncio.Lock()
        self._last_mal_poll = 0.0
        self._closing = False

    async def _guild_state(self, guild_id: object, feature: str) -> dict[str, Any]:
        guild_data = await asyncio.to_thread(self.store.guild, guild_id)
        if feature == "anime":
            return normalize_anime_state(guild_data.get("anime"))
        return normalize_mal_state(guild_data.get("malNews"))

    async def _save_state(self, guild_id: object, feature: str, state: Mapping[str, Any]) -> None:
        await asyncio.to_thread(
            self.store.update_guild_fields,
            guild_id,
            {feature: copy.deepcopy(dict(state))},
        )

    async def on_ready(self, client: Any) -> None:
        self.client = client
        self._closing = False
        if self._poll_task is None or self._poll_task.done():
            self._poll_task = asyncio.create_task(
                self._poll_loop(),
                name="kirin-anime-integrations-poller",
            )

    async def on_resumed(self) -> None:
        if self.client is not None and (self._poll_task is None or self._poll_task.done()):
            await self.on_ready(self.client)

    async def shutdown(self) -> None:
        self._closing = True
        task = self._poll_task
        self._poll_task = None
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
                    self.logger.exception("[Anime] Polling integrations gagal.")
                await asyncio.sleep(self.poll_interval)
        except asyncio.CancelledError:
            raise

    async def poll_once(self) -> None:
        if self.client is None or self._poll_lock.locked():
            return
        async with self._poll_lock:
            try:
                await self._poll_anilist()
            except asyncio.CancelledError:
                raise
            except Exception:
                self.logger.exception("[AniList] Poll sumber gagal; MAL tetap diteruskan.")

            now = time.monotonic()
            if now - self._last_mal_poll >= self.mal_poll_interval:
                self._last_mal_poll = now
                try:
                    await self._poll_mal_news()
                except asyncio.CancelledError:
                    raise
                except Exception:
                    self.logger.exception("[MAL News] Poll sumber gagal.")

    async def _guild_ids(self, feature: str) -> list[str]:
        root = await asyncio.to_thread(self.store.read)
        guilds = root.get("guilds") if isinstance(root, Mapping) else {}
        if not isinstance(guilds, Mapping):
            return []
        identifiers: list[str] = []
        for guild_id, data in guilds.items():
            if not isinstance(data, Mapping):
                continue
            state = data.get(feature)
            if not isinstance(state, Mapping):
                continue
            if feature == "anime":
                personal = state.get("userSubscriptions")
                has_personal = isinstance(personal, Mapping) and any(
                    isinstance(items, list) and bool(items) for items in personal.values()
                )
                if state.get("channelId") or has_personal:
                    identifiers.append(str(guild_id))
            elif state.get("channelId"):
                identifiers.append(str(guild_id))
        return identifiers

    async def _poll_anilist(self) -> None:
        guild_ids = await self._guild_ids("anime")
        if not guild_ids:
            return
        schedules = await self.anilist.recent_schedules()
        if not schedules:
            return
        now_ms = int(time.time() * 1000)
        for guild_id in guild_ids:
            try:
                await self._poll_anilist_guild(guild_id, schedules, now_ms)
            except asyncio.CancelledError:
                raise
            except Exception:
                self.logger.exception("[AniList] Poll gagal untuk guild %s.", guild_id)

    async def _poll_anilist_guild(
        self,
        guild_id: str,
        schedules: list[dict[str, Any]],
        now_ms: int,
    ) -> None:
        guild = _guild(self.client, guild_id)
        if guild is None:
            return
        state = await self._guild_state(guild_id, "anime")
        channel = _channel(guild, state.get("channelId")) if state.get("channelId") else None
        if _is_text_channel(channel):
            wanted = {item["id"] for item in state["subscriptions"]}
            for schedule in schedules:
                media = schedule.get("media", {})
                media_id = media.get("id") if isinstance(media, Mapping) else None
                if wanted and media_id not in wanted:
                    continue
                schedule_id = str(schedule["id"])
                if schedule_id in state["sent"]:
                    continue
                await self._send_airing_card(channel, schedule, role_id=state.get("roleId"))
                state["sent"][schedule_id] = now_ms
                if is_final_episode(schedule):
                    state["subscriptions"] = [
                        item for item in state["subscriptions"] if item["id"] != media_id
                    ]
                await self._save_state(guild_id, "anime", state)

        for user_id, subscriptions in list(state["userSubscriptions"].items()):
            if not subscriptions:
                continue
            wanted = {item["id"]: item for item in subscriptions}
            for schedule in schedules:
                media = schedule.get("media", {})
                media_id = media.get("id") if isinstance(media, Mapping) else None
                subscription = wanted.get(media_id)
                if subscription is None:
                    continue
                sent_key = f"{user_id}:{schedule['id']}"
                if sent_key in state["userSent"]:
                    continue
                target = _channel(guild, subscription.get("channelId"))
                if not _is_text_channel(target):
                    continue
                await self._send_airing_card(target, schedule, user_id=user_id)
                state["userSent"][sent_key] = now_ms
                if is_final_episode(schedule):
                    state["userSubscriptions"][user_id] = [
                        item for item in subscriptions if item["id"] != media_id
                    ]
                await self._save_state(guild_id, "anime", state)

        cutoff = now_ms - DEDUP_RETENTION_MS
        state["sent"] = {key: value for key, value in state["sent"].items() if value >= cutoff}
        state["userSent"] = {key: value for key, value in state["userSent"].items() if value >= cutoff}
        await self._save_state(guild_id, "anime", state)

    async def _send_airing_card(
        self,
        channel: Any,
        schedule: Mapping[str, Any],
        *,
        user_id: object = None,
        role_id: object = None,
        test: bool = False,
    ) -> None:
        media = schedule.get("media") if isinstance(schedule.get("media"), Mapping) else {}
        final = is_final_episode(schedule)
        title = safe(anime_title(media), 220)
        title_data = media.get("title") if isinstance(media.get("title"), Mapping) else {}
        romaji = title_data.get("romaji")
        episode = max(1, int(schedule.get("episode") or 1))
        total = media.get("episodes")
        total_text = str(total) if isinstance(total, int) and total > 0 else "?"
        details = "Episod akhir telah ditayangkan." if final else (
            "Episod baharu untuk anime yang kau ikuti." if user_id else "Episod baharu telah ditayangkan."
        )
        embed = self.discord.Embed(
            title=_short(plain(title), 256),
            url=anime_url(media),
            description=f"Episod **{episode:02d} / {total_text}**\n{details}",
            colour=0x57A477 if final else 0x4169E1,
        )
        event = "Episod akhir" if final else "Reminder kau" if user_id else "Episod baru"
        embed.set_author(name=f"AniList Feed · {event}{' · TEST' if test else ''}")
        if isinstance(romaji, str) and romaji and plain(romaji) != plain(anime_title(media)):
            embed.add_field(name="Romaji", value=safe(romaji, 150), inline=False)
        timestamp = int(schedule.get("airingAt") or 0)
        if timestamp > 0:
            embed.timestamp = datetime.fromtimestamp(timestamp, tz=timezone.utc)
        cover = media.get("coverImage")
        cover_url = cover.get("large") if isinstance(cover, Mapping) else None
        if isinstance(cover_url, str) and cover_url.startswith("https://") and len(cover_url) <= 2048:
            embed.set_thumbnail(url=cover_url)
        embed.set_footer(text="Data daripada AniList")

        links = _anime_links(media)
        view = _link_view(self.discord, links) if links else None
        content = f"<@{user_id}>" if user_id else f"<@&{role_id}>" if role_id else None
        allowed = _allowed_mentions(self.discord, user=bool(user_id), role=bool(role_id))
        kwargs: dict[str, Any] = {"embed": embed, "allowed_mentions": allowed}
        if content:
            kwargs["content"] = content
        if view is not None:
            kwargs["view"] = view
        await channel.send(**kwargs)

    async def _poll_mal_news(self) -> None:
        guild_ids = await self._guild_ids("malNews")
        if not guild_ids:
            return
        items = await self.mal.latest()
        if not items:
            return
        now_ms = int(time.time() * 1000)
        newest = items[0]
        newest_id = mal_item_id(newest)
        newest_time = int(newest.get("publishedAt") or now_ms)
        cutoff = now_ms - CATCHUP_WINDOW_MS
        for guild_id in guild_ids:
            try:
                await self._poll_mal_guild(guild_id, items, newest_id, newest_time, cutoff)
            except asyncio.CancelledError:
                raise
            except Exception:
                self.logger.exception("[MAL News] Poll gagal untuk guild %s.", guild_id)

    async def _poll_mal_guild(
        self,
        guild_id: str,
        items: list[dict[str, Any]],
        newest_id: str,
        newest_time: int,
        cutoff: int,
    ) -> None:
        guild = _guild(self.client, guild_id)
        if guild is None:
            return
        state = await self._guild_state(guild_id, "malNews")
        channel = _channel(guild, state.get("channelId"))
        if not _is_text_channel(channel):
            return

        if (not state.get("lastGuid") and not state.get("lastSeenAt")) or state.get("lastGuid") == "baseline_pending":
            state["lastGuid"] = newest_id
            state["lastSeenAt"] = newest_time
            await self._save_state(guild_id, "malNews", state)
            return

        position = next(
            (index for index, item in enumerate(items) if mal_item_id(item) == state.get("lastGuid")),
            -1,
        )
        if not state.get("lastSeenAt") and position >= 0:
            state["lastSeenAt"] = items[position].get("publishedAt")
            await self._save_state(guild_id, "malNews", state)

        if position >= 0:
            candidates = items[:position]
        elif state.get("lastSeenAt"):
            candidates = [
                item for item in items
                if item.get("publishedAt") is not None and item["publishedAt"] > state["lastSeenAt"]
            ]
        else:
            candidates = items

        fresh = [
            item for item in candidates
            if item.get("publishedAt") is not None and item["publishedAt"] >= cutoff
        ]
        fresh.reverse()
        for item in fresh:
            enriched = await self.mal.enrich(item)
            await self._send_mal_card(channel, enriched, role_id=state.get("roleId"))
            state["lastGuid"] = mal_item_id(item)
            state["lastSeenAt"] = int(item.get("publishedAt") or int(time.time() * 1000))
            await self._save_state(guild_id, "malNews", state)
            await asyncio.sleep(0.75)

        if not fresh and state.get("lastGuid") != newest_id:
            state["lastGuid"] = newest_id
            state["lastSeenAt"] = newest_time
            await self._save_state(guild_id, "malNews", state)

    async def _send_mal_card(
        self,
        channel: Any,
        item: Mapping[str, Any],
        *,
        role_id: object = None,
        test: bool = False,
    ) -> None:
        url = article_url(item.get("link")) or article_url(item.get("guid")) or "https://myanimelist.net/news"
        tags = normalize_tags(item.get("tags"))
        group = next((TAG_GROUPS.get(tag["group"]) for tag in tags if tag.get("group") in TAG_GROUPS), None)
        description = safe(item.get("description") or "Buka artikel untuk membaca berita penuh.", 320)
        labels = safe(tag_text(tags), 600) if tags else ""
        if labels:
            description += f"\n\n{labels}"
        embed = self.discord.Embed(
            title=_short(plain(item.get("title") or "Berita anime terbaru"), 256),
            url=url,
            description=description,
            colour=group["color"] if group else 0x2E51A2,
        )
        embed.set_author(name=f"MyAnimeList News{' · TEST' if test else ''}")
        published = item.get("publishedAt")
        if published:
            embed.timestamp = datetime.fromtimestamp(int(published) / 1000, tz=timezone.utc)
        thumbnail = item.get("thumbnail")
        if isinstance(thumbnail, str) and thumbnail.startswith("https://") and len(thumbnail) <= 2048:
            embed.set_thumbnail(url=thumbnail)
        embed.set_footer(text=f"MyAnimeList · {group['name'] if group else 'RSS News'}")
        view = _link_view(self.discord, [("Baca di MAL", url)])
        kwargs: dict[str, Any] = {
            "embed": embed,
            "allowed_mentions": _allowed_mentions(self.discord, role=bool(role_id)),
        }
        if role_id:
            kwargs["content"] = f"<@&{role_id}>"
        if view is not None:
            kwargs["view"] = view
        await channel.send(**kwargs)

    def register_commands(self, bot: Any, bridge: Any) -> None:
        self.bot = bot
        discord = self.discord

        @bot.bridge_group(name="anilist", description="Kelola feed dan reminder AniList", invoke_without_command=True)
        @bridge.map_to("list")
        async def anilist_list(ctx: Any) -> None:
            await self._command_anilist_list(ctx)

        @anilist_list.command(name="setchannel", description="Tetapkan channel notifikasi AniList")
        @bridge.bridge_option("channel", discord.TextChannel, description="Channel tujuan")
        async def anilist_set_channel(ctx: Any, channel: Any) -> None:
            if not await self._admin(ctx):
                return
            guild_id = ctx.guild.id
            state = await self._guild_state(guild_id, "anime")
            state["channelId"] = str(channel.id)
            await self._save_state(guild_id, "anime", state)
            await _respond(ctx, "✅ Channel AniList disimpan. Langganan kosong menghantar semua anime Jepun bukan dewasa.")

        @anilist_list.command(name="removechannel", description="Matikan feed AniList server")
        async def anilist_remove_channel(ctx: Any) -> None:
            if not await self._admin(ctx):
                return
            state = await self._guild_state(ctx.guild.id, "anime")
            state["channelId"] = None
            await self._save_state(ctx.guild.id, "anime", state)
            await _respond(ctx, "✅ Feed AniList dimatikan.")

        @anilist_list.command(name="setrole", description="Tetapkan role ping AniList")
        @bridge.bridge_option("role", discord.Role, description="Role notifikasi")
        async def anilist_set_role(ctx: Any, role: Any) -> None:
            if not await self._admin(ctx):
                return
            state = await self._guild_state(ctx.guild.id, "anime")
            state["roleId"] = str(role.id)
            await self._save_state(ctx.guild.id, "anime", state)
            await _respond(ctx, "✅ Role ping AniList disimpan.")

        @anilist_list.command(name="removerole", description="Buang role ping AniList")
        async def anilist_remove_role(ctx: Any) -> None:
            if not await self._admin(ctx):
                return
            state = await self._guild_state(ctx.guild.id, "anime")
            state["roleId"] = None
            await self._save_state(ctx.guild.id, "anime", state)
            await _respond(ctx, "✅ Role ping AniList dibuang.")

        @anilist_list.command(name="add", description="Langgan anime menggunakan ID AniList")
        @bridge.bridge_option("id", int, description="ID anime pada AniList", min_value=1)
        async def anilist_add(ctx: Any, id: int) -> None:
            if not await self._admin(ctx):
                return
            try:
                media = await self.anilist.find_anime(id)
                if not isinstance(media, Mapping) or media.get("type") != "ANIME":
                    raise ValueError("ID itu bukan anime.")
                if media.get("isAdult") is True or media.get("countryOfOrigin") != "JP":
                    raise ValueError("Hanya anime Jepun bukan dewasa disokong.")
                state = await self._guild_state(ctx.guild.id, "anime")
                if any(item["id"] == id for item in state["subscriptions"]):
                    raise ValueError("Anime itu sudah dilanggan.")
                state["subscriptions"].append({
                    "id": id,
                    "title": anime_title(media),
                    "addedBy": str(ctx.author.id),
                    "addedAt": int(time.time() * 1000),
                })
                await self._save_state(ctx.guild.id, "anime", state)
                await _respond(ctx, f"✅ {safe(anime_title(media), 160)} ditambah ke langganan.")
            except Exception as error:
                self.logger.exception("[AniList] Gagal tambah langganan.")
                await _respond(ctx, f"❌ {_short(error, 200)}")

        @anilist_list.command(name="remove", description="Buang anime daripada langganan server")
        @bridge.bridge_option("id", int, description="ID anime pada AniList", min_value=1)
        async def anilist_remove(ctx: Any, id: int) -> None:
            if not await self._admin(ctx):
                return
            state = await self._guild_state(ctx.guild.id, "anime")
            before = len(state["subscriptions"])
            state["subscriptions"] = [item for item in state["subscriptions"] if item["id"] != id]
            if len(state["subscriptions"]) == before:
                await _respond(ctx, "❌ ID itu tiada dalam langganan.")
                return
            await self._save_state(ctx.guild.id, "anime", state)
            await _respond(ctx, "✅ Anime dibuang daripada langganan.")

        @anilist_list.command(name="clear", description="Kosongkan semua langganan server")
        async def anilist_clear(ctx: Any) -> None:
            if not await self._admin(ctx):
                return
            state = await self._guild_state(ctx.guild.id, "anime")
            state["subscriptions"] = []
            await self._save_state(ctx.guild.id, "anime", state)
            await _respond(ctx, "✅ Langganan dikosongkan. Feed kembali menghantar semua anime Jepun bukan dewasa.")

        @anilist_list.command(name="test", description="Hantar contoh kad feed AniList")
        async def anilist_test(ctx: Any) -> None:
            if not await self._admin(ctx):
                return
            state = await self._guild_state(ctx.guild.id, "anime")
            channel = _channel(ctx.guild, state.get("channelId"))
            if not _is_text_channel(channel):
                await _respond(ctx, "❌ Tetapkan channel AniList dahulu.")
                return
            try:
                media_id = state["subscriptions"][0]["id"] if state["subscriptions"] else 21
                media = await self.anilist.find_anime(media_id)
                if not isinstance(media, Mapping):
                    raise ValueError("Maklumat anime tidak dijumpai.")
                await self._send_airing_card(
                    channel,
                    {"airingAt": int(time.time()), "episode": 1, "media": media},
                    role_id=state.get("roleId"),
                    test=True,
                )
                await _respond(ctx, "✅ Kad ujian AniList dihantar.")
            except Exception as error:
                self.logger.exception("[AniList] Ujian feed gagal.")
                await _respond(ctx, f"❌ {_short(error, 200)}")

        @anilist_list.command(name="follow", description="Ikut anime untuk reminder peribadi")
        @bridge.bridge_option("id", int, description="ID anime pada AniList", min_value=1)
        async def anilist_follow(ctx: Any, id: int) -> None:
            if ctx.guild is None or not _is_text_channel(ctx.channel):
                await _respond(ctx, "❌ Reminder hanya tersedia dalam channel teks server.")
                return
            try:
                media = await self.anilist.find_anime(id)
                if not isinstance(media, Mapping) or media.get("type") != "ANIME":
                    raise ValueError("ID itu bukan anime.")
                if media.get("isAdult") is True or media.get("countryOfOrigin") != "JP":
                    raise ValueError("Reminder hanya menyokong anime Jepun bukan dewasa.")
                state = await self._guild_state(ctx.guild.id, "anime")
                user_id = str(ctx.author.id)
                subscriptions = state["userSubscriptions"].setdefault(user_id, [])
                if any(item["id"] == id for item in subscriptions):
                    raise ValueError("Anime itu sudah ada dalam reminder kamu.")
                title = anime_title(media)
                subscriptions.append({
                    "id": id,
                    "title": title,
                    "channelId": str(ctx.channel.id),
                    "addedAt": int(time.time() * 1000),
                })
                await self._save_state(ctx.guild.id, "anime", state)
                await _respond(ctx, f"✅ Reminder peribadi untuk {safe(title, 160)} disimpan di {ctx.channel.mention}.")
            except Exception as error:
                self.logger.exception("[AniList] Gagal menyimpan reminder peribadi.")
                await _respond(ctx, f"❌ {_short(error, 200)}")

        @anilist_list.command(name="unfollow", description="Buang reminder peribadi")
        @bridge.bridge_option("id", int, description="ID anime pada AniList", min_value=1)
        async def anilist_unfollow(ctx: Any, id: int) -> None:
            if ctx.guild is None:
                await _respond(ctx, "❌ Command hanya tersedia dalam server.")
                return
            user_id = str(ctx.author.id)
            state = await self._guild_state(ctx.guild.id, "anime")
            subscriptions = state["userSubscriptions"].get(user_id, [])
            kept = [item for item in subscriptions if item["id"] != id]
            if len(kept) == len(subscriptions):
                await _respond(ctx, "❌ Anime itu tiada dalam reminder kamu.")
                return
            if kept:
                state["userSubscriptions"][user_id] = kept
            else:
                state["userSubscriptions"].pop(user_id, None)
            await self._save_state(ctx.guild.id, "anime", state)
            await _respond(ctx, "✅ Reminder peribadi dibuang.")

        @anilist_list.command(name="mylist", description="Lihat reminder anime peribadi kamu")
        async def anilist_mylist(ctx: Any) -> None:
            if ctx.guild is None:
                await _respond(ctx, "❌ Command hanya tersedia dalam server.")
                return
            state = await self._guild_state(ctx.guild.id, "anime")
            subscriptions = state["userSubscriptions"].get(str(ctx.author.id), [])
            if not subscriptions:
                await _respond(ctx, "Belum ada reminder peribadi. Gunakan /anilist follow.")
                return
            rows = [
                f"{index}. {safe(item['title'], 120)} — AniList {item['id']} · <#{item['channelId']}>"
                for index, item in enumerate(subscriptions, 1)
            ]
            await _respond(ctx, "**Reminder anime kamu**\n" + "\n".join(rows[:25]))

        @bot.bridge_group(name="malnews", description="Kelola berita MyAnimeList", invoke_without_command=True)
        @bridge.map_to("status")
        async def malnews_status(ctx: Any) -> None:
            await self._command_mal_status(ctx)

        @malnews_status.command(name="setchannel", description="Tetapkan channel berita MAL")
        @bridge.bridge_option("channel", discord.TextChannel, description="Channel tujuan")
        async def malnews_set_channel(ctx: Any, channel: Any) -> None:
            if not await self._admin(ctx):
                return
            state = await self._guild_state(ctx.guild.id, "malNews")
            state["channelId"] = str(channel.id)
            await self._save_state(ctx.guild.id, "malNews", state)
            await _respond(ctx, "✅ Channel berita MyAnimeList disimpan.")

        @malnews_status.command(name="removechannel", description="Matikan berita MAL")
        async def malnews_remove_channel(ctx: Any) -> None:
            if not await self._admin(ctx):
                return
            state = await self._guild_state(ctx.guild.id, "malNews")
            state["channelId"] = None
            await self._save_state(ctx.guild.id, "malNews", state)
            await _respond(ctx, "✅ Berita MyAnimeList dimatikan.")

        @malnews_status.command(name="setrole", description="Tetapkan role ping berita MAL")
        @bridge.bridge_option("role", discord.Role, description="Role notifikasi")
        async def malnews_set_role(ctx: Any, role: Any) -> None:
            if not await self._admin(ctx):
                return
            state = await self._guild_state(ctx.guild.id, "malNews")
            state["roleId"] = str(role.id)
            await self._save_state(ctx.guild.id, "malNews", state)
            await _respond(ctx, "✅ Role ping berita MAL disimpan.")

        @malnews_status.command(name="removerole", description="Buang role ping berita MAL")
        async def malnews_remove_role(ctx: Any) -> None:
            if not await self._admin(ctx):
                return
            state = await self._guild_state(ctx.guild.id, "malNews")
            state["roleId"] = None
            await self._save_state(ctx.guild.id, "malNews", state)
            await _respond(ctx, "✅ Role ping berita MAL dibuang.")

        @malnews_status.command(name="test", description="Hantar berita MAL terbaru sebagai ujian")
        async def malnews_test(ctx: Any) -> None:
            if not await self._admin(ctx):
                return
            state = await self._guild_state(ctx.guild.id, "malNews")
            channel = _channel(ctx.guild, state.get("channelId"))
            if not _is_text_channel(channel):
                await _respond(ctx, "❌ Tetapkan channel berita MAL dahulu.")
                return
            try:
                items = await self.mal.latest()
                if not items:
                    raise ValueError("Feed MyAnimeList kosong.")
                item = await self.mal.enrich(items[0])
                await self._send_mal_card(channel, item, role_id=state.get("roleId"), test=True)
                await _respond(ctx, "✅ Kad berita ujian dihantar.")
            except Exception as error:
                self.logger.exception("[MAL News] Ujian feed gagal.")
                await _respond(ctx, f"❌ {_short(error, 200)}")

    async def _admin(self, ctx: Any) -> bool:
        if getattr(ctx, "guild", None) is None:
            await _respond(ctx, "❌ Command hanya tersedia dalam server.")
            return False
        if not _is_manage_guild(ctx):
            await _respond(ctx, "❌ Command ini memerlukan permission Manage Server.")
            return False
        return True

    async def _command_anilist_list(self, ctx: Any) -> None:
        if not await self._admin(ctx):
            return
        state = await self._guild_state(ctx.guild.id, "anime")
        mode = "anime terpilih" if state["subscriptions"] else "semua anime Jepun bukan dewasa"
        rows = [
            f"Channel: <#{state['channelId']}>" if state.get("channelId") else "Channel: belum ditetapkan",
            f"Role: <@&{state['roleId']}>" if state.get("roleId") else "Role: tiada",
            f"Mod: {mode}",
        ]
        rows.extend(
            f"{index}. {safe(item['title'], 120)} — AniList {item['id']}"
            for index, item in enumerate(state["subscriptions"], 1)
        )
        await _respond(ctx, "\n".join(rows[:30]))

    async def _command_mal_status(self, ctx: Any) -> None:
        if not await self._admin(ctx):
            return
        state = await self._guild_state(ctx.guild.id, "malNews")
        channel = f"<#{state['channelId']}>" if state.get("channelId") else "belum ditetapkan"
        role = f"<@&{state['roleId']}>" if state.get("roleId") else "tiada"
        latest = "sudah direkod" if state.get("lastGuid") else "belum direkod"
        await _respond(ctx, f"Channel: {channel}\nRole: {role}\nArtikel terakhir: {latest}")


def register_anime_commands(
    bot: Any,
    bridge: Any,
    store: Any,
    logger: logging.Logger,
    *,
    discord_module: Any,
) -> AnimeIntegrationsRuntime:
    runtime = AnimeIntegrationsRuntime(store, logger, discord_module=discord_module)
    runtime.register_commands(bot, bridge)
    return runtime
