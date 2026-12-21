"""Anime discovery, AniList/MAL comparison and per-user watchlist commands."""
from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Mapping
from typing import Any
from urllib.parse import urlsplit

from services.anime_discovery import (
    AnimeComparisonService,
    AniListDiscovery,
    JikanClient,
    anime_from_mal,
)


_WATCH_STATUSES = ("PLANNING", "WATCHING", "COMPLETED", "PAUSED", "DROPPED")
_STATUS_LABELS = {
    "PLANNING": "Plan to Watch", "WATCHING": "Watching", "COMPLETED": "Completed",
    "PAUSED": "Paused", "DROPPED": "Dropped",
}


def _safe(value: object, maximum: int = 500) -> str:
    text = " ".join(str(value or "").replace(chr(0), "").split())
    return text.replace("@", "@\u200b")[:maximum]


def _positive(value: object) -> int | None:
    if isinstance(value, bool):
        return None
    try:
        number = int(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return number if 0 < number <= 2_147_483_647 else None


def _https(value: object) -> str | None:
    raw = str(value or "").strip()
    try:
        parsed = urlsplit(raw)
    except ValueError:
        return None
    if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
        return None
    return raw


def _anime_title(media: Mapping[str, Any]) -> str:
    titles = media.get("title")
    if isinstance(titles, Mapping):
        for key in ("english", "romaji", "native"):
            candidate = _safe(titles.get(key), 180)
            if candidate:
                return candidate
    return "Anime tanpa tajuk"


def _media_description(media: Mapping[str, Any]) -> str:
    format_name = _safe(media.get("format") or "Anime", 40)
    status = _safe(media.get("status") or "UNKNOWN", 50).replace("_", " ").title()
    episodes = media.get("episodes") or "?"
    season = media.get("season")
    year = media.get("seasonYear")
    season_text = f"{season.title()} {year}" if season and year else (str(year) if year else "Musim belum diketahui")
    return f"{format_name} · {episodes} episod · {status}\n{season_text}"


def _number(value: object) -> str:
    try:
        number = int(value or 0)
    except (TypeError, ValueError, OverflowError):
        return "0"
    return f"{max(0, number):,}"


def _media_detail(discord: Any, media: Mapping[str, Any], *, title: str | None = None) -> Any:
    embed = discord.Embed(
        title=_safe(title or _anime_title(media), 256),
        description=_safe(media.get("description") or "Sinopsis belum tersedia.", 3500),
        color=0x4169E1,
        url=_https(media.get("siteUrl")),
    )
    embed.add_field(
        name="Format / Status",
        value=f"{_safe(media.get('format') or '—', 30)} · {_safe(media.get('status') or '—', 40)}",
        inline=True,
    )
    embed.add_field(name="Score", value=f"{_number(media.get('averageScore'))} / 100", inline=True)
    embed.add_field(name="Popularity", value=_number(media.get("popularity")), inline=True)
    genres = media.get("genres") if isinstance(media.get("genres"), list) else []
    if genres:
        embed.add_field(name="Genre", value=_safe(", ".join(str(item) for item in genres[:10]), 500), inline=False)
    return embed


def _source_view(discord: Any, requester_id: int, detail_embed: Any, links: list[tuple[str, str]]) -> Any:
    view = discord.ui.View(timeout=20 * 60)
    for label, url in links[:4]:
        safe_url = _https(url)
        if safe_url:
            view.add_item(discord.ui.Button(label=label[:80], style=discord.ButtonStyle.link, url=safe_url))
    if detail_embed is not None:
        button = discord.ui.Button(label="More Info", style=discord.ButtonStyle.secondary, emoji="ℹ️", custom_id="anime_tools:info")

        async def show_details(interaction: Any) -> None:
            ui = getattr(discord, "ui", None)
            modal_type = getattr(ui, "DesignerModal", None)
            text_type = getattr(ui, "TextDisplay", None)
            if callable(modal_type) and callable(text_type):
                blocks = [f"### {_safe(getattr(detail_embed, 'title', None) or 'Maklumat Anime', 180)}"]
                description = str(getattr(detail_embed, "description", "") or "")
                if description: blocks.append(description[:1500])
                for field in getattr(detail_embed, "fields", []) or []:
                    blocks.append(f"**{_safe(field.name, 120)}**\n{_safe(field.value, 900)}")
                url = _https(getattr(detail_embed, "url", None))
                if url: blocks.append(f"-# [Sumber AniList]({url})\n-# Popup ini hanya boleh dilihat oleh pengguna yang membukanya.")
                parts = []
                remaining = 3900
                for block in blocks[:5]:
                    if remaining <= 0: break
                    text = block[:remaining]
                    parts.append(text_type(text))
                    remaining -= len(text)
                owner_id = str(getattr(getattr(interaction, "user", None), "id", ""))
                class AnimeInfoModal(modal_type):
                    async def on_submit(self, modal_interaction: Any) -> None:
                        if str(getattr(getattr(modal_interaction, "user", None), "id", "")) != owner_id:
                            await modal_interaction.response.send_message("❌ Popup ini bukan untuk pengguna ini.", ephemeral=True)
                        else:
                            await modal_interaction.response.defer()
                await interaction.response.send_modal(AnimeInfoModal(
                    *parts, title="Maklumat anime", custom_id=f"anime_tools:modal:{owner_id}", timeout=120
                ))
                return
            await interaction.response.send_message(
                embed=detail_embed, ephemeral=True,
                allowed_mentions=discord.AllowedMentions.none(),
            )

        button.callback = show_details
        view.add_item(button)
    return view if view.children else None

async def _defer(ctx: Any) -> None:
    if bool(getattr(ctx, "is_app", False)):
        defer = getattr(ctx, "defer", None)
        if callable(defer):
            await defer()


async def _respond(ctx: Any, *, content: str | None = None, embed: Any = None, view: Any = None, ephemeral: bool = False) -> None:
    payload: dict[str, Any] = {}
    if content is not None:
        payload["content"] = content
    if embed is not None:
        payload["embed"] = embed
    if view is not None:
        payload["view"] = view
    if bool(getattr(ctx, "is_app", False)):
        payload["ephemeral"] = ephemeral
    await ctx.respond(**payload)


class AnimeToolsRuntime:
    def __init__(
        self,
        feature_store: Any,
        logger: logging.Logger,
        *,
        discord_module: Any,
        anilist: AniListDiscovery | None = None,
        jikan: JikanClient | None = None,
    ) -> None:
        self.store = feature_store
        self.logger = logger
        self.discord = discord_module
        self.anilist = anilist or AniListDiscovery()
        self.jikan = jikan or JikanClient()
        self.comparison = AnimeComparisonService(self.anilist, self.jikan)

    async def _run_card(self, ctx: Any, operation: Any, *, ephemeral: bool = False) -> None:
        await _defer(ctx)
        try:
            embed, view = await operation()
            await _respond(ctx, embed=embed, view=view, ephemeral=ephemeral)
        except Exception as error:
            self.logger.exception("[Anime Tools] Carian gagal.")
            await _respond(ctx, content=f"❌ {_safe(error, 220)}", ephemeral=True)

    async def _character(self, name: str, requester_id: int) -> tuple[Any, Any]:
        item = await self.anilist.find_character(name)
        names = item.get("name") if isinstance(item.get("name"), Mapping) else {}
        title = _safe(names.get("full") or names.get("native") or "Watak", 180)
        url = _https(item.get("siteUrl")) or f"https://anilist.co/character/{_positive(item.get('id'))}/"
        embed = self.discord.Embed(title=title, description=_safe(names.get("native") or "Watak anime / manga", 300), color=0x4169E1, url=url)
        embed.set_author(name="Anime Tools · Watak")
        embed.add_field(name="Kegemaran", value=_number(item.get("favourites")), inline=True)
        works = item.get("media", {}).get("nodes", []) if isinstance(item.get("media"), Mapping) else []
        lines = []
        for work in works[:6] if isinstance(works, list) else []:
            if not isinstance(work, Mapping):
                continue
            work_id = _positive(work.get("id"))
            work_type = str(work.get("type") or "ANIME").lower()
            work_title = work.get("title") if isinstance(work.get("title"), Mapping) else {}
            name_value = _safe(work_title.get("english") or work_title.get("romaji") or work_title.get("native"), 100)
            if work_id and name_value:
                lines.append(f"[{name_value}](https://anilist.co/{work_type}/{work_id}/)")
        embed.add_field(name="Karya popular", value="\n".join(lines) or "Tiada data karya.", inline=False)
        description = _safe(item.get("description") or "Biografi belum tersedia.", 1400)
        detail = self.discord.Embed(title=f"Maklumat watak · {title}", description=description, color=0x4169E1, url=url)
        detail.add_field(name="Nama Jepun", value=_safe(names.get("native") or "—", 120), inline=True)
        detail.add_field(name="Kegemaran", value=_number(item.get("favourites")), inline=True)
        detail.add_field(name="Anime / Manga popular", value="\n".join(lines) or "Tiada data karya.", inline=False)
        if _https((item.get("image") or {}).get("large") if isinstance(item.get("image"), Mapping) else None):
            embed.set_thumbnail(url=item["image"]["large"])
        return embed, _source_view(self.discord, requester_id, detail, [("AniList", url)])

    async def _staff(self, name: str, requester_id: int) -> tuple[Any, Any]:
        item = await self.anilist.find_staff(name)
        names = item.get("name") if isinstance(item.get("name"), Mapping) else {}
        title = _safe(names.get("full") or names.get("native") or "Seiyuu / Staff", 180)
        url = _https(item.get("siteUrl")) or f"https://anilist.co/staff/{_positive(item.get('id'))}/"
        embed = self.discord.Embed(title=title, description=_safe(names.get("native") or "Seiyuu / Staff", 300), color=0xE91E63, url=url)
        embed.set_author(name="Anime Tools · Seiyuu / Staff")
        occupations = item.get("primaryOccupations") if isinstance(item.get("primaryOccupations"), list) else []
        embed.add_field(name="Kerjaya", value=_safe(", ".join(occupations[:3]) or "Staff / Voice Actor", 150), inline=True)
        embed.add_field(name="Kegemaran", value=_number(item.get("favourites")), inline=True)
        characters = item.get("characters", {}).get("nodes", []) if isinstance(item.get("characters"), Mapping) else []
        rows = []
        for character in characters[:6] if isinstance(characters, list) else []:
            if not isinstance(character, Mapping):
                continue
            cid = _positive(character.get("id"))
            cname = character.get("name") if isinstance(character.get("name"), Mapping) else {}
            char_title = _safe(cname.get("full") or cname.get("native") or "Watak", 90)
            if cid:
                rows.append(f"[{char_title}](https://anilist.co/character/{cid}/)")
        embed.add_field(name="Watak popular", value="\n".join(rows) or "Tiada data watak.", inline=False)
        detail = self.discord.Embed(title=f"Maklumat seiyuu / staff · {title}", description=_safe(item.get("description") or "Biografi belum tersedia.", 2500), color=0xE91E63, url=url)
        detail.add_field(name="Nama Jepun", value=_safe(names.get("native") or "—", 120), inline=True)
        detail.add_field(name="Kerjaya", value=_safe(", ".join(occupations) or "Belum diketahui", 180), inline=True)
        detail.add_field(name="Kegemaran", value=_number(item.get("favourites")), inline=True)
        staff_media = item.get("staffMedia", {}).get("nodes", []) if isinstance(item.get("staffMedia"), Mapping) else []
        media_lines = []
        for work in staff_media[:4] if isinstance(staff_media, list) else []:
            if isinstance(work, Mapping):
                wid = _positive(work.get("id"))
                wtype = str(work.get("type") or "ANIME").lower()
                wtitle = work.get("title") if isinstance(work.get("title"), Mapping) else {}
                wname = _safe(wtitle.get("english") or wtitle.get("romaji") or wtitle.get("native"), 80)
                if wid and wname:
                    media_lines.append(f"[{wname}](https://anilist.co/{wtype}/{wid}/)")
        detail.add_field(name="Watak popular", value="\n".join(rows) or "Tiada data watak.", inline=False)
        detail.add_field(name="Karya popular", value="\n".join(media_lines) or "Tiada data karya.", inline=False)
        image = item.get("image") if isinstance(item.get("image"), Mapping) else {}
        if _https(image.get("large")):
            embed.set_thumbnail(url=image["large"])
        return embed, _source_view(self.discord, requester_id, detail, [("AniList", url)])

    async def _random(self, genre: str | None, min_score: int, status: str | None, requester_id: int) -> tuple[Any, Any]:
        media = await self.anilist.random_anime(genre=genre, min_score=min_score, status=status)
        url = _https(media.get("siteUrl")) or f"https://anilist.co/anime/{_positive(media.get('id'))}/"
        embed = _media_detail(self.discord, media)
        embed.color = 0xDEA834
        embed.set_author(name="Anime Tools · Anime Rawak")
        embed.description = _media_description(media)
        embed.add_field(name="Genre", value=_safe(", ".join((media.get("genres") or [])[:5]) or "Belum diketahui", 180), inline=False)
        cover = media.get("coverImage") if isinstance(media.get("coverImage"), Mapping) else {}
        if _https(cover.get("large")):
            embed.set_thumbnail(url=cover["large"])
        detail = _media_detail(self.discord, media)
        return embed, _source_view(self.discord, requester_id, detail, [("AniList", url)])

    async def _countdown(self, name: str, requester_id: int) -> tuple[Any, Any]:
        media = await self.anilist.find_anime(name=name)
        url = _https(media.get("siteUrl")) or f"https://anilist.co/anime/{_positive(media.get('id'))}/"
        next_episode = media.get("nextAiringEpisode") if isinstance(media.get("nextAiringEpisode"), Mapping) else None
        airing_at = _positive(next_episode.get("airingAt")) if next_episode else None
        episode = _positive(next_episode.get("episode")) if next_episode else None
        upcoming = bool(airing_at and episode and airing_at > int(time.time()))
        description = _media_description(media)
        if upcoming:
            description += f"\n\n**Episod {episode}** dijadualkan <t:{airing_at}:R>."
        else:
            description += "\n\nTiada jadual episod seterusnya di AniList."
        embed = self.discord.Embed(title=_anime_title(media), description=description, color=0x4169E1, url=url)
        embed.set_author(name="Anime Tools · Countdown")
        if upcoming:
            embed.add_field(name="Waktu tayangan", value=f"<t:{airing_at}:F>", inline=False)
        cover = media.get("coverImage") if isinstance(media.get("coverImage"), Mapping) else {}
        if _https(cover.get("large")):
            embed.set_thumbnail(url=cover["large"])
        return embed, _source_view(self.discord, requester_id, _media_detail(self.discord, media), [("AniList", url)])

    async def _compare(self, name: str, requester_id: int) -> tuple[Any, Any]:
        data = await self.comparison.compare(name)
        ani = data.get("ani")
        mal = data.get("mal")
        media = ani or data.get("malMapped") or {}
        title = _anime_title(media)
        ani_id = _positive(ani.get("id")) if isinstance(ani, Mapping) else None
        mal_id = _positive(mal.get("mal_id")) if isinstance(mal, Mapping) else None
        ani_url = _https(ani.get("siteUrl")) if isinstance(ani, Mapping) else None
        ani_url = ani_url or (f"https://anilist.co/anime/{ani_id}/" if ani_id else None)
        mal_url = _https(mal.get("url")) if isinstance(mal, Mapping) else None
        mal_url = mal_url or (f"https://myanimelist.net/anime/{mal_id}" if mal_id else None)
        embed = self.discord.Embed(title=title, description=_media_description(media), color=0x9B59B6, url=ani_url or mal_url)
        embed.set_author(name="Anime Compare · AniList + MyAnimeList")
        if ani:
            embed.add_field(
                name="AniList",
                value=f"**{_number(ani.get('averageScore'))}** / 100\nPengguna senarai · **{_number(ani.get('popularity'))}**\nKegemaran · **{_number(ani.get('favourites'))}**",
                inline=True,
            )
        else:
            embed.add_field(name="AniList", value="Data belum tersedia.", inline=True)
        if mal:
            try:
                score = float(mal.get("score") or 0)
                score_text = f"{score:.2f}" if score > 0 else "—"
            except (TypeError, ValueError):
                score_text = "—"
            embed.add_field(
                name="MyAnimeList",
                value=f"**{score_text}** / 10\nMembers · **{_number(mal.get('members'))}**\nKegemaran · **{_number(mal.get('favorites'))}**",
                inline=True,
            )
        else:
            embed.add_field(name="MyAnimeList", value="Data belum tersedia.", inline=True)
        cover = media.get("coverImage") if isinstance(media.get("coverImage"), Mapping) else {}
        if _https(cover.get("large")):
            embed.set_thumbnail(url=cover["large"])
        sources = [("AniList", ani_url), ("MyAnimeList", mal_url)]
        details = self.discord.Embed(
            title=f"Maklumat perbandingan · {title}",
            description=_safe(media.get("description") or "Sinopsis belum tersedia.", 3500),
            color=0x9B59B6,
        )
        if ani_id:
            details.add_field(name="AniList ID", value=str(ani_id), inline=True)
        if mal_id:
            details.add_field(name="MAL ID", value=str(mal_id), inline=True)
        if ani:
            details.add_field(name="AniList score", value=f"{_number(ani.get('averageScore'))} / 100", inline=True)
        if mal:
            try:
                mal_rank = int(mal.get("rank") or 0)
            except (TypeError, ValueError, OverflowError):
                mal_rank = 0
            details.add_field(name="MAL score / rank", value=f"{mal.get('score') or '—'} / 10 · {('#' + str(mal_rank)) if mal_rank > 0 else 'Rank —'}", inline=True)
            details.add_field(name="MAL members", value=_number(mal.get("members")), inline=True)
            details.add_field(name="MAL favourites", value=_number(mal.get("favorites")), inline=True)
        return embed, _source_view(self.discord, requester_id, details, [(label, url) for label, url in sources if url])

    async def _watchlist_embed(self, user_id: int) -> Any:
        rows = await asyncio.to_thread(self.store.watchlist, user_id)
        embed = self.discord.Embed(title="Anime Watchlist", color=0x4169E1)
        lines = []
        for index, item in enumerate(rows[:25], 1):
            title = _safe(item.get("title") or f"AniList #{item.get('id')}", 140)
            status = _STATUS_LABELS.get(str(item.get("status") or "PLANNING"), "Plan to Watch")
            url = _https(item.get("url"))
            label = f"{index}. [{title}]({url})" if url else f"{index}. {title}"
            lines.append(f"{label} · {status} · ID {_safe(item.get('id'), 20)}")
        embed.description = "\n".join(lines) or "Watchlist masih kosong."
        embed.set_footer(text=f"{len(rows)} anime disimpan · Paparan maksimum 25")
        return embed

    def register_commands(self, bot: Any, bridge: Any) -> None:
        discord = self.discord

        @bot.bridge_command(name="character", description="Cari character anime / manga di AniList")
        @bridge.bridge_option("name", str, description="Nama character", min_length=1, max_length=100)
        async def character(ctx: Any, name: str) -> None:
            await self._run_card(ctx, lambda: self._character(name, int(ctx.author.id)))

        @bot.bridge_command(name="seiyuu", description="Cari seiyuu / voice actor di AniList")
        @bridge.bridge_option("name", str, description="Nama seiyuu / staff", min_length=1, max_length=100)
        async def seiyuu(ctx: Any, name: str) -> None:
            await self._run_card(ctx, lambda: self._staff(name, int(ctx.author.id)))

        @bot.bridge_command(name="animerandom", description="Gacha anime rawak daripada AniList")
        @bridge.bridge_option("genre", str, description="Genre anime", required=False, max_length=80)
        @bridge.bridge_option("min_score", int, description="Minimum score 0 hingga 100", required=False, min_value=0, max_value=100)
        @bridge.bridge_option("status", str, description="Status anime", required=False, choices=["RELEASING", "FINISHED", "NOT_YET_RELEASED"])
        async def animerandom(ctx: Any, genre: str | None = None, min_score: int = 60, status: str | None = None) -> None:
            await self._run_card(ctx, lambda: self._random(genre, min_score, status, int(ctx.author.id)))

        @bot.bridge_command(name="countdown", description="Countdown episod anime seterusnya")
        @bridge.bridge_option("name", str, description="Nama anime", min_length=1, max_length=100)
        async def countdown(ctx: Any, name: str) -> None:
            await self._run_card(ctx, lambda: self._countdown(name, int(ctx.author.id)))

        @bot.bridge_command(name="animecompare", description="Bandingkan data AniList dan MyAnimeList")
        @bridge.bridge_option("name", str, description="Nama anime", min_length=1, max_length=100)
        async def animecompare(ctx: Any, name: str) -> None:
            await self._run_card(ctx, lambda: self._compare(name, int(ctx.author.id)))

        # Prefix-only aliases from the Node.js MessageCreate router.
        @bot.command(name="char")
        async def character_prefix(ctx: Any, *, name: str) -> None:
            await self._run_card(ctx, lambda: self._character(name, int(ctx.author.id)))

        @bot.command(name="randomanime")
        async def random_anime_prefix(ctx: Any, *, genre: str | None = None) -> None:
            await self._run_card(ctx, lambda: self._random(genre, 60, None, int(ctx.author.id)))

        @bot.command(name="compare")
        async def compare_prefix(ctx: Any, *, name: str) -> None:
            await self._run_card(ctx, lambda: self._compare(name, int(ctx.author.id)))

        @bot.bridge_group(name="watchlist", description="Watchlist anime per pengguna", invoke_without_command=True)
        @bridge.map_to("list")
        async def watchlist(ctx: Any) -> None:
            await _respond(ctx, embed=await self._watchlist_embed(int(ctx.author.id)), ephemeral=True)

        @watchlist.command(name="add", description="Tambah anime menggunakan AniList ID")
        @bridge.bridge_option("id", int, description="AniList anime ID", min_value=1)
        @bridge.bridge_option("status", str, description="Status watchlist", required=False, choices=list(_WATCH_STATUSES))
        async def watchlist_add(ctx: Any, id: int, status: str = "PLANNING") -> None:
            try:
                selected_status = str(status or "PLANNING").upper()
                if selected_status not in _WATCH_STATUSES:
                    raise ValueError("Status watchlist tidak sah.")
                await _defer(ctx)
                media = await self.anilist.find_anime(media_id=id)
                item = {
                    "id": int(media["id"]),
                    "title": _anime_title(media),
                    "url": _https(media.get("siteUrl")) or f"https://anilist.co/anime/{int(media['id'])}/",
                    "cover": _https((media.get("coverImage") or {}).get("large")) if isinstance(media.get("coverImage"), Mapping) else None,
                    "status": selected_status,
                    "mediaStatus": media.get("status"),
                    "episodes": media.get("episodes"),
                }
                saved = await asyncio.to_thread(self.store.add_watch, ctx.author.id, item)
                await _respond(ctx, content=f"✅ **{_safe(saved['title'], 150)}** ditambah sebagai **{_STATUS_LABELS[selected_status]}**.", ephemeral=True)
            except Exception as error:
                self.logger.exception("[Anime Tools] Watchlist add gagal.")
                await _respond(ctx, content=f"❌ {_safe(error, 200)}", ephemeral=True)

        @watchlist.command(name="remove", description="Buang anime daripada watchlist")
        @bridge.bridge_option("id", int, description="AniList anime ID", min_value=1)
        async def watchlist_remove(ctx: Any, id: int) -> None:
            removed = await asyncio.to_thread(self.store.remove_watch, ctx.author.id, id)
            await _respond(ctx, content="✅ Anime dibuang daripada watchlist." if removed else "❌ Anime itu tiada dalam watchlist.", ephemeral=True)

        @watchlist.command(name="status", description="Tukar status anime dalam watchlist")
        @bridge.bridge_option("id", int, description="AniList anime ID", min_value=1)
        @bridge.bridge_option("status", str, description="Status watchlist", choices=list(_WATCH_STATUSES))
        async def watchlist_status(ctx: Any, id: int, status: str) -> None:
            selected_status = str(status or "").upper()
            if selected_status not in _WATCH_STATUSES:
                await _respond(ctx, content="❌ Status watchlist tidak sah.", ephemeral=True)
                return
            item = await asyncio.to_thread(self.store.update_watch, ctx.author.id, id, {"status": selected_status})
            if item:
                await _respond(ctx, content=f"✅ **{_safe(item.get('title'), 150)}** → **{_STATUS_LABELS[selected_status]}**.", ephemeral=True)
            else:
                await _respond(ctx, content="❌ Anime itu tiada dalam watchlist.", ephemeral=True)



def register_anime_tools_commands(
    bot: Any,
    bridge: Any,
    store: Any,
    logger: logging.Logger,
    *,
    discord_module: Any,
) -> AnimeToolsRuntime:
    runtime = AnimeToolsRuntime(store, logger, discord_module=discord_module)
    runtime.register_commands(bot, bridge)
    return runtime


__all__ = ["AnimeToolsRuntime", "register_anime_tools_commands"]
