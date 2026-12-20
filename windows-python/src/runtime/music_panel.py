"""Interactive Pycord music player panel and ephemeral music tools."""
from __future__ import annotations

import asyncio
import logging
from collections.abc import Mapping, Sequence
from typing import Any
from urllib.parse import urlsplit

from services.music_lyrics import MusicLyricsService


QUEUE_PAGE_SIZE = 10
TRACK_PICKER_PAGE_SIZE = 25
VIEW_TIMEOUT = 180.0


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
        logger: logging.Logger | None = None,
    ) -> None:
        self._bot = bot
        self._player = player
        self._queue = queue
        self._store = store
        self._lyrics = lyrics
        self._discord = discord_module
        self._presence = presence_manager
        self._logger = logger or logging.getLogger(__name__)
        self._panels: dict[str, Any] = {}
        self._locks: dict[str, asyncio.Lock] = {}
        self._last_render: dict[str, str] = {}
        self._refresh_requested: set[str] = set()

    def attach(self, guild_id: object, message: Any) -> None:
        gid = _id(guild_id)
        if not gid or message is None:
            return
        old = self._panels.get(gid)
        self._panels[gid] = message
        self._last_render.pop(gid, None)
        if old is not None and _id(old) != _id(message):
            delete = getattr(old, "delete", None)
            if callable(delete):
                try:
                    asyncio.create_task(delete())
                except RuntimeError:
                    self._logger.debug("[Music] Panel lama tidak dapat dijadualkan untuk dipadam.")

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
        embed, view = self._build_panel(guild, snapshot, saved, settings)
        message = await target.send(embed=embed, view=view)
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
                saved = await self._queue.last_session(gid)
                settings = await asyncio.to_thread(self._store.settings, gid)
                key = self._render_key(snapshot, saved, settings)
                if self._last_render.get(gid) == key:
                    continue
                embed, view = self._build_panel(guild, snapshot, saved, settings)
                try:
                    await message.edit(embed=embed, view=view)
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

    def _build_panel(
        self,
        guild: Any,
        snapshot: Mapping[str, Any],
        saved: object,
        settings: Mapping[str, Any] | None = None,
    ) -> tuple[Any, Any]:
        current = snapshot.get("current") if isinstance(snapshot.get("current"), Mapping) else None
        waiting = snapshot.get("queue") if isinstance(snapshot.get("queue"), list) else []
        state = str(snapshot.get("state") or "idle").lower()
        voice = getattr(guild, "voice_client", None)
        connected_method = getattr(voice, "is_connected", None)
        connected = bool(connected_method()) if callable(connected_method) else voice is not None
        labels = {
            "playing": "Sedang dimainkan",
            "paused": "Dijeda",
            "buffering": "Memuatkan audio",
            "reconnecting": "Menyambung semula",
            "idle": "Menunggu lagu",
        }
        from core.music_colors import resolve_player_color
        config = settings if isinstance(settings, Mapping) else {}
        track_key = str((current or {}).get("requestId") or (current or {}).get("url") or "")
        accent_index = sum(ord(character) for character in track_key) % 14 if track_key else 0
        colour = 0xE9BE70 if state == "reconnecting" or not connected and current else resolve_player_color(config, accent_index)
        embed = self._discord.Embed(
            title="Kirin Music",
            colour=colour,
            description=f"**{labels.get(state, 'Menunggu lagu')}**",
        )
        if current:
            title = _short(current.get("title") or "Tidak diketahui", 180)
            url = _safe_url(current.get("url"))
            if url:
                embed.title = title
                embed.url = url
            else:
                embed.add_field(name="Lagu", value=title, inline=False)
            embed.add_field(
                name="Artis",
                value=_short(current.get("author") or "Tidak diketahui", 100),
                inline=True,
            )
            embed.add_field(
                name="Diminta oleh",
                value=f"<@{current['requester']}>" if str(current.get("requester") or "").isdigit() else "Tidak diketahui",
                inline=True,
            )
            embed.add_field(
                name="Masa",
                value=_progress(snapshot.get("position"), current.get("duration")),
                inline=True,
            )
            embed.add_field(
                name="Player",
                value=(
                    f"Volume **{snapshot.get('volume', 70)}%** · "
                    f"Queue **{len(waiting)}** · "
                    f"Loop **{'ON' if snapshot.get('loop') else 'OFF'}** · "
                    f"AutoPlay **{'ON' if snapshot.get('autoplay') else 'OFF'}**"
                ),
                inline=False,
            )
            equalizer = config.get("equalizer") if isinstance(config.get("equalizer"), Mapping) else {}
            embed.add_field(
                name="Audio",
                value=(
                    f"Filter **{str(config.get('filter') or 'off').upper()}** · "
                    f"Karaoke **{'ON' if config.get('karaokeMode') or config.get('filter') == 'karaoke' else 'OFF'}**\n"
                    f"EQ Bass **{equalizer.get('bass', 0)} dB** · "
                    f"Mid **{equalizer.get('mid', 0)} dB** · "
                    f"Treble **{equalizer.get('treble', 0)} dB**"
                ),
                inline=False,
            )
            idle_value = (
                "24/7 Voice" if config.get("twentyFourSeven") is True else
                ("Idle Disconnect OFF" if int(config.get("idleMinutes", 5) or 0) == 0
                 else f"Idle Disconnect {config.get('idleMinutes', 5)} minit")
            )
            embed.add_field(name="Voice Mode", value=idle_value, inline=True)
            if waiting:
                embed.add_field(
                    name="Seterusnya",
                    value=_short(waiting[0].get("title") or "Tidak diketahui", 180),
                    inline=False,
                )
            thumbnail = _safe_url(current.get("thumbnail"))
            if thumbnail:
                embed.set_thumbnail(url=thumbnail)
            if not connected:
                embed.add_field(
                    name="Sambungan",
                    value="Terputus. Masuk voice channel asal dan gunakan /join untuk sambung semula.",
                    inline=False,
                )
            elif state == "reconnecting":
                embed.add_field(name="Sambungan", value="Menyambung semula voice channel…", inline=False)
        else:
            embed.description = (
                "Queue kosong. Buka menu di bawah untuk tambah lagu, pilih favourite atau pulihkan sesi."
            )
            if isinstance(saved, Mapping) and (
                saved.get("current") or saved.get("queue")
            ):
                last = saved.get("current") or (saved.get("queue") or [None])[0]
                if isinstance(last, Mapping):
                    embed.add_field(
                        name="Sesi terakhir tersedia",
                        value=f"{_short(last.get('title'), 100)} · {_duration(saved.get('position'))}",
                        inline=False,
                    )
            channel_id = snapshot.get("voiceChannelId")
            if connected and channel_id:
                embed.add_field(name="Voice", value=f"<#{channel_id}> · Bersambung", inline=False)
            elif channel_id:
                embed.add_field(name="Voice", value=f"<#{channel_id}> · Terputus", inline=False)

        embed.set_footer(text=f"{len(waiting)} lagu menunggu · {len(snapshot.get('history') or [])} dalam history")
        return embed, self._build_panel_view(guild, snapshot, saved, config)

    def _view(self, *, timeout: float | None = VIEW_TIMEOUT) -> Any:
        return self._discord.ui.View(timeout=timeout)

    def _button(
        self,
        view: Any,
        *,
        label: str,
        emoji: str,
        action: str,
        style: Any = None,
        row: int | None = None,
    ) -> None:
        kwargs: dict[str, Any] = {
            "label": label,
            "emoji": emoji,
            "custom_id": f"kirin_music:{action}",
        }
        if style is not None:
            kwargs["style"] = style
        if row is not None:
            kwargs["row"] = row
        button = self._discord.ui.Button(**kwargs)

        async def callback(interaction: Any) -> None:
            await self._dispatch_panel_action(interaction, action)

        button.callback = callback
        view.add_item(button)

    def _select(
        self,
        view: Any,
        *,
        options: list[Any],
        placeholder: str,
        callback: Any,
        row: int | None = None,
    ) -> None:
        kwargs = {
            "placeholder": placeholder,
            "min_values": 1,
            "max_values": 1,
            "options": options[:25],
        }
        if row is not None:
            kwargs["row"] = row
        kwargs["custom_id"] = "kirin_music:panel_menu"
        select = self._discord.ui.Select(**kwargs)

        async def dispatch(interaction: Any) -> None:
            await callback(interaction, select)

        select.callback = dispatch
        view.add_item(select)

    def _option(self, label: str, value: str, emoji: str, description: str = "") -> Any:
        kwargs = {"label": _short(label, 100), "value": value, "emoji": emoji}
        if description:
            kwargs["description"] = _short(description, 100)
        return self._discord.SelectOption(**kwargs)

    def _build_panel_view(
        self, guild: Any, snapshot: Mapping[str, Any], saved: object,
        settings: Mapping[str, Any] | None = None,
    ) -> Any:
        view = self._view(timeout=None)
        current = snapshot.get("current")
        if current:
            style = self._discord.ButtonStyle
            self._button(view, label="Sebelumnya", emoji="⏮️", action="previous", style=style.secondary, row=0)
            self._button(
                view,
                label="Resume" if snapshot.get("paused") else "Pause",
                emoji="▶️" if snapshot.get("paused") else "⏸️",
                action="toggle",
                style=style.primary,
                row=0,
            )
            self._button(
                view, label="Vote Skip" if (settings or {}).get("voteSkip") is True else "Langkau",
                emoji="🗳️" if (settings or {}).get("voteSkip") is True else "⏭️",
                action="skip", style=style.secondary, row=0,
            )
            self._button(view, label="Queue", emoji="📜", action="queue", style=style.secondary, row=0)
            self._button(view, label="Favourite", emoji="❤️", action="favorite", style=style.secondary, row=0)
            options = [
                self._option("Semak masa semasa", "position", "🕒"),
                self._option("Volume −10%", "down", "🔉"),
                self._option("Volume +10%", "up", "🔊"),
                self._option("Shuffle queue", "shuffle", "🔀"),
                self._option(f"Loop: {'ON' if snapshot.get('loop') else 'OFF'}", "loop", "🔁"),
                self._option(f"AutoPlay: {'ON' if snapshot.get('autoplay') else 'OFF'}", "autoplay", "♾️"),
                self._option("History", "history", "🕘"),
                self._option("Lirik lagu", "lyrics", "🎤"),
                self._option("Maklumat lagu", "details", "ℹ️"),
                self._option("Simpan queue sebagai playlist", "save_playlist", "💾"),
                self._option("Stop muzik", "stop", "⏹️"),
            ]
            async def select_action(interaction: Any, component: Any) -> None:
                values = list(getattr(component, "values", []) or [])
                action = values[0] if values else ""
                await self._dispatch_panel_action(interaction, action)
            self._select(view, options=options, placeholder="Kawalan lain…", callback=select_action, row=1)
        else:
            self._button(view, label="Menu", emoji="📖", action="idle_menu", style=self._discord.ButtonStyle.secondary, row=0)
            options = [self._option("Tambah lagu", "add", "➕")]
            has_saved = isinstance(saved, Mapping) and bool(saved.get("current") or saved.get("queue"))
            if has_saved:
                options.append(self._option("Resume sesi terakhir", "resume", "♻️"))
                options.append(self._option("Main semula lagu terakhir", "replay", "▶️"))
            options.extend([
                self._option("History", "history", "🕘"),
                self._option("Favourite saya", "favorites", "❤️"),
                self._option("Playlist saya", "playlists", "💾"),
                self._option("Tamatkan sesi", "stop", "⏹️"),
            ])
            async def idle_action(interaction: Any, component: Any) -> None:
                values = list(getattr(component, "values", []) or [])
                await self._dispatch_panel_action(interaction, values[0] if values else "")
            self._select(view, options=options, placeholder="Pilih tindakan…", callback=idle_action, row=1)
        return view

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
        if done:
            await interaction.followup.send(content, embed=embed, view=view, ephemeral=ephemeral)
        else:
            await response.send_message(content, embed=embed, view=view, ephemeral=ephemeral)

    async def _defer(self, interaction: Any) -> None:
        response = interaction.response
        is_done = getattr(response, "is_done", None)
        done = bool(is_done()) if callable(is_done) else False
        if not done:
            await response.defer(ephemeral=True)

    async def _guard_current_panel(self, interaction: Any) -> bool:
        gid = _id(getattr(interaction, "guild", None) or getattr(interaction, "guild_id", None))
        message = getattr(interaction, "message", None)
        current = self._panels.get(gid)
        if current is None or message is None or _id(current) != _id(message):
            await self._respond(
                interaction,
                "Player ini sudah lama. Gunakan /nowplaying untuk membuka player semasa.",
            )
            return False
        return True

    async def _control_guard(self, interaction: Any) -> None:
        from runtime.music_commands import _control_context
        await _control_context(interaction, self._store)

    async def _request_guard(self, interaction: Any) -> None:
        from runtime.music_commands import _request_context
        await _request_context(interaction, self._store)

    async def _dispatch_panel_action(self, interaction: Any, action: str) -> None:
        if not await self._guard_current_panel(interaction):
            return
        if action == "idle_menu":
            await self._respond(
                interaction,
                "Gunakan menu pilihan pada panel utama untuk tambah lagu atau pulihkan sesi.",
            )
            return

        gid = _id(interaction.guild)
        snapshot = await self._queue.snapshot(gid)
        current = snapshot.get("current")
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
                    await self._show_details(interaction, current)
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

    async def _show_details(self, interaction: Any, track: object) -> None:
        if not isinstance(track, Mapping):
            await self._respond(interaction, "Tiada lagu sedang dimainkan.")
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
        waiting = snapshot.get("queue") if isinstance(snapshot.get("queue"), list) else []
        pages = max(1, (len(waiting) + QUEUE_PAGE_SIZE - 1) // QUEUE_PAGE_SIZE)
        page = max(0, min(pages - 1, int(page)))
        start = page * QUEUE_PAGE_SIZE
        lines: list[str] = []
        current = snapshot.get("current")
        if page == 0 and isinstance(current, Mapping):
            lines.append(f"▶️ **Sedang:** {_short(current.get('title'), 100)}")
        for index, track in enumerate(waiting[start:start + QUEUE_PAGE_SIZE], start + 1):
            lines.append(f"**{index}.** {_short(track.get('title'), 100)} · {_duration(track.get('duration'))}")
        if not lines:
            lines.append("Queue kosong.")
        embed = self._discord.Embed(
            title="📜 Kirin Music Queue",
            description="\\n".join(lines),
            colour=0x5865F2,
        )
        embed.set_footer(text=f"{len(waiting)} lagu menunggu · Halaman {page + 1}/{pages}")
        view = self._queue_view(interaction, snapshot, page) if pages > 1 else None
        await self._respond(interaction, embed=embed, view=view)

    def _queue_view(self, owner: Any, snapshot: Mapping[str, Any], page: int) -> Any:
        waiting = snapshot.get("queue") if isinstance(snapshot.get("queue"), list) else []
        pages = max(1, (len(waiting) + QUEUE_PAGE_SIZE - 1) // QUEUE_PAGE_SIZE)
        view = self._view()
        previous = self._discord.ui.Button(
            label="Sebelumnya", emoji="◀️", style=self._discord.ButtonStyle.secondary,
            custom_id=f"kirin_music:queue_prev:{page}", disabled=page <= 0,
        )
        following = self._discord.ui.Button(
            label="Seterusnya", emoji="▶️", style=self._discord.ButtonStyle.secondary,
            custom_id=f"kirin_music:queue_next:{page}", disabled=page >= pages - 1,
        )

        async def move(interaction: Any, delta: int) -> None:
            if _id(interaction.user) != _id(owner.user):
                await self._respond(interaction, "Paparan queue ini dibuka oleh pengguna lain.")
                return
            new_page = max(0, min(pages - 1, page + delta))
            latest = await self._queue.snapshot(_id(owner.guild))
            latest_waiting = latest.get("queue") if isinstance(latest.get("queue"), list) else []
            latest_pages = max(1, (len(latest_waiting) + QUEUE_PAGE_SIZE - 1) // QUEUE_PAGE_SIZE)
            new_page = min(new_page, latest_pages - 1)
            start = new_page * QUEUE_PAGE_SIZE
            lines: list[str] = []
            current = latest.get("current")
            if new_page == 0 and isinstance(current, Mapping):
                lines.append(f"▶️ **Sedang:** {_short(current.get('title'), 100)}")
            for index, track in enumerate(latest_waiting[start:start + QUEUE_PAGE_SIZE], start + 1):
                lines.append(f"**{index}.** {_short(track.get('title'), 100)} · {_duration(track.get('duration'))}")
            if not lines:
                lines.append("Queue kosong.")
            updated = self._discord.Embed(
                title="📜 Kirin Music Queue",
                description="\\n".join(lines),
                colour=0x5865F2,
            )
            updated.set_footer(text=f"{len(latest_waiting)} lagu menunggu · Halaman {new_page + 1}/{latest_pages}")
            await interaction.response.edit_message(
                embed=updated,
                view=self._queue_view(owner, latest, new_page) if latest_pages > 1 else None,
            )

        previous.callback = lambda interaction: move(interaction, -1)
        following.callback = lambda interaction: move(interaction, 1)
        view.add_item(previous)
        view.add_item(following)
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

    async def _show_playlists(self, interaction: Any) -> None:
        await self._defer(interaction)
        playlists = await asyncio.to_thread(
            self._store.list_playlists, interaction.guild.id, interaction.user.id
        )
        valid = [item for item in playlists if isinstance(item, Mapping) and item.get("tracks")]
        if not valid:
            await self._respond(interaction, "Playlist saya: tiada playlist yang disimpan.")
            return
        options = [
            self._option(
                str(item.get("name") or "Playlist"),
                str(index),
                "💾",
                f"{len(item.get('tracks') or [])} lagu",
            )
            for index, item in enumerate(valid[:25])
        ]
        view = self._view()
        select = self._discord.ui.Select(
            placeholder="Pilih playlist…",
            min_values=1,
            max_values=1,
            options=options,
        )

        async def choose(interaction2: Any) -> None:
            if _id(interaction2.user) != _id(interaction.user):
                await self._respond(interaction2, "Playlist ini dibuka oleh pengguna lain.")
                return
            try:
                values = list(getattr(select, "values", []) or [])
                if not values:
                    values = list(getattr(interaction2, "data", {}).get("values", []) or [])
                playlist = valid[int(values[0])]
                await self._request_guard(interaction2)
                await self._defer(interaction2)
                queued = await self._player.enqueue_tracks(interaction2, playlist["tracks"])
                await self.publish_safely(interaction2.guild, interaction2.channel)
                await interaction2.followup.send(
                    f"💾 **{len(queued)} lagu** daripada playlist **{_short(playlist.get('name'), 60)}** ditambah.",
                    ephemeral=True,
                )
                view.stop()
            except Exception as error:
                await self._respond(interaction2, f"❌ {error}")

        select.callback = choose
        view.add_item(select)
        embed = self._discord.Embed(
            title="Playlist saya",
            description="Pilih playlist untuk menambah lagu mengikut susunan asal.",
            colour=0x5865F2,
        )
        await self._respond(interaction, embed=embed, view=view)

    async def _show_lyrics(self, interaction: Any, track: object) -> None:
        if not isinstance(track, Mapping):
            await self._respond(interaction, "Tiada lagu sedang dimainkan.")
            return
        await self._defer(interaction)
        result = await self._lyrics.lookup(track)
        record = result.get("record")
        if not isinstance(record, Mapping):
            await interaction.followup.send(
                f"🎤 {result.get('reason') or 'Lirik tidak dijumpai.'}",
                ephemeral=True,
            )
            return
        pages = self._lyrics.pages(record)
        if not pages:
            await interaction.followup.send("Lagu ini ditandakan sebagai instrumental.", ephemeral=True)
            return
        embed, view = self._lyrics_payload(interaction, record, pages, 0)
        await interaction.followup.send(embed=embed, view=view, ephemeral=True)

    def _lyrics_payload(
        self,
        owner: Any,
        record: Mapping[str, Any],
        pages: list[str],
        page: int,
    ) -> tuple[Any, Any]:
        page = max(0, min(len(pages) - 1, int(page)))
        embed = self._discord.Embed(
            title=_short(f"🎤 {record.get('title')} — {record.get('artist')}", 250),
            description=pages[page],
            colour=0x5865F2,
        )
        provider = str(record.get("providerName") or "Lyrics")
        embed.set_footer(text=f"{provider} · Halaman {page + 1}/{len(pages)}")
        view = self._lyrics_view(owner, record, pages, page) if len(pages) > 1 else None
        return embed, view

    def _lyrics_view(
        self,
        owner: Any,
        record: Mapping[str, Any],
        pages: list[str],
        page: int,
    ) -> Any:
        view = self._view()
        previous = self._discord.ui.Button(
            label="Sebelumnya", emoji="◀️", style=self._discord.ButtonStyle.secondary,
            custom_id=f"kirin_music:lyrics_prev:{page}", disabled=page <= 0,
        )
        following = self._discord.ui.Button(
            label="Seterusnya", emoji="▶️", style=self._discord.ButtonStyle.secondary,
            custom_id=f"kirin_music:lyrics_next:{page}", disabled=page >= len(pages) - 1,
        )

        async def move(interaction: Any, delta: int) -> None:
            if _id(interaction.user) != _id(owner.user):
                await self._respond(interaction, "Panel lirik ini dibuka oleh pengguna lain.")
                return
            next_page = max(0, min(len(pages) - 1, page + delta))
            embed, next_view = self._lyrics_payload(owner, record, pages, next_page)
            await interaction.response.edit_message(embed=embed, view=next_view)

        previous.callback = lambda interaction: move(interaction, -1)
        following.callback = lambda interaction: move(interaction, 1)
        view.add_item(previous)
        view.add_item(following)
        return view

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
        snapshot = await self._queue.snapshot(guild.id)
        waiting = snapshot.get("queue") if isinstance(snapshot.get("queue"), list) else []
        pages = max(1, (len(waiting) + QUEUE_PAGE_SIZE - 1) // QUEUE_PAGE_SIZE)
        lines = []
        current = snapshot.get("current")
        if isinstance(current, Mapping):
            lines.append(f"▶️ **Sedang:** {_short(current.get('title'), 100)}")
        for index, track in enumerate(waiting[:QUEUE_PAGE_SIZE], 1):
            lines.append(f"**{index}.** {_short(track.get('title'), 100)} · {_duration(track.get('duration'))}")
        if not lines:
            lines.append("Queue kosong.")
        embed = self._discord.Embed(
            title="📜 Kirin Music Queue",
            description="\\n".join(lines),
            colour=0x5865F2,
        )
        embed.set_footer(text=f"{len(waiting)} lagu menunggu · Halaman 1/{pages}")
        member = getattr(context, "author", None) or getattr(context, "user", None)
        owner = type("QueueOwner", (), {"user": member, "guild": guild})()
        view = self._queue_view(owner, snapshot, 0) if pages > 1 else None
        respond = getattr(context, "respond", None)
        if callable(respond):
            kwargs = {"embed": embed, "view": view}
            if getattr(context, "is_app", False):
                kwargs["ephemeral"] = True
            await respond(**kwargs)
            return
        send = getattr(context, "send", None)
        if not callable(send):
            raise RuntimeError("Context Discord tidak menyediakan kaedah menghantar queue.")
        await send(embed=embed, view=view)
