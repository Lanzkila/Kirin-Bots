"""System status and Discord profile commands ported from the Node runtime."""
from __future__ import annotations

import logging
import math
import os
import platform
import time
from datetime import datetime
from pathlib import Path
from typing import Any

from core.prefix import DEFAULT_PREFIX
from .bridge_helpers import grouped_bridge_command


def _safe(value: object, limit: int = 300) -> str:
    text = " ".join(str(value or "").replace("@", "@\u200b").split())
    return text if len(text) <= limit else text[: max(0, limit - 1)].rstrip() + "…"


def _relative_timestamp(value: Any) -> str:
    if not isinstance(value, datetime):
        return "Tidak diketahui"
    try:
        timestamp = int(value.timestamp())
    except (OverflowError, OSError, TypeError, ValueError):
        return "Tidak diketahui"
    return f"<t:{timestamp}:R>"


def _avatar_url(user: Any) -> str | None:
    avatar = getattr(user, "display_avatar", None) or getattr(user, "avatar", None)
    url = getattr(avatar, "url", None)
    if not url and callable(getattr(avatar, "replace", None)):
        try:
            url = avatar.replace(size=4096).url
        except (AttributeError, TypeError, ValueError):
            url = None
    return str(url) if url else None


def _memory_mb() -> float | None:
    """Read resident memory using native OS sources without adding dependencies."""
    try:
        for line in Path("/proc/self/status").read_text(encoding="ascii").splitlines():
            if line.startswith("VmRSS:"):
                return max(0.0, float(line.split()[1]) / 1024.0)
    except (OSError, ValueError, IndexError):
        pass

    if os.name == "nt":
        try:
            import ctypes
            from ctypes import wintypes

            class ProcessMemoryCounters(ctypes.Structure):
                _fields_ = [
                    ("cb", wintypes.DWORD),
                    ("PageFaultCount", wintypes.DWORD),
                    ("PeakWorkingSetSize", ctypes.c_size_t),
                    ("WorkingSetSize", ctypes.c_size_t),
                    ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                    ("PagefileUsage", ctypes.c_size_t),
                    ("PeakPagefileUsage", ctypes.c_size_t),
                ]

            counters = ProcessMemoryCounters()
            counters.cb = ctypes.sizeof(ProcessMemoryCounters)
            kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
            psapi = ctypes.WinDLL("psapi", use_last_error=True)
            kernel32.GetCurrentProcess.restype = wintypes.HANDLE
            psapi.GetProcessMemoryInfo.argtypes = (
                wintypes.HANDLE,
                ctypes.POINTER(ProcessMemoryCounters),
                wintypes.DWORD,
            )
            psapi.GetProcessMemoryInfo.restype = wintypes.BOOL
            process = kernel32.GetCurrentProcess()
            ok = psapi.GetProcessMemoryInfo(
                process, ctypes.byref(counters), counters.cb,
            )
            if ok:
                return max(0.0, counters.WorkingSetSize / (1024.0 * 1024.0))
        except (AttributeError, OSError, TypeError, ValueError):
            return None
    return None


def _uptime_text(seconds: object) -> str:
    try:
        value = max(0, int(float(seconds)))
    except (TypeError, ValueError, OverflowError):
        value = 0
    days, value = divmod(value, 86400)
    hours, value = divmod(value, 3600)
    minutes = value // 60
    return " ".join(part for part in (
        f"{days}h" if days else "",
        f"{hours}j" if hours else "",
        f"{minutes}m",
    ) if part)


def _health_label(state: Any, key: str) -> str:
    item = state.get(key) if isinstance(state, dict) else None
    if not isinstance(item, dict) or item.get("ok") is None:
        return "⏳ Belum diperiksa"
    prefix = "✅" if item.get("ok") is True else "❌"
    detail = _safe(item.get("detail") or ("OK" if item.get("ok") else "Gagal"), 900)
    return f"{prefix} {detail}"


def _status_embed(bot: Any, discord: Any, *, now: float | None = None) -> Any:
    current = time.monotonic() if now is None else now
    started = getattr(bot, "_kirin_started_monotonic", current)
    uptime = _uptime_text(max(0.0, current - started))
    latency = getattr(bot, "latency", None)
    try:
        ping_ms = max(0.0, float(latency) * 1000.0)
        ping_text = f"{ping_ms:.0f} ms" if math.isfinite(ping_ms) else "Tidak tersedia"
    except (TypeError, ValueError, OverflowError):
        ping_text = "Tidak tersedia"

    snapshot_provider = getattr(bot, "_kirin_music_snapshot", None)
    try:
        snapshot = snapshot_provider() if callable(snapshot_provider) else {}
    except Exception:
        snapshot = {}
    if not isinstance(snapshot, dict):
        snapshot = {}
    music_state = _safe(snapshot.get("state") or "idle", 24).title()
    title = _safe(snapshot.get("title"), 90)
    voice_clients = getattr(bot, "voice_clients", ()) or ()
    try:
        voice_count = len(voice_clients)
    except TypeError:
        voice_count = 0
    music_value = f"{music_state} · {title}" if title else music_state
    music_value += f"\n{voice_count} sambungan voice"

    health_runtime = getattr(bot, "_kirin_healthwatch", None)
    health = getattr(health_runtime, "state", {})
    memory = _memory_mb()
    pycord_version = str(getattr(discord, "__version__", "Unknown"))
    embed = discord.Embed(title="🩺 Kirin Bot Status", color=0x57F287)
    embed.add_field(name="Discord Ping", value=ping_text, inline=True)
    embed.add_field(name="Uptime", value=uptime, inline=True)
    embed.add_field(name="RAM", value=f"{memory:.1f} MB" if memory is not None else "Tidak tersedia", inline=True)
    embed.add_field(name="Python", value=platform.python_version(), inline=True)
    embed.add_field(name="Pycord", value=f"v{_safe(pycord_version, 50)}", inline=True)
    embed.add_field(name="Music", value=music_value[:1024], inline=False)
    embed.add_field(name="yt-dlp", value=_health_label(health, "yt-dlp"), inline=False)
    embed.add_field(name="FFmpeg", value=_health_label(health, "ffmpeg"), inline=False)
    embed.add_field(name="AniList Health", value=_health_label(health, "anilist"), inline=True)
    embed.add_field(name="MAL News Health", value=_health_label(health, "mal-news"), inline=True)
    embed.timestamp = datetime.now().astimezone()
    return embed


async def _send(ctx: Any, discord: Any, *, embed: Any, ephemeral: bool = True) -> None:
    response = getattr(ctx, "respond", None)
    if callable(response):
        await response(
            embed=embed,
            ephemeral=bool(ephemeral and getattr(ctx, "is_app", False)),
            allowed_mentions=discord.AllowedMentions.none(),
        )
        return
    sender = getattr(ctx, "send", None)
    if not callable(sender):
        raise RuntimeError("Context Discord tidak menyediakan kaedah menghantar mesej.")
    await sender(embed=embed, allowed_mentions=discord.AllowedMentions.none())


async def _resolve_member(guild: Any, user: Any) -> Any:
    if guild is None:
        return None
    getter = getattr(guild, "get_member", None)
    member = getter(user.id) if callable(getter) else None
    if member is not None:
        return member
    fetcher = getattr(guild, "fetch_member", None)
    if callable(fetcher):
        try:
            return await fetcher(user.id)
        except Exception:
            return None
    return None


def register_system_commands(
    bot: Any,
    bridge: Any,
    logger: logging.Logger,
    *,
    discord_module: Any,
) -> None:
    """Register Node-compatible system and profile command equivalents."""
    discord = discord_module

    @bot.bridge_group(
        name="system",
        description="Status bot dan maklumat Discord",
        invoke_without_command=True,
    )
    @bridge.map_to("help")
    async def system(ctx: Any) -> None:
        message = "Gunakan /system status, /system userinfo, /system serverinfo atau /system avatar."
        if bool(getattr(ctx, "is_app", False)):
            await ctx.respond(message, ephemeral=True)
        else:
            await ctx.send(message)

    def system_command(name: str, description: str):
        return grouped_bridge_command(bot, system, name=name, description=description)

    @system_command(name="status", description="Semak status dan dependency utama bot")
    async def status(ctx: Any) -> None:
        if getattr(ctx, "guild", None) is None:
            await ctx.respond("❌ Command ini hanya boleh digunakan dalam server.")
            return
        await _send(ctx, discord, embed=_status_embed(bot, discord), ephemeral=True)

    @system_command(name="userinfo", description="Maklumat pengguna")
    @bridge.bridge_option("user", discord.User, description="Kosong = diri sendiri", required=False)
    async def userinfo(ctx: Any, user: Any = None) -> None:
        guild = getattr(ctx, "guild", None)
        if guild is None:
            await ctx.respond("❌ Command ini hanya boleh digunakan dalam server.")
            return
        target = user or ctx.author
        member = await _resolve_member(guild, target)
        display_name = getattr(member, "display_name", None) or getattr(target, "global_name", None) or getattr(target, "name", "Pengguna")
        embed = discord.Embed(title=_safe(display_name, 240), color=0x5865F2)
        avatar = _avatar_url(member or target)
        if avatar:
            embed.set_thumbnail(url=avatar)
        embed.add_field(name="User ID", value=_safe(getattr(target, "id", "Unknown"), 32), inline=True)
        embed.add_field(name="Akaun dibuat", value=_relative_timestamp(getattr(target, "created_at", None)), inline=True)
        embed.add_field(name="Masuk server", value=_relative_timestamp(getattr(member, "joined_at", None)), inline=True)
        await _send(ctx, discord, embed=embed, ephemeral=False)

    @system_command(name="serverinfo", description="Maklumat server")
    async def serverinfo(ctx: Any) -> None:
        guild = getattr(ctx, "guild", None)
        if guild is None:
            await ctx.respond("❌ Command ini hanya boleh digunakan dalam server.")
            return
        embed = discord.Embed(title=_safe(getattr(guild, "name", "Discord Server"), 240), color=0x5865F2)
        icon = getattr(getattr(guild, "icon", None), "url", None)
        if icon:
            embed.set_thumbnail(url=icon)
        embed.add_field(name="Server ID", value=_safe(getattr(guild, "id", "Unknown"), 32), inline=True)
        embed.add_field(name="Ahli", value=str(max(0, int(getattr(guild, "member_count", 0) or 0))), inline=True)
        embed.add_field(name="Dibuat", value=_relative_timestamp(getattr(guild, "created_at", None)), inline=True)
        await _send(ctx, discord, embed=embed, ephemeral=False)

    @system_command(name="avatar", description="Lihat gambar profil ahli Discord")
    @bridge.bridge_option("user", discord.User, description="Ahli pilihan; kosong untuk diri sendiri", required=False)
    async def avatar(ctx: Any, user: Any = None) -> None:
        target = user or ctx.author
        member = await _resolve_member(getattr(ctx, "guild", None), target)
        display_name = getattr(member, "display_name", None) or getattr(target, "global_name", None) or getattr(target, "name", "Pengguna")
        image_url = _avatar_url(member or target)
        if not image_url:
            await ctx.respond("❌ Avatar pengguna ini tidak tersedia.")
            return
        embed = discord.Embed(title=f"Avatar {_safe(display_name, 180)}", url=image_url, color=0x5865F2)
        embed.set_image(url=image_url)
        embed.set_footer(text=f"User ID: {_safe(getattr(target, 'id', 'Unknown'), 32)}")
        await _send(ctx, discord, embed=embed, ephemeral=False)

    logger.info("Registered /system group (status, userinfo, serverinfo, avatar); legacy prefix aliases retained.")
