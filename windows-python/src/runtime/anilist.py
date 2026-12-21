"""AniList airing and MyAnimeList News Discord integration runtime."""
from __future__ import annotations

import asyncio
import copy
import logging
import re
import time
from collections.abc import Mapping
from datetime import datetime, timezone
from typing import Any

from core.anime_data import anime_title, anime_url, format_label, https_url, is_final_episode, plain, safe, status_label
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


def _embed_colour(value: object, fallback: int = 0x4169E1) -> int:
    if isinstance(value, int) and not isinstance(value, bool) and 0 <= value <= 0xFFFFFF:
        return value
    if isinstance(value, str):
        raw = value.strip()
        if re.fullmatch(r"#[0-9a-fA-F]{6}", raw):
            return int(raw[1:], 16)
        if re.fullmatch(r"#[0-9a-fA-F]{3}", raw):
            return int("".join(char * 2 for char in raw[1:]), 16)
    return fallback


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

    @staticmethod
    def _is_components_v2(self, view: Any) -> bool:
        checker = getattr(view, "is_components_v2", None)
        if callable(checker):
            return bool(checker())
        return bool(getattr(view, "components_v2", False))

    def _airing_view(
        self, schedule: Mapping[str, Any], *, personal_user_id: object = None,
        role_id: object = None, test: bool = False,
    ) -> Any:
        """Create the matching AniList Components V2 feed card, with a legacy fallback."""
        ui = getattr(self.discord, "ui", None)
        designer = getattr(ui, "DesignerView", None)
        container_type = getattr(ui, "Container", None)
        text_type = getattr(ui, "TextDisplay", None)
        row_type = getattr(ui, "ActionRow", None)
        button_type = getattr(ui, "Button", None)
        styles = getattr(self.discord, "ButtonStyle", None)
        if not all(callable(value) for value in (designer, container_type, text_type, row_type, button_type)) or styles is None:
            return self._legacy_airing_view(schedule, personal_user_id=personal_user_id)
        media = schedule.get("media") if isinstance(schedule.get("media"), Mapping) else {}
        media_id = _nonnegative_int(media.get("id"))
        if media_id <= 0: return None
        final = is_final_episode(schedule)
        title = safe(anime_title(media), 160)
        title_data = media.get("title") if isinstance(media.get("title"), Mapping) else {}
        romaji = title_data.get("romaji")
        romaji_line = f"\n-# {safe(romaji, 140)}" if romaji and plain(romaji) != plain(title) else ""
        episode = max(1, _nonnegative_int(schedule.get("episode"), maximum=99999))
        total = _nonnegative_int(media.get("episodes"), maximum=99999)
        total_text = str(total) if total else "?"
        event = "Episod akhir" if final else "Reminder kau" if personal_user_id else "Episod baru"
        description = "Episod akhir telah ditayangkan." if final else "Episod baharu untuk anime yang kau ikuti." if personal_user_id else "Episod baharu telah ditayangkan."
        timestamp = _nonnegative_int(schedule.get("airingAt"), maximum=4_102_444_800)
        cover = media.get("coverImage") if isinstance(media.get("coverImage"), Mapping) else {}
        cover_url = cover.get("large")
        if not isinstance(cover_url, str) or not cover_url.startswith("https://"): cover_url = None
        mention_user, mention_role = str(personal_user_id or ""), str(role_id or "")
        link_buttons = [button_type(style=styles.link, label=label, url=url) for label, url in _anime_links(media)]
        info_button = button_type(style=styles.secondary, label="More Info", emoji="ℹ️", custom_id=f"anilist_feed:info:{media_id}")
        async def toggle_follow(interaction: Any) -> None:
            actor_id = str(getattr(getattr(interaction, "user", None), "id", ""))
            if mention_user and actor_id != mention_user:
                await interaction.response.send_message("❌ Reminder peribadi ini hanya boleh diurus oleh pemiliknya.", ephemeral=True)
                return
            guild, channel = getattr(interaction, "guild", None), getattr(interaction, "channel", None)
            if guild is None or channel is None:
                await interaction.response.send_message("❌ Reminder hanya tersedia dalam channel teks server.", ephemeral=True)
                return
            state = await self._guild_state(guild.id, "anime")
            subscriptions = state["userSubscriptions"].setdefault(actor_id, [])
            existing = next((row for row in subscriptions if row.get("id") == media_id), None)
            if mention_user:
                if existing is None:
                    await interaction.response.send_message("ℹ️ Reminder ini sudah tiada dalam senarai kamu.", ephemeral=True)
                    return
                state["userSubscriptions"][actor_id] = [row for row in subscriptions if row.get("id") != media_id]
                if not state["userSubscriptions"][actor_id]: state["userSubscriptions"].pop(actor_id, None)
                await self._save_state(guild.id, "anime", state)
                await interaction.response.send_message(f"✅ Reminder **{safe(anime_title(media), 140)}** dihentikan.", ephemeral=True)
                return
            if existing is not None:
                await interaction.response.send_message("ℹ️ Anime ini sudah ada dalam reminder peribadi kamu.", ephemeral=True)
                return
            if media.get("type") != "ANIME" or media.get("isAdult") is True or media.get("countryOfOrigin") != "JP":
                await interaction.response.send_message("❌ Reminder hanya menyokong anime Jepun bukan kandungan dewasa.", ephemeral=True)
                return
            subscriptions.append({"id": media_id, "title": safe(anime_title(media), 160), "channelId": str(channel.id), "addedAt": int(time.time() * 1000)})
            await self._save_state(guild.id, "anime", state)
            await interaction.response.send_message(f"✅ Reminder **{safe(anime_title(media), 140)}** diaktifkan di {getattr(channel, 'mention', 'channel ini')}.", ephemeral=True, allowed_mentions=_allowed_mentions(self.discord))
        follow = None
        if not final:
            follow = button_type(style=styles.primary, label="Berhenti ikut" if mention_user else "Ikuti", emoji="🔔", custom_id=f"anilist_feed:{'unfollow' if mention_user else 'follow'}:{media_id}")
            follow.callback = toggle_follow
        async def show_info(interaction: Any) -> None:
            details = media
            try:
                fetched = await self.anilist.find_anime(media_id)
                if isinstance(fetched, Mapping): details = fetched
            except Exception:
                self.logger.debug("[AniList] More Info menggunakan metadata airing cache.", exc_info=True)
            title_info = safe(anime_title(details), 160)
            details_title = details.get("title") if isinstance(details.get("title"), Mapping) else {}
            studios_data = details.get("studios") if isinstance(details.get("studios"), Mapping) else {}
            studio_names = [str(item.get("name")) for item in studios_data.get("nodes", []) if isinstance(item, Mapping)]
            genres = [str(item) for item in details.get("genres", [])[:15]]
            season = f"{details.get('season')} {details.get('seasonYear')}" if details.get("season") and details.get("seasonYear") else "Belum diketahui"
            synopsis = plain(details.get("description") or "Sinopsis belum tersedia.")
            modal_body = (
                f"### {title_info}\n**Romaji** · {safe(details_title.get('romaji') or '—', 140)}\n**Jepun** · {safe(details_title.get('native') or '—', 140)}\n\n"
                f"**Format** · {format_label(details.get('format'))} · **Status** · {status_label(details.get('status'))}\n"
                f"**Episod** · {details.get('episodes') or 'Belum diketahui'} · **Durasi** · {details.get('duration') or '—'} min / episod\n"
                f"**Musim** · {season}\n**Studio** · {safe(', '.join(studio_names) or 'Belum diketahui', 200)}\n"
                f"**Sumber** · {safe(details.get('source') or 'Belum diketahui', 100)}\n**Genre** · {safe(', '.join(genres) or 'Belum diketahui', 220)}\n\n"
                f"**Sinopsis**\n{safe(synopsis, 1500)}\n\n-# [Sumber: AniList]({anime_url(details)}) · ID {media_id}"
            )[:3900]
            modal_type = getattr(ui, "DesignerModal", None)
            if callable(modal_type):
                await interaction.response.send_modal(modal_type(text_type(modal_body), title="Maklumat anime", timeout=120))
                return
            embed = self.discord.Embed(title=title_info, url=anime_url(details), description=_short(synopsis, 3500), colour=_embed_colour((details.get("coverImage") or {}).get("color") if isinstance(details.get("coverImage"), Mapping) else None))
            embed.add_field(name="Format", value=format_label(details.get("format")), inline=True)
            embed.add_field(name="Status", value=status_label(details.get("status")), inline=True)
            embed.add_field(name="Studio", value=_short(', '.join(studio_names) or 'Belum diketahui', 900), inline=False)
            await interaction.response.send_message(embed=embed, ephemeral=True, allowed_mentions=_allowed_mentions(self.discord))
        info_button.callback = show_info
        allowed = _allowed_mentions(self.discord, user=bool(mention_user), role=bool(mention_role))
        class AniListDesignerView(designer):
            def __init__(self) -> None:
                super().__init__(timeout=1800)
                if mention_user: self.add_item(text_type(f"<@{mention_user}>"))
                elif mention_role: self.add_item(text_type(f"<@&{mention_role}>"))
                container = container_type(color=0x57A477 if final else 0x4169E1)
                container.add_text(f"**AniList Feed** · {event}{' · TEST' if test else ''}")
                heading = text_type(f"### {title}{romaji_line}")
                episode_text = text_type(f"**Episod {episode:02d} / {total_text}**\n{description}")
                if cover_url and callable(getattr(ui, "Section", None)) and callable(getattr(ui, "Thumbnail", None)):
                    container.add_item(ui.Section(heading, episode_text, accessory=ui.Thumbnail(cover_url, description=title[:100])))
                else:
                    container.add_item(heading)
                    container.add_item(episode_text)
                container.add_text(f"-# Waktu tayangan\n{f'<t:{timestamp}:F>' if timestamp else 'Belum diketahui'}")
                container.add_separator()
                row_buttons = [*link_buttons]
                if follow is not None: row_buttons.append(follow)
                row_buttons.append(info_button)
                container.add_item(row_type(*row_buttons))
                container.add_text(f"-# Data daripada AniList · {'Reminder peribadi' if mention_user else 'Notifikasi server'}")
                self.add_item(container)
                self.components_v2 = True
        try: return AniListDesignerView()
        except (AttributeError, TypeError, ValueError):
            self.logger.exception("[AniList] Components V2 builder gagal; embed fallback digunakan.")
            return self._legacy_airing_view(schedule, personal_user_id=personal_user_id)
    def _legacy_airing_view(
        self, schedule: Mapping[str, Any], *, personal_user_id: object = None
    ) -> Any:
        """Create AniList, MAL, Follow and More Info actions for each airing card."""
        ui = getattr(self.discord, "ui", None)
        view_type = getattr(ui, "View", None)
        button_type = getattr(ui, "Button", None)
        styles = getattr(self.discord, "ButtonStyle", None)
        if not callable(view_type) or not callable(button_type) or styles is None:
            return None
        media = schedule.get("media") if isinstance(schedule.get("media"), Mapping) else {}
        media_id = _nonnegative_int(media.get("id"))
        if media_id <= 0:
            return None
        final = is_final_episode(schedule)
        view = view_type(timeout=1800)
        for label, url in _anime_links(media):
            view.add_item(button_type(style=styles.link, label=label, url=url))

        if not final:
            follow_label = "Berhenti ikut" if personal_user_id else "Ikuti"
            follow = button_type(
                style=styles.primary, label=follow_label, emoji="🔔",
                custom_id=f"anilist_feed:{'unfollow' if personal_user_id else 'follow'}:{media_id}",
            )

            async def toggle_follow(interaction: Any) -> None:
                actor_id = str(getattr(getattr(interaction, "user", None), "id", ""))
                if personal_user_id and actor_id != str(personal_user_id):
                    await interaction.response.send_message(
                        "❌ Reminder peribadi ini hanya boleh diurus oleh pemiliknya.", ephemeral=True
                    )
                    return
                guild = getattr(interaction, "guild", None)
                channel = getattr(interaction, "channel", None)
                if guild is None or channel is None:
                    await interaction.response.send_message(
                        "❌ Reminder hanya tersedia dalam channel teks server.", ephemeral=True
                    )
                    return
                state = await self._guild_state(guild.id, "anime")
                subscriptions = state["userSubscriptions"].setdefault(actor_id, [])
                existing = next((row for row in subscriptions if row.get("id") == media_id), None)
                if personal_user_id:
                    if existing is None:
                        await interaction.response.send_message(
                            "ℹ️ Reminder ini sudah tiada dalam senarai kamu.", ephemeral=True
                        )
                        return
                    state["userSubscriptions"][actor_id] = [
                        row for row in subscriptions if row.get("id") != media_id
                    ]
                    if not state["userSubscriptions"][actor_id]:
                        state["userSubscriptions"].pop(actor_id, None)
                    await self._save_state(guild.id, "anime", state)
                    await interaction.response.send_message(
                        f"✅ Reminder **{safe(anime_title(media), 140)}** dihentikan.", ephemeral=True
                    )
                    return
                if existing is not None:
                    await interaction.response.send_message(
                        "ℹ️ Anime ini sudah ada dalam reminder peribadi kamu.", ephemeral=True
                    )
                    return
                if media.get("type") != "ANIME" or media.get("isAdult") is True or media.get("countryOfOrigin") != "JP":
                    await interaction.response.send_message(
                        "❌ Reminder hanya menyokong anime Jepun bukan kandungan dewasa.", ephemeral=True
                    )
                    return
                subscriptions.append({
                    "id": media_id, "title": safe(anime_title(media), 160),
                    "channelId": str(channel.id), "addedAt": int(time.time() * 1000),
                })
                await self._save_state(guild.id, "anime", state)
                await interaction.response.send_message(
                    f"✅ Reminder **{safe(anime_title(media), 140)}** diaktifkan di {getattr(channel, 'mention', 'channel ini')}.",
                    ephemeral=True, allowed_mentions=_allowed_mentions(self.discord),
                )

            follow.callback = toggle_follow
            view.add_item(follow)

        info = button_type(
            style=styles.secondary, label="More Info", emoji="ℹ️",
            custom_id=f"anilist_feed:info:{media_id}",
        )

        async def show_info(interaction: Any) -> None:
            details = media
            try:
                fetched = await self.anilist.find_anime(media_id)
                if isinstance(fetched, Mapping):
                    details = fetched
            except Exception:
                self.logger.debug("[AniList] More Info menggunakan metadata airing cache.", exc_info=True)
            title = safe(anime_title(details), 180)
            title_data = details.get("title") if isinstance(details.get("title"), Mapping) else {}
            cover = details.get("coverImage") if isinstance(details.get("coverImage"), Mapping) else {}
            synopsis = plain(details.get("description") or "Sinopsis belum tersedia.")
            embed = self.discord.Embed(
                title=title, url=anime_url(details),
                description=_short(synopsis, 3500),
                colour=_embed_colour(cover.get("color")),
            )
            fields = (
                ("Format", format_label(details.get("format"))),
                ("Status", status_label(details.get("status"))),
                ("Episod", str(details.get("episodes") or "Belum diketahui")),
                ("Durasi", f"{details.get('duration')} min / episod" if details.get("duration") else "Belum diketahui"),
                ("Musim", f"{details.get('season')} {details.get('seasonYear')}" if details.get("season") and details.get("seasonYear") else "Belum diketahui"),
                ("Studio", ", ".join(str(item.get("name")) for item in (details.get("studios", {}).get("nodes", []) if isinstance(details.get("studios"), Mapping) else []) if isinstance(item, Mapping))[:900] or "Belum diketahui"),
                ("Genre", ", ".join(str(item) for item in details.get("genres", [])[:15])[:900] or "Belum diketahui"),
            )
            for name, value in fields:
                embed.add_field(name=name, value=_short(value, 1000), inline=True)
            if isinstance(cover.get("large"), str) and cover["large"].startswith("https://"):
                embed.set_thumbnail(url=cover["large"])
            embed.set_footer(text="Data daripada AniList")
            await interaction.response.send_message(
                embed=embed, ephemeral=True, allowed_mentions=_allowed_mentions(self.discord)
            )

        info.callback = show_info
        view.add_item(info)
        return view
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

        view = self._airing_view(schedule, personal_user_id=user_id, role_id=role_id, test=test)
        content = f"<@{user_id}>" if user_id else f"<@&{role_id}>" if role_id else None
        allowed = _allowed_mentions(self.discord, user=bool(user_id), role=bool(role_id))
        fallback: dict[str, Any] = {"embed": embed, "allowed_mentions": allowed}
        if content: fallback["content"] = content
        if view is not None and self._is_components_v2(view):
            try:
                await channel.send(content=content, view=view, allowed_mentions=allowed)
            except ValueError as error:
                if "interaktif" not in str(error).lower(): raise
                # Quiet Hours queues the metadata-only embed because live DesignerView callbacks cannot be restored.
                await channel.send(**fallback)
            return
        if view is not None: fallback["view"] = view
        try:
            await channel.send(**fallback)
        except ValueError as error:
            if view is None or "interaktif" not in str(error).lower(): raise
            fallback.pop("view", None)
            await channel.send(**fallback)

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

    def _mal_news_view(self, item: Mapping[str, Any], url: str, tags: list[dict[str, Any]]) -> Any:
        """Build MAL News source and More Info actions matching the Node.js feed card."""
        ui = getattr(self.discord, "ui", None)
        view_type = getattr(ui, "View", None)
        button_type = getattr(ui, "Button", None)
        styles = getattr(self.discord, "ButtonStyle", None)
        if not callable(view_type) or not callable(button_type) or styles is None:
            return None
        view = view_type(timeout=1800)
        view.add_item(button_type(style=styles.link, label="Baca di MAL", url=url))
        info = button_type(style=styles.secondary, emoji="ℹ️", custom_id="mal_news:info")

        async def show_info(interaction: Any) -> None:
            title = _short(plain(item.get("title") or "Berita anime terbaru"), 240)
            description = safe(item.get("description") or "Buka artikel untuk membaca berita penuh.", 2100)
            labels = tag_text(tags) if tags else ""
            published = item.get("publishedAt")
            published_text = f"<t:{int(published) // 1000}:F>" if published else "Tidak diketahui"
            ui = getattr(self.discord, "ui", None)
            modal_type = getattr(ui, "DesignerModal", None)
            text_type = getattr(ui, "TextDisplay", None)
            if callable(modal_type) and callable(text_type):
                blocks = [
                    f"### {title}\n**Sumber** · MyAnimeList News RSS\n**Diterbitkan** · {published_text}",
                    f"**Tags**\n{safe(labels or 'Tiada tag.', 700)}\n\n**Penerangan**\n{description}",
                    f"**Pautan sumber**\n<{url}>",
                ]
                parts = tuple(text_type(block[:3900]) for block in blocks)
                owner_id = str(getattr(getattr(interaction, "user", None), "id", ""))
                class MalNewsInfoModal(modal_type):
                    async def on_submit(self, modal_interaction: Any) -> None:
                        if str(getattr(getattr(modal_interaction, "user", None), "id", "")) != owner_id:
                            await modal_interaction.response.send_message("❌ Popup ini bukan untuk pengguna ini.", ephemeral=True)
                        else:
                            await modal_interaction.response.defer()
                await interaction.response.send_modal(MalNewsInfoModal(
                    *parts, title="Maklumat MAL News", custom_id=f"mal_news:modal:{owner_id}", timeout=120
                ))
                return
            embed = self.discord.Embed(title=title, url=url, description=description, colour=0x2E51A2)
            embed.set_author(name="MyAnimeList News · More Info")
            if labels: embed.add_field(name="Tags", value=_short(labels, 1000), inline=False)
            embed.add_field(name="Diterbitkan", value=published_text, inline=False)
            embed.add_field(name="Sumber", value="MyAnimeList News RSS", inline=False)
            await interaction.response.send_message(embed=embed, ephemeral=True, allowed_mentions=_allowed_mentions(self.discord))

        info.callback = show_info
        view.add_item(info)
        return view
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
        view = self._mal_news_view(item, url, tags)
        kwargs: dict[str, Any] = {
            "embed": embed,
            "allowed_mentions": _allowed_mentions(self.discord, role=bool(role_id)),
        }
        if role_id:
            kwargs["content"] = f"<@&{role_id}>"
        if view is not None:
            kwargs["view"] = view
        try:
            await channel.send(**kwargs)
        except ValueError as error:
            if view is None or "interaktif" not in str(error).lower():
                raise
            # Quiet Hours can queue the embed after dropping non-restorable View callbacks.
            kwargs.pop("view", None)
            await channel.send(**kwargs)

    def register_commands(self, bot: Any, bridge: Any) -> None:
        self.bot = bot
        discord = self.discord

        @bot.bridge_command(name="animeairing", description="Anime yang akan airing dalam tempoh pilihan")
        @bridge.bridge_option("hours", int, description="Dalam berapa jam (1–168)", min_value=1, max_value=168, required=False)
        async def anime_airing(ctx: Any, hours: int = 24) -> None:
            try:
                selected_hours = 24 if hours is None else int(hours)
                await self._defer_public(ctx)
                schedules = await self.anilist.upcoming_schedules(selected_hours)
                await self._send_public(ctx, embed=self._airing_embed(schedules, selected_hours))
            except Exception as error:
                self.logger.exception("[AniList] Upcoming airing lookup gagal.")
                await _respond(ctx, f"❌ {_short(error, 200)}")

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


        @anilist_list.command(name="seasonal", description="Senarai anime mengikut musim")
        @bridge.bridge_option("season", str, description="Musim anime; kosong untuk musim semasa", choices=["WINTER", "SPRING", "SUMMER", "FALL"], required=False)
        @bridge.bridge_option("year", int, description="Tahun anime", min_value=1940, max_value=2100, required=False)
        async def anilist_seasonal(ctx: Any, season: str | None = None, year: int | None = None) -> None:
            try:
                selected_season, selected_year = self._selected_season(season, year)
                await self._defer_public(ctx)
                items = await self.anilist.seasonal_anime(selected_season, selected_year)
                await self._send_paginated(
                    ctx,
                    items,
                    lambda page, pages: self._seasonal_embed(items, selected_season, selected_year, page, pages),
                    empty_title=f"AniList Seasonal · {selected_season} {selected_year}",
                )
            except Exception as error:
                self.logger.exception("[AniList] Seasonal lookup gagal.")
                await _respond(ctx, f"❌ {_short(error, 200)}")

        @anilist_list.command(name="schedule", description="Jadual anime untuk satu season")
        @bridge.bridge_option("season", str, description="Musim anime; kosong untuk musim semasa", choices=["WINTER", "SPRING", "SUMMER", "FALL"], required=False)
        @bridge.bridge_option("year", int, description="Tahun anime", min_value=1940, max_value=2100, required=False)
        async def anilist_schedule(ctx: Any, season: str | None = None, year: int | None = None) -> None:
            try:
                selected_season, selected_year = self._selected_season(season, year)
                await self._defer_public(ctx)
                items = await self.anilist.season_schedule(selected_season, selected_year)
                entries = self._schedule_entries(items)
                await self._send_paginated(
                    ctx,
                    entries,
                    lambda page, pages: self._schedule_embed(entries, selected_season, selected_year, page, pages),
                    empty_title=f"Jadual {selected_season} {selected_year}",
                )
            except Exception as error:
                self.logger.exception("[AniList] Schedule lookup gagal.")
                await _respond(ctx, f"❌ {_short(error, 200)}")

        @anilist_list.command(name="studio", description="Cari studio anime")
        @bridge.bridge_option("name", str, description="Nama studio", min_length=1, max_length=80)
        async def anilist_studio(ctx: Any, name: str) -> None:
            try:
                await self._defer_public(ctx)
                studio = await self.anilist.find_studio(name)
                if not isinstance(studio, Mapping):
                    await _respond(ctx, "❌ Studio tidak dijumpai.")
                    return
                media = studio.get("media") if isinstance(studio.get("media"), Mapping) else {}
                works = [
                    item for item in (media.get("nodes") or [])
                    if isinstance(item, Mapping) and item.get("type") == "ANIME" and not item.get("isAdult")
                ]
                await self._send_paginated(
                    ctx,
                    works,
                    lambda page, pages: self._studio_embed(studio, works, page, pages),
                    empty_title=str(studio.get("name") or "Studio"),
                )
            except Exception as error:
                self.logger.exception("[AniList] Studio lookup gagal.")
                await _respond(ctx, f"❌ {_short(error, 200)}")

        @anilist_list.command(name="manga", description="Cari maklumat manga")
        @bridge.bridge_option("name", str, description="Nama manga", min_length=1, max_length=80)
        async def anilist_manga(ctx: Any, name: str) -> None:
            try:
                await self._defer_public(ctx)
                media = await self.anilist.find_manga(name)
                if not isinstance(media, Mapping):
                    await _respond(ctx, "❌ Manga tidak dijumpai.")
                    return
                await self._send_public(ctx, embed=self._manga_embed(media))
            except Exception as error:
                self.logger.exception("[AniList] Manga lookup gagal.")
                await _respond(ctx, f"❌ {_short(error, 200)}")

        @anilist_list.command(name="staff", description="Cari seiyuu atau staff anime")
        @bridge.bridge_option("name", str, description="Nama staff atau seiyuu", min_length=1, max_length=80)
        async def anilist_staff(ctx: Any, name: str) -> None:
            try:
                await self._defer_public(ctx)
                staff = await self.anilist.find_staff(name)
                if not isinstance(staff, Mapping):
                    await _respond(ctx, "❌ Staff/seiyuu tidak dijumpai.")
                    return
                await self._send_public(ctx, embed=self._staff_embed(staff))
            except Exception as error:
                self.logger.exception("[AniList] Staff lookup gagal.")
                await _respond(ctx, f"❌ {_short(error, 200)}")

        @anilist_list.command(name="trending", description="Lihat anime atau manga trending")
        @bridge.bridge_option("type", str, description="Jenis media", choices=["ANIME", "MANGA"], required=False)
        async def anilist_trending(ctx: Any, type: str = "ANIME") -> None:
            try:
                selected_type = str(type or "ANIME").upper()
                await self._defer_public(ctx)
                items = await self.anilist.trending(selected_type)
                await self._send_paginated(
                    ctx,
                    items,
                    lambda page, pages: self._trending_embed(items, selected_type, page, pages),
                    empty_title=f"AniList Trending · {selected_type}",
                )
            except Exception as error:
                self.logger.exception("[AniList] Trending lookup gagal.")
                await _respond(ctx, f"❌ {_short(error, 200)}")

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


    def _selected_season(self, season: object = None, year: object = None) -> tuple[str, int]:
        current = datetime.now(timezone.utc)
        month = current.month
        current_season = (
            "WINTER" if month <= 3 else
            "SPRING" if month <= 6 else
            "SUMMER" if month <= 9 else "FALL"
        )
        return str(season or current_season).upper(), int(year or current.year)

    async def _defer_public(self, ctx: Any) -> None:
        if not getattr(ctx, "is_app", False):
            return
        defer = getattr(ctx, "defer", None)
        if callable(defer):
            await defer()

    async def _send_public(self, ctx: Any, *, embed: Any, view: Any = None) -> None:
        respond = getattr(ctx, "respond", None)
        if callable(respond):
            await respond(embed=embed, view=view, ephemeral=False)
            return
        send = getattr(ctx, "send", None)
        if not callable(send):
            raise RuntimeError("Context Discord tidak menyediakan kaedah menghantar mesej.")
        await send(embed=embed, view=view)

    async def _send_paginated(
        self,
        ctx: Any,
        items: list[Any],
        render: Any,
        *,
        empty_title: str,
    ) -> None:
        page_size = 10
        pages = max(1, (len(items) + page_size - 1) // page_size)
        if pages == 1:
            await self._send_public(ctx, embed=render(0, 1))
            return
        ui = getattr(self.discord, "ui", None)
        view_type = getattr(ui, "View", None)
        button_type = getattr(ui, "Button", None)
        style = getattr(self.discord, "ButtonStyle", None)
        secondary = getattr(style, "secondary", None) if style is not None else None
        if not callable(view_type) or not callable(button_type) or secondary is None:
            await self._send_public(ctx, embed=render(0, pages))
            return

        view = view_type(timeout=300)
        state = {"page": 0}

        async def move(interaction: Any, offset: int) -> None:
            if str(getattr(getattr(interaction, "user", None), "id", "")) != str(getattr(getattr(ctx, "author", None), "id", "")):
                response = getattr(interaction, "response", None)
                if response is not None:
                    await response.send_message("Hanya pengguna yang membuka senarai ini boleh menukar halaman.", ephemeral=True)
                return
            state["page"] = max(0, min(pages - 1, state["page"] + offset))
            previous.disabled = state["page"] == 0
            following.disabled = state["page"] >= pages - 1
            await interaction.response.edit_message(
                embed=render(state["page"], pages),
                view=view,
            )

        previous = button_type(label="Sebelum", style=secondary, disabled=True)
        following = button_type(label="Seterusnya", style=secondary, disabled=False)
        previous.callback = lambda interaction: move(interaction, -1)
        following.callback = lambda interaction: move(interaction, 1)
        view.add_item(previous)
        view.add_item(following)
        await self._send_public(ctx, embed=render(0, pages), view=view)

    def _media_link(self, media: Mapping[str, Any]) -> str:
        title = safe(anime_title(media), 130)
        url = https_url(media.get("siteUrl"))
        return f"[{title}]({url})" if url else title

    def _seasonal_embed(
        self,
        items: list[dict[str, Any]],
        season: str,
        year: int,
        page: int,
        pages: int,
    ) -> Any:
        from core.anime_data import format_number

        start = page * 10
        visible = items[start:start + 10]
        rows = []
        for index, media in enumerate(visible, start + 1):
            score = f"{media.get('averageScore')}%" if media.get("averageScore") else "—"
            next_episode = media.get("nextAiringEpisode")
            next_text = ""
            if isinstance(next_episode, Mapping) and next_episode.get("airingAt"):
                next_text = f" · Ep {next_episode.get('episode', '?')} <t:{int(next_episode['airingAt'])}:R>"
            rows.append(
                f"**{index}.** {self._media_link(media)}\n"
                f"{format_label(media.get('format'))} · Score {score}{next_text}"
            )
        description = "\n\n".join(rows) or "Tiada anime dijumpai untuk season ini."
        first = visible[0] if visible else (items[0] if items else {})
        cover = first.get("coverImage") if isinstance(first, Mapping) else {}
        embed = self.discord.Embed(
            title=f"🌸 {season.title()} {year} · AniList Seasonal",
            description=description[:4096],
            colour=_embed_colour(cover.get("color") if isinstance(cover, Mapping) else None),
        )
        if isinstance(cover, Mapping):
            image = https_url(cover.get("large"))
            if image:
                embed.set_thumbnail(url=image)
        embed.set_footer(text=f"Disusun mengikut populariti · Halaman {page + 1}/{pages} · Data AniList")
        return embed

    def _airing_embed(self, schedules: list[dict[str, Any]], hours: int) -> Any:
        rows = []
        for item in schedules[:20]:
            media = item.get("media")
            if not isinstance(media, Mapping):
                continue
            airing_at = _nonnegative_int(item.get("airingAt"))
            episode = _nonnegative_int(item.get("episode"))
            if airing_at <= 0:
                continue
            rows.append(
                f"<t:{airing_at}:R> • Ep {episode or '?'} — {self._media_link(media)}"
            )
        description = (
            "\n".join(rows)
            if rows else f"Tiada anime dijadualkan untuk {hours} jam akan datang."
        )
        embed = self.discord.Embed(
            title="📅 Anime Akan Airing",
            description=description[:4096],
            colour=0x4169E1,
        )
        embed.set_footer(
            text=f"Dalam {hours} jam · Menunjukkan {len(rows)}/{len(schedules)} anime · AniList"
        )
        return embed

    def _schedule_entries(self, items: list[dict[str, Any]]) -> list[dict[str, Any]]:
        scheduled: list[dict[str, Any]] = []
        unscheduled: list[dict[str, Any]] = []
        for media in items:
            next_episode = media.get("nextAiringEpisode")
            if not isinstance(next_episode, Mapping):
                schedule = media.get("airingSchedule")
                nodes = schedule.get("nodes") if isinstance(schedule, Mapping) else None
                next_episode = nodes[0] if isinstance(nodes, list) and nodes and isinstance(nodes[0], Mapping) else None
            entry = {"media": media, "schedule": next_episode}
            timestamp = next_episode.get("airingAt") if isinstance(next_episode, Mapping) else None
            (scheduled if timestamp else unscheduled).append(entry)
        scheduled.sort(
            key=lambda entry: int(entry["schedule"].get("airingAt") or 0)
        )
        return scheduled + unscheduled

    def _schedule_embed(
        self,
        entries: list[dict[str, Any]],
        season: str,
        year: int,
        page: int,
        pages: int,
    ) -> Any:
        from zoneinfo import ZoneInfo

        start = page * 10
        rows = []
        for entry in entries[start:start + 10]:
            media = entry["media"]
            schedule = entry.get("schedule")
            timestamp = schedule.get("airingAt") if isinstance(schedule, Mapping) else None
            if not timestamp:
                rows.append(f"• {self._media_link(media)} — jadual belum tersedia")
                continue
            local_date = datetime.fromtimestamp(int(timestamp), tz=timezone.utc).astimezone(
                ZoneInfo("Asia/Kuala_Lumpur")
            )
            weekday_names = ("Isnin", "Selasa", "Rabu", "Khamis", "Jumaat", "Sabtu", "Ahad")
            local_day = weekday_names[local_date.weekday()]
            episode = schedule.get("episode")
            suffix = f" · Ep {episode}" if episode else ""
            rows.append(
                f"**{local_day}** · <t:{int(timestamp)}:t> · {self._media_link(media)}{suffix}"
            )
        embed = self.discord.Embed(
            title=f"📅 Jadual {season.title()} {year}",
            description=(
                ("\n\n".join(rows) or "Tiada jadual dijumpai untuk season ini.")
                + "\n\nWaktu Discord mengikuti timezone pengguna; nama hari menggunakan waktu Malaysia (UTC+8)."
            )[:4096],
            colour=0x4169E1,
        )
        embed.set_footer(text=f"Halaman {page + 1}/{pages} · Jadual AniList · Data masa hadapan mungkin berubah")
        return embed

    def _studio_embed(
        self,
        studio: Mapping[str, Any],
        works: list[dict[str, Any]],
        page: int,
        pages: int,
    ) -> Any:
        site_url = https_url(studio.get("siteUrl"))
        embed = self.discord.Embed(
            title=f"🏢 {_short(studio.get('name') or 'Studio', 240)}",
            description="Animation Studio" if studio.get("isAnimationStudio") else "Production Company",
            url=site_url,
            colour=0x4169E1,
        )
        embed.add_field(name="AniList Studio ID", value=str(studio.get("id") or "—"), inline=True)
        embed.add_field(name="Favourites", value=str(studio.get("favourites") or 0), inline=True)
        rows = [
            f"• {self._media_link(media)}"
            + (f" — {media.get('season').title()} {media.get('seasonYear')}"
               if media.get("season") and media.get("seasonYear") else "")
            for media in works[page * 10:(page + 1) * 10]
        ]
        embed.add_field(name="Anime Popular", value=("\n".join(rows) or "Tiada anime dijumpai.")[:1024], inline=False)
        embed.set_footer(text=f"Halaman {page + 1}/{pages} · Data AniList")
        return embed

    def _manga_embed(self, media: Mapping[str, Any]) -> Any:
        from core.anime_data import format_number

        cover = media.get("coverImage")
        cover = cover if isinstance(cover, Mapping) else {}
        colour = _embed_colour(cover.get("color"))
        start = self._fuzzy_date(media.get("startDate"))
        end = self._fuzzy_date(media.get("endDate"))
        embed = self.discord.Embed(
            title=_short(plain(anime_title(media)), 256),
            url=https_url(media.get("siteUrl")),
            description=(safe(plain(media.get("description") or ""), 1200) or "Tiada sinopsis."),
            colour=colour,
        )
        embed.add_field(name="Format", value=format_label(media.get("format")), inline=True)
        embed.add_field(name="Status", value=status_label(media.get("status")), inline=True)
        score = f"{media.get('averageScore')}%" if media.get("averageScore") else "—"
        embed.add_field(name="Score", value=score, inline=True)
        embed.add_field(name="Chapter", value=format_number(media.get("chapters")), inline=True)
        embed.add_field(name="Volume", value=format_number(media.get("volumes")), inline=True)
        embed.add_field(name="Tarikh", value=f"{start} → {end}", inline=False)
        genres = media.get("genres")
        if isinstance(genres, list) and genres:
            embed.add_field(name="Genre", value=safe(" · ".join(str(item) for item in genres[:8]), 900), inline=False)
        embed.set_footer(text=f"AniList ID {media.get('id')}" + (f" · MAL ID {media.get('idMal')}" if media.get("idMal") else ""))
        image = https_url(cover.get("large"))
        if image:
            embed.set_thumbnail(url=image)
        return embed

    def _fuzzy_date(self, value: object) -> str:
        if not isinstance(value, Mapping):
            return "—"
        year = _nonnegative_int(value.get("year"), maximum=9999)
        month = _nonnegative_int(value.get("month"), maximum=12)
        day = _nonnegative_int(value.get("day"), maximum=31)
        if not year:
            return "—"
        if not month:
            return str(year)
        if not day:
            return f"{year:04d}-{month:02d}"
        try:
            return datetime(year, month, day).strftime("%Y-%m-%d")
        except ValueError:
            return str(year)

    def _staff_embed(self, staff: Mapping[str, Any]) -> Any:
        name = staff.get("name") if isinstance(staff.get("name"), Mapping) else {}
        image = staff.get("image") if isinstance(staff.get("image"), Mapping) else {}
        embed = self.discord.Embed(
            title=_short(name.get("full") or f"Staff #{staff.get('id')}", 256),
            url=https_url(staff.get("siteUrl")),
            description=safe(plain(staff.get("description") or ""), 1000) or "Tiada biografi ringkas.",
            colour=0x4169E1,
        )
        embed.add_field(name="Nama Native", value=safe(name.get("native") or "—", 200), inline=True)
        embed.add_field(name="Bahasa", value=safe(staff.get("languageV2") or "—", 100), inline=True)
        occupations = staff.get("primaryOccupations")
        embed.add_field(
            name="Pekerjaan",
            value=safe(", ".join(str(item) for item in occupations[:5]), 500) if isinstance(occupations, list) and occupations else "—",
            inline=False,
        )
        media_data = staff.get("staffMedia") if isinstance(staff.get("staffMedia"), Mapping) else {}
        nodes = media_data.get("nodes") if isinstance(media_data.get("nodes"), list) else []
        rows = [f"• {self._media_link(item)}" for item in nodes if isinstance(item, Mapping) and not item.get("isAdult")][:8]
        embed.add_field(name="Karya Popular", value=("\n".join(rows) or "Tiada data karya.")[:1024], inline=False)
        embed.set_footer(text=f"AniList Staff ID {staff.get('id')}")
        image_url = https_url(image.get("large"))
        if image_url:
            embed.set_thumbnail(url=image_url)
        return embed

    def _trending_embed(
        self,
        items: list[dict[str, Any]],
        media_type: str,
        page: int,
        pages: int,
    ) -> Any:
        from core.anime_data import format_number

        rows = []
        for index, media in enumerate(items[page * 10:(page + 1) * 10], page * 10 + 1):
            count = (
                f"{format_number(media.get('episodes'))} ep" if media_type == "ANIME" and media.get("episodes")
                else f"{format_number(media.get('chapters'))} ch" if media_type == "MANGA" and media.get("chapters")
                else format_label(media.get("format"))
            )
            score = f" · {media.get('averageScore')}%" if media.get("averageScore") else ""
            trending = _nonnegative_int(media.get("trending"), maximum=2_147_483_647)
            rows.append(f"**{index}.** {self._media_link(media)}\n{count}{score} · Trending {trending}")
        embed = self.discord.Embed(
            title=f"🔥 AniList Trending · {'Anime' if media_type == 'ANIME' else 'Manga'}",
            description=("\n\n".join(rows) or "Tiada data trending.")[:4096],
            colour=0x4169E1,
        )
        embed.set_footer(text=f"Halaman {page + 1}/{pages} · Data AniList")
        return embed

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
