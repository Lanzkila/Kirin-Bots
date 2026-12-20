"""Admin, config transfer and changelog commands ported from Node.js."""
from __future__ import annotations

import asyncio
import copy
import io
import json
import logging
import platform
import re
import tracemalloc
from collections.abc import Mapping
from datetime import datetime, timezone
from typing import Any

from runtime.commands import _is_manage_guild
from runtime.system_commands import _memory_mb

CONFIG_FORMAT = "kirin-bot-config"
CONFIG_VERSION = 1
MAX_CONFIG_BYTES = 2 * 1024 * 1024
_ADVANCED_FIELDS = (
    "aiChannelId", "tempCreatorId", "feeds", "anime", "malNews", "social",
)
_SENSITIVE_KEY = re.compile(
    r"(?:token|password|passwd|secret|credential|api[_-]?key|client[_-]?secret)$",
    re.IGNORECASE,
)


def _safe_text(value: object, limit: int = 1000) -> str:
    text = " ".join(str(value or "").replace("@", "@\u200b").split())
    return text if len(text) <= limit else text[: max(0, limit - 1)].rstrip() + "…"


def _strip_sensitive(value: Any) -> Any:
    """Copy JSON-compatible data while excluding secret-like property names."""
    if isinstance(value, Mapping):
        return {
            str(key): _strip_sensitive(item)
            for key, item in value.items()
            if not _SENSITIVE_KEY.search(str(key).replace(" ", ""))
        }
    if isinstance(value, list):
        return [_strip_sensitive(item) for item in value]
    return copy.deepcopy(value)


def build_config_payload(
    guild_id: object,
    *,
    core: Mapping[str, Any],
    music: Mapping[str, Any],
    features: Mapping[str, Any],
    advanced: Mapping[str, Any],
    exported_at: datetime | None = None,
) -> dict[str, Any]:
    """Build the Node.js version-1 export envelope, without bot credentials."""
    stamp = exported_at or datetime.now(timezone.utc)
    if stamp.tzinfo is None:
        stamp = stamp.replace(tzinfo=timezone.utc)
    selected_advanced = {
        key: copy.deepcopy(advanced.get(key))
        for key in _ADVANCED_FIELDS
    }
    return {
        "format": CONFIG_FORMAT,
        "version": CONFIG_VERSION,
        "guildId": str(guild_id),
        "exportedAt": stamp.astimezone(timezone.utc).isoformat().replace("+00:00", "Z"),
        "core": _strip_sensitive(core),
        "music": _strip_sensitive(music),
        "features": _strip_sensitive(features),
        "advanced": _strip_sensitive(selected_advanced),
    }


def _unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"Config mengandungi kunci JSON pendua: {key}.")
        result[key] = value
    return result


def _reject_json_constant(value: str) -> None:
    raise ValueError(f"Nilai JSON bukan standard tidak dibenarkan: {value}.")


def parse_config_payload(data: bytes) -> dict[str, Any]:
    """Decode a bounded, duplicate-free config and validate every store section."""
    if not isinstance(data, bytes) or not data:
        raise ValueError("Fail config kosong atau tidak sah.")
    if len(data) > MAX_CONFIG_BYTES:
        raise ValueError("Fail config melebihi had 2 MiB.")
    try:
        decoded = data.decode("utf-8-sig")
        payload = json.loads(
            decoded,
            object_pairs_hook=_unique_object,
            parse_constant=_reject_json_constant,
        )
    except (UnicodeDecodeError, json.JSONDecodeError, RecursionError) as error:
        raise ValueError("Fail config bukan JSON UTF-8 yang sah.") from error

    if not isinstance(payload, dict) or payload.get("format") != CONFIG_FORMAT:
        raise ValueError("Format config bukan Kirin Bot config.")
    version = payload.get("version")
    if isinstance(version, bool) or version != CONFIG_VERSION:
        raise ValueError("Versi config tidak disokong.")

    for key in ("core", "music", "features", "advanced"):
        value = payload.get(key)
        if value is not None and not isinstance(value, Mapping):
            raise ValueError(f"Bahagian config '{key}' mesti berupa objek JSON.")

    features = payload.get("features")
    if isinstance(features, Mapping):
        for key in ("settings", "roleMenus"):
            value = features.get(key)
            if value is not None and not isinstance(value, Mapping):
                raise ValueError(f"features.{key} mesti berupa objek JSON.")

    advanced = payload.get("advanced")
    if isinstance(advanced, Mapping):
        for key in ("aiChannelId", "tempCreatorId"):
            value = advanced.get(key)
            if value is not None and (
                not str(value).isdigit() or len(str(value)) > 20 or int(value) <= 0
            ):
                raise ValueError(f"advanced.{key} mesti ID Discord yang sah atau null.")
        for key in ("feeds", "social"):
            value = advanced.get(key)
            if value is not None and (
                not isinstance(value, list)
                or any(not isinstance(item, Mapping) for item in value)
            ):
                raise ValueError(f"advanced.{key} mesti berupa senarai objek JSON.")
        for key in ("anime", "malNews"):
            value = advanced.get(key)
            if value is not None and not isinstance(value, Mapping):
                raise ValueError(f"advanced.{key} mesti berupa objek JSON atau null.")

    return {
        "format": CONFIG_FORMAT,
        "version": CONFIG_VERSION,
        "guildId": _safe_text(payload.get("guildId"), 32),
        "exportedAt": _safe_text(payload.get("exportedAt"), 48),
        "core": _strip_sensitive(payload.get("core") or {}),
        "music": _strip_sensitive(payload.get("music") or {}),
        "features": _strip_sensitive(payload.get("features") or {}),
        "advanced": _strip_sensitive(payload.get("advanced") or {}),
    }


def apply_config_payload(
    guild_id: object,
    payload: Mapping[str, Any],
    *,
    settings_store: Any,
    music_store: Any,
    feature_store: Any,
    advanced_store: Any,
) -> None:
    """Apply a prevalidated config to the current guild using existing stores."""
    gid = str(guild_id)
    core = payload.get("core")
    music = payload.get("music")
    features = payload.get("features")
    advanced = payload.get("advanced")

    if isinstance(core, Mapping):
        settings_store.update_settings(gid, core)
    if isinstance(music, Mapping):
        music_store.update_settings(gid, music)
    if isinstance(features, Mapping):
        feature_store.import_guild(gid, features)
    if isinstance(advanced, Mapping):
        patch = {
            key: copy.deepcopy(advanced[key])
            for key in _ADVANCED_FIELDS
            if key in advanced
        }
        if patch:
            advanced_store.update_guild_fields(gid, patch)


async def _reply(
    ctx: Any,
    discord: Any,
    content: str | None = None,
    *,
    embed: Any = None,
    file: Any = None,
    ephemeral: bool = True,
) -> None:
    kwargs: dict[str, Any] = {
        "allowed_mentions": discord.AllowedMentions.none(),
    }
    if bool(getattr(ctx, "is_app", False)):
        kwargs["ephemeral"] = bool(ephemeral)
    if embed is not None:
        kwargs["embed"] = embed
    if file is not None:
        kwargs["file"] = file
    await ctx.respond(content, **kwargs)


async def _defer(ctx: Any) -> None:
    if bool(getattr(ctx, "is_app", False)) and callable(getattr(ctx, "defer", None)):
        await ctx.defer(ephemeral=True)


async def _is_owner(ctx: Any, owner_check: Any, logger: logging.Logger) -> bool:
    author_id = getattr(getattr(ctx, "author", None), "id", None)
    if author_id is None or not callable(owner_check):
        return False
    try:
        result = owner_check(int(author_id))
        if hasattr(result, "__await__"):
            result = await result
        return bool(result)
    except (TypeError, ValueError):
        return False
    except Exception:
        logger.exception("[Admin] Pemeriksaan owner gagal.")
        return False


def _changelog_embed(discord: Any) -> Any:
    embed = discord.Embed(
        title="📝 Kirin Bot • Changelog",
        description="\n".join([
            "**Music** — request channel, 24/7 voice, vote skip, FFmpeg presets, resume session, user stats.",
            "**Anime** — character, seiyuu, random anime, local watchlist, release countdown.",
            "**Community** — suggestions, ticket/support, self role menu, temporary roles.",
            "**Moderation** — case IDs + AutoMod toggles.",
            "**System** — config export/import, owner console, health watch.",
            "**MAL** — command carian MAL kekal dibuang; MAL News sahaja dikekalkan.",
        ]),
        color=0x5865F2,
    )
    embed.set_footer(text="Kirin Discord Bot • feature batch")
    return embed


def register_admin_commands(
    bot: Any,
    bridge: Any,
    *,
    settings_store: Any,
    music_store: Any,
    feature_store: Any,
    advanced_store: Any,
    music_queue: Any,
    health_watch: Any,
    owner_check: Any,
    logger: logging.Logger,
    discord_module: Any,
) -> None:
    """Register config transfer, changelog and the owner-only bot console."""
    discord = discord_module

    @bot.bridge_group(
        name="config",
        description="Backup/restore tetapan bot untuk server ini",
        invoke_without_command=True,
    )
    async def config(ctx: Any) -> None:
        await _reply(
            ctx, discord,
            "Gunakan /config export untuk muat turun atau /config import untuk pulihkan tetapan.",
        )

    @config.command(name="export", description="Export config server sebagai JSON")
    async def config_export(ctx: Any) -> None:
        guild = getattr(ctx, "guild", None)
        if guild is None:
            await _reply(ctx, discord, "❌ Config hanya boleh diexport dalam server.")
            return
        if not _is_manage_guild(ctx):
            await _reply(ctx, discord, "❌ Command ini memerlukan permission Manage Server.")
            return
        try:
            core, music, features, advanced = await asyncio.gather(
                asyncio.to_thread(settings_store.get_settings, guild.id),
                asyncio.to_thread(music_store.settings, guild.id),
                asyncio.to_thread(feature_store.export_guild, guild.id),
                asyncio.to_thread(advanced_store.guild, guild.id),
            )
            payload = build_config_payload(
                guild.id, core=core, music=music, features=features, advanced=advanced,
            )
            data = json.dumps(
                payload, ensure_ascii=False, indent=2, allow_nan=False,
            ).encode("utf-8")
            if len(data) > MAX_CONFIG_BYTES:
                raise ValueError("Config server melebihi had export 2 MiB.")
            filename = f"kirin-config-{_safe_text(guild.id, 24)}.json"
            file = discord.File(io.BytesIO(data), filename=filename)
            await _reply(
                ctx,
                discord,
                "✅ Config server diexport. Fail ini tidak mengandungi token/password.",
                file=file,
            )
        except Exception as error:
            logger.exception("[Admin] Config export gagal.")
            await _reply(ctx, discord, f"❌ Export config gagal: {_safe_text(error, 180)}")

    @config.command(name="import", description="Import config JSON yang diexport daripada Kirin Bot")
    @bridge.bridge_option(
        "file", discord.Attachment,
        description="Fail JSON daripada arahan config export",
        required=True,
    )
    async def config_import(ctx: Any, file: Any) -> None:
        guild = getattr(ctx, "guild", None)
        if guild is None:
            await _reply(ctx, discord, "❌ Config hanya boleh diimport dalam server.")
            return
        if not _is_manage_guild(ctx):
            await _reply(ctx, discord, "❌ Command ini memerlukan permission Manage Server.")
            return
        filename = str(
            getattr(file, "filename", None) or getattr(file, "name", "")
        ).strip()
        if not filename.lower().endswith(".json"):
            await _reply(ctx, discord, "❌ Gunakan fail JSON daripada arahan config export.")
            return
        size = getattr(file, "size", None)
        if isinstance(size, int) and size > MAX_CONFIG_BYTES:
            await _reply(ctx, discord, "❌ Fail config melebihi had 2 MiB.")
            return
        reader = getattr(file, "read", None)
        if not callable(reader):
            await _reply(ctx, discord, "❌ Lampiran tidak dapat dibaca.")
            return
        try:
            await _defer(ctx)
            raw = await reader()
            payload = parse_config_payload(raw)
            await asyncio.to_thread(
                apply_config_payload,
                guild.id,
                payload,
                settings_store=settings_store,
                music_store=music_store,
                feature_store=feature_store,
                advanced_store=advanced_store,
            )
            await _reply(
                ctx, discord,
                "✅ Config berjaya diimport ke server ini. Token, password dan credential tidak diimport.",
            )
        except ValueError as error:
            await _reply(ctx, discord, f"❌ {_safe_text(error, 200)}")
        except Exception as error:
            logger.exception("[Admin] Config import gagal.")
            await _reply(
                ctx, discord,
                f"❌ Import config gagal: {_safe_text(error, 180)}. Semak log sebelum cuba semula.",
            )

    @bot.bridge_command(name="changelog", description="Lihat perubahan versi Kirin Bot")
    async def changelog(ctx: Any) -> None:
        await _reply(ctx, discord, embed=_changelog_embed(discord), ephemeral=False)

    @bot.bridge_group(
        name="bot",
        description="Owner console Kirin Bot",
        invoke_without_command=True,
    )
    async def bot_console(ctx: Any) -> None:
        if not await _is_owner(ctx, owner_check, logger):
            await _reply(ctx, discord, "❌ Owner console hanya untuk pemilik bot.")
            return
        await _reply(
            ctx, discord,
            "Gunakan /bot diagnostics, /bot cleanup, /bot cache atau /bot reload.",
        )

    async def owner_guard(ctx: Any) -> bool:
        if await _is_owner(ctx, owner_check, logger):
            return True
        await _reply(ctx, discord, "❌ Owner console hanya untuk pemilik bot.")
        return False

    @bot_console.command(name="cleanup", description="Bersihkan rekod suggestion lama")
    async def bot_cleanup(ctx: Any) -> None:
        if not await owner_guard(ctx):
            return
        try:
            removed = await asyncio.to_thread(feature_store.cleanup)
            await _reply(ctx, discord, f"✅ Cleanup selesai. {removed} rekod lama dibuang.")
        except Exception as error:
            logger.exception("[Admin] Cleanup gagal.")
            await _reply(ctx, discord, f"❌ Cleanup gagal: {_safe_text(error, 180)}")

    @bot_console.command(name="reload", description="Reload config store tanpa restart")
    async def bot_reload(ctx: Any) -> None:
        if not await owner_guard(ctx):
            return
        try:
            await asyncio.gather(
                asyncio.to_thread(feature_store.reload),
                asyncio.to_thread(music_store.reload),
            )
            await _reply(
                ctx, discord,
                "✅ Config store dimuat semula. Ini bukan hot-reload source code.",
            )
        except Exception as error:
            logger.exception("[Admin] Store reload gagal.")
            await _reply(ctx, discord, f"❌ Reload gagal: {_safe_text(error, 180)}")

    @bot_console.command(name="cache", description="Lihat ringkasan cache dan memory")
    async def bot_cache(ctx: Any) -> None:
        if not await owner_guard(ctx):
            return
        rss = _memory_mb()
        heap = None
        if tracemalloc.is_tracing():
            current, _peak = tracemalloc.get_traced_memory()
            heap = current / (1024.0 * 1024.0)
        try:
            stats = music_queue.stats()
        except Exception:
            logger.exception("[Admin] Music queue stats gagal dibaca.")
            stats = {}
        voice_clients = getattr(bot, "voice_clients", ()) or ()
        try:
            connected = len(voice_clients)
        except TypeError:
            connected = 0
        embed = discord.Embed(title="🧠 Cache / Memory", color=0x5865F2)
        embed.add_field(name="RSS", value=f"{rss:.0f} MB" if rss is not None else "Tidak tersedia", inline=True)
        embed.add_field(name="Python Heap", value=f"{heap:.1f} MB" if heap is not None else "Tidak dijejak", inline=True)
        embed.add_field(name="Music States", value=str(stats.get("guilds", 0)), inline=True)
        embed.add_field(name="Playing", value=str(stats.get("playing", 0)), inline=True)
        embed.add_field(name="Queued", value=str(stats.get("queued", 0)), inline=True)
        embed.add_field(name="Connected", value=str(connected), inline=True)
        await _reply(ctx, discord, embed=embed)

    @bot_console.command(name="diagnostics", description="Diagnostik dependency dan health")
    async def bot_diagnostics(ctx: Any) -> None:
        if not await owner_guard(ctx):
            return
        state = getattr(health_watch, "state", {})
        rows = []
        if isinstance(state, Mapping):
            for key, item in state.items():
                if not isinstance(item, Mapping):
                    continue
                status = "✅" if item.get("ok") is True else "❌" if item.get("ok") is False else "⏳"
                rows.append(
                    f"{status} **{_safe_text(key, 80)}** — "
                    f"{_safe_text(item.get('detail') or 'Belum diperiksa', 180)}"
                )
        embed = discord.Embed(
            title="🩺 Owner Diagnostics",
            description="\n".join(rows)[:3800] or "Health check belum berjalan.",
            color=0x5865F2,
        )
        embed.add_field(name="Python", value=platform.python_version(), inline=True)
        embed.add_field(
            name="Pycord",
            value=f"v{_safe_text(getattr(discord, '__version__', 'Unknown'), 40)}",
            inline=True,
        )
        await _reply(ctx, discord, embed=embed)


__all__ = [
    "CONFIG_FORMAT",
    "CONFIG_VERSION",
    "MAX_CONFIG_BYTES",
    "apply_config_payload",
    "build_config_payload",
    "parse_config_payload",
    "register_admin_commands",
]
