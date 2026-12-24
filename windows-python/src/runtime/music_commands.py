"""Shared Pycord bridge commands for the music queue and voice player."""
from __future__ import annotations

import asyncio
import logging
import math
from collections.abc import Mapping
from typing import Any
from urllib.parse import urlsplit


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


def _count(value: object) -> int:
    try:
        number = float(value)
        return max(0, int(number)) if math.isfinite(number) else 0
    except (TypeError, ValueError, OverflowError):
        return 0


def _duration(value: object) -> str:
    try:
        seconds = max(0, int(float(value or 0)))
    except (TypeError, ValueError, OverflowError):
        return "LIVE / tidak diketahui"
    hours, remainder = divmod(seconds, 3600)
    minutes, seconds = divmod(remainder, 60)
    return f"{hours}:{minutes:02d}:{seconds:02d}" if hours else f"{minutes}:{seconds:02d}"


def _receipt_safe_url(value: object) -> str | None:
    raw = str(value or "").strip()
    if not raw or len(raw) > 2048:
        return None
    try:
        parsed = urlsplit(raw)
    except ValueError:
        return None
    if parsed.scheme.lower() not in {"http", "https"} or not parsed.hostname:
        return None
    return raw.replace("(", "%28").replace(")", "%29")


def _receipt_markdown(discord: Any, value: object, limit: int = 120) -> str:
    raw = _short(value, limit)
    escape = getattr(getattr(discord, "utils", None), "escape_markdown", None)
    if callable(escape):
        try:
            return escape(raw, as_needed=False, ignore_links=True)
        except TypeError:
            return escape(raw)
    for character in ("\\", "*", "_", "~", "|", ">", "[", "]", "(", ")"):
        raw = raw.replace(character, "\\" + character)
    return raw


def _music_receipt_view(
    discord: Any,
    track: Mapping[str, Any],
    *,
    status: str = "queued",
    position: int = 0,
    playlist: Mapping[str, Any] | None = None,
    controls: list[Any] | None = None,
    color: int = 0x5865F2,
) -> Any:
    """Build the Node.js Components V2 queue/request receipt in a Pycord DesignerView."""
    ui = getattr(discord, "ui", None)
    designer_view = getattr(ui, "DesignerView", None)
    container_type = getattr(ui, "Container", None)
    if not callable(designer_view) or not callable(container_type):
        raise RuntimeError("Pycord Components V2 tidak tersedia untuk kad muzik.")

    playlist_data = playlist if isinstance(playlist, Mapping) else None
    is_playlist = playlist_data is not None
    cancelled = status == "cancelled"
    playing = status == "playing" and not is_playlist
    source_title = (
        playlist_data.get("title") if is_playlist
        else track.get("title")
    ) or "Tidak diketahui"
    source_url = _receipt_safe_url(
        (playlist_data.get("url") if is_playlist else track.get("url"))
        or track.get("url")
    )
    cover_url = _receipt_safe_url(
        (playlist_data.get("thumbnail") if is_playlist else track.get("thumbnail"))
        or track.get("thumbnail")
    )
    title = _receipt_markdown(discord, source_title, 120)
    linked_title = f"[{title}]({source_url})" if source_url else f"**{title}**"
    author = _receipt_markdown(discord, track.get("author") or "Tidak diketahui", 100)
    requester_id = str(track.get("requester") or "").strip()
    requester = (
        f"<@{requester_id}>"
        if requester_id.isdigit() and 17 <= len(requester_id) <= 20
        else "Tidak diketahui"
    )
    count = _count(playlist_data.get("count")) if is_playlist else 0
    source = _receipt_markdown(discord, track.get("source") or "Music", 40)
    duration = _duration(track.get("duration"))
    accent = max(0, min(0xFFFFFF, int(color)))

    view = designer_view(timeout=600 if controls else 180)
    container = container_type(colour=accent)

    def add_text(value: str) -> None:
        container.add_text(value)

    def add_track_section(value: str) -> None:
        text_display = ui.TextDisplay(value)
        if cover_url:
            container.add_item(ui.Section(
                text_display,
                accessory=ui.Thumbnail(
                    cover_url,
                    description=f"Cover {str(source_title)[:100]}",
                ),
            ))
        else:
            container.add_item(text_display)

    if playing:
        add_text("-# 🎵 KIRIN MUSIC\n-# NOW PLAYING • 🟢 PLAYING")
        current_url = _receipt_safe_url(track.get("url"))
        original_link = f"\n[↗ Buka lagu asal]({current_url})" if current_url else ""
        add_track_section(
            f"### {linked_title}\n{author}\n-# 🕒 {duration} • {source}{original_link}"
        )
        container.add_separator()
        add_text(f"-# REQUESTED BY\n**{requester}**")
        container.add_separator()
        add_text("-# KIRIN MUSIC PLAYER • ▶️ Sedang Dimainkan")
    else:
        add_text("-# 🎵 KIRIN MUSIC • REQUEST")
        heading = (
            "📃 Playlist Added to Queue"
            if is_playlist
            else "❌ Request Dibatalkan"
            if cancelled
            else "✅ Added to Queue"
        )
        add_text(f"## {heading}")
        if is_playlist:
            artist = f"{count} lagu dalam playlist"
            metadata = (
                "-# Bermula dengan: "
                + _receipt_markdown(discord, track.get("title") or "Tidak diketahui", 100)
            )
        else:
            artist = author
            metadata = f"-# {duration} • {source}"
        add_track_section(f"### {linked_title}\n{artist}\n{metadata}")
        container.add_separator()
        if is_playlist:
            add_text(
                f"**{count} lagu** telah dimasukkan mengikut susunan asal playlist."
            )
        else:
            if cancelled:
                position_text = "Dibatalkan"
            elif isinstance(position, int) and not isinstance(position, bool) and position > 0:
                position_text = f"#{position:02d}"
            else:
                position_text = "Dalam queue"
            add_text(f"-# QUEUE POSITION\n**{position_text}**\n-# REQUESTED BY\n{requester}")

    if controls and not is_playlist:
        container.add_item(ui.ActionRow(*controls))
    view.add_item(container)
    return view


def _music_receipt_position(snapshot: Mapping[str, Any], track: Mapping[str, Any]) -> tuple[str, int]:
    current = snapshot.get("current")
    def identity(item: Mapping[str, Any]) -> tuple[str, str, str]:
        return (
            str(item.get("requestId") or ""),
            str(item.get("url") or ""),
            str(item.get("title") or ""),
        )

    target = identity(track)
    if isinstance(current, Mapping) and identity(current) == target:
        return "playing", 0
    waiting = snapshot.get("queue") if isinstance(snapshot.get("queue"), list) else []
    for index, queued in enumerate(waiting, 1):
        if isinstance(queued, Mapping) and identity(queued) == target:
            return "queued", index
    return "queued", 0




async def _send(
    ctx: Any,
    content: str | None = None,
    *,
    ephemeral: bool = False,
    view: Any = None,
    embed: Any = None,
) -> None:
    respond = getattr(ctx, "respond", None)
    if callable(respond):
        kwargs: dict[str, Any] = {"ephemeral": bool(ephemeral and getattr(ctx, "is_app", False))}
        if view is not None:
            kwargs["view"] = view
        if embed is not None:
            kwargs["embed"] = embed
        if content is None:
            await respond(**kwargs)
        else:
            await respond(content, **kwargs)
        return

    send = getattr(ctx, "send", None)
    if not callable(send):
        raise RuntimeError("Context Discord tidak menyediakan kaedah menghantar mesej.")
    kwargs = {}
    if view is not None:
        kwargs["view"] = view
    if embed is not None:
        kwargs["embed"] = embed
    if content is None:
        await send(**kwargs)
    else:
        await send(content, **kwargs)


async def _defer(ctx: Any, *, ephemeral: bool = False) -> None:
    if not getattr(ctx, "is_app", False):
        return
    defer = getattr(ctx, "defer", None)
    if callable(defer):
        await defer(ephemeral=ephemeral)


async def _guild_settings(store: Any, guild_id: object) -> Mapping[str, Any]:
    settings = await asyncio.to_thread(store.settings, guild_id)
    return settings if isinstance(settings, Mapping) else {}


def _voice_context(ctx: Any) -> tuple[Any, Any, Any]:
    """Resolve the caller's voice channel without applying text request-channel policy."""
    guild = _guild(ctx)
    member = _member(ctx)
    if guild is None or member is None:
        raise ValueError("Command muzik hanya boleh digunakan dalam server.")
    channel = getattr(getattr(member, "voice", None), "channel", None)
    if channel is None:
        raise ValueError("Masuk voice channel dahulu.")
    return guild, member, channel


async def _request_context(ctx: Any, store: Any) -> tuple[Any, Any, Any, Mapping[str, Any]]:
    guild, member, channel = _voice_context(ctx)
    settings = await _guild_settings(store, guild.id)
    request_channel = str(settings.get("requestChannelId") or "").strip()
    channel_id = _id(getattr(ctx, "channel", None))
    if request_channel and channel_id != request_channel:
        raise ValueError(f"Permintaan lagu hanya dibenarkan dalam #{request_channel}.")
    # Node.js join(context) moves an existing bot connection to the caller's voice channel.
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
            or getattr(permissions, "manage_messages", False)
        )
        if not has_dj_role and not elevated:
            raise PermissionError("DJ Mode aktif. Command kawalan hanya untuk DJ atau moderator.")
    return guild, member, settings


async def _settings_control(
    ctx: Any, store: Any
) -> tuple[Any, Any, Mapping[str, Any]]:
    """Validate DJ settings access using the same privileged roles as Node.js."""
    guild = _guild(ctx)
    member = _member(ctx)
    if guild is None or member is None:
        raise ValueError("Tetapan muzik hanya boleh digunakan dalam server.")
    settings = await _guild_settings(store, guild.id)
    if settings.get("djMode") is True:
        role_id = str(settings.get("djRoleId") or "").strip()
        roles = getattr(member, "roles", ()) or ()
        has_dj_role = bool(role_id and any(_id(role) == role_id for role in roles))
        permissions = getattr(member, "guild_permissions", None)
        elevated = bool(
            getattr(permissions, "manage_guild", False)
            or getattr(permissions, "manage_messages", False)
        )
        if not has_dj_role and not elevated:
            raise PermissionError("DJ Mode aktif. Hanya DJ atau moderator boleh ubah tetapan audio.")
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


    def _manage_guild(member: Any) -> bool:
        permissions = getattr(member, "guild_permissions", None)
        return bool(getattr(permissions, "manage_guild", False))

    async def _save_settings(ctx: Any, patch: Mapping[str, Any]) -> Mapping[str, Any]:
        guild = _guild(ctx)
        if guild is None:
            raise ValueError("Tetapan muzik hanya boleh digunakan dalam server.")
        update = getattr(store, "update_settings", None)
        if not callable(update):
            raise RuntimeError("MusicStore tidak menyokong penyimpanan tetapan.")
        saved = await asyncio.to_thread(update, guild.id, dict(patch))
        changed = getattr(player, "on_settings_changed", None)
        if callable(changed):
            await changed(guild)
        await refresh_panel(guild.id)
        return saved if isinstance(saved, Mapping) else {}

    async def _require_manage_guild(ctx: Any) -> Any:
        guild = _guild(ctx)
        member = _member(ctx)
        if guild is None or member is None:
            raise ValueError("Command ini hanya boleh digunakan dalam server.")
        if not _manage_guild(member):
            raise PermissionError("Command ini memerlukan permission Manage Server.")
        return guild

    async def _require_audio_control(ctx: Any) -> tuple[Any, Any, Mapping[str, Any]]:
        return await _settings_control(ctx, store)

    def _equalizer_preset(name: str) -> dict[str, int]:
        presets = {
            "flat": {"bass": 0, "mid": 0, "treble": 0},
            "bass": {"bass": 6, "mid": 0, "treble": -1},
            "vocal": {"bass": -2, "mid": 5, "treble": 1},
            "bright": {"bass": -1, "mid": 1, "treble": 5},
            "vshape": {"bass": 5, "mid": -2, "treble": 5},
        }
        if name not in presets:
            raise ValueError("Preset equalizer tidak dikenali.")
        return dict(presets[name])

    def _eq_value(value: object, band: str) -> int:
        if isinstance(value, bool):
            raise ValueError(f"Equalizer {band} mesti antara -12 hingga +12 dB.")
        try:
            number = float(value)
        except (TypeError, ValueError, OverflowError) as error:
            raise ValueError(f"Equalizer {band} mesti nombor antara -12 hingga +12 dB.") from error
        if not math.isfinite(number):
            raise ValueError(f"Equalizer {band} mesti nombor terhingga.")
        # Match JavaScript Math.round(), including negative half values.
        return max(-12, min(12, math.floor(number + 0.5)))

    def _request_controls_view(
        guild_id: object,
        track: Mapping[str, Any],
        *,
        status: str = "queued",
        position: int = 0,
        playlist: Mapping[str, Any] | None = None,
    ) -> Any:
        if discord_module is None:
            return None
        ui = getattr(discord_module, "ui", None)
        button_type = getattr(ui, "Button", None)
        if not callable(button_type):
            return None

        request_id = str(track.get("requestId") or "").strip()
        requester_id = str(track.get("requester") or "").strip()
        cancelled = status == "cancelled"
        controls: list[Any] = []
        view_holder: dict[str, Any] = {}
        if not playlist and request_id and requester_id:
            styles = discord_module.ButtonStyle

            cancel_button = button_type(
                label="Dibatalkan" if cancelled else "Batal",
                emoji="🚫",
                style=styles.secondary,
                disabled=cancelled,
            )
            delete_button = button_type(
                label="Padam",
                emoji="🗑️",
                style=styles.danger,
            )

            async def _authorized(interaction: Any) -> bool:
                user_id = _id(getattr(interaction, "user", None))
                permissions = getattr(
                    getattr(interaction, "user", None),
                    "guild_permissions",
                    None,
                )
                moderator = bool(getattr(permissions, "manage_messages", False))
                if user_id == requester_id or moderator:
                    return True
                await interaction.response.send_message(
                    "❌ Hanya pembuat request atau moderator (Manage Messages) boleh guna butang ini.",
                    ephemeral=True,
                )
                return False

            async def _cancel(interaction: Any) -> None:
                if not await _authorized(interaction):
                    return
                try:
                    await interaction.response.defer(ephemeral=True)
                    result = await player.cancel_request(interaction.guild, request_id)
                    if result is None:
                        await interaction.followup.send(
                            "ℹ️ Request ini sudah tiada dalam queue atau sudah selesai.",
                            ephemeral=True,
                        )
                        return
                    cancelled_track = result.get("track")
                    if not isinstance(cancelled_track, Mapping):
                        cancelled_track = track
                    updated_view = _request_controls_view(
                        guild_id,
                        cancelled_track,
                        status="cancelled",
                        position=0,
                    )
                    edit_kwargs: dict[str, Any] = {
                        "content": None,
                        "embeds": [],
                        "view": updated_view,
                    }
                    allowed_mentions = getattr(
                        getattr(discord_module, "AllowedMentions", None),
                        "none",
                        None,
                    )
                    if callable(allowed_mentions):
                        edit_kwargs["allowed_mentions"] = allowed_mentions()
                    await interaction.message.edit(**edit_kwargs)
                    current_view = view_holder.get("view")
                    if current_view is not None:
                        current_view.stop()
                    await _refresh_presence(presence)
                    await refresh_panel(guild_id)
                except Exception as error:
                    await interaction.followup.send(f"❌ {error}", ephemeral=True)

            async def _delete(interaction: Any) -> None:
                if not await _authorized(interaction):
                    return
                try:
                    await interaction.response.defer(ephemeral=True)
                    await interaction.message.delete()
                    current_view = view_holder.get("view")
                    if current_view is not None:
                        current_view.stop()
                except Exception as error:
                    await interaction.followup.send(f"❌ {error}", ephemeral=True)

            cancel_button.callback = _cancel
            delete_button.callback = _delete
            controls.extend((cancel_button, delete_button))

        settings = {}
        try:
            settings = store.settings(str(guild_id))
        except Exception:
            logger.debug("[Music] Player skin tidak tersedia untuk receipt guild %s.", guild_id)
        try:
            from core.music_colors import resolve_queue_color
            track_key = str(track.get("requestId") or track.get("url") or "")
            accent_index = sum(ord(character) for character in track_key) % 14 if track_key else 0
            color = resolve_queue_color(settings, accent_index, cancelled=cancelled)
        except Exception:
            color = 0xED4245 if cancelled else 0x5865F2

        view = _music_receipt_view(
            discord_module,
            track,
            status=status,
            position=position,
            playlist=playlist,
            controls=controls,
            color=color,
        )
        view_holder["view"] = view
        return view

    @bot.bridge_command(name="join", description="Sambungkan bot ke voice channel kau")
    async def music_join(ctx: Any) -> None:
        try:
            guild, _member, channel = _voice_context(ctx)
            # Voice gateway handshakes can exceed Discord's initial interaction deadline.
            await _defer(ctx)
            await player.connect(guild, channel, text_channel_id=getattr(getattr(ctx, "channel", None), "id", None))
            schedule_idle = getattr(player, "on_settings_changed", None)
            if callable(schedule_idle):
                await schedule_idle(guild)
            await _refresh_presence(presence)
        except (ValueError, PermissionError, RuntimeError, OSError) as error:
            await report_error(ctx, error)
            return
        await _send(ctx, f"🔊 Bot sudah masuk {getattr(channel, 'mention', 'voice channel')}.")

    async def _handle_play_request(ctx: Any, query: str, *, direct_only: bool = False) -> None:
        try:
            await _request_context(ctx, store)
            await _defer(ctx)
            result = await player.request(ctx, query)
            if result.get("kind") == "select":
                if direct_only:
                    raise ValueError("Carian ini mempunyai beberapa pilihan. Gunakan play atau ps untuk memilih lagu.")
                tracks = result.get("tracks") or []
                if discord_module is None or not tracks:
                    raise RuntimeError("Carian memerlukan komponen pilihan lagu Discord.")
                options = []
                for index, track in enumerate(tracks[:25]):
                    title = _short(track.get("title") or "Tidak diketahui", 95)
                    author = _short(track.get("author") or "Unknown", 90)
                    description = _short(f"{author} • {_duration(track.get('duration'))}", 100)
                    options.append(discord_module.SelectOption(
                        label=title,
                        value=str(index),
                        description=description,
                    ))

                ui = discord_module.ui
                view = ui.DesignerView(timeout=300)
                container = ui.Container(colour=0x5865F2)
                container.add_text(
                    "-# 🎵 KIRIN MUSIC • SEARCH\n"
                    "## 🔎 Music Search • Pilih Lagu\n"
                    "Pilih satu hasil carian untuk dimasukkan ke queue."
                )
                container.add_separator()
                select = ui.Select(
                    placeholder="Pilih lagu yang betul",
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
                        selected_index = int((getattr(select, "values", None) or [])[0])
                        if not 0 <= selected_index < len(tracks):
                            raise ValueError("Pilihan lagu tidak sah.")
                        selected = tracks[selected_index]
                        await interaction.response.defer()
                        await _request_context(interaction, store)
                        queued = await player.enqueue_tracks(interaction, [selected])
                        selected_track = queued[0]
                        if panel_manager is not None:
                            await panel_manager.publish_safely(interaction.guild, interaction.channel)
                        await _refresh_presence(presence, request=query)
                        snapshot = await queue.snapshot(interaction.guild.id)
                        status, position = _music_receipt_position(snapshot, selected_track)
                        receipt = _request_controls_view(
                            interaction.guild.id,
                            selected_track,
                            status=status,
                            position=position,
                        )
                        edit_kwargs: dict[str, Any] = {
                            "content": None,
                            "embeds": [],
                            "view": receipt,
                        }
                        allowed_mentions = getattr(
                            getattr(discord_module, "AllowedMentions", None),
                            "none",
                            None,
                        )
                        if callable(allowed_mentions):
                            edit_kwargs["allowed_mentions"] = allowed_mentions()
                        message = getattr(interaction, "message", None)
                        if callable(getattr(message, "edit", None)):
                            await message.edit(**edit_kwargs)
                        else:
                            await interaction.followup.send(
                                view=receipt,
                                ephemeral=True,
                                allowed_mentions=(
                                    allowed_mentions() if callable(allowed_mentions) else None
                                ),
                            )
                        if panel_manager is not None:
                            await panel_manager.refresh(interaction.guild.id)
                        view.stop()
                    except Exception as error:
                        try:
                            await interaction.followup.send(f"❌ {error}", ephemeral=True)
                        except Exception:
                            logger.exception("[Music] Search selection response gagal.")
                        view.stop()

                select.callback = choose_track
                container.add_item(ui.ActionRow(select))
                view.add_item(container)
                await _send(ctx, None, view=view)
                return

            track = result.get("track") or {}
            if not isinstance(track, Mapping):
                raise RuntimeError("Metadata lagu tidak sah.")
            playlist = result.get("playlist")
            if playlist is not None and not isinstance(playlist, Mapping):
                raise RuntimeError("Metadata playlist tidak sah.")

            if panel_manager is not None:
                await panel_manager.publish_safely(_guild(ctx), getattr(ctx, "channel", None))
            await _refresh_presence(presence, request=query)
            snapshot = await queue.snapshot(_guild(ctx).id)
            status, position = _music_receipt_position(snapshot, track)
            receipt = _request_controls_view(
                _guild(ctx).id,
                track,
                status=status,
                position=position,
                playlist=playlist,
            )
            await _send(ctx, None, view=receipt)
        except Exception as error:
            await report_error(ctx, error)

    @bot.bridge_command(name="play", description="Mainkan lagu, pautan atau YouTube playlist")
    @bridge.bridge_option(
        "query", str,
        description="Nama lagu, URL lagu atau YouTube playlist",
        min_length=1,
        max_length=512,
    )
    async def music_play(ctx: Any, query: str) -> None:
        await _handle_play_request(ctx, query)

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

    @bot.bridge_command(name="skip", description="Langkau lagu atau hantar Vote Skip")
    async def music_skip(ctx: Any) -> None:
        try:
            guild = _guild(ctx)
            member = _member(ctx)
            if guild is None or member is None:
                raise ValueError("Command muzik hanya boleh digunakan dalam server.")
            settings = await _guild_settings(store, guild.id)
            if settings.get("voteSkip") is True:
                vote = await player.vote_skip(guild, member)
                if not vote.get("enabled"):
                    raise ValueError("Vote Skip belum diaktifkan oleh admin.")
                if vote.get("bypassed"):
                    message = "⏭️ DJ/moderator melangkau lagu."
                elif vote.get("skipped"):
                    message = f"✅ Vote cukup ({vote['votes']}/{vote['needed']}). Lagu dilangkau."
                else:
                    message = f"🗳️ Vote Skip diterima ({vote['votes']}/{vote['needed']})."
            else:
                guild, _member, _settings = await _control_context(ctx, store)
                changed = await player.skip(guild)
                if not changed:
                    raise ValueError("Tiada lagu untuk dilangkau.")
                message = "⏭️ Lagu dilangkau."
            await _refresh_presence(presence)
            await refresh_panel(guild.id)
        except Exception as error:
            await report_error(ctx, error)
            return
        await _send(ctx, message)

    @bot.bridge_command(name="stop", description="Hentikan muzik dan putuskan voice")
    async def music_stop(ctx: Any) -> None:
        try:
            guild, _member, settings = await _control_context(ctx, store)
            disconnect = settings.get("twentyFourSeven") is not True
            changed = await player.stop(guild, disconnect=disconnect)
            if not changed:
                raise ValueError("Tiada sesi muzik aktif.")
            await _refresh_presence(presence)
        except Exception as error:
            await report_error(ctx, error)
            return
        await _send(
            ctx,
            "⏹️ Muzik dihentikan dan bot keluar dari voice channel."
            if disconnect else "⏹️ Muzik dihentikan. Bot kekal dalam voice channel (24/7).",
        )

    @bot.bridge_command(name="history", description="Pilih lagu daripada history server")
    async def music_history(ctx: Any) -> None:
        guild = _guild(ctx)
        if guild is None:
            await report_error(ctx, ValueError("History hanya tersedia dalam server."))
            return
        try:
            tracks = await asyncio.to_thread(store.history, guild.id)
            if not tracks:
                await _send(ctx, "🕘 History muzik masih kosong.")
                return
            if panel_manager is not None and discord_module is not None:
                owner = type("MusicPickerOwner", (), {"user": _member(ctx), "guild": guild})()
                embed, view = panel_manager._track_picker_payload(owner, tracks, "History", "history", 0)
                await _send(ctx, "Pilih lagu daripada history:", view=view, embed=embed, ephemeral=True)
                return
            lines = ["**🕘 Music History**"]
            lines.extend(
                f"{index}. **{_short(track.get('title'), 110)}** · {_short(track.get('author') or 'Unknown', 60)}"
                for index, track in enumerate(tracks[-15:][::-1], 1)
            )
            await _send(ctx, "\n".join(lines))
        except Exception as error:
            await report_error(ctx, error)

    @bot.bridge_command(name="favorites", description="Pilih lagu kegemaran sendiri")
    async def music_favorites(ctx: Any) -> None:
        guild = _guild(ctx)
        member = _member(ctx)
        if guild is None or member is None:
            await report_error(ctx, ValueError("Favourite hanya tersedia dalam server."))
            return
        try:
            tracks = await asyncio.to_thread(store.favorites, member.id)
            if not tracks:
                await _send(ctx, "❤️ Senarai favourite masih kosong.")
                return
            if panel_manager is not None and discord_module is not None:
                owner = type("MusicPickerOwner", (), {"user": member, "guild": guild})()
                embed, view = panel_manager._track_picker_payload(owner, tracks, "Favourite saya", "favorites", 0)
                await _send(ctx, "Pilih lagu kegemaran untuk dimainkan:", view=view, embed=embed, ephemeral=True)
                return
            lines = ["**❤️ Favourite saya**"]
            lines.extend(
                f"{index}. **{_short(track.get('title'), 110)}** · {_short(track.get('author') or 'Unknown', 60)}"
                for index, track in enumerate(tracks[:15], 1)
            )
            await _send(ctx, "\n".join(lines))
        except Exception as error:
            await report_error(ctx, error)

    @bot.bridge_command(name="playlistlist", description="Lihat playlist muzik tersimpan")
    async def music_playlist_list(ctx: Any) -> None:
        guild, member = _guild(ctx), _member(ctx)
        if guild is None or member is None:
            await report_error(ctx, ValueError("Playlist hanya tersedia dalam server."))
            return
        try:
            if panel_manager is not None:
                await panel_manager.show_playlist_library(ctx)
                return
            playlists = await asyncio.to_thread(store.list_playlists, guild.id, member.id)
            if not playlists:
                await _send(ctx, "💾 Tiada playlist yang disimpan.")
                return
            lines = ["**💾 Playlist saya**"]
            lines.extend(
                f"{index}. **{_short(item.get('name'), 50)}** · {len(item.get('tracks') or [])} lagu"
                for index, item in enumerate(playlists[:20], 1)
            )
            await _send(ctx, "\n".join(lines))
        except Exception as error:
            await report_error(ctx, error)

    @bot.bridge_command(name="playlistsave", description="Simpan lagu semasa dan queue sebagai playlist")
    @bridge.bridge_option("name", str, description="Nama playlist", min_length=1, max_length=50)
    async def music_playlist_save(ctx: Any, name: str) -> None:
        try:
            guild, member, _settings = await _control_context(ctx, store)
            snapshot = await queue.snapshot(guild.id)
            current = snapshot.get("current")
            waiting = snapshot.get("queue") if isinstance(snapshot.get("queue"), list) else []
            tracks = ([current] if isinstance(current, Mapping) else []) + waiting
            saved = await asyncio.to_thread(store.save_playlist, guild.id, member.id, name, tracks)
            await _send(ctx, f"💾 Playlist **{_short(saved.get('name'), 50)}** disimpan ({len(saved.get('tracks') or [])} lagu).")
        except Exception as error:
            await report_error(ctx, error)

    @bot.bridge_command(name="playlistload", description="Tambah playlist tersimpan ke queue")
    @bridge.bridge_option("name", str, description="Nama playlist", min_length=1, max_length=50)
    async def music_playlist_load(ctx: Any, name: str) -> None:
        try:
            guild, member, _channel, _settings = await _request_context(ctx, store)
            playlist = await asyncio.to_thread(store.get_playlist, guild.id, member.id, name)
            if not isinstance(playlist, Mapping) or not playlist.get("tracks"):
                raise ValueError("Playlist tidak dijumpai atau tiada lagu.")
            await _defer(ctx)
            queued = await player.enqueue_tracks(ctx, playlist["tracks"])
            if panel_manager is not None:
                await panel_manager.publish_safely(guild, getattr(ctx, "channel", None))
            await _refresh_presence(presence, request=f"playlist {name}")
            await _send(ctx, f"💾 **{len(queued)} lagu** daripada playlist **{_short(playlist.get('name'), 50)}** ditambah.")
        except Exception as error:
            await report_error(ctx, error)

    @bot.bridge_command(name="playlistdelete", description="Padam playlist tersimpan")
    @bridge.bridge_option("name", str, description="Nama playlist", min_length=1, max_length=50)
    async def music_playlist_delete(ctx: Any, name: str) -> None:
        guild, member = _guild(ctx), _member(ctx)
        if guild is None or member is None:
            await report_error(ctx, ValueError("Playlist hanya tersedia dalam server."))
            return
        try:
            removed = await asyncio.to_thread(store.delete_playlist, guild.id, member.id, name)
            if not removed:
                raise ValueError("Playlist tidak dijumpai.")
            await _send(ctx, f"✅ Playlist **{_short(name, 50)}** dipadam.")
        except Exception as error:
            await report_error(ctx, error)

    @bot.bridge_command(name="mystats", description="Lihat statistik muzik sendiri")
    async def music_my_stats(ctx: Any) -> None:
        guild, member = _guild(ctx), _member(ctx)
        if guild is None or member is None:
            await report_error(ctx, ValueError("Statistik hanya tersedia dalam server."))
            return
        try:
            stats = await asyncio.to_thread(store.user_stats, guild.id, member.id)
            seconds = max(0, int(stats.get("seconds", 0)))
            hours, remainder = divmod(seconds, 3600)
            minutes, seconds = divmod(remainder, 60)
            top_track = stats.get("topTrack")
            top_artist = stats.get("topArtist")
            lines = [
                f"**🎵 Music Stats • {_short(getattr(member, 'display_name', getattr(member, 'name', 'User')), 80)}**",
                f"Requests: **{stats.get('requests', 0)}**",
                f"Lagu dimainkan: **{stats.get('played', 0)}**",
                f"Masa mendengar: **{hours}j {minutes}m {seconds}s**",
                f"Top Track: **{_short(top_track[0], 100)} ×{int(float(top_track[1]))}**" if top_track else "Top Track: —",
                f"Top Artist: **{_short(top_artist[0], 100)} ×{int(float(top_artist[1]))}**" if top_artist else "Top Artist: —",
            ]
            await _send(ctx, "\n".join(lines), ephemeral=True)
        except Exception as error:
            await report_error(ctx, error)

    @bot.bridge_command(name="musicstats", description="Lihat statistik muzik server")
    async def music_server_stats(ctx: Any) -> None:
        guild = _guild(ctx)
        if guild is None:
            await report_error(ctx, ValueError("Statistik hanya tersedia dalam server."))
            return
        try:
            data = await asyncio.to_thread(store.server_stats, guild.id)
            root = await asyncio.to_thread(store.read)
            guilds = root.get("guilds") if isinstance(root.get("guilds"), Mapping) else {}
            guild_row = guilds.get(str(guild.id))
            guild_row = guild_row if isinstance(guild_row, Mapping) else {}
            raw_stats = guild_row.get("stats")
            raw_stats = raw_stats if isinstance(raw_stats, Mapping) else {}
            users = raw_stats.get("users") if isinstance(raw_stats.get("users"), Mapping) else {}
            user_rows = [row for row in users.values() if isinstance(row, Mapping)]
            total_requests = sum(_count(row.get("requests", 0)) for row in user_rows)
            total_played = sum(_count(row.get("played", 0)) for row in user_rows)
            total_seconds = sum(_count(row.get("seconds", 0)) for row in user_rows)
            hours, remainder = divmod(total_seconds, 3600)
            minutes, seconds = divmod(remainder, 60)
            requester = data.get("topRequester")
            track = data.get("topTrack")
            artist = data.get("topArtist")
            requester_row = requester[1] if requester and len(requester) > 1 and isinstance(requester[1], Mapping) else {}
            lines = [
                f"**📊 Server Music Stats • {_short(getattr(guild, 'name', 'Server'), 80)}**",
                f"Total Requests: **{total_requests}**",
                f"Lagu dimainkan: **{total_played}**",
                f"Listening Time: **{hours}j {minutes}m {seconds}s**",
                f"Top Requester: **<@{requester[0]}> · {_count(requester_row.get('requests'))} request**" if requester else "Top Requester: —",
                f"Top Track: **{_short(track[0], 100)} ×{_count(track[1])}**" if track and len(track) > 1 else "Top Track: —",
                f"Top Artist: **{_short(artist[0], 100)} ×{_count(artist[1])}**" if artist and len(artist) > 1 else "Top Artist: —",
            ]
            await _send(ctx, "\n".join(lines))
        except Exception as error:
            await report_error(ctx, error)

    @bot.bridge_command(name="lyrics", description="Lihat lirik lagu atau cari tajuk dan artis")
    @bridge.bridge_option(
        "query",
        str,
        description="Pilihan: Tajuk Lagu - Nama Artis",
        required=False,
        min_length=3,
        max_length=240,
    )
    async def music_lyrics(ctx: Any, query: str | None = None) -> None:
        guild = _guild(ctx)
        if guild is None or panel_manager is None:
            await report_error(ctx, ValueError("Panel lirik tidak tersedia."))
            return
        try:
            snapshot = await queue.snapshot(guild.id) if not query else {}
            track = snapshot.get("current") if not query else None
            await panel_manager.show_lyrics(
                ctx,
                track,
                query=query,
                public=False,
            )
        except Exception as error:
            await report_error(ctx, error)

    @bot.bridge_command(name="back", description="Main semula lagu sebelumnya daripada history")
    async def music_back(ctx: Any) -> None:
        try:
            guild, _member, _settings = await _control_context(ctx, store)
            changed = await player.previous(guild)
            if not changed:
                raise ValueError("Tiada lagu sebelumnya dalam history.")
            await _refresh_presence(presence)
            await refresh_panel(guild.id)
        except Exception as error:
            await report_error(ctx, error)
            return
        await _send(ctx, "⏮️ Lagu sebelumnya dimainkan semula.")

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
    @bridge.bridge_option("state", str, description="Keadaan loop; kosong = toggle", choices=["on", "off"], required=False)
    async def music_loop(ctx: Any, state: str | None = None) -> None:
        try:
            guild, _member, _settings = await _control_context(ctx, store)
            snapshot = await queue.snapshot(guild.id)
            enabled = (
                not bool(snapshot.get("loop"))
                if state is None
                else str(state).lower() == "on"
            )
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

    @bot.bridge_command(name="djstatus", description="Lihat tetapan DJ dan Music")
    async def music_dj_status(ctx: Any) -> None:
        try:
            await _require_manage_guild(ctx)
            guild = _guild(ctx)
            settings = await _guild_settings(store, guild.id)
            equalizer = settings.get("equalizer") if isinstance(settings.get("equalizer"), Mapping) else {}
            lines = [
                "**Kirin Music Settings**",
                f"DJ Mode: **{'ON' if settings.get('djMode') else 'OFF'}**",
                f"DJ Role: **{settings.get('djRoleId') or 'Belum ditetapkan'}**",
                f"Idle Disconnect: **{'OFF' if int(settings.get('idleMinutes', 5) or 0) == 0 else str(settings.get('idleMinutes', 5)) + ' minit'}**",
                f"24/7 Voice: **{'ON' if settings.get('twentyFourSeven') else 'OFF'}**",
                f"Vote Skip: **{'ON' if settings.get('voteSkip') else 'OFF'}**",
                f"Request Channel: **{settings.get('requestChannelId') or 'Semua channel'}**",
                f"Filter: **{str(settings.get('filter') or 'off').upper()}**",
                f"Equalizer: **Bass {equalizer.get('bass', 0)} dB · Mid {equalizer.get('mid', 0)} dB · Treble {equalizer.get('treble', 0)} dB**",
                f"Karaoke: **{'ON' if settings.get('karaokeMode') or settings.get('filter') == 'karaoke' else 'OFF'}**",
                f"Player Skin: **{'RGB' if settings.get('playerColorMode') == 'rgb' else settings.get('playerColor', '#5865F2')}**",
            ]
            await _send(ctx, "\n".join(lines))
        except Exception as error:
            await report_error(ctx, error)

    @bot.bridge_command(name="djmode", description="Hidup atau matikan DJ Mode")
    @bridge.bridge_option("state", str, description="Keadaan DJ Mode", choices=["on", "off"])
    async def music_dj_mode(ctx: Any, state: str) -> None:
        try:
            await _require_manage_guild(ctx)
            enabled = str(state).lower() == "on"
            await _save_settings(ctx, {"djMode": enabled})
            await _send(ctx, f"✅ DJ Mode **{'ON' if enabled else 'OFF'}**.")
        except Exception as error:
            await report_error(ctx, error)

    @bot.bridge_command(name="djrole", description="Tetapkan ID role DJ")
    @bridge.bridge_option("role_id", str, description="ID role Discord")
    async def music_dj_role(ctx: Any, role_id: str) -> None:
        try:
            guild = await _require_manage_guild(ctx)
            value = str(role_id or "").strip()
            if not value.isdigit():
                raise ValueError("Masukkan ID role Discord yang sah.")
            getter = getattr(guild, "get_role", None)
            role = getter(int(value)) if callable(getter) else None
            if callable(getter) and role is None:
                raise ValueError("Role tersebut tidak dijumpai dalam server.")
            await _save_settings(ctx, {"djRoleId": value})
            await _send(ctx, f"✅ DJ Role ditetapkan kepada <@&{value}>.")
        except Exception as error:
            await report_error(ctx, error)

    @bot.bridge_command(name="djremoverole", description="Buang role DJ")
    async def music_dj_remove_role(ctx: Any) -> None:
        try:
            await _require_manage_guild(ctx)
            await _save_settings(ctx, {"djRoleId": None})
            await _send(ctx, "✅ DJ Role dibuang.")
        except Exception as error:
            await report_error(ctx, error)

    @bot.bridge_command(name="djidle", description="Tetapkan idle disconnect (0 hingga 30 minit)")
    @bridge.bridge_option("minutes", int, description="0 = OFF", min_value=0, max_value=30)
    async def music_dj_idle(ctx: Any, minutes: int) -> None:
        try:
            await _require_manage_guild(ctx)
            if isinstance(minutes, bool) or not 0 <= int(minutes) <= 30:
                raise ValueError("Idle Disconnect mesti antara 0 hingga 30 minit.")
            await _save_settings(ctx, {"idleMinutes": int(minutes)})
            await _send(ctx, f"✅ Idle Disconnect: **{'OFF' if minutes == 0 else str(minutes) + ' minit'}**.")
        except Exception as error:
            await report_error(ctx, error)

    @bot.bridge_command(name="musicconfig", description="Lihat atau ringkaskan konfigurasi Music")
    async def music_config(ctx: Any) -> None:
        await music_dj_status(ctx)

    @bot.bridge_command(name="music247", description="Hidup atau matikan 24/7 Voice")
    @bridge.bridge_option("state", str, description="Keadaan 24/7", choices=["on", "off"])
    async def music_247(ctx: Any, state: str) -> None:
        try:
            await _require_manage_guild(ctx)
            enabled = str(state).lower() == "on"
            await _save_settings(ctx, {"twentyFourSeven": enabled})
            await _send(ctx, f"✅ 24/7 Voice **{'ON' if enabled else 'OFF'}**.")
        except Exception as error:
            await report_error(ctx, error)

    @bot.bridge_command(name="voteskiptoggle", description="Hidup atau matikan Vote Skip")
    @bridge.bridge_option("state", str, description="Keadaan Vote Skip", choices=["on", "off"])
    async def music_vote_skip_toggle(ctx: Any, state: str) -> None:
        try:
            await _require_manage_guild(ctx)
            enabled = str(state).lower() == "on"
            await _save_settings(ctx, {"voteSkip": enabled})
            await _send(ctx, f"✅ Vote Skip **{'ON' if enabled else 'OFF'}**.")
        except Exception as error:
            await report_error(ctx, error)

    @bot.bridge_command(name="voteskip", description="Hantar satu undi untuk langkau lagu semasa")
    async def music_vote_skip(ctx: Any) -> None:
        try:
            guild = _guild(ctx)
            member = _member(ctx)
            if guild is None or member is None:
                raise ValueError("Vote Skip hanya boleh digunakan dalam server.")
            vote = await player.vote_skip(guild, member)
            if not vote.get("enabled"):
                raise ValueError("Vote Skip belum diaktifkan oleh admin.")
            if vote.get("bypassed"):
                message = "⏭️ DJ/moderator melangkau lagu."
            elif vote.get("skipped"):
                message = f"✅ Vote cukup ({vote['votes']}/{vote['needed']}). Lagu dilangkau."
            else:
                message = f"🗳️ Vote Skip diterima ({vote['votes']}/{vote['needed']})."
            await _refresh_presence(presence)
            await refresh_panel(guild.id)
            await _send(ctx, message)
        except Exception as error:
            await report_error(ctx, error)

    @bot.bridge_command(name="musicrequestchannel", description="Tetapkan saluran permintaan muzik")
    @bridge.bridge_option("channel_id", str, description="ID saluran teks")
    async def music_request_channel(ctx: Any, channel_id: str) -> None:
        try:
            guild = await _require_manage_guild(ctx)
            value = str(channel_id or "").strip()
            if not value.isdigit():
                raise ValueError("Masukkan ID saluran Discord yang sah.")
            getter = getattr(guild, "get_channel", None)
            channel = getter(int(value)) if callable(getter) else None
            if callable(getter) and channel is None:
                raise ValueError("Saluran tersebut tidak dijumpai dalam server.")
            await _save_settings(ctx, {"requestChannelId": value})
            await _send(ctx, f"✅ Music request channel → <#{value}>.")
        except Exception as error:
            await report_error(ctx, error)

    @bot.bridge_command(name="musicremovechannel", description="Benarkan permintaan muzik di semua saluran")
    async def music_remove_request_channel(ctx: Any) -> None:
        try:
            await _require_manage_guild(ctx)
            await _save_settings(ctx, {"requestChannelId": None})
            await _send(ctx, "✅ Permintaan muzik dibenarkan di semua channel.")
        except Exception as error:
            await report_error(ctx, error)

    @bot.bridge_command(name="musicresume", description="Pulihkan sesi muzik terakhir")
    async def music_resume_session(ctx: Any) -> None:
        try:
            guild = _guild(ctx)
            member = _member(ctx)
            if guild is None or member is None:
                raise ValueError("Sesi muzik hanya boleh dipulihkan dalam server.")
            settings = await _guild_settings(store, guild.id)
            request_channel = str(settings.get("requestChannelId") or "").strip()
            if request_channel and _id(getattr(ctx, "channel", None)) != request_channel:
                raise PermissionError(f"Pemulihan sesi hanya dibenarkan dalam saluran <#{request_channel}>.")
            restored = await player.restore_last_session(
                guild,
                member=member,
                text_channel_id=_id(getattr(ctx, "channel", None)) or None,
            )
            current = restored.get("current") if isinstance(restored.get("current"), Mapping) else {}
            await _refresh_presence(presence)
            await _send(ctx, f"♻️ Sesi dipulihkan: **{_short(current.get('title') or 'Lagu', 140)}**.")
        except Exception as error:
            await report_error(ctx, error)

    @bot.bridge_command(name="musicfilter", description="Tetapkan audio filter")
    @bridge.bridge_option("filter", str, description="Preset audio filter", choices=["off", "bass", "nightcore", "vaporwave", "karaoke"])
    async def music_filter(ctx: Any, filter: str) -> None:
        try:
            guild, _member, _settings = await _require_audio_control(ctx)
            preset = str(filter).lower()
            if preset not in {"off", "bass", "nightcore", "vaporwave", "karaoke"}:
                raise ValueError("Audio filter tidak disokong.")
            await _save_settings(ctx, {"filter": preset})
            await _send(ctx, f"✅ Audio Filter → **{preset.upper()}**. Digunakan bermula lagu seterusnya.")
        except Exception as error:
            await report_error(ctx, error)

    @bot.bridge_command(name="equalizer", description="Tetapkan preset atau custom 3-band equalizer")
    @bridge.bridge_option("preset", str, description="Preset equalizer", choices=["flat", "bass", "vocal", "bright", "vshape", "custom"])
    @bridge.bridge_option("bass", int, description="Bass -12 hingga +12 dB", required=False, min_value=-12, max_value=12)
    @bridge.bridge_option("mid", int, description="Mid -12 hingga +12 dB", required=False, min_value=-12, max_value=12)
    @bridge.bridge_option("treble", int, description="Treble -12 hingga +12 dB", required=False, min_value=-12, max_value=12)
    async def music_equalizer(ctx: Any, preset: str, bass: int | None = None, mid: int | None = None, treble: int | None = None) -> None:
        try:
            guild, _member, settings = await _require_audio_control(ctx)
            key = str(preset).lower()
            if key == "custom":
                current = settings.get("equalizer") if isinstance(settings.get("equalizer"), Mapping) else {}
                eq = {
                    "bass": _eq_value(current.get("bass", 0) if bass is None else bass, "bass"),
                    "mid": _eq_value(current.get("mid", 0) if mid is None else mid, "mid"),
                    "treble": _eq_value(current.get("treble", 0) if treble is None else treble, "treble"),
                }
            else:
                eq = _equalizer_preset(key)
            await _save_settings(ctx, {"equalizer": eq})
            await _send(ctx, f"✅ Equalizer → **Bass {eq['bass']} dB · Mid {eq['mid']} dB · Treble {eq['treble']} dB**. Digunakan bermula lagu seterusnya.")
        except Exception as error:
            await report_error(ctx, error)

    @bot.bridge_command(name="karaoke", description="Hidup atau matikan Karaoke Mode")
    @bridge.bridge_option("state", str, description="Keadaan Karaoke", choices=["on", "off"])
    async def music_karaoke(ctx: Any, state: str) -> None:
        try:
            await _require_audio_control(ctx)
            enabled = str(state).lower() == "on"
            await _save_settings(ctx, {"karaokeMode": enabled})
            await _send(ctx, f"✅ Karaoke Mode **{'ON' if enabled else 'OFF'}**. Digunakan bermula lagu seterusnya.")
        except Exception as error:
            await report_error(ctx, error)

    @bot.bridge_command(name="skin", description="Lihat atau tetapkan Player Skin")
    @bridge.bridge_option("value", str, description="rgb / default / HEX 6 digit", required=False)
    async def music_skin(ctx: Any, value: str | None = None) -> None:
        try:
            await _require_manage_guild(ctx)
            settings = await _guild_settings(store, _guild(ctx).id)
            if value is None or not str(value).strip():
                result = "RGB" if settings.get("playerColorMode") == "rgb" else str(settings.get("playerColor") or "#5865F2")
                await _send(ctx, f"🎨 Player Skin semasa: **{result}**.")
                return
            from core.music_colors import normalize_hex_color
            raw = str(value).strip()
            if raw.lower() in {"rgb", "default"}:
                patch = {"playerColor": "#5865F2", "playerColorMode": "rgb"}
                result = "RGB"
            else:
                hex_color = normalize_hex_color(raw)
                patch = {"playerColor": hex_color, "playerColorMode": "static"}
                result = hex_color
            await _save_settings(ctx, patch)
            await _send(ctx, f"✅ Player Skin → **{result}**.")
        except Exception as error:
            await report_error(ctx, error)

    # Node-compatible grouped command entry points; root commands remain available.
    @bot.bridge_group(name="playlist", description="Kelola playlist muzik tersimpan", invoke_without_command=True)
    async def playlist_group(ctx: Any) -> None:
        await music_playlist_list(ctx)

    @playlist_group.command(name="list", description="Lihat playlist tersimpan")
    async def playlist_group_list(ctx: Any) -> None:
        await music_playlist_list(ctx)

    @playlist_group.command(name="save", description="Simpan lagu semasa dan queue")
    @bridge.bridge_option("name", str, description="Nama playlist", min_length=1, max_length=50)
    async def playlist_group_save(ctx: Any, name: str) -> None:
        await music_playlist_save(ctx, name)

    @playlist_group.command(name="load", description="Tambah playlist ke queue")
    @bridge.bridge_option("name", str, description="Nama playlist", min_length=1, max_length=50)
    async def playlist_group_load(ctx: Any, name: str) -> None:
        await music_playlist_load(ctx, name)

    @playlist_group.command(name="delete", description="Padam playlist tersimpan")
    @bridge.bridge_option("name", str, description="Nama playlist", min_length=1, max_length=50)
    async def playlist_group_delete(ctx: Any, name: str) -> None:
        await music_playlist_delete(ctx, name)

    @bot.bridge_group(name="dj", description="Tetapan DJ dan Idle Disconnect", invoke_without_command=True)
    async def dj_group(ctx: Any) -> None:
        await music_dj_status(ctx)

    @dj_group.command(name="status", description="Lihat tetapan DJ")
    async def dj_group_status(ctx: Any) -> None:
        await music_dj_status(ctx)

    @dj_group.command(name="mode", description="Hidup atau matikan DJ Mode")
    @bridge.bridge_option("state", str, description="Keadaan DJ Mode", choices=["on", "off"])
    async def dj_group_mode(ctx: Any, state: str) -> None:
        await music_dj_mode(ctx, state)

    role_type = getattr(discord_module, "Role", str)
    @dj_group.command(name="role", description="Tetapkan role DJ")
    @bridge.bridge_option("role", role_type, description="Role DJ")
    async def dj_group_role(ctx: Any, role: Any) -> None:
        await music_dj_role(ctx, _id(role))

    @dj_group.command(name="removerole", description="Buang role DJ")
    async def dj_group_remove_role(ctx: Any) -> None:
        await music_dj_remove_role(ctx)

    @dj_group.command(name="idle", description="Minit sebelum auto disconnect; 0 = OFF")
    @bridge.bridge_option("minutes", int, description="0 hingga 30 minit", min_value=0, max_value=30)
    async def dj_group_idle(ctx: Any, minutes: int) -> None:
        await music_dj_idle(ctx, minutes)

    # Compact aliases retained from the Node.js schema.
    @bot.bridge_command(name="j", description="Alias pendek /join")
    async def music_alias_join(ctx: Any) -> None:
        await music_join(ctx)

    @bot.bridge_command(name="p", description="Alias pendek /play")
    @bridge.bridge_option("query", str, description="Nama lagu atau URL terus", min_length=1, max_length=512)
    async def music_alias_play(ctx: Any, query: str) -> None:
        await _handle_play_request(
            ctx,
            query,
            direct_only=not bool(getattr(ctx, "is_app", False)),
        )

    @bot.bridge_command(name="u", description="Alias pendek /pause")
    async def music_alias_pause(ctx: Any) -> None:
        await music_pause(ctx)

    @bot.bridge_command(name="r", description="Alias pendek /resume")
    async def music_alias_resume(ctx: Any) -> None:
        await music_resume(ctx)

    @bot.bridge_command(name="k", description="Alias pendek /skip")
    async def music_alias_skip(ctx: Any) -> None:
        await music_skip(ctx)

    @bot.bridge_command(name="s", description="Alias pendek /stop")
    async def music_alias_stop(ctx: Any) -> None:
        await music_stop(ctx)

    @bot.bridge_command(name="q", description="Alias pendek /queue")
    async def music_alias_queue(ctx: Any) -> None:
        await music_queue(ctx)

    @bot.bridge_command(name="l", description="Alias pendek /loop")
    async def music_alias_loop(ctx: Any) -> None:
        await music_loop(ctx)

    @bot.bridge_command(name="n", description="Alias pendek /nowplaying")
    async def music_alias_nowplaying(ctx: Any) -> None:
        await music_nowplaying(ctx)

    # Node.js MessageCreate shortcuts are prefix-only; do not create additional slash commands.
    async def _call_bridge(handler: Any, ctx: Any, *args: Any) -> None:
        callback = getattr(handler, "callback", handler)
        await callback(ctx, *args)

    @bot.command(name="ps")
    async def music_prefix_playselect(ctx: Any, *, query: str) -> None:
        await _handle_play_request(ctx, query)

    @bot.command(name="hist")
    async def music_prefix_history(ctx: Any) -> None:
        await _call_bridge(music_history, ctx)

    @bot.command(name="fav")
    async def music_prefix_favorites(ctx: Any) -> None:
        await _call_bridge(music_favorites, ctx)

    @bot.command(name="favorite")
    async def music_prefix_favorite(ctx: Any) -> None:
        await _call_bridge(music_favorites, ctx)

    @bot.command(name="mstats")
    async def music_prefix_stats(ctx: Any) -> None:
        await _call_bridge(music_server_stats, ctx)

    @bot.command(name="b")
    async def music_prefix_back(ctx: Any) -> None:
        await _call_bridge(music_back, ctx)

    @bot.command(name="v")
    async def music_prefix_volume(ctx: Any, value: int) -> None:
        await _call_bridge(music_volume, ctx, value)

    @bot.command(name="pl")
    async def music_prefix_playlist(
        ctx: Any,
        action: str = "list",
        *,
        name: str | None = None,
    ) -> None:
        selected = str(action or "list").strip().lower()
        if selected in {"list", "ls"}:
            await _call_bridge(music_playlist_list, ctx)
        elif selected == "save" and name:
            await _call_bridge(music_playlist_save, ctx, name)
        elif selected == "load" and name:
            await _call_bridge(music_playlist_load, ctx, name)
        elif selected in {"delete", "remove"} and name:
            await _call_bridge(music_playlist_delete, ctx, name)
        else:
            await _send(ctx, "Gunakan pl list, pl save nama, pl load nama atau pl delete nama.")

    @bot.command(name="eq")
    async def music_prefix_equalizer(
        ctx: Any,
        preset: str | None = None,
        bass: int | None = None,
        mid: int | None = None,
        treble: int | None = None,
    ) -> None:
        if not preset:
            try:
                guild = _guild(ctx)
                if guild is None:
                    raise ValueError("Equalizer hanya tersedia dalam server.")
                settings = await _guild_settings(store, guild.id)
                values = settings.get("equalizer") if isinstance(settings.get("equalizer"), Mapping) else {}
                await _send(
                    ctx,
                    "Equalizer semasa: "
                    f"**Bass {_eq_value(values.get('bass', 0), 'bass')} dB · "
                    f"Mid {_eq_value(values.get('mid', 0), 'mid')} dB · "
                    f"Treble {_eq_value(values.get('treble', 0), 'treble')} dB**.",
                )
            except Exception as error:
                await report_error(ctx, error)
            return
        await _call_bridge(music_equalizer, ctx, preset, bass, mid, treble)

    @bot.command(name="playercolor")
    async def music_prefix_playercolor(ctx: Any, value: str | None = None) -> None:
        await _call_bridge(music_skin, ctx, value)

    @bot.command(name="color")
    async def music_prefix_color(ctx: Any, value: str | None = None) -> None:
        await _call_bridge(music_skin, ctx, value)

    async def _send_prefix_lyrics(ctx: Any, query: str | None = None) -> None:
        if panel_manager is None:
            await report_error(ctx, ValueError("Panel lirik tidak tersedia."))
            return
        try:
            await panel_manager.send_lyrics(ctx, query)
        except Exception as error:
            await report_error(ctx, error)

    @bot.command(name="lyrics")
    async def music_prefix_lyrics(ctx: Any, *, query: str | None = None) -> None:
        await _send_prefix_lyrics(ctx, query)

    @bot.command(name="lyric")
    async def music_prefix_lyric(ctx: Any, *, query: str | None = None) -> None:
        await _send_prefix_lyrics(ctx, query)

    @bot.command(name="lirik")
    async def music_prefix_lirik(ctx: Any, *, query: str | None = None) -> None:
        await _send_prefix_lyrics(ctx, query)

    logger.info(
        "Registered Python music Bridge commands, Node-compatible prefix-only aliases and playlist/DJ groups: join, play, queue, nowplaying, pause, resume, "
        "skip, stop, volume, loop, autoplay, shuffle, clear, remove, vote skip, session restore, DJ and audio settings."
    )
