"""Shared Pycord bridge commands for the music queue and voice player."""
from __future__ import annotations

import asyncio
import logging
from collections.abc import Mapping
from typing import Any


def _guild(ctx: Any) -> Any | None:
    return getattr(ctx, "guild", None)


def _member(ctx: Any) -> Any | None:
    return getattr(ctx, "author", None) or getattr(ctx, "user", None) or getattr(ctx, "member", None)


def _id(value: object) -> str:
    raw = getattr(value, "id", value)
    return str(raw).strip() if raw is not None else ""


def _short(value: object, limit: int = 100) -> str:
    text = " ".join(str(value or "").replace(chr(96), "'").split())
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _duration(value: object) -> str:
    try:
        seconds = max(0, int(float(value or 0)))
    except (TypeError, ValueError, OverflowError):
        return "LIVE / tidak diketahui"
    hours, remainder = divmod(seconds, 3600)
    minutes, seconds = divmod(remainder, 60)
    return f"{hours}:{minutes:02d}:{seconds:02d}" if hours else f"{minutes}:{seconds:02d}"


async def _send(ctx: Any, content: str, *, ephemeral: bool = False, view: Any = None) -> None:
    respond = getattr(ctx, "respond", None)
    if callable(respond):
        kwargs: dict[str, Any] = {"ephemeral": bool(ephemeral and getattr(ctx, "is_app", False))}
        if view is not None:
            kwargs["view"] = view
        await respond(content, **kwargs)
        return

    send = getattr(ctx, "send", None)
    if not callable(send):
        raise RuntimeError("Context Discord tidak menyediakan kaedah menghantar mesej.")
    kwargs = {}
    if view is not None:
        kwargs["view"] = view
    await send(content, **kwargs)


async def _defer(ctx: Any) -> None:
    if not getattr(ctx, "is_app", False):
        return
    defer = getattr(ctx, "defer", None)
    if callable(defer):
        await defer(ephemeral=False)


async def _guild_settings(store: Any, guild_id: object) -> Mapping[str, Any]:
    settings = await asyncio.to_thread(store.settings, guild_id)
    return settings if isinstance(settings, Mapping) else {}


async def _request_context(ctx: Any, store: Any) -> tuple[Any, Any, Any, Mapping[str, Any]]:
    guild = _guild(ctx)
    member = _member(ctx)
    if guild is None or member is None:
        raise ValueError("Command muzik hanya boleh digunakan dalam server.")

    voice_state = getattr(member, "voice", None)
    channel = getattr(voice_state, "channel", None)
    if channel is None:
        raise ValueError("Masuk voice channel dahulu.")

    current_voice = getattr(guild, "voice_client", None)
    connected = getattr(current_voice, "is_connected", None)
    is_connected = bool(connected()) if callable(connected) else current_voice is not None
    if is_connected:
        current_channel = getattr(current_voice, "channel", None)
        if _id(current_channel) != _id(channel):
            raise ValueError("Masuk voice channel yang sama dengan bot dahulu.")

    settings = await _guild_settings(store, guild.id)
    request_channel = str(settings.get("requestChannelId") or "").strip()
    channel_id = _id(getattr(ctx, "channel", None))
    if request_channel and channel_id != request_channel:
        raise ValueError(f"Permintaan lagu hanya dibenarkan dalam #{request_channel}.")
    return guild, member, channel, settings


async def _control_context(ctx: Any, store: Any) -> tuple[Any, Any, Mapping[str, Any]]:
    guild = _guild(ctx)
    member = _member(ctx)
    if guild is None or member is None:
        raise ValueError("Command muzik hanya boleh digunakan dalam server.")

    member_voice = getattr(getattr(member, "voice", None), "channel", None)
    voice = getattr(guild, "voice_client", None)
    connected = getattr(voice, "is_connected", None)
    is_connected = bool(connected()) if callable(connected) else voice is not None
    bot_channel = getattr(voice, "channel", None) if is_connected else None
    if member_voice is None or bot_channel is None:
        raise ValueError("Masuk voice channel yang sama dengan bot dahulu.")
    if _id(member_voice) != _id(bot_channel):
        raise ValueError("Kau mesti berada dalam voice channel yang sama dengan bot.")

    settings = await _guild_settings(store, guild.id)
    if settings.get("djMode") is True:
        dj_role_id = str(settings.get("djRoleId") or "").strip()
        roles = getattr(member, "roles", ()) or ()
        has_dj_role = bool(dj_role_id and any(_id(role) == dj_role_id for role in roles))
        permissions = getattr(member, "guild_permissions", None)
        elevated = bool(
            getattr(permissions, "manage_guild", False)
            or getattr(permissions, "manage_channels", False)
            or getattr(permissions, "manage_messages", False)
        )
        if not has_dj_role and not elevated:
            raise PermissionError("DJ Mode aktif. Command kawalan hanya untuk DJ atau moderator.")
    return guild, member, settings


async def _refresh_presence(presence: Any, *, request: str | None = None) -> None:
    if request:
        await presence.notify_chat_activity("music_request", request)
    await presence.refresh()


def register_music_commands(
    bot: Any,
    bridge: Any,
    player: Any,
    queue: Any,
    store: Any,
    presence: Any,
    logger: logging.Logger,
    *,
    discord_module: Any = None,
    panel_manager: Any = None,
) -> None:
    """Register slash/prefix music commands with requester-bound search choices."""

    async def report_error(ctx: Any, error: Exception) -> None:
        logger.info("[Music] Command ditolak/gagal: %s", error)
        await _send(ctx, f"❌ {error}", ephemeral=True)

    async def refresh_panel(guild_id: object) -> None:
        if panel_manager is not None:
            await panel_manager.refresh(guild_id)

    @bot.bridge_command(name="join", description="Sambungkan bot ke voice channel kau")
    async def music_join(ctx: Any) -> None:
        try:
            guild, _member, channel, _settings = await _request_context(ctx, store)
            await player.connect(guild, channel)
            await _refresh_presence(presence)
        except (ValueError, PermissionError, RuntimeError, OSError) as error:
            await report_error(ctx, error)
            return
        await _send(ctx, f"🔊 Bot sudah masuk {getattr(channel, 'mention', 'voice channel')}.")

    @bot.bridge_command(name="play", description="Mainkan lagu, pautan atau YouTube playlist")
    @bridge.bridge_option(
        "query", str,
        description="Nama lagu, URL lagu atau YouTube playlist",
        min_length=1,
        max_length=512,
    )
    async def music_play(ctx: Any, query: str) -> None:
        try:
            await _request_context(ctx, store)
            await _defer(ctx)
            result = await player.request(ctx, query)
            if result.get("kind") == "select":
                tracks = result.get("tracks") or []
                if discord_module is None or not tracks:
                    raise RuntimeError("Carian memerlukan komponen pilihan lagu Discord.")
                options = []
                for index, track in enumerate(tracks[:25]):
                    title = _short(track.get("title") or "Tidak diketahui", 95)
                    author = _short(track.get("author") or "Unknown", 90)
                    description = _short(f"{author} • {_duration(track.get('duration'))}", 100)
                    options.append(discord_module.SelectOption(
                        label=title, value=str(index), description=description
                    ))
                view = discord_module.ui.View(timeout=90)
                select = discord_module.ui.Select(
                    placeholder="Pilih lagu untuk dimasukkan ke queue…",
                    min_values=1,
                    max_values=1,
                    options=options,
                )
                requester_id = _id(_member(ctx))

                async def choose_track(interaction: Any) -> None:
                    if _id(getattr(interaction, "user", None)) != requester_id:
                        await interaction.response.send_message(
                            "❌ Pilihan ini hanya untuk orang yang membuat carian.",
                            ephemeral=True,
                        )
                        return
                    try:
                        await interaction.response.defer(ephemeral=True)
                        index = int(select.values[0])
                        selected = tracks[index]
                        await _request_context(interaction, store)
                        queued = await player.enqueue_tracks(interaction, [selected])
                        if panel_manager is not None:
                            await panel_manager.publish_safely(interaction.guild, interaction.channel)
                        await _refresh_presence(presence, request=query)
                        title = _short(queued[0].get("title") or "Lagu", 150)
                        await interaction.followup.send(
                            f"✅ Ditambah ke queue: **{title}**.",
                            ephemeral=True,
                        )
                        view.stop()
                    except Exception as error:
                        await interaction.followup.send(f"❌ {error}", ephemeral=True)
                        view.stop()

                select.callback = choose_track
                view.add_item(select)
                await _send(ctx, "Pilih satu hasil carian:", view=view)
                return

            track = result.get("track") or {}
            playlist = result.get("playlist")
            title = _short(track.get("title") or "Lagu", 150)
            if isinstance(playlist, Mapping):
                count = int(playlist.get("count") or 0)
                message = f"✅ **{count} lagu** daripada playlist ditambah. Bermula dengan **{title}**."
            else:
                message = f"✅ Ditambah ke queue: **{title}**."
            if panel_manager is not None:
                await panel_manager.publish_safely(_guild(ctx), getattr(ctx, "channel", None))
            await _refresh_presence(presence, request=query)
            await _send(ctx, message)
        except Exception as error:
            await report_error(ctx, error)

    @bot.bridge_command(name="queue", description="Lihat lagu semasa dan senarai queue")
    async def music_queue(ctx: Any) -> None:
        guild = _guild(ctx)
        if guild is None:
            await report_error(ctx, ValueError("Queue hanya tersedia dalam server."))
            return
        try:
            if panel_manager is not None:
                await panel_manager.send_queue(ctx)
                return
            snapshot = await queue.snapshot(guild.id)
        except Exception as error:
            await report_error(ctx, error)
            return
        current = snapshot.get("current")
        lines = ["**🎵 Kirin Music Queue**"]
        if current:
            lines.append(f"▶️ **Sedang dimainkan:** {_short(current.get('title'), 150)}")
        else:
            lines.append("⏹️ Tiada lagu sedang dimainkan.")
        waiting = snapshot.get("queue") or []
        if waiting:
            lines.append("\n**Seterusnya:**")
            for index, track in enumerate(waiting[:12], 1):
                lines.append(f"{index:02d}. {_short(track.get('title'), 110)} · {_duration(track.get('duration'))}")
            if len(waiting) > 12:
                lines.append(f"… dan {len(waiting) - 12} lagu lagi.")
        else:
            lines.append("Queue seterusnya kosong.")
        lines.append(
            f"\nVolume **{snapshot.get('volume', 70)}%** · "
            f"Loop **{'ON' if snapshot.get('loop') else 'OFF'}** · "
            f"{len(waiting)}/{snapshot.get('queueLimit', 100)} lagu menunggu"
        )
        await _send(ctx, "\n".join(lines))

    @bot.bridge_command(name="nowplaying", description="Lihat lagu yang sedang dimainkan")
    async def music_nowplaying(ctx: Any) -> None:
        guild = _guild(ctx)
        if guild is None:
            await report_error(ctx, ValueError("Player hanya tersedia dalam server."))
            return
        try:
            snapshot = await queue.snapshot(guild.id)
        except Exception as error:
            await report_error(ctx, error)
            return
        track = snapshot.get("current")
        if not track:
            await _send(ctx, "⏹️ Tiada lagu sedang dimainkan.")
            return
        if panel_manager is not None:
            try:
                await panel_manager.publish_safely(guild, getattr(ctx, "channel", None))
            except Exception as error:
                logger.warning("[Music] Panel player gagal dihantar: %s", error)
        state = str(snapshot.get("state") or "idle").title()
        title = _short(track.get("title"), 180)
        url = str(track.get("url") or "").strip()
        suffix = f"\n{url}" if url.startswith(("https://", "http://")) else ""
        await _send(
            ctx,
            f"🎵 **{title}**\n{_short(track.get('author') or 'Unknown', 100)}"
            f" · {_duration(track.get('duration'))}\nStatus: **{state}**"
            f" · Volume **{snapshot.get('volume', 70)}%**{suffix}",
        )

    @bot.bridge_command(name="pause", description="Jeda lagu semasa")
    async def music_pause(ctx: Any) -> None:
        try:
            guild, _member, _settings = await _control_context(ctx, store)
            changed = await player.pause(guild)
            if not changed:
                raise ValueError("Tiada lagu yang sedang dimainkan untuk dijeda.")
            await _refresh_presence(presence)
        except Exception as error:
            await report_error(ctx, error)
            return
        await _send(ctx, "⏸️ Lagu dijeda.")

    @bot.bridge_command(name="resume", description="Sambung lagu yang dijeda")
    async def music_resume(ctx: Any) -> None:
        try:
            guild, _member, _settings = await _control_context(ctx, store)
            changed = await player.resume(guild)
            if not changed:
                raise ValueError("Tiada lagu yang sedang dijeda.")
            await _refresh_presence(presence)
        except Exception as error:
            await report_error(ctx, error)
            return
        await _send(ctx, "▶️ Sambungan lagu diteruskan.")

    @bot.bridge_command(name="skip", description="Langkau lagu semasa")
    async def music_skip(ctx: Any) -> None:
        try:
            guild, _member, _settings = await _control_context(ctx, store)
            changed = await player.skip(guild)
            if not changed:
                raise ValueError("Tiada lagu untuk dilangkau.")
            await _refresh_presence(presence)
        except Exception as error:
            await report_error(ctx, error)
            return
        await _send(ctx, "⏭️ Lagu dilangkau.")

    @bot.bridge_command(name="stop", description="Hentikan muzik dan putuskan voice")
    async def music_stop(ctx: Any) -> None:
        try:
            guild, _member, _settings = await _control_context(ctx, store)
            changed = await player.stop(guild, disconnect=True)
            if not changed:
                raise ValueError("Tiada sesi muzik aktif.")
            await _refresh_presence(presence)
        except Exception as error:
            await report_error(ctx, error)
            return
        await _send(ctx, "⏹️ Muzik dihentikan dan bot keluar dari voice channel.")

    @bot.bridge_command(name="volume", description="Tetapkan volume muzik (10–150%)")
    @bridge.bridge_option("value", int, description="Volume 10–150%", min_value=10, max_value=150)
    async def music_volume(ctx: Any, value: int) -> None:
        try:
            guild, _member, _settings = await _control_context(ctx, store)
            volume = await player.set_volume(guild, value)
            await _refresh_presence(presence)
        except Exception as error:
            await report_error(ctx, error)
            return
        await _send(ctx, f"🔊 Volume ditetapkan kepada **{volume}%**.")

    @bot.bridge_command(name="loop", description="Hidup atau matikan loop lagu semasa")
    @bridge.bridge_option("state", str, description="Keadaan loop", choices=["on", "off"])
    async def music_loop(ctx: Any, state: str) -> None:
        try:
            guild, _member, _settings = await _control_context(ctx, store)
            enabled = state == "on"
            await queue.set_loop(guild.id, enabled)
            await _refresh_presence(presence)
            await refresh_panel(guild.id)
        except Exception as error:
            await report_error(ctx, error)
            return
        await _send(ctx, f"🔁 Loop {'ON' if enabled else 'OFF'}.")

    @bot.bridge_command(name="autoplay", description="Hidup atau matikan carian lagu seterusnya secara automatik")
    async def music_autoplay(ctx: Any) -> None:
        try:
            guild, _member, _settings = await _control_context(ctx, store)
            snapshot = await queue.snapshot(guild.id)
            enabled = not bool(snapshot.get("autoplay", False))
            enabled = await queue.set_autoplay(guild.id, enabled)
            await _refresh_presence(presence)
            await refresh_panel(guild.id)
        except Exception as error:
            await report_error(ctx, error)
            return
        message = (
            "AutoPlay diaktifkan. Lagu seterusnya dicari apabila queue kosong."
            if enabled else "AutoPlay dimatikan."
        )
        await _send(ctx, message)

    @bot.bridge_command(name="shuffle", description="Susun semula lagu yang menunggu")
    async def music_shuffle(ctx: Any) -> None:
        try:
            guild, _member, _settings = await _control_context(ctx, store)
            count = await queue.shuffle(guild.id)
            await _refresh_presence(presence)
            await refresh_panel(guild.id)
        except Exception as error:
            await report_error(ctx, error)
            return
        await _send(ctx, f"🔀 Queue disusun semula ({count} lagu menunggu).")

    @bot.bridge_command(name="clear", description="Kosongkan lagu yang menunggu")
    async def music_clear(ctx: Any) -> None:
        try:
            guild, _member, _settings = await _control_context(ctx, store)
            count = await queue.clear_queue(guild.id)
            await _refresh_presence(presence)
            await refresh_panel(guild.id)
        except Exception as error:
            await report_error(ctx, error)
            return
        await _send(ctx, f"🗑️ {count} lagu menunggu dibuang. Lagu semasa tidak dihentikan.")

    @bot.bridge_command(name="remove", description="Buang lagu daripada queue menggunakan nombor kedudukan")
    @bridge.bridge_option("position", int, description="Nombor lagu dalam queue", min_value=1, max_value=100)
    async def music_remove(ctx: Any, position: int) -> None:
        try:
            guild, _member, _settings = await _control_context(ctx, store)
            snapshot = await queue.snapshot(guild.id)
            waiting = snapshot.get("queue") or []
            index = position - 1
            if index < 0 or index >= len(waiting):
                raise ValueError("Nombor kedudukan tiada dalam queue.")
            removed = await queue.remove_queued(guild.id, waiting[index].get("requestId"))
            if not removed:
                raise RuntimeError("Lagu berubah semasa operasi. Semak queue dan cuba lagi.")
            await _refresh_presence(presence)
            await refresh_panel(guild.id)
        except Exception as error:
            await report_error(ctx, error)
            return
        await _send(ctx, f"✅ Dibuang daripada queue: **{_short(removed.get('title'), 150)}**.")

    logger.info(
        "Registered Python music commands: join, play, queue, nowplaying, pause, resume, "
        "skip, stop, volume, loop, autoplay, shuffle, clear, remove."
    )
