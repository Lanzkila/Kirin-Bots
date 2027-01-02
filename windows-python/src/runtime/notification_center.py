"""Pycord notification queue, quiet-hours controls and operational commands."""
from __future__ import annotations

import asyncio
import inspect
import io
import logging
import os
import time
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from backup.windows_adapter import create_backup, data_size
from core.notification_policy import human_duration, validate_time, validate_timezone
from storage.notification_store import (
    MAX_ATTACHMENT_BYTES,
    MAX_PENDING_ITEMS,
    MAX_QUEUE_SEND_PER_FLUSH,
    NotificationStore,
)
from storage.settings_warning_store import SettingsWarningStore

MAX_SCAN_PER_FLUSH = MAX_PENDING_ITEMS
DEFAULT_POLL_SECONDS = 30.0
BACKUP_DISCORD_LIMIT = 24 * 1024 * 1024


def _has_permission(member: Any, permission: str) -> bool:
    return bool(getattr(getattr(member, "guild_permissions", None), permission, False))


def _short(value: object, limit: int = 180) -> str:
    text = " ".join(str(value or "").split())
    return text if len(text) <= limit else text[: limit - 1] + "…"


async def _defer(ctx: Any, *, ephemeral: bool = True) -> None:
    """Acknowledge slow application commands before network or archive work."""
    callback = getattr(ctx, "defer", None)
    if callable(callback):
        await callback(ephemeral=bool(ephemeral and getattr(ctx, "is_app", False)))


async def _respond(ctx: Any, content: str, *, ephemeral: bool = True, embed: Any = None) -> None:
    callback = getattr(ctx, "respond", None)
    if callable(callback):
        kwargs: dict[str, Any] = {"ephemeral": bool(ephemeral and getattr(ctx, "is_app", False))}
        if embed is not None:
            kwargs["embed"] = embed
        await callback(content, **kwargs)
        return
    callback = getattr(ctx, "send", None)
    if not callable(callback):
        raise RuntimeError("Context Discord tidak menyediakan kaedah menghantar mesej.")
    await callback(content, **({"embed": embed} if embed is not None else {}))


def _plain_json(value: Any) -> Any:
    if value is None or isinstance(value, (str, bool, int, float)):
        return value
    converter = getattr(value, "to_dict", None)
    if callable(converter):
        return _plain_json(converter())
    if isinstance(value, Mapping):
        return {str(key): _plain_json(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain_json(item) for item in value]
    enum_value = getattr(value, "value", None)
    if isinstance(enum_value, (str, int, float, bool)):
        return enum_value
    raise TypeError(f"Jenis payload {type(value).__name__} tidak boleh disimpan.")


def _attachment_bytes(value: Any, index: int) -> tuple[str, bytes]:
    candidate = value
    filename = (
        getattr(candidate, "filename", None)
        or getattr(candidate, "name", None)
        or f"attachment-{index + 1}.bin"
    )
    if isinstance(candidate, Mapping):
        filename = candidate.get("name") or candidate.get("filename") or filename
        candidate = candidate.get("attachment", candidate.get("path", candidate.get("data")))
    if isinstance(candidate, memoryview):
        data = candidate.tobytes()
        if len(data) > MAX_ATTACHMENT_BYTES:
            raise ValueError("Satu lampiran melebihi had 25 MiB.")
        return str(filename), data
    if isinstance(candidate, (bytes, bytearray)):
        data = bytes(candidate)
        if len(data) > MAX_ATTACHMENT_BYTES:
            raise ValueError("Satu lampiran melebihi had 25 MiB.")
        return str(filename), data
    if isinstance(candidate, os.PathLike):
        path = Path(candidate).expanduser()
        if not path.is_file():
            raise FileNotFoundError("Fail lampiran tidak dijumpai.")
        with path.open("rb") as stream:
            data = stream.read(MAX_ATTACHMENT_BYTES + 1)
        if len(data) > MAX_ATTACHMENT_BYTES:
            raise ValueError("Satu lampiran melebihi had 25 MiB.")
        return str(filename if filename != f"attachment-{index + 1}.bin" else path.name), data
    if isinstance(candidate, str):
        path = Path(candidate).expanduser()
        if not path.is_file():
            raise ValueError("Lampiran string mesti menunjuk kepada fail tempatan yang wujud.")
        with path.open("rb") as stream:
            data = stream.read(MAX_ATTACHMENT_BYTES + 1)
        if len(data) > MAX_ATTACHMENT_BYTES:
            raise ValueError("Satu lampiran melebihi had 25 MiB.")
        return str(filename if filename != f"attachment-{index + 1}.bin" else path.name), data

    stream = getattr(candidate, "fp", candidate)
    reader = getattr(stream, "read", None)
    if callable(reader):
        position = None
        try:
            if callable(getattr(stream, "tell", None)):
                position = stream.tell()
            try:
                data = reader(MAX_ATTACHMENT_BYTES + 1)
            except TypeError:
                data = reader()
            if not isinstance(data, (bytes, bytearray, memoryview)):
                raise TypeError("Stream lampiran tidak memulangkan bytes.")
            normalized = bytes(data)
            if len(normalized) > MAX_ATTACHMENT_BYTES:
                raise ValueError("Satu lampiran melebihi had 25 MiB.")
            return str(filename), normalized
        finally:
            if position is not None and callable(getattr(stream, "seek", None)):
                try:
                    stream.seek(position)
                except (OSError, ValueError):
                    pass
    raise TypeError("Lampiran mesti berupa bytes, path atau fail stream.")


class NotificationRuntime:
    """Owns notification persistence, delivery scheduling and Pycord commands."""

    def __init__(
        self,
        store: NotificationStore,
        settings_store: SettingsWarningStore,
        logger: logging.Logger,
        *,
        discord_module: Any,
        owner_check: Any = None,
        poll_interval: float = DEFAULT_POLL_SECONDS,
        health_watch: Any = None,
        telegram_bridge: Any = None,
        advanced_store: Any = None,
    ) -> None:
        if poll_interval < 5 or poll_interval > 3600:
            raise ValueError("Poll notification mesti antara 5 hingga 3600 saat.")
        self.store = store
        self.settings_store = settings_store
        self.logger = logger
        self.discord = discord_module
        self.owner_check = owner_check
        self.poll_interval = float(poll_interval)
        self.health_watch = health_watch
        self.telegram_bridge = telegram_bridge
        self.advanced_store = advanced_store
        self.bot: Any = None
        self._poll_task: asyncio.Task[None] | None = None
        self._flush_lock = asyncio.Lock()
        self._started = False
        self._closed = False
        self._started_at = time.monotonic()
        self._messageable_type: Any = None
        self._original_messageable_send: Any = None
        self._installed_messageable_send: Any = None

    def install_channel_send(self) -> bool:
        """Route every Pycord Messageable.send through the persistent quiet queue."""
        abc_module = getattr(self.discord, "abc", None)
        messageable = getattr(abc_module, "Messageable", None)
        if messageable is None or not callable(getattr(messageable, "send", None)):
            self.logger.warning("[Notification] Pycord Messageable.send tidak tersedia; global queue interception dimatikan.")
            return False

        original = getattr(messageable, "_kirin_notification_original_send", None)
        if not callable(original):
            original = messageable.send
            setattr(messageable, "_kirin_notification_original_send", original)

        runtime = self

        async def intercepted_send(channel: Any, *args: Any, **kwargs: Any) -> Any:
            guild = getattr(channel, "guild", None)
            guild_id = getattr(channel, "guild_id", None) or getattr(guild, "id", None)
            channel_id = getattr(channel, "id", None)
            if guild_id is None or channel_id is None or len(args) > 1:
                return await original(channel, *args, **kwargs)

            payload: dict[str, Any] = {}
            if args:
                payload["content"] = args[0]
            payload.update(kwargs)
            return await runtime.send_or_queue(
                channel,
                payload,
                f"Channel/{type(channel).__name__}",
                _sender=lambda: original(channel, *args, **kwargs),
            )

        setattr(intercepted_send, "_kirin_notification_wrapper", True)
        setattr(messageable, "send", intercepted_send)
        setattr(messageable, "_kirin_notification_owner", self)
        self._messageable_type = messageable
        self._original_messageable_send = original
        self._installed_messageable_send = intercepted_send
        return True

    def _restore_channel_send(self) -> None:
        messageable = self._messageable_type
        if messageable is not None and getattr(messageable, "_kirin_notification_owner", None) is self:
            if getattr(messageable, "send", None) is self._installed_messageable_send:
                setattr(messageable, "send", self._original_messageable_send)
            for name in ("_kirin_notification_owner", "_kirin_notification_original_send"):
                try:
                    delattr(messageable, name)
                except AttributeError:
                    pass
        self._messageable_type = None
        self._original_messageable_send = None
        self._installed_messageable_send = None

    async def _send_raw(self, channel: Any, payload: Any) -> Any:
        """Bypass the interceptor for queue restoration and startup/test control messages."""
        original = self._original_messageable_send
        if callable(original):
            if isinstance(payload, str):
                return await original(channel, payload)
            return await original(channel, **dict(payload or {}))
        if isinstance(payload, str):
            return await channel.send(payload)
        return await channel.send(**dict(payload or {}))

    async def _store_call(self, name: str, *args: Any, **kwargs: Any) -> Any:
        return await asyncio.to_thread(getattr(self.store, name), *args, **kwargs)

    def quiet_text(self, guild_id: object) -> str:
        quiet = self.store.quiet_config(guild_id)
        if not quiet["enabled"]:
            return "OFF"
        suffix = " • aktif sekarang" if self.store.is_quiet(guild_id) else ""
        return f"{quiet['start']} → {quiet['end']} ({quiet['timezone']}){suffix}"

    def _serialize_payload(self, payload: Any) -> tuple[dict[str, Any], list[tuple[str, bytes]]]:
        body = {"content": payload} if isinstance(payload, str) else dict(payload or {})
        if body.get("view") is not None:
            raise ValueError(
                "Notification interaktif tidak boleh masuk quiet queue kerana callback View "
                "tidak boleh dipulihkan selepas restart. Gunakan embed tanpa View."
            )
        if body.get("components"):
            raise ValueError(
                "Komponen interaktif Discord tidak boleh dipulihkan dengan selamat selepas restart."
            )

        file_values: list[Any] = []
        single = body.pop("file", None)
        multiple = body.pop("files", None)
        if single is not None:
            file_values.append(single)
        if multiple is not None:
            if isinstance(multiple, (bytes, bytearray, memoryview, str, os.PathLike)):
                file_values.append(multiple)
            elif isinstance(multiple, Sequence):
                file_values.extend(multiple)
            else:
                file_values.append(multiple)
        attachments = [_attachment_bytes(value, index) for index, value in enumerate(file_values)]

        embed_values = body.get("embeds")
        if embed_values is None and body.get("embed") is not None:
            embed_values = [body["embed"]]
        normalized: dict[str, Any] = {}
        if body.get("content") is not None:
            normalized["content"] = str(body["content"])
        if embed_values:
            normalized["embeds"] = _plain_json(list(embed_values))
        allowed_mentions = body.get("allowed_mentions", body.get("allowedMentions"))
        if allowed_mentions is not None:
            normalized["allowed_mentions"] = _plain_json(allowed_mentions)
        flags = body.get("flags")
        if flags is not None:
            normalized["flags"] = int(getattr(flags, "value", flags))
        for key in ("tts", "silent"):
            if key in body:
                normalized[key] = bool(body[key])
        if not normalized and not attachments:
            normalized["content"] = ""
        return normalized, attachments

    async def send_or_queue(
        self,
        channel: Any,
        payload: Any,
        source: str = "Notification",
        *,
        _sender: Any = None,
    ) -> Any:
        guild = getattr(channel, "guild", None)
        guild_id = getattr(channel, "guild_id", None) or getattr(guild, "id", None)
        channel_id = getattr(channel, "id", None)
        if guild_id is not None and channel_id is not None:
            if await self._store_call("is_quiet", guild_id):
                serializable, attachments = self._serialize_payload(payload)
                item = await self._store_call(
                    "enqueue", guild_id, channel_id, source, serializable, attachments
                )
                return {"id": f"quiet-{item['id']}", "queued": True}

        try:
            sent = await (_sender() if callable(_sender) else self._send_raw(channel, payload))
        except Exception as error:
            if guild_id is not None:
                await self._store_call(
                    "record_delivery",
                    guild_id,
                    source,
                    "failed",
                    {"channelId": str(channel_id), "error": _short(error, 300)},
                )
            raise
        if guild_id is not None:
            await self._store_call(
                "record_delivery",
                guild_id,
                source,
                "sent",
                {
                    "channelId": str(channel_id),
                    "messageId": str(getattr(sent, "id", "")) or None,
                },
            )
        return sent

    async def _resolve_channel(self, client: Any, guild_id: str, channel_id: str) -> Any:
        guild = None
        guild_getter = getattr(client, "get_guild", None)
        if callable(guild_getter):
            try:
                guild = guild_getter(int(guild_id))
            except (TypeError, ValueError):
                guild = guild_getter(guild_id)
        if guild is None:
            guilds = getattr(client, "guilds", None)
            if isinstance(guilds, Mapping):
                guild = guilds.get(int(guild_id), guilds.get(guild_id))
            elif guilds is not None:
                guild = next(
                    (item for item in guilds if str(getattr(item, "id", "")) == guild_id),
                    None,
                )
        if guild is None:
            return None
        channel = None
        getter = getattr(guild, "get_channel", None)
        if callable(getter):
            try:
                channel = getter(int(channel_id))
            except (TypeError, ValueError):
                channel = getter(channel_id)
        if channel is None:
            fetcher = getattr(guild, "fetch_channel", None)
            if callable(fetcher):
                try:
                    channel = await fetcher(int(channel_id))
                except Exception:
                    return None
        return channel if callable(getattr(channel, "send", None)) else None

    def _allowed_mentions(self, value: Mapping[str, Any]) -> Any:
        if self.discord is None:
            return dict(value)
        allowed = getattr(self.discord, "AllowedMentions", None)
        if allowed is None:
            return None
        parse = set(value.get("parse") or [])
        users: Any = "users" in parse
        roles: Any = "roles" in parse
        if isinstance(value.get("users"), list):
            users = [
                self.discord.Object(id=int(item))
                for item in value["users"]
                if str(item).isdigit()
            ]
        if isinstance(value.get("roles"), list):
            roles = [
                self.discord.Object(id=int(item))
                for item in value["roles"]
                if str(item).isdigit()
            ]
        return allowed(
            everyone="everyone" in parse,
            users=users,
            roles=roles,
            replied_user=bool(value.get("replied_user", value.get("repliedUser", False))),
        )

    def _build_send_kwargs(self, item: Mapping[str, Any]) -> tuple[dict[str, Any], list[Any]]:
        payload = item.get("payload", {})
        kwargs: dict[str, Any] = {}
        if payload.get("content") is not None:
            kwargs["content"] = payload["content"]
        if payload.get("embeds"):
            if self.discord is not None:
                kwargs["embeds"] = [
                    self.discord.Embed.from_dict(value) if isinstance(value, Mapping) else value
                    for value in payload["embeds"]
                ]
            else:
                kwargs["embeds"] = payload["embeds"]
        if payload.get("allowed_mentions") is not None:
            allowed = payload["allowed_mentions"]
            kwargs["allowed_mentions"] = (
                self._allowed_mentions(allowed) if isinstance(allowed, Mapping) else allowed
            )
        if payload.get("flags") is not None:
            kwargs["flags"] = int(payload["flags"])
        if payload.get("tts"):
            kwargs["tts"] = True
        if payload.get("silent"):
            kwargs["silent"] = True

        opened: list[Any] = []
        files = payload.get("files") or []
        if files:
            if self.discord is None:
                raise RuntimeError("Pycord diperlukan untuk memulihkan lampiran notification.")
            for entry in files:
                path = self.store.attachment_path(entry.get("path"))
                stream = path.open("rb")
                try:
                    wrapper = self.discord.File(stream, filename=str(entry.get("name") or path.name))
                except Exception:
                    stream.close()
                    raise
                opened.append(wrapper)
            kwargs["file" if len(opened) == 1 else "files"] = opened[0] if len(opened) == 1 else opened
        return kwargs, opened

    @staticmethod
    def _close_files(files: Sequence[Any]) -> None:
        for item in files:
            closer = getattr(item, "close", None)
            if callable(closer):
                try:
                    closer()
                except Exception:
                    pass

    async def flush(
        self,
        client: Any = None,
        *,
        guild_id: object | None = None,
        force: bool = False,
    ) -> dict[str, int]:
        selected_client = client or self.bot
        if selected_client is None or self._flush_lock.locked():
            return {"sent": 0, "expired": 0, "failed": 0}
        async with self._flush_lock:
            expired = await self._store_call("cleanup_expired")
            sent = 0
            failed = 0
            scanned = 0
            items = await self._store_call("pending_items")
            quiet_cache: dict[str, bool] = {}
            for item in items:
                if sent >= MAX_QUEUE_SEND_PER_FLUSH:
                    break
                item_guild = str(item["guildId"])
                if guild_id is not None and item_guild != str(guild_id):
                    continue
                if scanned >= MAX_SCAN_PER_FLUSH:
                    break
                scanned += 1
                if not force:
                    if item_guild not in quiet_cache:
                        quiet_cache[item_guild] = await self._store_call("is_quiet", item_guild)
                    if quiet_cache[item_guild]:
                        continue

                channel = await self._resolve_channel(
                    selected_client, item_guild, str(item["channelId"])
                )
                if channel is None:
                    await self._store_call("update_attempt", item["id"], "Discord channel tidak dijumpai.")
                    failed += 1
                    continue

                opened: list[Any] = []
                try:
                    kwargs, opened = self._build_send_kwargs(item)
                    message = await self._send_raw(channel, kwargs)
                except Exception as error:
                    await self._store_call("update_attempt", item["id"], _short(error, 300))
                    failed += 1
                    self.logger.warning(
                        "[Notification] Restore gagal untuk guild %s channel %s: %s",
                        item_guild,
                        item["channelId"],
                        _short(error, 180),
                    )
                    continue
                finally:
                    self._close_files(opened)

                completed = await self._store_call(
                    "complete", item["id"], message_id=getattr(message, "id", None)
                )
                if completed:
                    sent += 1
                    await asyncio.sleep(0.35)
            return {"sent": sent, "expired": expired, "failed": failed}

    async def poll(self, client: Any = None) -> dict[str, int]:
        await self._store_call("heartbeat")
        return await self.flush(client)

    async def _poll_loop(self) -> None:
        try:
            while not self._closed:
                await asyncio.sleep(self.poll_interval)
                try:
                    await self.poll()
                except asyncio.CancelledError:
                    raise
                except Exception:
                    self.logger.exception("[Notification] Poll/flush berkala gagal.")
        except asyncio.CancelledError:
            raise

    async def on_ready(self, client: Any) -> None:
        self.bot = client
        self.install_channel_send()
        if not self._started:
            self._started = True
            try:
                await self._store_call("cleanup_orphan_attachments")
                startup = await self._store_call("mark_startup")
                restored = await self.flush(client)
                await self._startup_summaries(client, startup, restored)
            except Exception:
                self.logger.exception("[Notification] Startup recovery gagal.")
            if self._poll_task is None or self._poll_task.done():
                self._poll_task = asyncio.create_task(
                    self._poll_loop(), name="kirin-notification-poll"
                )
            return
        await self.on_resumed(client)

    async def on_resumed(self, client: Any = None) -> None:
        self.bot = client or self.bot
        self.install_channel_send()
        try:
            await self.poll(self.bot)
        except Exception:
            self.logger.exception("[Notification] Resume recovery gagal.")

    async def _startup_summaries(
        self,
        client: Any,
        startup: Mapping[str, Any],
        restored: Mapping[str, Any],
    ) -> None:
        for guild in getattr(client, "guilds", []) or []:
            try:
                settings = await asyncio.to_thread(
                    self.settings_store.get_settings, getattr(guild, "id", "")
                )
                channel_id = settings.get("errorLogChannelId") or settings.get("logChannelId")
                channel = None
                if channel_id:
                    getter = getattr(guild, "get_channel", None)
                    if callable(getter):
                        channel = getter(int(channel_id)) if str(channel_id).isdigit() else getter(channel_id)
                if channel is None or not callable(getattr(channel, "send", None)):
                    continue
                guild_stats = await self._store_call("stats", guild.id)
                offline = startup.get("offlineMs")
                offline_text = (
                    "Startup pertama / tiada checkpoint"
                    if offline is None else human_duration(offline)
                )
                embed = self.discord.Embed(
                    title="Kirin Bot • Startup Summary",
                    description="Bot hidup semula dan state notification persistent telah dimuat.",
                    color=0x57F287,
                )
                embed.add_field(name="Offline", value=offline_text, inline=True)
                embed.add_field(name="Quiet Queue", value=f"{guild_stats['pending']} pending", inline=True)
                embed.add_field(
                    name="Restore Sekarang",
                    value=f"{restored.get('sent', 0)} dihantar • "
                    f"{startup.get('expired', 0) + restored.get('expired', 0)} expired",
                    inline=True,
                )
                embed.add_field(name="Quiet Hours", value=self.quiet_text(guild.id)[:1024], inline=False)
                embed.set_footer(text="Queue local notification disimpan sehingga 48 jam.")
                await self._send_raw(channel, {"embed": embed})
            except Exception:
                self.logger.debug(
                    "[Notification] Startup summary tidak dapat dihantar untuk guild %s.",
                    getattr(guild, "id", "unknown"),
                    exc_info=True,
                )

    async def shutdown(self) -> None:
        self._closed = True
        task = self._poll_task
        self._poll_task = None
        if task is not None and not task.done():
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass
        try:
            await self._store_call("shutdown")
        except Exception:
            self.logger.exception("[Notification] Checkpoint shutdown gagal.")
        self._restore_channel_send()

    async def _is_owner(self, ctx: Any) -> bool:
        if callable(self.owner_check):
            result = self.owner_check(getattr(getattr(ctx, "author", None), "id", 0))
            if inspect.isawaitable(result):
                return bool(await result)
            return bool(result)
        guild = getattr(ctx, "guild", None)
        author_id = str(getattr(getattr(ctx, "author", None), "id", ""))
        return bool(guild is not None and str(getattr(guild, "owner_id", "")) == author_id)

    async def _require_manage_guild(self, ctx: Any) -> bool:
        if getattr(ctx, "guild", None) is None:
            await _respond(ctx, "Command ini hanya boleh digunakan dalam server.")
            return False
        if _has_permission(getattr(ctx, "author", None), "manage_guild"):
            return True
        await _respond(ctx, "Command ini memerlukan permission Manage Server.")
        return False

    def _test_embed(self, source: str) -> Any:
        descriptions = {
            "anilist": ("AniList Airing • TEST", "Anime Example — Episode 7", "Contoh notifikasi airing AniList."),
            "mal": ("MyAnimeList News • TEST", "MAL News Test", "Contoh kad berita MyAnimeList."),
            "telegram": ("Telegram Bridge • TEST", "Telegram → Discord", "Contoh bridge Telegram."),
            "notify": ("Notify / Feeds • TEST", "Feed Notification Test", "Contoh feed daripada YouTube, Twitch, GitHub, TikTok, Instagram, Bluesky, Mastodon, Medium, Tumblr, Substack dan RSS."),
        }
        author, title, description = descriptions.get(source, descriptions["notify"])
        colors = {
            "anilist": 0x4169E1, "mal": 0x2E51A2,
            "telegram": 0x229ED9, "notify": 0x5865F2,
        }
        embed = self.discord.Embed(title=title, description=description, color=colors[source])
        embed.set_author(name=author)
        embed.set_footer(text="Kirin Notification Test • TEST sahaja")
        return embed

    async def _notification_test(self, ctx: Any, source: str, channel: Any = None) -> None:
        target = channel or getattr(ctx, "channel", None)
        if target is None or not callable(getattr(target, "send", None)):
            await _respond(ctx, "Channel test mesti text channel.")
            return
        sources = ["anilist", "mal", "telegram", "notify"] if source == "all" else [source]
        await _defer(ctx)
        for item in sources:
            await self._send_raw(target, {"embed": self._test_embed(item)})
        await _respond(
            ctx,
            f"{len(sources)} notification test dihantar ke "
            f"{getattr(target, 'mention', getattr(target, 'id', 'channel'))}. Test bypass Quiet Hours.",
        )

    async def _source_health(self, ctx: Any) -> None:
        await _defer(ctx)
        guild = getattr(ctx, "guild", None)
        local = await self._store_call("stats", getattr(guild, "id", None))
        rows = [
            f"**Quiet Queue** — {local['pending']} pending",
            f"**Quiet Hours** — {self.quiet_text(guild.id) if guild is not None else 'Per-server'}",
        ]
        failures = False

        health_results: dict[str, Any] = {}
        if self.health_watch is not None:
            checker = getattr(self.health_watch, "check_all", None)
            if callable(checker):
                try:
                    result = checker()
                    if inspect.isawaitable(result):
                        result = await result
                    if isinstance(result, Mapping):
                        health_results = dict(result)
                except Exception as error:
                    failures = True
                    rows.append(f"FAIL Health Watch: {_short(error, 120)}")
            else:
                rows.append("**Health Watch** — adapter tiada kaedah check_all().")
        else:
            rows.append("**Health Watch** — belum dipautkan.")

        for key, label in (("AniList", "AniList"), ("MAL News", "MAL News")):
            status = health_results.get(key)
            if isinstance(status, Mapping) and status.get("ok") is not None:
                ok = status.get("ok") is True
                failures = failures or not ok
                detail = _short(status.get("detail") or ("available" if ok else "unavailable"), 140)
                rows.append(f"{'OK' if ok else 'FAIL'} **{label}** — {detail}")
            else:
                rows.append(f"**{label}** — API health belum disediakan oleh adapter.")

        if guild is not None and self.advanced_store is not None:
            try:
                data = await asyncio.to_thread(self.advanced_store.guild, guild.id)
                from runtime.legacy_notify import migrate_legacy_social
                migrated = migrate_legacy_social(data)
                if migrated:
                    await asyncio.to_thread(
                        self.advanced_store.update_guild_fields,
                        guild.id,
                        {"feeds": data.get("feeds") or [], "socialMigratedAt": data["socialMigratedAt"]},
                    )
                feeds = data.get("feeds") if isinstance(data.get("feeds"), list) else []
                errors = sum(bool(item.get("lastError")) for item in feeds if isinstance(item, Mapping))
                latest = max(
                    (int(item.get("lastCheckedAt") or 0) for item in feeds if isinstance(item, Mapping)),
                    default=0,
                )
                platforms = sorted({
                    str(item.get("type") or "").upper()
                    for item in feeds if isinstance(item, Mapping) and item.get("type")
                })
                failures = failures or errors > 0
                state = "FAIL" if errors else "OK" if feeds else "CHECK"
                rows.append(
                    f"{state} **Notify / Feeds** — {len(feeds)} source • "
                    f"{', '.join(platforms) if platforms else 'tiada platform'} • "
                    f"error {errors} • last poll {latest or 'belum'}"
                )
            except Exception as error:
                failures = True
                rows.append(f"FAIL **Notify / Feeds store** — {_short(error, 120)}")
        else:
            rows.append("**Notify / Feeds** — source store belum tersedia.")

        if self.telegram_bridge is not None:
            health = getattr(self.telegram_bridge, "health", None)
            stats_provider = getattr(self.telegram_bridge, "stats", None)
            try:
                tg_health = health() if callable(health) else {"ok": None, "detail": "health() tidak tersedia"}
                if inspect.isawaitable(tg_health):
                    tg_health = await tg_health
                tg_stats = stats_provider(getattr(guild, "id", None)) if callable(stats_provider) else {}
                if inspect.isawaitable(tg_stats):
                    tg_stats = await tg_stats
                tg_stats = tg_stats if isinstance(tg_stats, Mapping) else {}
                tg_ok = tg_health.get("ok") if isinstance(tg_health, Mapping) else None
                failures = failures or tg_ok is False
                label = "OK" if tg_ok is True else "FAIL" if tg_ok is False else "CHECK"
                detail = tg_health.get("detail", "status tidak diketahui") if isinstance(tg_health, Mapping) else str(tg_health)
                rows.append(
                    f"{label} **Telegram** — {_short(detail, 100)} • "
                    f"{int(tg_stats.get('bridges') or 0)} bridge • "
                    f"{int(tg_stats.get('pending') or 0)} pending"
                )
            except Exception as error:
                failures = True
                rows.append(f"FAIL **Telegram** — {_short(error, 120)}")
        else:
            rows.append("**Telegram** — belum dipautkan.")

        for name, status in health_results.items():
            if name in {"AniList", "MAL News"} or not isinstance(status, Mapping):
                continue
            ok = status.get("ok")
            label = "OK" if ok is True else "FAIL" if ok is False else "CHECK"
            failures = failures or ok is False
            detail = _short(status.get("detail") or "status tidak diketahui", 120)
            rows.append(f"{label} **{name}** — {detail}")

        embed = self.discord.Embed(
            title="Kirin • Source Health",
            description="\n".join(rows)[:4000],
            color=0xFEE75C if failures else 0x57F287,
        )
        await _respond(ctx, "", embed=embed)

    async def _backup(self, ctx: Any) -> None:
        if not await self._is_owner(ctx):
            await _respond(ctx, "Full backup hanya untuk pemilik bot kerana ia mengandungi data persistent semua server.")
            return
        await _defer(ctx)
        try:
            result = await asyncio.to_thread(create_backup, self.store.data_dir)
            buffer = result.get("buffer")
            if not isinstance(buffer, bytes) or not buffer:
                raise RuntimeError("Backup adapter tidak memulangkan fail .kbu.")
            if len(buffer) > BACKUP_DISCORD_LIMIT:
                await _respond(
                    ctx,
                    f"Backup siap tetapi terlalu besar untuk attachment Discord "
                    f"({len(buffer) / 1024 / 1024:.1f} MiB). Data tidak dipadam.",
                )
                return
            file = self.discord.File(io.BytesIO(buffer), filename=result.get("name") or "KirinBots.kbu")
            callback = getattr(ctx, "respond", None)
            if callable(callback):
                await callback(
                    f"KirinBackup universal siap: **{result.get('files', 0)} stor portable**. "
                    "Token, credential dan sesi aktif tidak dimasukkan.",
                    file=file,
                    ephemeral=bool(getattr(ctx, "is_app", False)),
                )
            else:
                await ctx.send("KirinBackup universal siap.", file=file)
        except Exception as error:
            self.logger.exception("[Notification] KirinBackup gagal.")
            await _respond(ctx, f"Backup gagal: {_short(error, 180)}")

    async def _owner_dashboard(self, ctx: Any) -> None:
        if not await self._is_owner(ctx):
            await _respond(ctx, "Owner dashboard hanya untuk pemilik bot.")
            return
        await _defer(ctx)
        stats = await self._store_call("stats")
        client = getattr(ctx, "bot", None) or self.bot
        guilds = list(getattr(client, "guilds", []) or [])
        members = sum(int(getattr(guild, "member_count", 0) or 0) for guild in guilds)
        try:
            data_bytes = await asyncio.to_thread(data_size, self.store.data_dir)
        except Exception:
            self.logger.exception("[Notification] Saiz data persistent gagal dibaca.")
            data_bytes = 0
        memory = "N/A"
        try:
            import psutil
            memory = f"{psutil.Process().memory_info().rss / 1024 / 1024:.0f} MiB RSS"
        except ImportError:
            pass
        embed = self.discord.Embed(title="Kirin Bot • Owner Dashboard", color=0x5865F2)
        embed.add_field(name="Uptime", value=human_duration((time.monotonic() - self._started_at) * 1000), inline=True)
        last_offline = stats.get("lastOfflineMs")
        embed.add_field(
            name="Last Offline",
            value="N/A" if last_offline is None else human_duration(last_offline),
            inline=True,
        )
        embed.add_field(name="Servers / Members", value=f"{len(guilds)} / {members}", inline=True)
        embed.add_field(name="Memory", value=memory, inline=True)
        embed.add_field(name="Data", value=f"{data_bytes / 1024 / 1024:.2f} MiB", inline=True)
        embed.add_field(name="Notification Queue", value=f"{stats['pending']} pending", inline=True)
        embed.add_field(
            name="Delivery",
            value=f"{stats['sent']} sent • {stats['restored']} restored • {stats['failed']} failed",
            inline=True,
        )
        await _respond(ctx, "", embed=embed)

    def register_commands(self, bot: Any, bridge: Any) -> None:
        self.bot = bot
        discord = self.discord

        @bot.bridge_group(name="quiet", description="Tetapan Quiet Hours notification", invoke_without_command=True)
        async def quiet(ctx: Any) -> None:
            if getattr(ctx, "guild", None) is None:
                await _respond(ctx, "Quiet Hours hanya tersedia dalam server.")
                return
            stats = await self._store_call("stats", ctx.guild.id)
            await _respond(ctx, f"Quiet Hours: **{self.quiet_text(ctx.guild.id)}**\nPending notification: **{stats['pending']}**")

        @quiet.command(name="status", description="Lihat Quiet Hours dan pending queue")
        async def quiet_status(ctx: Any) -> None:
            if getattr(ctx, "guild", None) is None:
                await _respond(ctx, "Quiet Hours hanya tersedia dalam server.")
                return
            stats = await self._store_call("stats", ctx.guild.id)
            await _respond(ctx, f"Quiet Hours: **{self.quiet_text(ctx.guild.id)}**\nPending notification: **{stats['pending']}**")

        @quiet.command(name="set", description="Tetapkan waktu Quiet Hours")
        @bridge.bridge_option("start", str, description="Masa mula HH:MM")
        @bridge.bridge_option("end", str, description="Masa tamat HH:MM")
        @bridge.bridge_option("timezone", str, description="Timezone IANA", required=False)
        async def quiet_set(ctx: Any, start: str, end: str, timezone: str | None = None) -> None:
            if not await self._require_manage_guild(ctx):
                return
            try:
                start_value = validate_time(start)
                end_value = validate_time(end)
                if start_value == end_value:
                    raise ValueError("Masa mula dan tamat tidak boleh sama.")
                zone = validate_timezone(timezone or self.store.quiet_config(ctx.guild.id)["timezone"])
                await self._store_call(
                    "set_quiet_hours",
                    ctx.guild.id,
                    enabled=True,
                    start=start_value,
                    end=end_value,
                    time_zone=zone,
                )
            except ValueError as error:
                await _respond(ctx, _short(error, 180))
                return
            await _respond(
                ctx,
                f"Quiet Hours **{start_value} → {end_value}** ({zone}) disimpan. "
                "Notifikasi akan masuk queue ketika tempoh ini aktif.",
            )

        @quiet.command(name="off", description="Matikan Quiet Hours")
        async def quiet_off(ctx: Any) -> None:
            if not await self._require_manage_guild(ctx):
                return
            current = self.store.quiet_config(ctx.guild.id)
            await self._store_call(
                "set_quiet_hours",
                ctx.guild.id,
                enabled=False,
                start=current["start"],
                end=current["end"],
                time_zone=current["timezone"],
            )
            await _respond(ctx, "Quiet Hours dimatikan. Pending notification akan dihantar pada flush seterusnya.")

        @quiet.command(name="flush", description="Hantar pending queue sekarang")
        async def quiet_flush(ctx: Any) -> None:
            if not await self._require_manage_guild(ctx):
                return
            await _defer(ctx)
            result = await self.flush(ctx.bot, guild_id=ctx.guild.id, force=True)
            await _respond(
                ctx,
                f"Force flush selesai: {result['sent']} dihantar • "
                f"{result['failed']} gagal • {result['expired']} expired.",
            )

        @bot.bridge_command(name="notiftest", description="Uji contoh notifikasi Kirin")
        @bridge.bridge_option(
            "source", str, description="Sumber notifikasi",
            choices=["all", "anilist", "mal", "telegram", "notify"],
        )
        @bridge.bridge_option("channel", discord.TextChannel, description="Channel sasaran", required=False)
        async def notiftest(ctx: Any, source: str, channel: Any = None) -> None:
            try:
                await self._notification_test(ctx, source, channel)
            except Exception as error:
                self.logger.exception("[Notification] Test notification gagal.")
                await _respond(ctx, f"Notification test gagal: {_short(error, 160)}")

        @bot.bridge_command(name="sources", description="Semak status sumber notification")
        async def sources(ctx: Any) -> None:
            await self._source_health(ctx)

        @bot.bridge_command(name="backup", description="Hantar KirinBackup universal kepada owner")
        async def backup(ctx: Any) -> None:
            await self._backup(ctx)

        @bot.bridge_command(name="owner", description="Dashboard operasi owner bot")
        async def owner(ctx: Any) -> None:
            await self._owner_dashboard(ctx)


def register_notification_commands(
    bot: Any,
    bridge: Any,
    store: NotificationStore,
    settings_store: SettingsWarningStore,
    logger: logging.Logger,
    *,
    discord_module: Any,
    owner_check: Any = None,
    poll_interval: float = DEFAULT_POLL_SECONDS,
    health_watch: Any = None,
    telegram_bridge: Any = None,
    advanced_store: Any = None,
) -> NotificationRuntime:
    runtime = NotificationRuntime(
        store,
        settings_store,
        logger,
        discord_module=discord_module,
        owner_check=owner_check,
        poll_interval=poll_interval,
        health_watch=health_watch,
        telegram_bridge=telegram_bridge,
        advanced_store=advanced_store,
    )
    runtime.register_commands(bot, bridge)
    return runtime
