"""Interactive, requester-scoped command Help Center for Pycord."""
from __future__ import annotations

import asyncio
import logging
import re
from collections.abc import Mapping
from typing import Any

from core.prefix import DEFAULT_PREFIX

PAGE_SIZE = 6
VIEW_TIMEOUT_SECONDS = 180
_CONTROL_RE = re.compile(r"[\x00-\x1f\x7f]")

# Descriptions stay curated, but availability comes from the live Bridge registry.
# New top-level commands are appended to Utility automatically.
HELP_CATEGORIES: dict[str, dict[str, Any]] = {
    "music": {
        "label": "Music", "emoji": "🎵",
        "description": "Main lagu, urus queue, playlist dan audio player.",
        "items": [
            (("play",), "Cari lagu, pautan audio atau YouTube playlist."),
            (("join",), "Sambungkan bot ke voice channel."),
            (("pause", "resume"), "Jeda atau sambung lagu semasa."),
            (("skip", "back", "stop"), "Langkau, ulang lagu terdahulu atau hentikan player."),
            (("queue", "nowplaying"), "Lihat queue dan lagu yang sedang dimainkan."),
            (("loop", "shuffle", "autoplay"), "Urus loop, susunan queue dan AutoPlay."),
            (("volume", "musicfilter", "equalizer", "karaoke"), "Laraskan volume dan audio filter."),
            (("playlistlist", "playlistsave", "playlistload", "playlistdelete"), "Urus playlist tersimpan."),
            (("history", "favorites"), "Pilih lagu daripada sejarah atau kegemaran."),
            (("mystats", "musicstats"), "Lihat statistik muzik sendiri atau server."),
            (("djstatus", "djmode", "djrole", "djremoverole", "djidle"), "Urus DJ Mode, role DJ dan Idle Disconnect."),
            (("musicconfig", "music247", "voteskiptoggle", "voteskip", "musicrequestchannel", "musicremovechannel", "musicresume", "skin"), "Urus 24/7, Vote Skip, request channel dan Player Skin."),
        ],
        "examples": [
            ("/play query:Gurenge", "Cari lagu melalui slash command."),
            ("{prefix}p Gurenge", "Main lagu menggunakan prefix server."),
            ("/equalizer preset:bass", "Pilih preset equalizer."),
        ],
        "guide": "Masuk voice channel sebelum memainkan lagu. Sesetengah kawalan mengikuti DJ Mode dan permission server.",
    },
    "anime": {
        "label": "Anime", "emoji": "🌸",
        "description": "Jadual airing, feed AniList, carian anime, watak, seiyuu dan watchlist.",
        "items": [
            (("animeairing",), "Lihat anime Jepun bukan dewasa yang akan airing dalam tempoh 1–168 jam."),
            (("anilist",), "Jadual, seasonal, studio, manga, staff dan reminder airing."),
            (("character", "seiyuu"), "Cari watak dan pelakon suara."),
            (("animerandom", "countdown", "animecompare"), "Anime rawak, countdown episod dan perbandingan MAL."),
            (("watchlist",), "Urus Plan to Watch, Watching, Completed dan status lain."),
        ],
        "examples": [
            ("/animeairing hours:24", "Lihat anime yang akan airing dalam 24 jam."),
            ("/character name:Frieren", "Cari maklumat watak."),
            ("/anilist seasonal", "Lihat anime mengikut musim."),
            ("/watchlist list", "Lihat watchlist peribadi."),
        ],
        "guide": "Watchlist dan reminder peribadi disimpan mengikut akaun pengguna.",
    },
    "notify": {
        "label": "Notification", "emoji": "🔔",
        "description": "AniList, MAL News, Notify/RSS, Social, Video, Telegram dan Quiet Hours.",
        "items": [
            (("notify", "malnews", "social"), "Urus feed RSS, MAL, YouTube, Twitch dan GitHub."),
            (("video",), "Paparkan maklumat video daripada pautan disokong."),
            (("telegram",), "Urus bridge Telegram ke Discord."),
            (("quiet", "notiftest", "sources"), "Quiet Hours, ujian notifikasi dan status sumber."),
            (("healthwatch",), "Semak yt-dlp, FFmpeg, AniList dan MAL RSS."),
        ],
        "examples": [
            ("/malnews test", "Uji penghantaran berita MAL."),
            ("/quiet status", "Semak Quiet Hours server."),
            ("/healthwatch test", "Jalankan pemeriksaan dependency."),
        ],
        "guide": "Tetapan channel, role dan sumber memerlukan permission server yang sesuai.",
    },
    "community": {
        "label": "Community", "emoji": "💬",
        "description": "Suggestion, ticket, role menu dan pengurusan komuniti.",
        "items": [
            (("suggest", "suggestconfig", "suggeststatus"), "Hantar dan urus suggestion."),
            (("ticket",), "Sediakan panel support dan tutup ticket."),
            (("rolemenu", "moderation temprole"), "Role menu dan temporary role."),
            (("setup",), "Welcome, leave, log, auto-role dan channel server."),
        ],
        "examples": [
            ("/suggest text:Tambah malam movie anime", "Hantar cadangan komuniti."),
            ("/ticket panel", "Sediakan panel support."),
            ("/rolemenu create", "Bina pilihan role."),
        ],
        "guide": "Konfigurasi panel dan role mengikuti permission server serta hierarki role bot.",
    },
    "moderation": {
        "label": "Moderation", "emoji": "🛡️",
        "description": "Amaran, sekatan, AutoMod dan rekod kes.",
        "items": [
            (("moderation warn", "moderation warnings", "moderation clearwarnings"), "Beri, semak dan kosongkan amaran."),
            (("moderation timeout", "moderation kick", "moderation ban", "moderation unban"), "Urus sekatan dan akses ahli."),
            (("moderation purge", "moderation lock", "moderation unlock", "moderation slowmode"), "Kawal mesej dan akses channel."),
            (("moderation case", "moderation cases", "caseadmin", "automod"), "Urus rekod kes dan AutoMod."),
        ],
        "examples": [
            ("/moderation warn user:@Ahli reason:Spam", "Beri amaran berserta sebab."),
            ("/moderation warnings user:@Ahli", "Semak amaran ahli."),
            ("/automod", "Lihat tetapan AutoMod."),
        ],
        "guide": "Tindakan mengikuti permission dan hierarki role. Bot memerlukan permission Discord yang sepadan.",
    },
    "utility": {
        "label": "Utility", "emoji": "🧰",
        "description": "Bantuan, prefix, level, reminder, AI dan statistik.",
        "items": [
            (("help", "ping", "prefix"), "Pusat bantuan, latency dan prefix."),
            (("rank", "leaderboard", "serverstats"), "Lihat level, XP dan statistik server."),
            (("reminder", "ai", "setaichannel"), "Reminder dan Gemini AI."),
            (("system status", "system userinfo", "system serverinfo", "system avatar"), "Status bot, profil pengguna dan maklumat server."),
        ],
        "examples": [
            ("/help", "Buka pusat bantuan Kirin."),
            ("{prefix}p Gurenge", "Contoh command prefix."),
            ("/rank", "Lihat kad level sendiri."),
        ],
        "guide": "Tetapan server memerlukan permission pengurusan yang sesuai.",
    },
    "admin": {
        "label": "Admin / Owner", "emoji": "⚙️",
        "description": "Backup, operasi owner dan tetapan pengurusan.",
        "items": [
            (("musicconfig", "settempvoice"), "Tetapan Music dan temporary voice."),
            (("presence",), "Tetapkan Activity global, Auto rotation, lihat status dan reset Presence."),
            (("backup",), "Sediakan KirinBackup untuk owner."),
            (("owner",), "Dashboard operasi owner bot."),
        ],
        "examples": [
            ("/musicconfig", "Semak tetapan Music server."),
            ("/presence status", "Lihat Discord Activity global bot."),
            ("/presence auto state:on interval:60", "Hidupkan Auto Presence dengan sela 60 saat."),
            ("/backup", "Hantar backup kepada owner bot."),
            ("/owner", "Buka dashboard operasi."),
        ],
        "guide": "Command owner hanya boleh digunakan oleh pemilik bot yang disahkan.",
    },
}


def _safe_text(value: object, limit: int = 350) -> str:
    text = _CONTROL_RE.sub(" ", str(value or ""))
    text = " ".join(text.replace("@", "@\u200b").split())
    return text if len(text) <= limit else text[: max(0, limit - 1)].rstrip() + "…"


def _category_state(category: object = "home", page: object = 0, *, categories: Mapping[str, Any] | None = None) -> tuple[str, int, int]:
    available = HELP_CATEGORIES if categories is None else categories
    key = str(category or "home").strip().lower()
    if key != "home" and key not in available:
        key = "home"
    try:
        requested = int(page)
    except (TypeError, ValueError, OverflowError):
        requested = 0
    items = available.get(key, {}).get("items", ()) if key != "home" else ()
    pages = max(1, (len(items) + PAGE_SIZE - 1) // PAGE_SIZE)
    return key, max(0, min(requested, pages - 1)), pages


def _qualified_name(command: Any) -> str:
    qualified = getattr(command, "qualified_name", None)
    if qualified:
        return str(qualified).strip().lower()
    name = str(getattr(command, "name", "") or "").strip().lower()
    parent = getattr(command, "parent", None)
    parent_name = getattr(parent, "qualified_name", None) or getattr(parent, "name", None)
    return f"{parent_name} {name}".strip().lower() if parent_name else name


def _registered_commands(bot: Any) -> dict[str, str]:
    walker = getattr(bot, "walk_bridge_commands", None)
    try:
        commands = walker() if callable(walker) else getattr(bot, "bridge_commands", ())
    except Exception:
        commands = getattr(bot, "bridge_commands", ())
    result: dict[str, str] = {}
    for command in commands or ():
        name = _qualified_name(command)
        if name:
            description = getattr(command, "description", None) or getattr(command, "brief", None) or "Command Kirin Bots."
            result[name] = _safe_text(description, 180)
    return result


def _available_categories(registry: Mapping[str, str]) -> dict[str, dict[str, Any]]:
    roots = {name.split(" ", 1)[0] for name in registry}
    result: dict[str, dict[str, Any]] = {}
    covered: set[str] = set()
    for key, definition in HELP_CATEGORIES.items():
        rows = []
        for names, description in definition["items"]:
            matches = tuple(name for name in names if name in registry or (" " not in name and name in roots))
            if matches:
                rows.append((matches, description))
                covered.update(name.split(" ", 1)[0] for name in matches)
        if rows:
            result[key] = {**definition, "items": rows}

    extras = [
        ((name,), description or "Command Kirin Bots.")
        for name, description in sorted(registry.items())
        if " " not in name and name not in covered and name != "help"
    ]
    if extras:
        utility = result.setdefault("utility", {**HELP_CATEGORIES["utility"], "items": []})
        utility["items"] = list(utility["items"]) + extras
    return result


def _help_embed(discord: Any, categories: Mapping[str, Any], category: str, page: int, prefix: str) -> Any:
    key, page, pages = _category_state(category, page, categories=categories)
    safe_prefix = _safe_text(prefix, 32) or DEFAULT_PREFIX
    embed = discord.Embed(color=0x5865F2)
    embed.set_author(name="Kirin Help")
    if key == "home":
        lines = ["Pilih kategori melalui menu di bawah untuk melihat command."]
        lines.extend(f"{item['emoji']} **{item['label']}**\n{item['description']}" for item in categories.values())
        embed.title = "📖 Pusat Command"
        embed.description = "\n\n".join(lines)[:4000]
        embed.set_footer(text=f"{len(categories)} kategori · Prefix server: {safe_prefix}")
        return embed
    item = categories[key]
    lines = [item["description"]]
    start = page * PAGE_SIZE
    for names, description in item["items"][start : start + PAGE_SIZE]:
        names_text = " ".join("/" + _safe_text(name, 80) for name in names)
        lines.append(f"{names_text}\n{_safe_text(description, 300)}")
    embed.title = f"{item['emoji']} {item['label']}"
    embed.description = "\n\n".join(lines)[:4000]
    embed.set_footer(text=f"{item['label']} · Halaman {page + 1}/{pages} · Prefix server: {safe_prefix}")
    return embed


def _info_embed(discord: Any, categories: Mapping[str, Any], category: str, prefix: str) -> Any:
    item = categories.get(category) or {
        "label": "Pusat Command", "emoji": "📖",
        "description": "Pilih kategori untuk meneroka command Kirin Bots.",
        "examples": [
            ("/help", "Buka panel bantuan Kirin."),
            ("/play query:Gurenge", "Cari lagu melalui slash command."),
            ("{prefix}p Gurenge", "Main lagu menggunakan prefix server."),
        ],
        "guide": "Gunakan menu kategori untuk mencari command dan pilih slash command daripada menu Discord.",
    }
    safe_prefix = _safe_text(prefix, 32) or DEFAULT_PREFIX
    examples = [
        f"{_safe_text(command.replace('{prefix}', safe_prefix), 120)} — {_safe_text(description, 220)}"
        for command, description in item.get("examples", ())
    ]
    embed = discord.Embed(title=f"{item['emoji']} {item['label']} · Panduan", description=_safe_text(item["description"], 1000), color=0x5865F2)
    if examples:
        embed.add_field(name="Contoh penggunaan", value="\n".join(examples)[:1024], inline=False)
    embed.add_field(name="Cara guna", value=_safe_text(item.get("guide", ""), 1000), inline=False)
    embed.set_footer(text=f"Prefix server: {safe_prefix}")
    return embed


def _create_help_view(discord: Any, *, owner_id: object, guild_id: object, prefix: str, categories: Mapping[str, Any], logger: logging.Logger) -> Any:
    """Create the Node-compatible Help panel with Menu and More Info actions."""
    ui = discord.ui

    class HelpPanelView(ui.View):
        def __init__(self) -> None:
            super().__init__(timeout=VIEW_TIMEOUT_SECONDS)
            self.owner_id = str(owner_id)
            self.guild_id = str(guild_id or "")
            self.category = "home"
            self.page = 0
            self.message: Any = None
            self._rebuild()

        def _state(self) -> tuple[str, int, int]:
            return _category_state(self.category, self.page, categories=categories)

        def _rebuild(self) -> None:
            self.clear_items()
            menu = ui.Button(
                label="Menu", emoji="📖", style=discord.ButtonStyle.secondary,
                custom_id=f"kirin_help:menu:{self.owner_id}", row=0,
            )
            info = ui.Button(
                label="More Info", emoji="ℹ️", style=discord.ButtonStyle.secondary,
                custom_id=f"kirin_help:info:{self.owner_id}", row=0,
            )
            menu.callback = self._open_menu
            info.callback = self._more_info
            self.add_item(menu)
            self.add_item(info)

        async def interaction_check(self, interaction: Any) -> bool:
            user_id = str(getattr(getattr(interaction, "user", None), "id", ""))
            guild_id_now = getattr(interaction, "guild_id", None)
            valid_guild = not self.guild_id or guild_id_now is None or str(guild_id_now) == self.guild_id
            if user_id == self.owner_id and valid_guild:
                return True
            await interaction.response.send_message(
                "❌ Menu Help ini milik pengguna yang membukanya.",
                ephemeral=True, allowed_mentions=discord.AllowedMentions.none(),
            )
            return False

        async def _open_menu(self, interaction: Any) -> None:
            options = [discord.SelectOption(
                label="Semua kategori", value="home:0", emoji="📖", default=self.category == "home"
            )]
            for key, item in categories.items():
                _, _, page_count = _category_state(key, 0, categories=categories)
                selected_page = self.page if key == self.category else 0
                selected_page = min(selected_page, page_count - 1)
                options.append(discord.SelectOption(
                    label=_safe_text(item["label"], 80), value=f"{key}:{selected_page}",
                    emoji=item["emoji"],
                    description=_safe_text(f"{page_count} halaman · {item['description']}", 95),
                    default=key == self.category,
                ))
            current, page, pages = self._state()
            if current != "home" and page > 0:
                options.append(discord.SelectOption(
                    label="Halaman sebelumnya", value=f"{current}:{page - 1}", emoji="◀️",
                    description=f"{categories[current]['label']} · Halaman {page}/{pages}",
                ))
            if current != "home" and page + 1 < pages:
                options.append(discord.SelectOption(
                    label="Halaman seterusnya", value=f"{current}:{page + 1}", emoji="▶️",
                    description=f"{categories[current]['label']} · Halaman {page + 2}/{pages}",
                ))
            selector = ui.Select(
                placeholder="Pilih kategori atau halaman", min_values=1, max_values=1,
                options=options[:25],
            )

            class HelpMenuModal(ui.DesignerModal):
                def __init__(self) -> None:
                    super().__init__(
                        ui.Label(
                            label="Kategori dan halaman", item=selector,
                            description="Pilih kategori atau tukar halaman kategori semasa.",
                        ),
                        title="Menu command", custom_id=f"kirin_help:choose:{self_view.owner_id}",
                        timeout=120,
                    )

                async def on_submit(self, modal_interaction: Any) -> None:
                    if str(getattr(modal_interaction.user, "id", "")) != self_view.owner_id:
                        await modal_interaction.response.send_message("❌ Menu ini bukan untuk kamu.", ephemeral=True)
                        return
                    selected = str((getattr(selector, "values", []) or ["home:0"])[0])
                    try:
                        selected_category, raw_page = selected.split(":", 1)
                        requested_page = int(raw_page)
                    except (ValueError, TypeError):
                        await modal_interaction.response.send_message("❌ Pilihan menu tidak sah.", ephemeral=True)
                        return
                    if selected_category != "home" and selected_category not in categories:
                        await modal_interaction.response.send_message("❌ Kategori ini tidak tersedia.", ephemeral=True)
                        return
                    normalized, page_number, _ = _category_state(
                        selected_category, requested_page, categories=categories
                    )
                    if page_number != requested_page:
                        await modal_interaction.response.send_message("❌ Halaman ini tidak tersedia.", ephemeral=True)
                        return
                    self_view.category = normalized
                    self_view.page = page_number
                    self_view._rebuild()
                    await modal_interaction.response.edit_message(
                        embed=_help_embed(discord, categories, self_view.category, self_view.page, prefix),
                        view=self_view,
                    )

            self_view = self
            await interaction.response.send_modal(HelpMenuModal())

        async def _more_info(self, interaction: Any) -> None:
            current, page, _ = self._state()
            embed = _info_embed(discord, categories, current, prefix)
            blocks = [f"### {embed.title or 'Panduan command'}", str(embed.description or "")]
            for field in getattr(embed, "fields", []):
                blocks.append(f"**{field.name}**\n{field.value}")
            blocks.append(f"**Prefix server** · {_safe_text(prefix, 32) or DEFAULT_PREFIX}")
            body = "\n\n".join(blocks)[:3900]

            class HelpInfoModal(ui.DesignerModal):
                def __init__(self) -> None:
                    super().__init__(
                        ui.TextDisplay(body), title="Panduan command",
                        custom_id=f"kirin_help:modal:{self_view.owner_id}", timeout=120,
                    )

                async def on_submit(self, modal_interaction: Any) -> None:
                    if str(getattr(modal_interaction.user, "id", "")) != self_view.owner_id:
                        await modal_interaction.response.send_message("❌ Popup ini bukan untuk kamu.", ephemeral=True)
                        return
                    await modal_interaction.response.defer()

            self_view = self
            await interaction.response.send_modal(HelpInfoModal())

        async def on_timeout(self) -> None:
            for child in self.children:
                child.disabled = True
            edit = getattr(self.message, "edit", None)
            if callable(edit):
                try:
                    await edit(view=self)
                except Exception:
                    logger.debug("Help panel tamat tempoh sebelum dapat dikemas kini.", exc_info=True)

    return HelpPanelView()
def register_help_command(bot: Any, store: Any, logger: logging.Logger, *, discord_module: Any) -> None:
    """Register Help as both a slash command and the configured-prefix command."""

    @bot.bridge_command(name="help", description="Buka pusat bantuan command Kirin Bots")
    async def help_command(ctx: Any) -> None:
        guild = getattr(ctx, "guild", None)
        guild_id = getattr(guild, "id", None)
        prefix = DEFAULT_PREFIX
        if guild_id is not None:
            try:
                prefix = await asyncio.to_thread(store.get_prefix, guild_id, DEFAULT_PREFIX)
            except Exception:
                logger.exception("[Help] Gagal membaca prefix server; guna prefix default.")

        categories = _available_categories(_registered_commands(bot))
        view = _create_help_view(
            discord_module,
            owner_id=getattr(getattr(ctx, "author", None), "id", "0"),
            guild_id=guild_id,
            prefix=prefix,
            categories=categories,
            logger=logger,
        )
        kwargs: dict[str, Any] = {
            "embed": _help_embed(discord_module, categories, "home", 0, prefix),
            "view": view,
            "allowed_mentions": discord_module.AllowedMentions.none(),
        }
        if bool(getattr(ctx, "is_app", False)):
            kwargs["ephemeral"] = True
        try:
            message = await ctx.respond(**kwargs)
            if callable(getattr(message, "edit", None)):
                view.message = message
        except Exception:
            view.stop()
            logger.exception("[Help] Gagal menghantar pusat bantuan.")
            raise

    logger.info("Registered interactive Help Center with %d Bridge commands, including nested subcommands.", len(_registered_commands(bot)))
