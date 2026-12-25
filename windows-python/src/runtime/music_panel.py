"""Interactive Pycord music player panel and ephemeral music tools."""
from __future__ import annotations

import asyncio
import copy
import io
import logging
import re
import secrets
import time
import unicodedata
from collections.abc import Mapping, Sequence
from typing import Any
from urllib.parse import urlsplit

from core.music_lyrics import parse_lyrics_search_query, split_pages
from services.music_lyrics import MusicLyricsService
from core.music_lyrics_localization import MusicLyricsLocalization


QUEUE_PAGE_SIZE = 10
QUEUE_TITLE_PREVIEW_LIMIT = 56
QUEUE_INDEX_EMOJIS = ("1️⃣", "2️⃣", "3️⃣", "4️⃣", "5️⃣", "6️⃣", "7️⃣", "8️⃣", "9️⃣", "🔟")
TRACK_PICKER_PAGE_SIZE = 25
VIEW_TIMEOUT = 180.0
PLAYLIST_LIBRARY_PAGE_SIZE = 4
PLAYLIST_DETAILS_PAGE_SIZE = 5
PLAYLIST_VIEW_TIMEOUT = 900.0


def _id(value: object) -> str:
    raw = getattr(value, "id", value)
    return str(raw).strip() if raw is not None else ""


def _short(value: object, limit: int = 100) -> str:
    text = " ".join(str(value or "").replace("`", "'").split())
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _duration(value: object) -> str:
    try:
        seconds = max(0, int(float(value or 0)))
    except (TypeError, ValueError, OverflowError):
        return "LIVE / tidak diketahui"
    hours, remainder = divmod(seconds, 3600)
    minutes, seconds = divmod(remainder, 60)
    return f"{hours}:{minutes:02d}:{seconds:02d}" if hours else f"{minutes}:{seconds:02d}"


def _safe_url(value: object) -> str | None:
    text = str(value or "").strip()
    if not text or len(text) > 2048:
        return None
    try:
        parsed = urlsplit(text)
        return text if parsed.scheme.lower() in {"http", "https"} and parsed.hostname else None
    except ValueError:
        return None


def _progress(position: object, duration: object) -> str:
    at = _duration(position)
    try:
        known_duration = float(duration or 0)
    except (TypeError, ValueError, OverflowError):
        known_duration = 0.0
    total = _duration(duration) if known_duration > 0 else "LIVE"
    return f"{at} / {total}"


def _queue_track_identity(track: Mapping[str, Any]) -> tuple[str, str, str]:
    return (
        str(track.get("requestId") or ""),
        str(track.get("url") or ""),
        str(track.get("title") or ""),
    )


class MusicPanelManager:
    """Own per-guild player messages and build safe, user-bound interaction views."""

    def __init__(
        self,
        bot: Any,
        player: Any,
        queue: Any,
        store: Any,
        lyrics: MusicLyricsService,
        *,
        discord_module: Any,
        presence_manager: Any = None,
        lyrics_localization: MusicLyricsLocalization | None = None,
        logger: logging.Logger | None = None,
    ) -> None:
        self._bot = bot
        self._player = player
        self._queue = queue
        self._store = store
        self._lyrics = lyrics
        self._lyrics_localization = lyrics_localization or MusicLyricsLocalization(logger=logger)
        self._discord = discord_module
        self._presence = presence_manager
        self._logger = logger or logging.getLogger(__name__)
        self._panels: dict[str, Any] = {}
        self._locks: dict[str, asyncio.Lock] = {}
        self._last_render: dict[str, str] = {}
        self._refresh_requested: set[str] = set()
        self._lyrics_sessions: dict[str, dict[str, Any]] = {}
        self._background_tasks: set[asyncio.Task[Any]] = set()
        self._external_audio_guard: Any = None

    def set_external_audio_guard(self, guard: Any) -> None:
        """Prevent Music panel actions from controlling a Radio voice stream."""
        if guard is not None and not callable(guard):
            raise TypeError("External audio guard mesti boleh dipanggil.")
        self._external_audio_guard = guard

    def attach(self, guild_id: object, message: Any) -> None:
        gid = _id(guild_id)
        if not gid or message is None:
            return
        old = self._panels.get(gid)
        self._panels[gid] = message
        self._last_render.pop(gid, None)
        replaced = old is None or _id(old) != _id(message)
        if old is not None and replaced:
            delete = getattr(old, "delete", None)
            if callable(delete):
                try:
                    self._spawn_task(delete(), "old music panel cleanup")
                except RuntimeError:
                    self._logger.debug("[Music] Panel lama tidak dapat dijadualkan untuk dipadam.")
        if replaced:
            self._spawn_task(
                self._relocate_active_lyrics_panels(gid, message),
                "lyrics panel relocation",
            )

    async def publish(self, guild: Any, channel: Any = None) -> Any:
        if guild is None:
            raise ValueError("Server tidak dijumpai.")
        gid = _id(guild)
        target = channel
        if target is None:
            snapshot = await self._queue.snapshot(gid)
            channel_id = snapshot.get("textChannelId")
            if channel_id:
                getter = getattr(guild, "get_channel", None)
                target = getter(int(channel_id)) if callable(getter) and str(channel_id).isdigit() else None
        if target is None or not callable(getattr(target, "send", None)):
            raise ValueError("Saluran teks player tidak dijumpai.")
        snapshot = await self._queue.snapshot(gid)
        saved = await self._queue.last_session(gid)
        settings = await asyncio.to_thread(self._store.settings, gid)
        view = self._build_panel(guild, snapshot, saved, settings)
        kwargs: dict[str, Any] = {"view": view}
        allowed_mentions = self._no_mentions()
        if allowed_mentions is not None:
            kwargs["allowed_mentions"] = allowed_mentions
        message = await target.send(**kwargs)
        self.attach(gid, message)
        self._last_render[gid] = self._render_key(snapshot, saved, settings)
        return message

    async def publish_safely(self, guild: Any, channel: Any = None) -> Any:
        try:
            return await self.publish(guild, channel)
        except Exception as error:
            self._logger.warning("[Music] Panel tidak dapat dihantar: %s", error)
            return None

    async def refresh(self, guild_id: object) -> None:
        gid = _id(guild_id)
        await self._refresh_presence()
        message = self._panels.get(gid)
        if not gid or message is None:
            return
        lock = self._locks.setdefault(gid, asyncio.Lock())
        async with lock:
            self._refresh_requested.add(gid)
            while gid in self._refresh_requested:
                self._refresh_requested.discard(gid)
                guild = getattr(message, "guild", None) or self._bot.get_guild(int(gid))
                if guild is None:
                    self._panels.pop(gid, None)
                    self._last_render.pop(gid, None)
                    return
                snapshot = await self._queue.snapshot(gid)
                self._update_following_lyrics(gid, snapshot.get("current"))
                saved = await self._queue.last_session(gid)
                settings = await asyncio.to_thread(self._store.settings, gid)
                key = self._render_key(snapshot, saved, settings)
                if self._last_render.get(gid) == key:
                    continue
                view = self._build_panel(guild, snapshot, saved, settings)
                edit_kwargs: dict[str, Any] = {"view": view}
                allowed_mentions = self._no_mentions()
                if allowed_mentions is not None:
                    edit_kwargs["allowed_mentions"] = allowed_mentions
                try:
                    await message.edit(**edit_kwargs)
                    self._last_render[gid] = key
                except Exception as error:
                    if getattr(error, "status", None) == 404 or getattr(error, "code", None) == 10008:
                        self._panels.pop(gid, None)
                        self._last_render.pop(gid, None)
                    else:
                        self._logger.warning("[Music] Gagal refresh panel guild %s: %s", gid, error)
                    return

    async def _refresh_presence(self) -> None:
        if self._presence is None:
            return
        try:
            await self._presence.refresh()
        except Exception:
            self._logger.exception("[Music] Presence gagal dikemas kini selepas perubahan player.")

    @staticmethod
    def _render_key(
        snapshot: Mapping[str, Any], saved: object, settings: Mapping[str, Any] | None = None
    ) -> str:
        current = snapshot.get("current") if isinstance(snapshot.get("current"), Mapping) else {}
        waiting = snapshot.get("queue") if isinstance(snapshot.get("queue"), list) else []
        saved_current = saved.get("current") if isinstance(saved, Mapping) else None
        saved_queue = saved.get("queue") if isinstance(saved, Mapping) else []
        return repr((
            snapshot.get("state"), current.get("requestId"), current.get("url"),
            tuple((item.get("requestId"), item.get("url")) for item in waiting if isinstance(item, Mapping)),
            snapshot.get("volume"), snapshot.get("loop"), snapshot.get("autoplay"),
            snapshot.get("voiceChannelId"), snapshot.get("position") if snapshot.get("state") == "paused" else None,
            bool(saved_current or saved_queue),
            tuple(sorted((str(key), repr(value)) for key, value in (settings or {}).items())),
        ))

    def _markdown(self, value: object, limit: int = 180) -> str:
        text = _short(value, limit)
        utils = getattr(self._discord, "utils", None)
        escape = getattr(utils, "escape_markdown", None)
        if callable(escape):
            try:
                return escape(text, as_needed=False, ignore_links=True)
            except TypeError:
                return escape(text)
        for character in ("\\", "*", "_", "~", "|", ">"):
            text = text.replace(character, "\\" + character)
        return text

    @staticmethod
    def _voice_mention(channel_id: object) -> str:
        value = str(channel_id or "").strip()
        return f"<#{value}>" if value.isdigit() else "Voice channel"

    def _no_mentions(self) -> Any:
        allowed_type = getattr(self._discord, "AllowedMentions", None)
        factory = getattr(allowed_type, "none", None)
        return factory() if callable(factory) else None

    def _panel_button(
        self,
        action: str,
        *,
        label: str | None = None,
        emoji: str | None = None,
        style: Any = None,
        disabled: bool = False,
    ) -> Any:
        kwargs: dict[str, Any] = {
            "custom_id": f"kirin_music:{action}",
            "disabled": bool(disabled),
        }
        if label:
            kwargs["label"] = label
        if emoji:
            kwargs["emoji"] = emoji
        if style is not None:
            kwargs["style"] = style
        button = self._discord.ui.Button(**kwargs)

        async def callback(interaction: Any) -> None:
            await self._dispatch_panel_action(interaction, action)

        button.callback = callback
        return button

    def _build_panel(
        self,
        guild: Any,
        snapshot: Mapping[str, Any],
        saved: object,
        settings: Mapping[str, Any] | None = None,
    ) -> Any:
        """Build the Components V2 player layout used by the Node.js runtime."""
        ui = self._discord.ui
        current = snapshot.get("current") if isinstance(snapshot.get("current"), Mapping) else None
        waiting = snapshot.get("queue") if isinstance(snapshot.get("queue"), list) else []
        state = str(snapshot.get("state") or "idle").lower()
        voice = getattr(guild, "voice_client", None)
        connected_method = getattr(voice, "is_connected", None)
        connected = bool(connected_method()) if callable(connected_method) else voice is not None
        config = settings if isinstance(settings, Mapping) else {}

        if not current:
            phase = "empty"
        elif state == "reconnecting":
            phase = "reconnecting"
        elif not connected:
            phase = "disconnected"
        elif state == "buffering":
            phase = "loading"
        elif state == "paused" or snapshot.get("paused") is True:
            phase = "paused"
        else:
            phase = "playing"

        from core.music_colors import resolve_player_color

        track_key = str((current or {}).get("requestId") or (current or {}).get("url") or "")
        accent_index = sum(ord(character) for character in track_key) % 14 if track_key else 0
        colour = (
            0xE9BE70
            if phase in {"reconnecting", "disconnected"}
            else resolve_player_color(config, accent_index)
        )
        labels = {
            "playing": "Sedang dimainkan",
            "paused": "Dijeda",
            "loading": "Loading",
            "reconnecting": "Reconnecting",
            "disconnected": "Sambungan terputus",
            "empty": "Menunggu lagu",
        }

        view = ui.DesignerView(timeout=None)
        container = ui.Container(colour=colour)
        container.add_text(f"-# 🎵 Kirin Music • {labels[phase]}")

        if current:
            title = self._markdown(current.get("title") or "Tidak diketahui", 180)
            url = _safe_url(current.get("url"))
            if url:
                url = url.replace("(", "%28").replace(")", "%29")
                title_line = f"### [{title}]({url})"
            else:
                title_line = f"### {title}"
            author = self._markdown(current.get("author") or "Tidak diketahui", 100)
            requester_id = str(current.get("requester") or "").strip()
            requester = f"<@{requester_id}>" if requester_id.isdigit() else "Tidak diketahui"
            track_text = f"{title_line}\n{author}\n-# Diminta oleh {requester}"
            thumbnail = _safe_url(current.get("thumbnail"))
            if thumbnail:
                section = ui.Section(
                    ui.TextDisplay(track_text),
                    accessory=ui.Thumbnail(
                        thumbnail,
                        description=f"Cover {str(current.get('title') or 'lagu')[:100]}",
                    ),
                )
                container.add_item(section)
            else:
                container.add_item(ui.TextDisplay(track_text))

            source = self._markdown(current.get("source") or "Music", 40)
            container.add_text(
                f"-# [🕒](https://discord.com/assets/741452e67010d534.svg) Tempoh lagu: **{_duration(current.get('duration'))}** • "
                f"[🔊](https://discord.com/assets/6446faea65f88f9b.svg) {snapshot.get('volume', 70)}% • "
                f"[📜](https://discord.com/assets/9b50a2e1be3cd515.svg) {len(waiting)} lagu • {source}"
            )
            show_loop = snapshot.get("loop") is True
            show_autoplay = snapshot.get("autoplay") is True
            if show_loop and show_autoplay:
                container.add_text("-# 🔁 Loop lagu • ♾️ Autoplay")
            elif show_loop:
                container.add_text("-# 🔁 Loop lagu")
            elif show_autoplay:
                container.add_text("-# ♾️ Autoplay")

        voice_channel_id = snapshot.get("voiceChannelId")
        if phase == "reconnecting":
            voice_status = "Menyambung semula"
        elif connected:
            voice_status = "Bersambung"
        else:
            voice_status = "Terputus"
        container.add_text(
            f"[🔈](https://discord.com/assets/3da910354aae5c93.svg) **{self._voice_mention(voice_channel_id)}** • {voice_status}"
        )

        if phase == "empty":
            container.add_text(
                "### Queue kosong\n"
                "Buka **Menu** untuk tambah lagu atau pilih lagu tersimpan."
            )
            saved_current = saved.get("current") if isinstance(saved, Mapping) else None
            saved_queue = saved.get("queue") if isinstance(saved, Mapping) else []
            if saved_current or saved_queue:
                container.add_text("-# ♻️ Sesi terakhir tersedia dalam **Menu → Resume sesi terakhir**.")
        elif phase == "loading":
            container.add_text("⌛ **Memuatkan audio…**\n-# Lagu akan dimainkan apabila audio tersedia.")
        elif phase == "reconnecting":
            container.add_text("📡 **Menyambung semula…**\n-# Lagu dan queue dikekalkan.")
        elif phase == "disconnected":
            container.add_text(
                "⚠️ **Sambungan terputus**\n"
                "-# Lagu dan queue dikekalkan. Masuk voice channel dan gunakan /join untuk sambung semula."
            )

        container.add_separator()
        if current:
            style = self._discord.ButtonStyle
            busy = phase in {"loading", "reconnecting", "disconnected"}
            row = ui.ActionRow(
                self._panel_button(
                    "previous",
                    emoji="⏮️",
                    style=style.secondary,
                    disabled=busy or not bool(snapshot.get("history")),
                ),
                self._panel_button(
                    "toggle",
                    label="Resume" if phase == "paused" else "Pause",
                    emoji="▶️" if phase == "paused" else "⏸️",
                    style=style.primary,
                    disabled=busy,
                ),
                self._panel_button(
                    "skip",
                    emoji="🗳️" if config.get("voteSkip") is True else "⏭️",
                    style=style.secondary,
                    disabled=busy,
                ),
                self._panel_button("queue", label="Queue", emoji="📜", style=style.secondary),
                self._panel_button("favorite", emoji="❤️", style=style.secondary),
            )
            container.add_item(row)

            options = [
                self._option("Semak masa semasa", "position", "🕒", "Semak masa lagu secara peribadi"),
                self._option("Volume −10%", "down", "🔉"),
                self._option("Volume +10%", "up", "🔊"),
            ]
            if len(waiting) > 1:
                options.append(self._option("Shuffle queue", "shuffle", "🔀"))
            options.extend([
                self._option(f"Loop: {'On' if snapshot.get('loop') else 'Off'}", "loop", "🔁"),
                self._option(f"Autoplay: {'On' if snapshot.get('autoplay') else 'Off'}", "autoplay", "♾️"),
                self._option("History", "history", "🕘"),
                self._option("Lirik lagu", "lyrics", "🎤", "Buka panel lirik semasa"),
                self._option("Maklumat lagu & audio", "details", "ℹ️"),
                self._option("Stop muzik", "stop", "⏹️"),
            ])
            select = ui.Select(
                custom_id="kirin_music:panel_menu",
                placeholder="Kawalan lain…",
                min_values=1,
                max_values=1,
                options=options,
            )

            async def select_action(interaction: Any) -> None:
                values = list(getattr(select, "values", []) or [])
                if not values:
                    values = list(getattr(interaction, "data", {}).get("values", []) or [])
                await self._dispatch_panel_action(interaction, values[0] if values else "")

            select.callback = select_action
            container.add_item(ui.ActionRow(select))
            if waiting:
                next_track = self._markdown(waiting[0].get("title") or "Tidak diketahui", 90)
                container.add_text(
                    f"-# Seterusnya: **{next_track}** • {_duration(waiting[0].get('duration'))}"
                )
            else:
                container.add_text("-# Seterusnya: Queue kosong")
        else:
            style = self._discord.ButtonStyle
            container.add_item(ui.ActionRow(
                self._panel_button("idle_menu", label="Menu", emoji="📖", style=style.secondary),
                self._panel_button("idle_info", label="More Info", emoji="ℹ️", style=style.secondary),
            ))

        view.add_item(container)
        return view

    def _build_idle_menu_view(
        self,
        snapshot: Mapping[str, Any],
        saved: object,
        settings: Mapping[str, Any] | None,
        *,
        owner_id: object,
        panel_id: object,
    ) -> Any:
        """Create the owner-bound idle menu as a separate ephemeral Components V2 view."""
        ui = self._discord.ui
        config = settings if isinstance(settings, Mapping) else {}
        owner = _id(owner_id)
        origin_id = _id(panel_id)
        view = ui.DesignerView(timeout=VIEW_TIMEOUT)
        container = ui.Container(colour=0x5865F2)
        container.add_text(
            "**Menu muzik • Queue kosong**\n"
            "Pilih tindakan untuk sambung mendengar atau tamatkan sesi."
        )

        saved_current = saved.get("current") if isinstance(saved, Mapping) else None
        saved_queue = saved.get("queue") if isinstance(saved, Mapping) else []
        last_track = saved_current or (saved_queue[0] if saved_queue else None)
        if isinstance(last_track, Mapping):
            saved_position = saved.get("position", 0) if isinstance(saved, Mapping) else 0
            queue_count = len(saved_queue) if isinstance(saved_queue, list) else 0
            container.add_text(
                f"\n\n♻️ **{self._markdown(last_track.get('title') or 'Tidak diketahui', 100)}**\n"
                f"{_duration(saved_position)} / {_duration(last_track.get('duration'))} "
                f"• {queue_count} lagu dalam queue"
            )

        history = snapshot.get("history") if isinstance(snapshot.get("history"), list) else []
        options = [
            self._option("Tambah lagu", "add", "➕", "Cari lagu atau masukkan pautan audio"),
        ]
        if saved_current or saved_queue:
            options.append(
                self._option("Resume sesi terakhir", "resume", "♻️", "Sambung lagu, posisi dan queue yang disimpan")
            )
        if history or saved_current or saved_queue:
            options.append(
                self._option("Main semula lagu terakhir", "replay", "▶️", "Mainkan semula lagu terakhir")
            )
        options.extend([
            self._option("History", "history", "🕘", "Pilih lagu daripada sejarah server"),
            self._option("Favourite saya", "favorites", "❤️", "Lihat dan mainkan lagu kegemaran sendiri"),
            self._option("Playlist saya", "playlists", "💾", "Lihat playlist yang kau sudah simpan"),
            self._option(
                "Tamatkan sesi",
                "stop",
                "⏹️",
                "Tutup sesi; bot kekal dalam voice mengikut mod 24/7"
                if config.get("twentyFourSeven") is True
                else "Tutup sesi dan putuskan sambungan voice",
            ),
        ])
        select = ui.Select(
            custom_id=f"kirin_music:idle_controls:{origin_id}:{owner}",
            placeholder="Pilih tindakan…",
            min_values=1,
            max_values=1,
            options=options,
        )

        async def idle_action(interaction: Any) -> None:
            values = list(getattr(select, "values", []) or [])
            if not values:
                values = list(getattr(interaction, "data", {}).get("values", []) or [])
            await self._dispatch_panel_action(
                interaction,
                values[0] if values else "",
                origin_panel_id=origin_id,
                owner_id=owner,
            )

        select.callback = idle_action
        container.add_item(ui.ActionRow(select))
        view.add_item(container)
        return view

    def _view(self, *, timeout: float | None = VIEW_TIMEOUT) -> Any:
        return self._discord.ui.View(timeout=timeout)

    def _option(self, label: str, value: str, emoji: str, description: str = "") -> Any:
        kwargs = {"label": _short(label, 100), "value": value, "emoji": emoji}
        if description:
            kwargs["description"] = _short(description, 100)
        return self._discord.SelectOption(**kwargs)

    async def _respond(
        self,
        interaction: Any,
        content: str | None = None,
        *,
        embed: Any = None,
        view: Any = None,
        ephemeral: bool = True,
    ) -> None:
        response = interaction.response
        is_done = getattr(response, "is_done", None)
        done = bool(is_done()) if callable(is_done) else False
        kwargs: dict[str, Any] = {"ephemeral": ephemeral}
        if embed is not None:
            kwargs["embed"] = embed
        if view is not None:
            kwargs["view"] = view
        allowed_mentions = self._no_mentions()
        if allowed_mentions is not None:
            kwargs["allowed_mentions"] = allowed_mentions
        if done:
            await interaction.followup.send(content, **kwargs)
        else:
            await response.send_message(content, **kwargs)

    async def _defer(self, interaction: Any) -> None:
        response = interaction.response
        is_done = getattr(response, "is_done", None)
        done = bool(is_done()) if callable(is_done) else False
        if not done:
            await response.defer(ephemeral=True)

    async def _guard_current_panel(
        self,
        interaction: Any,
        *,
        origin_panel_id: object = None,
        owner_id: object = None,
    ) -> bool:
        if owner_id is not None and _id(getattr(interaction, "user", None)) != _id(owner_id):
            await self._respond(interaction, "Menu ini dibuka oleh pengguna lain.")
            return False
        gid = _id(getattr(interaction, "guild", None) or getattr(interaction, "guild_id", None))
        message = getattr(interaction, "message", None)
        expected_id = _id(origin_panel_id) if origin_panel_id is not None else _id(message)
        current = self._panels.get(gid)
        if current is None or not expected_id or _id(current) != expected_id:
            await self._respond(
                interaction,
                "Player ini sudah lama. Gunakan /nowplaying untuk membuka player semasa.",
            )
            return False
        return True

    async def _control_guard(self, interaction: Any) -> None:
        guild = getattr(interaction, "guild", None)
        guard = self._external_audio_guard
        if guild is not None and guard is not None and guard(str(guild.id)):
            raise ValueError("Kirin Radio sedang aktif. Hentikan Radio dahulu sebelum menggunakan kawalan Music Player.")
        from runtime.music_commands import _control_context
        await _control_context(interaction, self._store)

    async def _request_guard(self, interaction: Any) -> None:
        from runtime.music_commands import _request_context
        await _request_context(interaction, self._store)

    async def _show_idle_menu(
        self, interaction: Any, snapshot: Mapping[str, Any]
    ) -> None:
        gid = _id(interaction.guild)
        saved = await self._queue.last_session(gid)
        settings = await asyncio.to_thread(self._store.settings, gid)
        panel = self._panels.get(gid)
        if panel is None:
            await self._respond(interaction, "Player ini sudah tidak tersedia.")
            return
        view = self._build_idle_menu_view(
            snapshot,
            saved,
            settings,
            owner_id=getattr(interaction, "user", None),
            panel_id=panel,
        )
        await self._respond(interaction, view=view)

    async def _dispatch_panel_action(
        self,
        interaction: Any,
        action: str,
        *,
        origin_panel_id: object = None,
        owner_id: object = None,
    ) -> None:
        if not await self._guard_current_panel(
            interaction,
            origin_panel_id=origin_panel_id,
            owner_id=owner_id,
        ):
            return

        if action == "idle_info":
            action = "details"

        gid = _id(interaction.guild)
        snapshot = await self._queue.snapshot(gid)
        current = snapshot.get("current")
        if action == "idle_menu":
            await self._show_idle_menu(interaction, snapshot)
            return
        try:
            if action in {"queue", "position", "details", "history", "favorites", "playlists", "lyrics", "favorite"}:
                if action == "queue":
                    await self._show_queue(interaction, snapshot, 0)
                    return
                if action == "position":
                    track = current or {}
                    await self._respond(
                        interaction,
                        "Tiada lagu sedang dimainkan." if not current else
                        f"🕒 **{_short(track.get('title'), 120)}**\n"
                        f"{_progress(snapshot.get('position'), track.get('duration'))} · "
                        f"{str(snapshot.get('state') or 'idle').title()}",
                    )
                    return
                if action == "details":
                    await self._show_details(interaction, current, snapshot=snapshot)
                    return
                if action == "history":
                    await self._defer(interaction)
                    tracks = await asyncio.to_thread(self._store.history, gid)
                    await self._show_track_picker(interaction, tracks, "History", "history")
                    return
                if action == "favorites":
                    await self._defer(interaction)
                    tracks = await asyncio.to_thread(self._store.favorites, _id(interaction.user))
                    await self._show_track_picker(interaction, tracks, "Favourite saya", "favorites")
                    return
                if action == "playlists":
                    await self._show_playlists(interaction)
                    return
                if action == "lyrics":
                    await self._show_lyrics(interaction, current)
                    return
                if action == "favorite":
                    if not current:
                        raise ValueError("Tiada lagu sedang dimainkan.")
                    await self._defer(interaction)
                    result = await asyncio.to_thread(self._store.toggle_favorite, interaction.user.id, current)
                    message = "❤️ Lagu disimpan ke favourite." if result.get("added") else "💔 Lagu dibuang daripada favourite."
                    await self._respond(interaction, message)
                    return

            if action == "add":
                await self._show_add_modal(interaction)
                return
            if action == "save_playlist":
                await self._show_save_playlist_modal(interaction, snapshot)
                return
            if action == "resume":
                await self._defer(interaction)
                restored = await self._player.restore_last_session(
                    interaction.guild,
                    member=interaction.user,
                    text_channel_id=interaction.channel.id,
                )
                await self.refresh(gid)
                await interaction.followup.send(
                    f"♻️ Sesi dipulihkan: **{_short((restored.get('current') or {}).get('title'), 120)}**.",
                    ephemeral=True,
                )
                return
            if action == "replay":
                await self._request_guard(interaction)
                saved = await self._queue.last_session(gid)
                history = self._store.history(gid)
                track = history[-1] if history else (saved.get("current") if isinstance(saved, Mapping) else None)
                if not isinstance(track, Mapping):
                    raise ValueError("Tiada lagu terakhir untuk dimainkan semula.")
                await self._defer(interaction)
                queued = await self._player.enqueue_tracks(interaction, [track])
                await self.publish_safely(interaction.guild, interaction.channel)
                await interaction.followup.send(
                    f"▶️ Main semula: **{_short(queued[0].get('title'), 140)}**.",
                    ephemeral=True,
                )
                return

            if action == "skip":
                settings = await asyncio.to_thread(self._store.settings, gid)
                if settings.get("voteSkip") is True:
                    await self._defer(interaction)
                    vote = await self._player.vote_skip(interaction.guild, interaction.user)
                    if vote.get("bypassed"):
                        message = "⏭️ DJ/moderator melangkau lagu."
                    elif vote.get("skipped"):
                        message = f"✅ Vote cukup ({vote['votes']}/{vote['needed']}). Lagu dilangkau."
                    else:
                        message = f"🗳️ Vote Skip diterima ({vote['votes']}/{vote['needed']})."
                    await interaction.followup.send(message, ephemeral=True)
                    await self.refresh(gid)
                    return
            await self._control_guard(interaction)
            await self._defer(interaction)
            if action == "toggle":
                changed = await (
                    self._player.resume(interaction.guild)
                    if snapshot.get("paused") else self._player.pause(interaction.guild)
                )
                if not changed:
                    raise ValueError("Keadaan playback sudah berubah.")
            elif action == "skip":
                if not await self._player.skip(interaction.guild):
                    raise ValueError("Tiada lagu untuk dilangkau.")
            elif action == "previous":
                if not await self._player.previous(interaction.guild):
                    raise ValueError("Tiada lagu sebelumnya dalam history.")
            elif action in {"down", "up"}:
                delta = -10 if action == "down" else 10
                volume = await self._player.set_volume(interaction.guild, int(snapshot.get("volume", 70)) + delta)
                await interaction.followup.send(f"🔊 Volume: **{volume}%**.", ephemeral=True)
            elif action == "shuffle":
                count = await self._queue.shuffle(gid)
                await interaction.followup.send(f"🔀 Queue disusun semula ({count} lagu).", ephemeral=True)
            elif action == "loop":
                enabled = await self._queue.set_loop(gid, not bool(snapshot.get("loop")))
                await interaction.followup.send(f"🔁 Loop {'ON' if enabled else 'OFF'}.", ephemeral=True)
            elif action == "autoplay":
                enabled = await self._queue.set_autoplay(gid, not bool(snapshot.get("autoplay")))
                await interaction.followup.send(f"♾️ AutoPlay {'ON' if enabled else 'OFF'}.", ephemeral=True)
            elif action == "stop":
                settings = await asyncio.to_thread(self._store.settings, gid)
                disconnect = settings.get("twentyFourSeven") is not True
                if not await self._player.stop(interaction.guild, disconnect=disconnect):
                    raise ValueError("Tiada sesi muzik aktif.")
                await interaction.followup.send("⏹️ Sesi muzik dihentikan.", ephemeral=True)
            else:
                raise ValueError("Kawalan player tidak dikenali.")
            await self.refresh(gid)
        except Exception as error:
            await self._respond(interaction, f"❌ {error}")

    async def _show_details(
        self,
        interaction: Any,
        track: object,
        *,
        snapshot: Mapping[str, Any] | None = None,
    ) -> None:
        if not isinstance(track, Mapping):
            gid = _id(interaction.guild)
            current_snapshot = snapshot or await self._queue.snapshot(gid)
            settings = await asyncio.to_thread(self._store.settings, gid)
            saved = await self._queue.last_session(gid)
            embed = self._discord.Embed(
                title="ℹ️ Sesi Muzik",
                colour=0x5865F2,
                description="Queue kosong • Menunggu lagu",
            )
            channel_id = current_snapshot.get("voiceChannelId")
            voice = getattr(interaction.guild, "voice_client", None)
            connected_method = getattr(voice, "is_connected", None)
            connected = bool(connected_method()) if callable(connected_method) else voice is not None
            state = str(current_snapshot.get("state") or "idle").lower()
            connection_text = (
                "Menyambung semula" if state == "reconnecting"
                else "Bersambung" if connected
                else "Terputus"
            )
            idle_minutes = int(settings.get("idleMinutes", 5) or 0)
            embed.add_field(
                name="Voice channel",
                value=self._voice_mention(channel_id) if channel_id else "Belum ditetapkan",
                inline=True,
            )
            embed.add_field(name="Sambungan", value=connection_text, inline=True)
            embed.add_field(name="Volume", value=f"{current_snapshot.get('volume', 70)}%", inline=True)
            embed.add_field(
                name="Mod 24/7",
                value="ON" if settings.get("twentyFourSeven") is True else "OFF",
                inline=True,
            )
            embed.add_field(
                name="Idle disconnect",
                value=(
                    "Tidak digunakan semasa 24/7 ON"
                    if settings.get("twentyFourSeven") is True
                    else f"{idle_minutes} minit selepas idle" if idle_minutes else "OFF"
                ),
                inline=True,
            )
            embed.add_field(
                name="Autoplay",
                value="ON" if current_snapshot.get("autoplay") is True else "OFF",
                inline=True,
            )
            history = current_snapshot.get("history") if isinstance(current_snapshot.get("history"), list) else []
            saved_current = saved.get("current") if isinstance(saved, Mapping) else None
            saved_queue = saved.get("queue") if isinstance(saved, Mapping) else []
            last_track = history[-1] if history else saved_current or (saved_queue[0] if saved_queue else None)
            if isinstance(last_track, Mapping):
                embed.add_field(
                    name="Lagu terakhir",
                    value=_short(last_track.get("title") or "Tidak diketahui", 250),
                    inline=False,
                )
            if saved_current or saved_queue:
                embed.add_field(
                    name="Resume sesi terakhir",
                    value=(
                        f"{_duration(saved.get('position', 0))} • "
                        f"{len(saved_queue) if isinstance(saved_queue, list) else 0} lagu dalam queue\n"
                        "Buka Menu → Resume sesi terakhir."
                    ),
                    inline=False,
                )
            await self._respond(interaction, embed=embed)
            return
        embed = self._discord.Embed(
            title=_short(track.get("title") or "Maklumat lagu", 256),
            colour=0x5865F2,
        )
        url = _safe_url(track.get("url"))
        if url:
            embed.url = url
        embed.add_field(name="Artis", value=_short(track.get("author"), 100), inline=True)
        embed.add_field(name="Tempoh", value=_duration(track.get("duration")), inline=True)
        embed.add_field(name="Sumber", value=_short(track.get("source") or "Unknown", 80), inline=True)
        if track.get("album"):
            embed.add_field(name="Album", value=_short(track.get("album"), 100), inline=True)
        if track.get("year"):
            embed.add_field(name="Tahun", value=_short(track.get("year"), 30), inline=True)
        if track.get("bitrate"):
            embed.add_field(name="Bitrate", value=_short(track.get("bitrate"), 30), inline=True)
        settings = await asyncio.to_thread(self._store.settings, _id(interaction.guild))
        equalizer = settings.get("equalizer") if isinstance(settings.get("equalizer"), Mapping) else {}
        embed.add_field(
            name="Audio",
            value=(
                f"Filter **{str(settings.get('filter') or 'off').upper()}** · "
                f"Karaoke **{'ON' if settings.get('karaokeMode') or settings.get('filter') == 'karaoke' else 'OFF'}**\n"
                f"EQ Bass **{equalizer.get('bass', 0)} dB** · "
                f"Mid **{equalizer.get('mid', 0)} dB** · "
                f"Treble **{equalizer.get('treble', 0)} dB**"
            ),
            inline=False,
        )
        voice_mode = (
            "24/7" if settings.get("twentyFourSeven") is True else
            ("Idle Disconnect OFF" if int(settings.get("idleMinutes", 5) or 0) == 0
             else f"Idle Disconnect {settings.get('idleMinutes', 5)} minit")
        )
        embed.add_field(name="Voice Mode", value=voice_mode, inline=True)
        await self._respond(interaction, embed=embed)

    async def _show_queue(self, interaction: Any, snapshot: Mapping[str, Any], page: int) -> None:
        owner = type("QueueOwner", (), {
            "user": getattr(interaction, "user", None),
            "guild": getattr(interaction, "guild", None),
        })()
        await self._respond(interaction, view=self._queue_view(owner, snapshot, page))

    def _queue_view(self, owner: Any, snapshot: Mapping[str, Any], page: int) -> Any:
        """Build the same Components V2 queue card used by the Node.js runtime."""
        ui = self._discord.ui
        style = self._discord.ButtonStyle
        waiting = snapshot.get("queue") if isinstance(snapshot.get("queue"), list) else []
        pages = max(1, (len(waiting) + QUEUE_PAGE_SIZE - 1) // QUEUE_PAGE_SIZE)
        selected_page = max(0, min(pages - 1, int(page)))
        start = selected_page * QUEUE_PAGE_SIZE
        visible = waiting[start:start + QUEUE_PAGE_SIZE]

        known_durations: list[int] = []
        unknown_durations = 0
        for track in waiting:
            if not isinstance(track, Mapping):
                unknown_durations += 1
                continue
            try:
                seconds = float(track.get("duration") or 0)
            except (TypeError, ValueError, OverflowError):
                seconds = 0.0
            if seconds > 0:
                known_durations.append(int(seconds))
            else:
                unknown_durations += 1
        if known_durations:
            wait_time = _duration(sum(known_durations))
            if unknown_durations:
                wait_time += f" + {unknown_durations} tidak diketahui"
        else:
            wait_time = "Tidak diketahui" if waiting else "0:00"

        history = snapshot.get("history")
        history_count = len(history) if isinstance(history, list) else 0
        current = snapshot.get("current") if isinstance(snapshot.get("current"), Mapping) else None

        view = ui.DesignerView(timeout=None)
        container = ui.Container(colour=0x5865F2)
        container.add_text(
            "-# 🎵 KIRIN MUSIC • PLAYBACK QUEUE\n"
            f"## Music Queue\n**{len(waiting)}** lagu menunggu • Anggaran masa: **{wait_time}**"
        )
        container.add_separator()

        def queue_requester(value: object) -> str:
            requester_id = str(value or "").strip()
            return f"<@{requester_id}>" if requester_id.isdigit() and 17 <= len(requester_id) <= 20 else "Tidak diketahui"

        if current:
            current_title = self._markdown(current.get("title") or "Tidak diketahui", 100)
            current_url = _safe_url(current.get("url"))
            linked_title = f"[{current_title}]({current_url})" if current_url else f"**{current_title}**"
            current_content = (
                "-# SEDANG DIMAINKAN\n"
                f"### {linked_title}\n"
                f"{self._markdown(current.get('author') or 'Tidak diketahui', 100)}\n"
                f"-# {_duration(current.get('duration'))} • Diminta oleh {queue_requester(current.get('requester'))}"
            )
            thumbnail = _safe_url(current.get("thumbnail"))
            if thumbnail:
                container.add_item(ui.Section(
                    ui.TextDisplay(current_content),
                    accessory=ui.Thumbnail(
                        thumbnail,
                        description=f"Cover {str(current.get('title') or 'lagu')[:100]}",
                    ),
                ))
            else:
                container.add_item(ui.TextDisplay(current_content))
            container.add_separator()

        if visible:
            container.add_text("### Seterusnya")
            for local_index, track in enumerate(visible):
                if not isinstance(track, Mapping):
                    continue
                raw_title = " ".join(str(track.get("title") or "Tidak diketahui").split())
                track_title = self._markdown(raw_title, QUEUE_TITLE_PREVIEW_LIMIT)
                track_url = _safe_url(track.get("url"))
                linked_title = f"[{track_title}]({track_url})" if track_url else f"**{track_title}**"
                absolute_index = start + local_index
                number = f"{absolute_index + 1:02d}"
                row_content = (
                    f"**{number} · {linked_title}**\n-# "
                    f"{self._markdown(track.get('author') or 'Tidak diketahui', 70)} • "
                    f"{_duration(track.get('duration'))} • "
                    f"Diminta oleh {queue_requester(track.get('requester'))}"
                )

                if len(raw_title) > QUEUE_TITLE_PREVIEW_LIMIT:
                    expected_identity = _queue_track_identity(track)
                    button = ui.Button(
                        label="…",
                        style=style.secondary,
                        custom_id=f"kirin_music:queue_title:{absolute_index}",
                    )

                    async def reveal_title(
                        interaction: Any,
                        index: int = absolute_index,
                        identity: tuple[str, str, str] = expected_identity,
                    ) -> None:
                        if _id(getattr(interaction, "user", None)) != _id(getattr(owner, "user", None)):
                            await self._respond(interaction, "Paparan queue ini dibuka oleh pengguna lain.")
                            return
                        latest = await self._queue.snapshot(_id(getattr(owner, "guild", None)))
                        latest_waiting = latest.get("queue") if isinstance(latest.get("queue"), list) else []
                        selected = latest_waiting[index] if 0 <= index < len(latest_waiting) else None
                        if not isinstance(selected, Mapping) or _queue_track_identity(selected) != identity:
                            await self._respond(
                                interaction,
                                "Lagu dalam queue sudah berubah. Buka semula queue dan cuba lagi.",
                            )
                            return
                        full_title = self._markdown(selected.get("title") or "Tidak diketahui", 1800)
                        embed = self._discord.Embed(
                            title="Tajuk penuh",
                            description=full_title,
                            colour=0x5865F2,
                        )
                        await self._respond(interaction, embed=embed)

                    button.callback = reveal_title
                    container.add_item(ui.Section(ui.TextDisplay(row_content), accessory=button))
                else:
                    container.add_text(row_content)
        elif current:
            container.add_text(
                "### Queue kosong\nTiada lagu seterusnya. Tambahkan lagu untuk sambung selepas lagu semasa."
            )
        else:
            container.add_text(
                "### Queue kosong\nGunakan /play untuk masukkan lagu ke dalam queue."
            )

        container.add_separator()
        shown = f"{start + 1}–{min(start + QUEUE_PAGE_SIZE, len(waiting))}" if waiting else "0"
        container.add_text(
            f"-# Menunjukkan {shown} daripada {len(waiting)} lagu • "
            f"Halaman {selected_page + 1}/{pages} • {history_count} dalam history"
        )

        previous = ui.Button(
            label="Sebelum",
            emoji="◀️",
            style=style.secondary,
            disabled=selected_page <= 0,
        )
        refresh = ui.Button(
            label="Muat semula",
            emoji="🔄",
            style=style.secondary,
        )
        following = ui.Button(
            label="Seterusnya",
            emoji="▶️",
            style=style.secondary,
            disabled=selected_page >= pages - 1,
        )

        async def update_queue(interaction: Any, requested_page: int) -> None:
            if _id(getattr(interaction, "user", None)) != _id(getattr(owner, "user", None)):
                await self._respond(interaction, "Paparan queue ini dibuka oleh pengguna lain.")
                return
            latest = await self._queue.snapshot(_id(getattr(owner, "guild", None)))
            latest_waiting = latest.get("queue") if isinstance(latest.get("queue"), list) else []
            latest_pages = max(1, (len(latest_waiting) + QUEUE_PAGE_SIZE - 1) // QUEUE_PAGE_SIZE)
            target = max(0, min(latest_pages - 1, requested_page))
            updated = self._queue_view(owner, latest, target)
            allowed_mentions = self._no_mentions()
            kwargs: dict[str, Any] = {"view": updated}
            if allowed_mentions is not None:
                kwargs["allowed_mentions"] = allowed_mentions
            await interaction.response.edit_message(**kwargs)

        previous.callback = lambda interaction: update_queue(interaction, selected_page - 1)
        refresh.callback = lambda interaction: update_queue(interaction, selected_page)
        following.callback = lambda interaction: update_queue(interaction, selected_page + 1)
        container.add_item(ui.ActionRow(previous, refresh, following))
        view.add_item(container)
        return view

    async def _show_track_picker(
        self,
        interaction: Any,
        tracks: object,
        title: str,
        source: str,
        *,
        page: int = 0,
    ) -> None:
        valid = [
            dict(item) for item in tracks
            if isinstance(item, Mapping) and _safe_url(item.get("url"))
        ] if isinstance(tracks, Sequence) and not isinstance(tracks, (str, bytes)) else []
        if not valid:
            await self._respond(interaction, f"{title}: tiada lagu untuk dipilih.")
            return
        pages = max(1, (len(valid) + TRACK_PICKER_PAGE_SIZE - 1) // TRACK_PICKER_PAGE_SIZE)
        page = max(0, min(pages - 1, int(page)))
        embed, view = self._track_picker_payload(interaction, valid, title, source, page)
        await self._respond(interaction, embed=embed, view=view)

    def _track_picker_payload(
        self,
        owner: Any,
        tracks: list[dict[str, Any]],
        title: str,
        source: str,
        page: int,
    ) -> tuple[Any, Any]:
        pages = max(1, (len(tracks) + TRACK_PICKER_PAGE_SIZE - 1) // TRACK_PICKER_PAGE_SIZE)
        page = max(0, min(pages - 1, int(page)))
        subset = tracks[page * TRACK_PICKER_PAGE_SIZE:(page + 1) * TRACK_PICKER_PAGE_SIZE]
        options = [
            self._option(
                _short(track.get("title") or "Tidak diketahui", 95),
                str(index),
                "🎵",
                f"{_short(track.get('author') or 'Unknown', 50)} · {_duration(track.get('duration'))}",
            )
            for index, track in enumerate(subset)
        ]
        embed = self._discord.Embed(
            title=title,
            description="Pilih satu lagu untuk dimasukkan ke queue.",
            colour=0x5865F2,
        )
        embed.set_footer(text=f"{len(tracks)} lagu · Halaman {page + 1}/{pages}")
        view = self._view()
        select = self._discord.ui.Select(
            placeholder="Pilih lagu…",
            min_values=1,
            max_values=1,
            options=options,
        )

        async def choose(interaction: Any) -> None:
            if _id(interaction.user) != _id(owner.user):
                await self._respond(interaction, "Pilihan ini hanya untuk pengguna yang membukanya.")
                return
            try:
                values = list(getattr(select, "values", []) or [])
                if not values:
                    values = list(getattr(interaction, "data", {}).get("values", []) or [])
                selected_index = int(values[0])
                if selected_index < 0 or selected_index >= len(subset):
                    raise ValueError("Pilihan lagu tidak sah.")
                selected = subset[selected_index]
                await self._request_guard(interaction)
                await self._defer(interaction)
                queued = await self._player.enqueue_tracks(interaction, [selected])
                await self.publish_safely(interaction.guild, interaction.channel)
                await interaction.followup.send(
                    f"✅ Ditambah: **{_short(queued[0].get('title'), 140)}**.",
                    ephemeral=True,
                )
                view.stop()
            except Exception as error:
                await self._respond(interaction, f"❌ {error}")

        select.callback = choose
        view.add_item(select)

        if pages > 1:
            previous = self._discord.ui.Button(
                label="Sebelumnya", emoji="◀️", style=self._discord.ButtonStyle.secondary,
                custom_id=f"kirin_music:picker_prev:{source}:{page}",
                disabled=page == 0,
            )
            following = self._discord.ui.Button(
                label="Seterusnya", emoji="▶️", style=self._discord.ButtonStyle.secondary,
                custom_id=f"kirin_music:picker_next:{source}:{page}",
                disabled=page >= pages - 1,
            )

            async def move(interaction: Any, delta: int) -> None:
                if _id(interaction.user) != _id(owner.user):
                    await self._respond(interaction, "Paparan ini dibuka oleh pengguna lain.")
                    return
                new_embed, new_view = self._track_picker_payload(
                    owner, tracks, title, source, max(0, min(pages - 1, page + delta))
                )
                await interaction.response.edit_message(embed=new_embed, view=new_view)

            previous.callback = lambda interaction: move(interaction, -1)
            following.callback = lambda interaction: move(interaction, 1)
            view.add_item(previous)
            view.add_item(following)
        return embed, view

    @staticmethod
    def _playlist_duration(tracks: object) -> str:
        items = tracks if isinstance(tracks, Sequence) and not isinstance(tracks, (str, bytes)) else []
        known: list[int] = []
        unknown = 0
        for track in items:
            if not isinstance(track, Mapping):
                unknown += 1
                continue
            try:
                seconds = float(track.get("duration") or 0)
            except (TypeError, ValueError, OverflowError):
                seconds = 0.0
            if seconds > 0:
                known.append(int(seconds))
            else:
                unknown += 1
        if not known:
            return "Masa tidak diketahui" if items else "0:00"
        total = sum(known)
        return _duration(total) + (f" + {unknown} tidak diketahui" if unknown else "")

    def _playlist_button(
        self,
        action: str,
        *,
        owner_id: object,
        origin_panel_id: object = None,
        custom_id: str,
        label: str,
        emoji: str,
        style: Any,
        disabled: bool = False,
        playlist_name: str | None = None,
        page: int = 0,
        library_page: int = 0,
    ) -> Any:
        button = self._discord.ui.Button(
            custom_id=custom_id,
            label=label,
            emoji=emoji,
            style=style,
            disabled=disabled,
        )

        async def callback(interaction: Any) -> None:
            if _id(getattr(interaction, "user", None)) != _id(owner_id):
                await self._respond(interaction, "Playlist ini hanya boleh diurus oleh pengguna yang membukanya.")
                return
            if origin_panel_id is not None and not await self._guard_current_panel(
                interaction,
                origin_panel_id=origin_panel_id,
                owner_id=owner_id,
            ):
                return
            await self._handle_playlist_action(
                interaction,
                action,
                owner_id=owner_id,
                origin_panel_id=origin_panel_id,
                playlist_name=playlist_name,
                page=page,
                library_page=library_page,
            )

        button.callback = callback
        return button

    def _playlist_library_view(
        self,
        playlists: list[dict[str, Any]],
        *,
        owner_id: object,
        origin_panel_id: object = None,
        page: int = 0,
        total_tracks: int = 0,
        notice: str | None = None,
    ) -> Any:
        ui = self._discord.ui
        style = self._discord.ButtonStyle
        total = len(playlists)
        pages = max(1, (total + PLAYLIST_LIBRARY_PAGE_SIZE - 1) // PLAYLIST_LIBRARY_PAGE_SIZE)
        page = max(0, min(pages - 1, int(page)))
        start = page * PLAYLIST_LIBRARY_PAGE_SIZE
        visible = playlists[start:start + PLAYLIST_LIBRARY_PAGE_SIZE]
        view = ui.DesignerView(timeout=PLAYLIST_VIEW_TIMEOUT)
        container = ui.Container(colour=0x5865F2)
        container.add_text(
            "-# 🎵 KIRIN MUSIC • YOUR COLLECTION\n"
            f"## 💾 Playlist Library\n**{total} Playlist{'s' if total != 1 else ''}** • "
            f"**{max(0, int(total_tracks))} lagu tersimpan** • Page {page + 1}/{pages}"
            + (f"\n-# ✅ {self._markdown(notice, 140)}" if notice else "")
        )

        if not visible:
            container.add_text(
                "### Koleksi masih kosong\n"
                "Belum ada playlist tersimpan. Simpan lagu semasa bersama queue untuk membina playlist pertama."
            )
        else:
            for index, playlist in enumerate(visible):
                tracks = playlist.get("tracks") if isinstance(playlist.get("tracks"), list) else []
                first = tracks[0] if tracks and isinstance(tracks[0], Mapping) else None
                name = self._markdown(playlist.get("name") or "Playlist tanpa nama", 50)
                first_track = (
                    self._markdown(first.get("title") or "Lagu tidak diketahui", 80)
                    + " • " + self._markdown(first.get("author") or "Artis tidak diketahui", 60)
                    if first else "Belum ada lagu"
                )
                text = (
                    f"### {name}\n-# {len(tracks)} lagu • {self._playlist_duration(tracks)}\n"
                    f"{first_track}"
                )
                artwork = _safe_url(first.get("thumbnail")) if first else None
                if artwork:
                    card = ui.Section(
                        ui.TextDisplay(text),
                        accessory=ui.Thumbnail(
                            artwork,
                            description=f"Artwork playlist {str(playlist.get('name') or '')[:80]}",
                        ),
                    )
                    container.add_item(card)
                else:
                    container.add_item(ui.TextDisplay(text))
                card_index = start + index
                container.add_item(ui.ActionRow(
                    self._playlist_button(
                        "open",
                        owner_id=owner_id,
                        origin_panel_id=origin_panel_id,
                        custom_id=f"kirin_music:playlist:open:{page}:{card_index}",
                        label="Buka",
                        emoji="📂",
                        style=style.secondary,
                        playlist_name=str(playlist.get("name") or ""),
                        library_page=page,
                    ),
                    self._playlist_button(
                        "load",
                        owner_id=owner_id,
                        origin_panel_id=origin_panel_id,
                        custom_id=f"kirin_music:playlist:load:{page}:{card_index}",
                        label="Load Queue",
                        emoji="➕",
                        style=style.success if hasattr(style, "success") else style.primary,
                        playlist_name=str(playlist.get("name") or ""),
                        library_page=page,
                    ),
                ))

        container.add_item(ui.ActionRow(
            self._playlist_button(
                "library_page",
                owner_id=owner_id,
                origin_panel_id=origin_panel_id,
                custom_id=f"kirin_music:playlist:library-prev:{page}",
                label="Previous",
                emoji="◀️",
                style=style.secondary,
                disabled=page <= 0,
                page=max(0, page - 1),
            ),
            self._playlist_button(
                "create",
                owner_id=owner_id,
                origin_panel_id=origin_panel_id,
                custom_id=f"kirin_music:playlist:create:{page}",
                label="Create Playlist",
                emoji="➕",
                style=style.primary,
                library_page=page,
            ),
            self._playlist_button(
                "library_page",
                owner_id=owner_id,
                origin_panel_id=origin_panel_id,
                custom_id=f"kirin_music:playlist:library-next:{page}",
                label="Next",
                emoji="▶️",
                style=style.secondary,
                disabled=page >= pages - 1,
                page=min(pages - 1, page + 1),
            ),
        ))
        view.add_item(container)
        return view

    def _playlist_details_view(
        self,
        playlist: Mapping[str, Any],
        *,
        owner_id: object,
        origin_panel_id: object = None,
        page: int = 0,
        library_page: int = 0,
    ) -> Any:
        ui = self._discord.ui
        style = self._discord.ButtonStyle
        tracks = playlist.get("tracks") if isinstance(playlist.get("tracks"), list) else []
        pages = max(1, (len(tracks) + PLAYLIST_DETAILS_PAGE_SIZE - 1) // PLAYLIST_DETAILS_PAGE_SIZE)
        page = max(0, min(pages - 1, int(page)))
        start = page * PLAYLIST_DETAILS_PAGE_SIZE
        visible = tracks[start:start + PLAYLIST_DETAILS_PAGE_SIZE]
        view = ui.DesignerView(timeout=PLAYLIST_VIEW_TIMEOUT)
        container = ui.Container(colour=0x5865F2)
        container.add_text("-# 🎵 KIRIN MUSIC • PLAYLIST DETAILS\n## 📀 Playlist Details")

        first = tracks[0] if tracks and isinstance(tracks[0], Mapping) else None
        summary = (
            f"### {self._markdown(playlist.get('name') or 'Playlist tanpa nama', 50)}\n"
            f"-# {len(tracks)} TRACKS • {self._playlist_duration(tracks)}"
        )
        if first:
            summary += (
                "\n" + self._markdown(first.get("title") or "Lagu tidak diketahui", 90)
                + " • " + self._markdown(first.get("author") or "Artis tidak diketahui", 70)
            )
        artwork = _safe_url(first.get("thumbnail")) if first else None
        if artwork:
            container.add_item(ui.Section(
                ui.TextDisplay(summary),
                accessory=ui.Thumbnail(
                    artwork,
                    description=f"Artwork playlist {str(playlist.get('name') or '')[:80]}",
                ),
            ))
        else:
            container.add_item(ui.TextDisplay(summary))

        container.add_separator()
        track_lines = ["### Track List"]
        if not visible:
            track_lines.append("Playlist ini belum mempunyai lagu.")
        else:
            for index, track in enumerate(visible, start + 1):
                title = self._markdown(track.get("title") or "Lagu tidak diketahui", 100)
                url = _safe_url(track.get("url"))
                linked = f"[{title}]({url.replace('(', '%28').replace(')', '%29')})" if url else f"**{title}**"
                author = self._markdown(track.get("author") or "Artis tidak diketahui", 70)
                track_lines.append(
                    f"**{index:02d} · {linked}**\n-# {author} • {_duration(track.get('duration'))}"
                )
        container.add_item(ui.TextDisplay("\n\n".join(track_lines)))
        container.add_separator()
        shown = f"{start + 1}–{min(start + PLAYLIST_DETAILS_PAGE_SIZE, len(tracks))}" if tracks else "0"
        container.add_text(
            f"-# Showing {shown} of {len(tracks)} tracks • Page {page + 1}/{pages}"
        )

        container.add_item(ui.ActionRow(
            self._playlist_button(
                "play",
                owner_id=owner_id,
                origin_panel_id=origin_panel_id,
                custom_id=f"kirin_music:playlist:play:{page}",
                label="Play All",
                emoji="▶️",
                style=style.primary,
                playlist_name=str(playlist.get("name") or ""),
                page=page,
                library_page=library_page,
            ),
            self._playlist_button(
                "queue",
                owner_id=owner_id,
                origin_panel_id=origin_panel_id,
                custom_id=f"kirin_music:playlist:queue:{page}",
                label="Add to Queue",
                emoji="➕",
                style=style.success if hasattr(style, "success") else style.primary,
                playlist_name=str(playlist.get("name") or ""),
                page=page,
                library_page=library_page,
            ),
        ))
        container.add_item(ui.ActionRow(
            self._playlist_button(
                "rename",
                owner_id=owner_id,
                origin_panel_id=origin_panel_id,
                custom_id=f"kirin_music:playlist:rename:{page}",
                label="Rename",
                emoji="✏️",
                style=style.secondary,
                playlist_name=str(playlist.get("name") or ""),
                page=page,
                library_page=library_page,
            ),
            self._playlist_button(
                "delete",
                owner_id=owner_id,
                origin_panel_id=origin_panel_id,
                custom_id=f"kirin_music:playlist:delete:{page}",
                label="Delete Playlist",
                emoji="🗑️",
                style=style.danger,
                playlist_name=str(playlist.get("name") or ""),
                page=page,
                library_page=library_page,
            ),
        ))
        container.add_item(ui.ActionRow(
            self._playlist_button(
                "details_page",
                owner_id=owner_id,
                origin_panel_id=origin_panel_id,
                custom_id=f"kirin_music:playlist:details-prev:{page}",
                label="Previous",
                emoji="◀️",
                style=style.secondary,
                disabled=page <= 0,
                playlist_name=str(playlist.get("name") or ""),
                page=max(0, page - 1),
                library_page=library_page,
            ),
            self._playlist_button(
                "back",
                owner_id=owner_id,
                origin_panel_id=origin_panel_id,
                custom_id=f"kirin_music:playlist:back:{page}",
                label="Library",
                emoji="📚",
                style=style.secondary,
                playlist_name=str(playlist.get("name") or ""),
                library_page=library_page,
            ),
            self._playlist_button(
                "details_page",
                owner_id=owner_id,
                origin_panel_id=origin_panel_id,
                custom_id=f"kirin_music:playlist:details-next:{page}",
                label="Next",
                emoji="▶️",
                style=style.secondary,
                disabled=page >= pages - 1,
                playlist_name=str(playlist.get("name") or ""),
                page=min(pages - 1, page + 1),
                library_page=library_page,
            ),
        ))
        view.add_item(container)
        return view

    def _playlist_delete_view(
        self,
        playlist_name: str,
        *,
        owner_id: object,
        origin_panel_id: object = None,
        page: int = 0,
        library_page: int = 0,
    ) -> Any:
        ui = self._discord.ui
        style = self._discord.ButtonStyle
        view = ui.DesignerView(timeout=PLAYLIST_VIEW_TIMEOUT)
        container = ui.Container(colour=0xED4245)
        container.add_text(
            "-# 🎵 KIRIN MUSIC • PLAYLIST LIBRARY\n## 🗑️ Delete Playlist?\n"
            f"Kau pasti mahu memadam **{self._markdown(playlist_name, 50)}**? "
            "Semua lagu dalam playlist ini akan dibuang daripada simpanan. "
            "Tindakan ini tidak boleh dibuat asal."
        )
        container.add_separator()
        container.add_item(ui.ActionRow(
            self._playlist_button(
                "confirm_delete",
                owner_id=owner_id,
                origin_panel_id=origin_panel_id,
                custom_id="kirin_music:playlist:confirm-delete",
                label="Confirm Delete",
                emoji="🗑️",
                style=style.danger,
                playlist_name=playlist_name,
                page=page,
                library_page=library_page,
            ),
            self._playlist_button(
                "cancel_delete",
                owner_id=owner_id,
                origin_panel_id=origin_panel_id,
                custom_id="kirin_music:playlist:cancel-delete",
                label="Keep Playlist",
                emoji="↩️",
                style=style.secondary,
                playlist_name=playlist_name,
                page=page,
                library_page=library_page,
            ),
        ))
        view.add_item(container)
        return view

    async def _render_playlist_library(
        self,
        interaction: Any,
        *,
        owner_id: object,
        origin_panel_id: object = None,
        page: int = 0,
        notice: str | None = None,
        edit: bool = False,
    ) -> None:
        gid = _id(getattr(interaction, "guild", None) or getattr(interaction, "guild_id", None))
        owner = _id(owner_id)
        playlists = await asyncio.to_thread(self._store.list_playlists, gid, owner)
        valid = [
            dict(item) for item in playlists
            if isinstance(item, Mapping) and isinstance(item.get("tracks"), list)
        ]
        total_tracks = sum(len(item.get("tracks") or []) for item in valid)
        pages = max(1, (len(valid) + PLAYLIST_LIBRARY_PAGE_SIZE - 1) // PLAYLIST_LIBRARY_PAGE_SIZE)
        selected = max(0, min(pages - 1, int(page)))
        view = self._playlist_library_view(
            valid,
            owner_id=owner,
            origin_panel_id=origin_panel_id,
            page=selected,
            total_tracks=total_tracks,
            notice=notice,
        )
        if edit:
            await interaction.response.edit_message(view=view, allowed_mentions=self._no_mentions())
        elif callable(getattr(interaction, "respond", None)) and not hasattr(interaction, "response"):
            await interaction.respond(view=view, ephemeral=True, allowed_mentions=self._no_mentions())
        else:
            await self._respond(interaction, view=view)

    async def _render_playlist_details(
        self,
        interaction: Any,
        playlist_name: str,
        *,
        owner_id: object,
        origin_panel_id: object = None,
        page: int = 0,
        library_page: int = 0,
        edit: bool = False,
    ) -> None:
        gid = _id(getattr(interaction, "guild", None) or getattr(interaction, "guild_id", None))
        owner = _id(owner_id)
        saved = await asyncio.to_thread(self._store.get_playlist, gid, owner, playlist_name)
        if not isinstance(saved, Mapping):
            raise ValueError("Playlist itu tidak dijumpai.")
        view = self._playlist_details_view(
            saved,
            owner_id=owner,
            origin_panel_id=origin_panel_id,
            page=page,
            library_page=library_page,
        )
        if edit:
            await interaction.response.edit_message(view=view, allowed_mentions=self._no_mentions())
        else:
            await self._respond(interaction, view=view)

    async def _playlist_create_or_rename_modal(
        self,
        interaction: Any,
        *,
        action: str,
        owner_id: object,
        origin_panel_id: object = None,
        playlist_name: str | None = None,
        page: int = 0,
        library_page: int = 0,
    ) -> None:
        manager = self
        discord = self._discord
        title = "Create Playlist" if action == "create" else "Rename Playlist"

        class PlaylistNameModal(discord.ui.Modal):
            def __init__(self) -> None:
                super().__init__(title=title, timeout=120)
                self.name_input = discord.ui.InputText(
                    label="Nama playlist" if action == "create" else "Nama baharu",
                    placeholder="Contoh: My Playlist",
                    min_length=1,
                    max_length=50,
                    required=True,
                )
                self.add_item(self.name_input)

            async def callback(self, modal_interaction: Any) -> None:
                if _id(getattr(modal_interaction, "user", None)) != _id(owner_id):
                    await manager._respond(modal_interaction, "Borang ini bukan untuk pengguna yang membukanya.")
                    return
                if origin_panel_id is not None and not await manager._guard_current_panel(
                    modal_interaction,
                    origin_panel_id=origin_panel_id,
                    owner_id=owner_id,
                ):
                    return
                name = str(getattr(self.name_input, "value", "") or "").strip()
                if not name or len(name) > 50:
                    await manager._respond(modal_interaction, "Nama playlist mesti 1–50 aksara.")
                    return
                gid = _id(getattr(modal_interaction, "guild", None) or getattr(modal_interaction, "guild_id", None))
                owner = _id(owner_id)
                try:
                    if action == "create":
                        snapshot = await manager._queue.snapshot(gid)
                        current = snapshot.get("current")
                        waiting = snapshot.get("queue") if isinstance(snapshot.get("queue"), list) else []
                        tracks = ([dict(current)] if isinstance(current, Mapping) else []) + [
                            dict(track) for track in waiting if isinstance(track, Mapping)
                        ]
                        if not tracks:
                            raise ValueError("Tiada lagu dalam player untuk disimpan. Tambah lagu dahulu.")
                        saved = await asyncio.to_thread(
                            manager._store.save_playlist, gid, owner, name, tracks
                        )
                        await manager._render_playlist_library(
                            modal_interaction,
                            owner_id=owner,
                            origin_panel_id=origin_panel_id,
                            page=library_page,
                            notice=f"Playlist {saved.get('name') or name} berjaya dibuat.",
                        )
                    else:
                        renamed = await asyncio.to_thread(
                            manager._store.rename_playlist, gid, owner, playlist_name or "", name
                        )
                        await manager._render_playlist_details(
                            modal_interaction,
                            str(renamed.get("name") or name),
                            owner_id=owner,
                            origin_panel_id=origin_panel_id,
                            page=0,
                            library_page=library_page,
                        )
                except Exception as error:
                    await manager._respond(modal_interaction, f"❌ {error}")

        await interaction.response.send_modal(PlaylistNameModal())

    async def _playlist_apply(
        self,
        interaction: Any,
        *,
        action: str,
        playlist_name: str,
    ) -> None:
        gid = _id(interaction.guild)
        owner = _id(interaction.user)
        await self._request_guard(interaction)
        saved = await asyncio.to_thread(self._store.get_playlist, gid, owner, playlist_name)
        if not isinstance(saved, Mapping):
            raise ValueError("Playlist itu tidak dijumpai.")
        tracks = [
            dict(track) for track in saved.get("tracks", [])
            if isinstance(track, Mapping) and _safe_url(track.get("url"))
        ]
        if not tracks:
            raise ValueError("Playlist ini tiada lagu yang boleh dimainkan.")
        await self._defer(interaction)
        if action == "play":
            snapshot = await self._queue.snapshot(gid)
            if snapshot.get("current") is not None or snapshot.get("queue"):
                await self._player.stop(interaction.guild, disconnect=False)
        queued = await self._player.enqueue_tracks(interaction, tracks)
        await self.publish_safely(interaction.guild, interaction.channel)
        verb = "mula dimainkan dan queue lama diganti" if action == "play" else "ditambah ke queue"
        await interaction.followup.send(
            f"✅ **{len(queued)} lagu** daripada playlist **{_short(saved.get('name'), 50)}** {verb}.",
            ephemeral=True,
            allowed_mentions=self._no_mentions(),
        )

    async def _handle_playlist_action(
        self,
        interaction: Any,
        action: str,
        *,
        owner_id: object,
        origin_panel_id: object = None,
        playlist_name: str | None = None,
        page: int = 0,
        library_page: int = 0,
    ) -> None:
        gid = _id(interaction.guild)
        owner = _id(owner_id)
        name = str(playlist_name or "")
        try:
            if action == "library_page":
                await self._render_playlist_library(
                    interaction,
                    owner_id=owner,
                    origin_panel_id=origin_panel_id,
                    page=page,
                    edit=True,
                )
            elif action == "details_page":
                await self._render_playlist_details(
                    interaction,
                    name,
                    owner_id=owner,
                    origin_panel_id=origin_panel_id,
                    page=page,
                    library_page=library_page,
                    edit=True,
                )
            elif action == "open":
                await self._render_playlist_details(
                    interaction,
                    name,
                    owner_id=owner,
                    origin_panel_id=origin_panel_id,
                    library_page=library_page,
                    edit=True,
                )
            elif action == "back":
                await self._render_playlist_library(
                    interaction,
                    owner_id=owner,
                    origin_panel_id=origin_panel_id,
                    page=library_page,
                    edit=True,
                )
            elif action == "create":
                await self._playlist_create_or_rename_modal(
                    interaction,
                    action="create",
                    owner_id=owner,
                    origin_panel_id=origin_panel_id,
                    library_page=library_page,
                )
            elif action == "rename":
                await self._playlist_create_or_rename_modal(
                    interaction,
                    action="rename",
                    owner_id=owner,
                    origin_panel_id=origin_panel_id,
                    playlist_name=name,
                    page=page,
                    library_page=library_page,
                )
            elif action == "delete":
                view = self._playlist_delete_view(
                    name,
                    owner_id=owner,
                    origin_panel_id=origin_panel_id,
                    page=page,
                    library_page=library_page,
                )
                await interaction.response.edit_message(view=view, allowed_mentions=self._no_mentions())
            elif action == "cancel_delete":
                await self._render_playlist_details(
                    interaction,
                    name,
                    owner_id=owner,
                    origin_panel_id=origin_panel_id,
                    page=page,
                    library_page=library_page,
                    edit=True,
                )
            elif action == "confirm_delete":
                removed = await asyncio.to_thread(self._store.delete_playlist, gid, owner, name)
                notice = f"Playlist {name} berjaya dipadam." if removed else "Playlist tidak dijumpai."
                await self._render_playlist_library(
                    interaction,
                    owner_id=owner,
                    origin_panel_id=origin_panel_id,
                    page=library_page,
                    notice=notice,
                    edit=True,
                )
            elif action in {"load", "queue", "play"}:
                await self._playlist_apply(interaction, action=action, playlist_name=name)
            else:
                await self._respond(interaction, "Tindakan playlist tidak dikenali.")
        except Exception as error:
            await self._respond(interaction, f"❌ {error}")

    async def _show_playlists(self, interaction: Any) -> None:
        await self._defer(interaction)
        gid = _id(interaction.guild)
        owner_id = _id(interaction.user)
        origin_panel_id = self._panels.get(gid)
        await self._render_playlist_library(
            interaction,
            owner_id=owner_id,
            origin_panel_id=origin_panel_id,
            page=0,
        )

    async def show_playlist_library(self, context: Any) -> None:
        """Public command entry point for the same interactive playlist library."""
        guild = getattr(context, "guild", None)
        member = getattr(context, "author", None) or getattr(context, "user", None)
        if guild is None or member is None:
            raise ValueError("Playlist hanya tersedia dalam server.")
        await self._render_playlist_library(
            context,
            owner_id=member,
            origin_panel_id=None,
            page=0,
        )

    def _spawn_task(self, awaitable: Any, label: str) -> asyncio.Task[Any]:
        """Track background work and consume task errors so callbacks never leak tasks."""
        try:
            task = asyncio.create_task(awaitable)
        except RuntimeError:
            close = getattr(awaitable, "close", None)
            if callable(close):
                close()
            raise

        self._background_tasks.add(task)

        def completed(done: asyncio.Task[Any]) -> None:
            self._background_tasks.discard(done)
            if done.cancelled():
                return
            try:
                error = done.exception()
            except asyncio.CancelledError:
                return
            if error is not None:
                self._logger.error(
                    "[Music] Background task %s failed: %s",
                    label,
                    error,
                    exc_info=(type(error), error, error.__traceback__),
                )

        task.add_done_callback(completed)
        return task

    @staticmethod
    def _same_lyrics_track(left: object, right: object) -> bool:
        if not isinstance(left, Mapping) or not isinstance(right, Mapping):
            return False
        left_url = str(left.get("url") or "").strip()
        right_url = str(right.get("url") or "").strip()
        if left_url and right_url:
            return left_url == right_url
        left_request = str(left.get("requestId") or "").strip()
        right_request = str(right.get("requestId") or "").strip()
        if left_request and right_request and left_request == right_request:
            return True

        def normalized(value: object) -> str:
            source = unicodedata.normalize("NFKC", str(value or "")).casefold()
            return " ".join(re.findall(r"[\w]+", source, flags=re.UNICODE))

        return (
            normalized(left.get("title")) == normalized(right.get("title"))
            and normalized(left.get("author")) == normalized(right.get("author"))
        )

    def _new_lyrics_session(
        self,
        guild_id: object,
        user_id: object,
        track: Mapping[str, Any],
        record: Mapping[str, Any],
        pages: list[str],
        *,
        follow_enabled: bool,
        public: bool,
    ) -> dict[str, Any]:
        now = time.monotonic()
        for token, session in tuple(self._lyrics_sessions.items()):
            if float(session.get("expires_at", 0)) <= now:
                self._lyrics_sessions.pop(token, None)
        while len(self._lyrics_sessions) >= 100:
            oldest = next(iter(self._lyrics_sessions), None)
            if oldest is None:
                break
            self._lyrics_sessions.pop(oldest, None)

        token = secrets.token_hex(10)
        while token in self._lyrics_sessions:
            token = secrets.token_hex(10)
        session: dict[str, Any] = {
            "token": token,
            "guild_id": _id(guild_id),
            "user_id": _id(user_id),
            "track": copy.deepcopy(dict(track)),
            "record": copy.deepcopy(dict(record)),
            "plain_pages": list(pages),
            "translated_pages": None,
            "romanized_pages": None,
            "display_mode": "original",
            "target_language": "ms",
            "view_note": "",
            "notice": None,
            "page": 0,
            "follow_enabled": bool(follow_enabled),
            "follow_sequence": 0,
            "translating": False,
            "expires_at": now + 15 * 60,
            "message": None,
            "public": bool(public),
            "move_sequence": 0,
        }
        self._lyrics_sessions[token] = session
        return session

    @staticmethod
    def _active_lyrics_pages(session: Mapping[str, Any]) -> list[str]:
        if session.get("display_mode") == "translated":
            translated = session.get("translated_pages")
            if isinstance(translated, list):
                return translated
        if session.get("display_mode") == "romanized":
            romanized = session.get("romanized_pages")
            if isinstance(romanized, list):
                return romanized
        pages = session.get("plain_pages")
        return pages if isinstance(pages, list) else []

    @staticmethod
    def _lyrics_view_label(session: Mapping[str, Any]) -> str:
        if session.get("display_mode") == "translated":
            language = str(session.get("target_language") or "ms")
            return "Translation: " + {"ms": "Bahasa Melayu", "en": "English"}.get(language, language)
        if session.get("display_mode") == "romanized":
            return "Romanized"
        return "Original"

    def _lyrics_payload(self, session: Mapping[str, Any]) -> tuple[Any, Any]:
        pages = self._active_lyrics_pages(session)
        page_count = max(1, len(pages))
        selected_page = max(0, min(page_count - 1, int(session.get("page", 0))))
        record = session.get("record") if isinstance(session.get("record"), Mapping) else {}
        track = session.get("track") if isinstance(session.get("track"), Mapping) else {}
        provider = str(record.get("providerName") or "Kirin Lyrics")
        title = _short(record.get("title") or track.get("title") or "Unknown", 180)
        artist = str(record.get("artist") or track.get("author") or "").strip()
        album = str(record.get("album") or "").strip()
        description = session.get("notice") or (pages[selected_page] if pages else "Lirik tidak tersedia.")
        from core.music_colors import resolve_player_color

        try:
            settings = self._store.settings(session.get("guild_id"))
            colour = resolve_player_color(settings, 0)
        except Exception:
            colour = 0x5865F2
        embed = self._discord.Embed(
            title=f"🎤 Lyrics • {title}",
            description=str(description)[:3900],
            colour=colour,
            url=_safe_url(record.get("sourceUrl")),
        )
        if artist:
            embed.add_field(name="Artist", value=_short(artist, 240), inline=True)
        if album:
            embed.add_field(name="Album", value=_short(album, 240), inline=True)
        if session.get("view_note"):
            embed.add_field(name="Nota", value=_short(session.get("view_note"), 700), inline=False)
        embed.set_footer(
            text=(
                f"Page {selected_page + 1}/{page_count} • {provider} • "
                f"{self._lyrics_view_label(session)} • "
                f"Follow {'ON' if session.get('follow_enabled') else 'OFF'}"
            )
        )
        return embed, self._lyrics_view(session)

    def _lyrics_view(self, session: Mapping[str, Any]) -> Any:
        ui = self._discord.ui
        style = self._discord.ButtonStyle
        token = str(session.get("token") or "")
        pages = self._active_lyrics_pages(session)
        page = max(0, min(max(0, len(pages) - 1), int(session.get("page", 0))))
        plain_pages = session.get("plain_pages")
        has_plain = isinstance(plain_pages, list) and bool(plain_pages)
        view = ui.View(timeout=15 * 60)

        buttons = (
            ("prev", "Previous", "◀️", page <= 0, style.secondary),
            ("next", "Next", "▶️", not pages or page >= len(pages) - 1, style.secondary),
            (
                "romanize",
                "Restore" if session.get("display_mode") == "romanized" else "Romanize",
                "🔤",
                not has_plain,
                style.secondary,
            ),
            ("download", "Download", "📥", not pages, style.secondary),
            ("refresh", "Refresh", "🔄", False, style.secondary),
        )
        for action, label, emoji, disabled, button_style in buttons:
            button = ui.Button(
                label=label,
                emoji=emoji,
                style=button_style,
                custom_id=f"kirin_music:lyrics:{token}:{action}",
                disabled=disabled,
                row=0,
            )

            async def invoke(interaction: Any, selected_action: str = action) -> None:
                await self._handle_lyrics_action(interaction, token, selected_action)

            button.callback = invoke
            view.add_item(button)

        target_language = str(session.get("target_language") or "ms")
        options = [
            self._discord.SelectOption(
                label="Bahasa Melayu",
                value="ms",
                emoji="🇲🇾",
                description="Terjemahan mesin melalui MyMemory",
                default=target_language == "ms",
            ),
            self._discord.SelectOption(
                label="English",
                value="en",
                emoji="🇬🇧",
                description="Machine translation through MyMemory",
                default=target_language == "en",
            ),
        ]
        translation = ui.Select(
            custom_id=f"kirin_music:lyrics:{token}:translate",
            placeholder=(
                "Translated: " + str({"ms": "Bahasa Melayu", "en": "English"}.get(
                    str(session.get("target_language") or ""), "Choose language"
                ))
                if session.get("display_mode") == "translated"
                else "Translate lyrics to…"
            ),
            min_values=1,
            max_values=1,
            options=options,
            disabled=not has_plain,
            row=1,
        )

        async def translate_action(interaction: Any) -> None:
            values = list(getattr(translation, "values", []) or [])
            if not values:
                data = getattr(interaction, "data", {})
                values = list(data.get("values", []) or []) if isinstance(data, Mapping) else []
            await self._handle_lyrics_action(
                interaction,
                token,
                "translate",
                str(values[0]) if values else "",
            )

        translation.callback = translate_action
        view.add_item(translation)

        row_actions: list[Any] = []
        if session.get("display_mode") != "original":
            original = ui.Button(
                label="Original Lyrics",
                emoji="↩️",
                style=style.primary,
                custom_id=f"kirin_music:lyrics:{token}:original",
                row=2,
            )
            original.callback = lambda interaction: self._handle_lyrics_action(
                interaction, token, "original"
            )
            row_actions.append(original)

        follow_enabled = bool(session.get("follow_enabled"))
        follow = ui.Button(
            label="Auto Follow: ON" if follow_enabled else "Auto Follow: OFF",
            emoji="🔁",
            style=style.success if follow_enabled else style.secondary,
            custom_id=f"kirin_music:lyrics:{token}:follow",
            row=2,
        )
        follow.callback = lambda interaction: self._handle_lyrics_action(
            interaction, token, "follow"
        )
        row_actions.append(follow)
        for button in row_actions:
            view.add_item(button)
        return view

    async def _respond_lyrics(self, interaction: Any, content: str) -> None:
        await self._respond(interaction, content, ephemeral=True)

    async def _edit_lyrics_interaction(self, interaction: Any, session: dict[str, Any]) -> None:
        embed, view = self._lyrics_payload(session)
        response = getattr(interaction, "response", None)
        is_done = getattr(response, "is_done", None)
        done = bool(is_done()) if callable(is_done) else False
        if not done and callable(getattr(response, "edit_message", None)):
            await response.edit_message(embed=embed, view=view)
            return
        message = session.get("message") or getattr(interaction, "message", None)
        edit = getattr(message, "edit", None)
        if not callable(edit):
            raise RuntimeError("Mesej panel lirik tidak lagi boleh dikemas kini.")
        session["message"] = await edit(embed=embed, view=view)

    async def _edit_lyrics_session(self, session: dict[str, Any]) -> bool:
        token = str(session.get("token") or "")
        if self._lyrics_sessions.get(token) is not session:
            return False
        message = session.get("message")
        edit = getattr(message, "edit", None)
        if not callable(edit):
            self._lyrics_sessions.pop(token, None)
            return False
        embed, view = self._lyrics_payload(session)
        kwargs: dict[str, Any] = {"embed": embed, "view": view}
        allowed_mentions = self._no_mentions()
        if allowed_mentions is not None:
            kwargs["allowed_mentions"] = allowed_mentions
        try:
            session["message"] = await edit(**kwargs)
            return True
        except Exception as error:
            if getattr(error, "status", None) == 404 or getattr(error, "code", None) == 10008:
                self._lyrics_sessions.pop(token, None)
            else:
                self._logger.warning("[Music] Gagal refresh panel lirik: %s", error)
            return False

    def _lyrics_download_content(self, session: Mapping[str, Any]) -> str:
        record = session.get("record") if isinstance(session.get("record"), Mapping) else {}
        track = session.get("track") if isinstance(session.get("track"), Mapping) else {}
        pages = self._active_lyrics_pages(session)
        title = record.get("title") or track.get("title") or "Unknown"
        artist = record.get("artist") or track.get("author") or ""
        album = str(record.get("album") or "").strip()
        return "\n".join([
            str(title),
            str(artist),
            f"Album: {album}" if album else "",
            "View: " + self._lyrics_view_label(session),
            "Provider: " + str(record.get("providerName") or "Kirin Lyrics"),
            "",
            "\n\n".join(pages),
        ]).strip() + "\n"

    @staticmethod
    def _lyrics_download_name(session: Mapping[str, Any]) -> str:
        record = session.get("record") if isinstance(session.get("record"), Mapping) else {}
        track = session.get("track") if isinstance(session.get("track"), Mapping) else {}
        value = " - ".join(
            str(part).strip()
            for part in (
                record.get("title") or track.get("title"),
                record.get("artist") or track.get("author"),
            )
            if str(part or "").strip()
        )
        value = unicodedata.normalize("NFKC", value)
        value = re.sub(r"[^\w.-]+", "_", value, flags=re.UNICODE)
        value = re.sub(r"^[-_.]+|[-_.]+$", "", value)[:90]
        return (value or "Kirin-Lyrics") + ".txt"

    async def _handle_lyrics_action(
        self,
        interaction: Any,
        token: str,
        action: str,
        value: str = "",
    ) -> None:
        session = self._lyrics_sessions.get(token)
        if session is None or float(session.get("expires_at", 0)) <= time.monotonic():
            self._lyrics_sessions.pop(token, None)
            await self._respond_lyrics(
                interaction,
                "Panel lirik ini sudah tamat. Jalankan /lyrics semula.",
            )
            return
        if (
            session.get("guild_id") != _id(getattr(interaction, "guild", None) or getattr(interaction, "guild_id", None))
            or session.get("user_id") != _id(getattr(interaction, "user", None))
        ):
            await self._respond_lyrics(interaction, "Panel lirik ini dibuka oleh pengguna lain.")
            return

        session["expires_at"] = time.monotonic() + 15 * 60
        if action == "download":
            pages = self._active_lyrics_pages(session)
            if not pages:
                await self._respond_lyrics(interaction, "Tiada lirik untuk dimuat turun.")
                return
            content = self._lyrics_download_content(session).encode("utf-8")
            if len(content) > 256 * 1024:
                await self._respond_lyrics(interaction, "Fail lirik melebihi had muat turun 256 KiB.")
                return
            file_factory = getattr(self._discord, "File", None)
            if not callable(file_factory):
                await self._respond_lyrics(interaction, "Muat turun fail tidak tersedia dalam versi Pycord ini.")
                return
            file = file_factory(io.BytesIO(content), filename=self._lyrics_download_name(session))
            response = interaction.response
            is_done = getattr(response, "is_done", None)
            if callable(is_done) and is_done():
                await interaction.followup.send(
                    "Lirik dimuat turun dalam format teks.",
                    file=file,
                    ephemeral=True,
                    allowed_mentions=self._no_mentions(),
                )
            else:
                await response.send_message(
                    "Lirik dimuat turun dalam format teks.",
                    file=file,
                    ephemeral=True,
                    allowed_mentions=self._no_mentions(),
                )
            return

        if action == "prev":
            session["page"] = max(0, int(session.get("page", 0)) - 1)
            await self._edit_lyrics_interaction(interaction, session)
            return
        if action == "next":
            pages = self._active_lyrics_pages(session)
            session["page"] = min(max(0, len(pages) - 1), int(session.get("page", 0)) + 1)
            await self._edit_lyrics_interaction(interaction, session)
            return
        if action == "original":
            session["display_mode"] = "original"
            session["view_note"] = ""
            session["notice"] = None
            session["page"] = 0
            await self._edit_lyrics_interaction(interaction, session)
            return
        if action == "romanize":
            if session.get("display_mode") == "romanized":
                session["display_mode"] = "original"
                session["view_note"] = ""
                session["page"] = 0
                await self._edit_lyrics_interaction(interaction, session)
                return
            try:
                original_pages = session.get("plain_pages") or []
                result = self._lyrics_localization.romanize("\n".join(original_pages))
                session["romanized_pages"] = split_pages(result["text"])
                session["display_mode"] = "romanized"
                session["view_note"] = " • ".join(result["languages"])
                if result.get("note"):
                    session["view_note"] += " — " + str(result["note"])
                session["notice"] = None
                session["page"] = 0
                await self._edit_lyrics_interaction(interaction, session)
            except Exception as error:
                await self._respond_lyrics(interaction, "❌ " + str(error))
            return
        if action == "follow":
            session["follow_enabled"] = not bool(session.get("follow_enabled"))
            if not session["follow_enabled"]:
                session["follow_sequence"] = int(session.get("follow_sequence", 0)) + 1
                if session.get("translating"):
                    session["translating"] = False
                    session["display_mode"] = "original"
                    session["view_note"] = ""
                if str(session.get("notice") or "").startswith("Mencari lirik"):
                    session["notice"] = None
            await self._edit_lyrics_interaction(interaction, session)
            if session["follow_enabled"]:
                snapshot = await self._queue.snapshot(session.get("guild_id"))
                self._update_following_lyrics(session.get("guild_id"), snapshot.get("current"))
            return
        if action == "refresh":
            response = interaction.response
            is_done = getattr(response, "is_done", None)
            if not (callable(is_done) and is_done()):
                await response.defer()
            revision = int(session.get("follow_sequence", 0))
            track = copy.deepcopy(session.get("track") or {})
            try:
                result = await self._lyrics.lookup(track, use_cache=False)
                if (
                    self._lyrics_sessions.get(token) is not session
                    or int(session.get("follow_sequence", 0)) != revision
                ):
                    return
                record = result.get("record")
                if not isinstance(record, Mapping):
                    raise ValueError(result.get("reason") or "Lirik tidak dijumpai.")
                pages = self._lyrics.pages(record)
                if not pages:
                    raise ValueError("Rekod lagu dijumpai tetapi teks lirik belum tersedia.")
                session["record"] = dict(record)
                session["plain_pages"] = pages
                session["translated_pages"] = None
                session["romanized_pages"] = None
                session["display_mode"] = "original"
                session["view_note"] = ""
                session["notice"] = None
                session["page"] = 0
            except Exception as error:
                if self._lyrics_sessions.get(token) is session:
                    session["notice"] = "Refresh lirik gagal: " + str(error)[:500]
            await self._edit_lyrics_session(session)
            return
        if action == "translate":
            target = str(value or "").strip().lower()
            if target not in {"ms", "en"}:
                await self._respond_lyrics(interaction, "Bahasa terjemahan tidak sah.")
                return
            if session.get("translating"):
                await self._respond_lyrics(interaction, "Terjemahan untuk panel ini sedang diproses.")
                return
            original_pages = session.get("plain_pages") or []
            if not original_pages:
                await self._respond_lyrics(interaction, "Tiada lirik untuk diterjemahkan.")
                return
            response = interaction.response
            is_done = getattr(response, "is_done", None)
            if not (callable(is_done) and is_done()):
                await response.defer()
            revision = int(session.get("follow_sequence", 0))
            track = copy.deepcopy(session.get("track") or {})
            session["translating"] = True
            session["notice"] = "Sedang menterjemah lirik…"
            await self._edit_lyrics_session(session)
            try:
                result = await self._lyrics_localization.translate(
                    "\n".join(original_pages),
                    target,
                )
                if (
                    self._lyrics_sessions.get(token) is not session
                    or int(session.get("follow_sequence", 0)) != revision
                    or not self._same_lyrics_track(session.get("track"), track)
                ):
                    return
                session["translated_pages"] = split_pages(result["text"])
                session["target_language"] = target
                session["display_mode"] = "translated"
                session["view_note"] = (
                    f"Sumber dikesan: {result['sourceLanguage']} • Sasaran: {result['targetName']} "
                    "• Terjemahan mesin; semak konteks lirik asal."
                )
                session["notice"] = None
                session["page"] = 0
            except Exception as error:
                if self._lyrics_sessions.get(token) is session:
                    session["display_mode"] = "original"
                    session["view_note"] = ""
                    session["notice"] = "Terjemahan gagal: " + str(error)[:500]
            finally:
                if (
                    self._lyrics_sessions.get(token) is session
                    and int(session.get("follow_sequence", 0)) == revision
                    and self._same_lyrics_track(session.get("track"), track)
                ):
                    session["translating"] = False
                    await self._edit_lyrics_session(session)
            return

        await self._respond_lyrics(interaction, "Tindakan panel lirik tidak dikenali.")

    async def _show_lyrics(self, interaction: Any, track: object) -> None:
        await self.show_lyrics(interaction, track, public=False)

    async def show_lyrics(
        self,
        context: Any,
        track: object = None,
        *,
        query: str | None = None,
        public: bool = False,
    ) -> Any:
        """Open a user-bound lyrics panel for slash, component and prefix commands."""
        guild = getattr(context, "guild", None)
        user = getattr(context, "user", None) or getattr(context, "author", None)
        if guild is None or user is None:
            raise ValueError("Panel lirik hanya tersedia dalam server.")
        selected_track = parse_lyrics_search_query(query) if query else track
        if not isinstance(selected_track, Mapping):
            raise ValueError("Tiada lagu sedang dimainkan. Gunakan Tajuk Lagu - Nama Artis untuk carian manual.")

        followup = getattr(context, "followup", None)
        is_interaction = (
            callable(getattr(followup, "send", None))
            and getattr(context, "response", None) is not None
        )
        if is_interaction:
            await self._defer(context)

        result = await self._lyrics.lookup(selected_track)
        record = result.get("record")
        if not isinstance(record, Mapping):
            raise ValueError(result.get("reason") or "Lirik tidak dijumpai.")
        pages = self._lyrics.pages(record)
        if not pages:
            raise ValueError("Lagu ini instrumental atau teks lirik belum tersedia.")

        session = self._new_lyrics_session(
            guild.id,
            user,
            selected_track,
            record,
            pages,
            follow_enabled=not bool(query),
            public=public,
        )
        embed, view = self._lyrics_payload(session)
        allowed_mentions = self._no_mentions()

        try:
            if is_interaction:
                kwargs: dict[str, Any] = {
                    "embed": embed,
                    "view": view,
                    "ephemeral": not public,
                    "wait": True,
                }
                if allowed_mentions is not None:
                    kwargs["allowed_mentions"] = allowed_mentions
                message = await context.followup.send(**kwargs)
            else:
                sender = getattr(context, "reply", None) if public else None
                if not callable(sender):
                    channel = getattr(context, "channel", None)
                    sender = getattr(channel, "send", None)
                if not callable(sender):
                    raise RuntimeError("Context Discord tidak menyediakan kaedah menghantar panel lirik.")
                kwargs = {"embed": embed, "view": view}
                if allowed_mentions is not None:
                    kwargs["allowed_mentions"] = allowed_mentions
                message = await sender(**kwargs)
        except Exception:
            self._lyrics_sessions.pop(session["token"], None)
            raise

        session["message"] = message
        return message

    async def send_lyrics(self, context: Any, query: str | None = None) -> Any:
        guild = getattr(context, "guild", None)
        if guild is None:
            raise ValueError("Lirik hanya tersedia dalam server.")
        snapshot = await self._queue.snapshot(guild.id)
        return await self.show_lyrics(
            context,
            snapshot.get("current"),
            query=query,
            public=True,
        )

    def _update_following_lyrics(self, guild_id: object, track: object) -> None:
        if not isinstance(track, Mapping):
            return
        gid = _id(guild_id)
        now = time.monotonic()
        for session in tuple(self._lyrics_sessions.values()):
            if (
                session.get("guild_id") != gid
                or not session.get("follow_enabled")
                or float(session.get("expires_at", 0)) <= now
                or self._same_lyrics_track(session.get("track"), track)
            ):
                continue
            revision = int(session.get("follow_sequence", 0)) + 1
            session["follow_sequence"] = revision
            session["track"] = copy.deepcopy(dict(track))
            session["record"] = {
                "title": str(track.get("title") or "Unknown"),
                "artist": str(track.get("author") or ""),
                "album": str(track.get("album") or ""),
                "providerName": "Kirin Lyrics",
            }
            session["plain_pages"] = []
            session["translated_pages"] = None
            session["romanized_pages"] = None
            session["display_mode"] = "original"
            session["view_note"] = ""
            session["notice"] = "Mencari lirik untuk lagu baharu…"
            session["page"] = 0
            session["translating"] = False
            session["expires_at"] = now + 15 * 60
            self._spawn_task(
                self._load_following_lyrics(session, revision),
                "auto-follow lyrics lookup",
            )

    async def _load_following_lyrics(self, session: dict[str, Any], revision: int) -> None:
        token = str(session.get("token") or "")
        track = copy.deepcopy(session.get("track") or {})
        try:
            result = await self._lyrics.lookup(track)
            if (
                self._lyrics_sessions.get(token) is not session
                or int(session.get("follow_sequence", 0)) != revision
                or not session.get("follow_enabled")
            ):
                return
            record = result.get("record")
            if not isinstance(record, Mapping):
                raise ValueError(result.get("reason") or "Lirik tidak dijumpai.")
            pages = self._lyrics.pages(record)
            if not pages:
                raise ValueError("Teks lirik belum tersedia.")
            session["record"] = dict(record)
            session["plain_pages"] = pages
            session["notice"] = None
        except Exception as error:
            if (
                self._lyrics_sessions.get(token) is not session
                or int(session.get("follow_sequence", 0)) != revision
                or not session.get("follow_enabled")
            ):
                return
            session["record"] = {
                "title": str(track.get("title") or "Unknown"),
                "artist": str(track.get("author") or ""),
                "providerName": "Kirin Lyrics",
            }
            session["plain_pages"] = []
            session["notice"] = "Lirik untuk lagu ini tidak dijumpai.\n" + str(error)[:220]
        session["page"] = 0
        session["expires_at"] = time.monotonic() + 15 * 60
        await self._edit_lyrics_session(session)

    async def _relocate_active_lyrics_panels(self, guild_id: object, anchor_message: Any) -> None:
        gid = _id(guild_id)
        channel = getattr(anchor_message, "channel", None)
        sender = getattr(channel, "send", None)
        if not callable(sender):
            return
        for session in tuple(self._lyrics_sessions.values()):
            if (
                session.get("guild_id") != gid
                or not session.get("public")
                or session.get("message") is None
                or float(session.get("expires_at", 0)) <= time.monotonic()
            ):
                continue

            previous_message = session.get("message")
            sequence = int(session.get("move_sequence", 0)) + 1
            session["move_sequence"] = sequence
            embed, view = self._lyrics_payload(session)
            kwargs: dict[str, Any] = {"embed": embed, "view": view}
            allowed_mentions = self._no_mentions()
            if allowed_mentions is not None:
                kwargs["allowed_mentions"] = allowed_mentions
            try:
                replacement = await sender(**kwargs)
            except Exception as error:
                self._logger.warning("[Music] Gagal memindahkan panel lirik: %s", error)
                continue

            still_current = (
                self._lyrics_sessions.get(str(session.get("token"))) is session
                and int(session.get("move_sequence", 0)) == sequence
                and self._panels.get(gid) is anchor_message
            )
            if not still_current:
                delete_new = getattr(replacement, "delete", None)
                if callable(delete_new):
                    await delete_new()
                continue

            session["message"] = replacement
            delete_old = getattr(previous_message, "delete", None)
            if callable(delete_old):
                try:
                    await delete_old()
                except Exception:
                    pass

    async def _show_add_modal(self, interaction: Any) -> None:
        manager = self
        discord = self._discord

        class AddTrackModal(discord.ui.Modal):
            def __init__(self) -> None:
                super().__init__(title="Tambah lagu", timeout=120)
                self.query_input = discord.ui.InputText(
                    label="Nama lagu atau pautan",
                    placeholder="Contoh: YOASOBI Idol atau pautan lagu",
                    min_length=1,
                    max_length=500,
                    required=True,
                )
                self.add_item(self.query_input)

            async def callback(self, modal_interaction: Any) -> None:
                query = str(getattr(self.query_input, "value", "") or "").strip()
                if not query or len(query) > 500:
                    await manager._respond(modal_interaction, "Masukkan nama lagu atau pautan 1–500 aksara.")
                    return
                try:
                    await manager._request_guard(modal_interaction)
                    await manager._defer(modal_interaction)
                    result = await manager._player.request(modal_interaction, query)
                    if result.get("kind") == "select":
                        await manager._show_track_picker(
                            modal_interaction,
                            result.get("tracks") or [],
                            "Pilih hasil carian",
                            "search",
                        )
                        return
                    await manager.publish(modal_interaction.guild, modal_interaction.channel)
                    track = result.get("track") or {}
                    await modal_interaction.followup.send(
                        f"✅ Ditambah ke queue: **{_short(track.get('title'), 140)}**.",
                        ephemeral=True,
                    )
                except Exception as error:
                    await manager._respond(modal_interaction, f"❌ {error}")

        await interaction.response.send_modal(AddTrackModal())

    async def _show_save_playlist_modal(
        self,
        interaction: Any,
        snapshot: Mapping[str, Any],
    ) -> None:
        current = snapshot.get("current")
        queue = snapshot.get("queue") if isinstance(snapshot.get("queue"), list) else []
        tracks = ([dict(current)] if isinstance(current, Mapping) else []) + [
            dict(item) for item in queue if isinstance(item, Mapping)
        ]
        if not tracks:
            await self._respond(interaction, "Tiada lagu untuk disimpan sebagai playlist.")
            return

        manager = self
        discord = self._discord

        class SavePlaylistModal(discord.ui.Modal):
            def __init__(self) -> None:
                super().__init__(title="Simpan playlist", timeout=120)
                self.name_input = discord.ui.InputText(
                    label="Nama playlist",
                    placeholder="Contoh: Lagu kegemaran",
                    min_length=1,
                    max_length=50,
                    required=True,
                )
                self.add_item(self.name_input)

            async def callback(self, modal_interaction: Any) -> None:
                name = str(getattr(self.name_input, "value", "") or "").strip()
                if not name or len(name) > 50:
                    await manager._respond(modal_interaction, "Nama playlist mesti 1–50 aksara.")
                    return
                try:
                    saved = await asyncio.to_thread(
                        manager._store.save_playlist,
                        modal_interaction.guild.id,
                        modal_interaction.user.id,
                        name,
                        tracks,
                    )
                    await modal_interaction.response.send_message(
                        f"💾 Playlist **{_short(saved.get('name'), 50)}** disimpan ({len(saved.get('tracks') or [])} lagu).",
                        ephemeral=True,
                    )
                except Exception as error:
                    await manager._respond(modal_interaction, f"❌ {error}")

        await interaction.response.send_modal(SavePlaylistModal())

    async def on_ready(self, client: Any = None) -> None:
        """Offer manual recovery for normal sessions and auto-restore 24/7 sessions."""
        target = client or self._bot
        sessions = await asyncio.to_thread(self._store.sessions)
        for guild_id, saved in sessions:
            try:
                guild = target.get_guild(int(guild_id))
                if guild is None:
                    continue
                settings = await asyncio.to_thread(self._store.settings, guild_id)
                channel_id = str(saved.get("textChannelId") or "")
                channel = guild.get_channel(int(channel_id)) if channel_id.isdigit() else None
                if channel is None:
                    self._logger.warning("[Music] Saluran teks sesi %s tidak dijumpai.", guild_id)
                    continue
                if settings.get("twentyFourSeven") is True:
                    try:
                        await self._player.restore_last_session(
                            guild, text_channel_id=channel_id, automatic=True
                        )
                    except Exception:
                        self._logger.exception("[Music] Auto-restore 24/7 gagal untuk guild %s.", guild_id)
                await self.publish(guild, channel)
            except Exception:
                self._logger.exception("[Music] Gagal membina panel pemulihan guild %s.", guild_id)

    async def on_voice_state_update(self, member: Any, before: Any, after: Any) -> None:
        await self._player.on_voice_state_update(member, before, after)

    async def on_gateway_resumed(self) -> None:
        await self._player.on_gateway_resumed()

    async def send_queue(self, context: Any) -> None:
        guild = getattr(context, "guild", None)
        if guild is None:
            raise ValueError("Queue hanya tersedia dalam server.")
        member = getattr(context, "author", None) or getattr(context, "user", None)
        if member is None:
            raise ValueError("Pengguna Discord tidak dijumpai.")
        snapshot = await self._queue.snapshot(guild.id)
        owner = type("QueueOwner", (), {"user": member, "guild": guild})()
        view = self._queue_view(owner, snapshot, 0)
        allowed_mentions = self._no_mentions()
        respond = getattr(context, "respond", None)
        if callable(respond):
            kwargs: dict[str, Any] = {"view": view}
            if getattr(context, "is_app", False):
                kwargs["ephemeral"] = True
            if allowed_mentions is not None:
                kwargs["allowed_mentions"] = allowed_mentions
            await respond(**kwargs)
            return
        send = getattr(context, "send", None)
        if not callable(send):
            raise RuntimeError("Context Discord tidak menyediakan kaedah menghantar queue.")
        kwargs = {"view": view}
        if allowed_mentions is not None:
            kwargs["allowed_mentions"] = allowed_mentions
        await send(**kwargs)
