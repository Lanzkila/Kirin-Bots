"""First-party Discord command handlers for the Pycord bridge runtime."""
from __future__ import annotations

import asyncio
import logging
import re
from collections.abc import Awaitable, Callable
from typing import Any

from core.prefix import DEFAULT_PREFIX, is_valid_prefix
from core.presence_policy import AUTO_ACTIVITIES

OwnerCheck = Callable[[int], Awaitable[bool]]


def _is_manage_guild(ctx: Any) -> bool:
    permissions = getattr(getattr(ctx, "author", None), "guild_permissions", None)
    return bool(getattr(permissions, "manage_guild", False))


async def _respond(ctx: Any, content: str) -> None:
    await ctx.respond(content, ephemeral=bool(getattr(ctx, "is_app", False)))


async async def handle_prefix_message(message: Any, store: Any) -> bool:
    """Handle the Node.js '<prefix> ke <symbol>' message shortcut."""
    guild = getattr(message, "guild", None)
    guild_id = getattr(guild, "id", None)
    if guild_id is None:
        return False

    content = getattr(message, "content", "")
    if not isinstance(content, str):
        return False

    current = await asyncio.to_thread(store.get_prefix, guild_id, DEFAULT_PREFIX)
    current = current if isinstance(current, str) and current else DEFAULT_PREFIX
    matched = re.fullmatch(
        rf"{re.escape(current)}\s+ke\s+(\S{{1,3}})",
        content.strip(),
        flags=re.IGNORECASE,
    )
    if matched is None:
        return False

    reply = getattr(message, "reply", None)
    if not callable(reply):
        return True
    permissions = getattr(getattr(message, "author", None), "guild_permissions", None)
    if not bool(getattr(permissions, "manage_guild", False)):
        await reply("❌ Hanya ahli dengan permission Manage Server boleh menukar prefix.")
        return True

    next_prefix = matched.group(1)
    if not is_valid_prefix(next_prefix):
        await reply("❌ Gunakan 1–3 simbol tanpa huruf, nombor atau ruang. Contoh: = atau !!.")
        return True

    await asyncio.to_thread(store.set_prefix, guild_id, next_prefix)
    await reply(
        f"✅ Prefix bot ditukar daripada {current} kepada {next_prefix}. "
        f"Contoh command muzik: {next_prefix}p nama lagu."
    )
    return True


def _presence_owner_guard(ctx: Any, is_owner: OwnerCheck) -> bool:
    if getattr(ctx, "guild", None) is None:
        await _respond(ctx, "❌ Command Presence hanya boleh digunakan dalam server Discord.")
        return False
    author_id = getattr(getattr(ctx, "author", None), "id", None)
    if author_id is not None:
        try:
            if await is_owner(int(author_id)):
                return True
        except (TypeError, ValueError):
            pass
    await _respond(ctx, "❌ Command Presence hanya boleh digunakan oleh pemilik bot.")
    return False


def _presence_status(manager: Any) -> str:
    config = manager.config
    effective = manager.current_activity()
    if config["mode"] == "manual":
        label = "Manual"
    elif effective.get("source") == "runtime":
        label = f"Auto • {effective.get('state', 'idle')}"
    elif effective.get("source") == "chat":
        label = f"Auto • Chat • {effective.get('state', 'chat')}"
    else:
        label = "Auto • Idle rotation"

    tick = chr(96)

    def safe_code(value: object) -> str:
        return str(value).replace(tick, "'")

    rotation = " → ".join(
        f"{tick}{item['type']}: {safe_code(item['text'])}{tick}"
        for item in AUTO_ACTIVITIES
    )
    manual = config["manual"]
    return (
        "**Discord Presence • Global Bot**\n"
        f"Mode: **{label}**\n"
        f"Activity semasa: **{effective['type'].title()}** · {tick}{safe_code(effective['text'])}{tick}\n"
        f"Auto rotation: **{'ON' if config['mode'] == 'auto' else 'OFF'}** · {config['auto']['intervalSeconds']} saat\n"
        f"Runtime: **{'ON' if manager.running else 'OFF'}**\n"
        f"Manual tersimpan: **{manual['type']}** · {tick}{safe_code(manual['text'])}{tick}\n"
        f"Rotation idle: {rotation}"
    )


def register_core_commands(
    bot: Any,
    bridge: Any,
    store: Any,
    presence: Any,
    is_owner: OwnerCheck,
    logger: logging.Logger,
) -> None:
    """Register shared slash/prefix commands for the initial Python runtime."""

    @bot.bridge_command(name="ping", description="Semak respons bot")
    async def ping(ctx: Any) -> None:
        latency = getattr(bot, "latency", 0.0)
        milliseconds = max(0, round(float(latency or 0.0) * 1000))
        await _respond(ctx, f"Pong! Gateway: **{milliseconds} ms**.")

    @bot.bridge_group(
        name="prefix",
        description="Lihat atau tukar simbol command bot",
        invoke_without_command=True,
    )
    @bridge.map_to("show")
    async def prefix(ctx: Any) -> None:
        guild = getattr(ctx, "guild", None)
        guild_id = getattr(guild, "id", None)
        if guild_id is None:
            await _respond(ctx, f"Prefix default bot ialah {DEFAULT_PREFIX}.")
            return
        value = await asyncio.to_thread(store.get_prefix, guild_id, DEFAULT_PREFIX)
        await _respond(
            ctx,
            f"ℹ️ Prefix server ini ialah {value}. Contoh: {value}p nama lagu.",
        )

    @prefix.command(name="set", description="Tukar simbol prefix bot")
    @bridge.bridge_option(
        "symbol", str,
        description="Gunakan 1–3 simbol, contoh = atau !!",
        min_length=1,
        max_length=3,
    )
    async def prefix_set(ctx: Any, symbol: str) -> None:
        guild_id = getattr(getattr(ctx, "guild", None), "id", None)
        if guild_id is None:
            await _respond(ctx, "❌ Prefix hanya boleh ditukar dalam server.")
            return
        if not _is_manage_guild(ctx):
            await _respond(ctx, "❌ Command ini memerlukan permission Manage Server.")
            return
        if not is_valid_prefix(symbol):
            await _respond(
                ctx,
                "❌ Gunakan 1–3 simbol tanpa huruf, nombor atau ruang. Contoh: = atau !!.",
            )
            return
        old = await asyncio.to_thread(store.get_prefix, guild_id, DEFAULT_PREFIX)
        await asyncio.to_thread(store.set_prefix, guild_id, symbol)
        await _respond(ctx, f"✅ Prefix ditukar daripada {old} kepada {symbol}.")

    @prefix.command(name="reset", description="Kembalikan prefix kepada simbol default")
    async def prefix_reset(ctx: Any) -> None:
        guild_id = getattr(getattr(ctx, "guild", None), "id", None)
        if guild_id is None:
            await _respond(ctx, "❌ Prefix hanya boleh direset dalam server.")
            return
        if not _is_manage_guild(ctx):
            await _respond(ctx, "❌ Command ini memerlukan permission Manage Server.")
            return
        old = await asyncio.to_thread(store.get_prefix, guild_id, DEFAULT_PREFIX)
        await asyncio.to_thread(store.set_prefix, guild_id, DEFAULT_PREFIX)
        await _respond(ctx, f"✅ Prefix dikembalikan daripada {old} kepada {DEFAULT_PREFIX}.")

    @bot.bridge_group(
        name="presence",
        description="Tetapkan Discord Activity bot secara global",
        invoke_without_command=True,
    )
    @bridge.map_to("status")
    async def presence_status(ctx: Any) -> None:
        if not await _presence_owner_guard(ctx, is_owner):
            return
        await _respond(ctx, _presence_status(presence))

    @presence_status.command(name="set", description="Tetapkan satu Activity manual")
    @bridge.bridge_option(
        "activity_type", str,
        description="Jenis Activity",
        choices=["playing", "listening", "watching", "competing"],
    )
    @bridge.bridge_option(
        "text", str,
        description="Teks Activity",
        min_length=1,
        max_length=128,
    )
    async def presence_set(ctx: Any, activity_type: str, text: str) -> None:
        if not await _presence_owner_guard(ctx, is_owner):
            return
        try:
            await presence.set_manual(activity_type, text)
        except (TypeError, ValueError) as error:
            await _respond(ctx, f"❌ {error}")
            return
        safe_text = text.replace(chr(96), "'")
        await _respond(
            ctx,
            f"✅ Presence manual ditetapkan: **{activity_type.title()}** · {chr(96)}{safe_text}{chr(96)}. "
            "Auto rotation dimatikan. Tetapan ini digunakan untuk semua server.",
        )

    @presence_status.command(name="auto", description="Hidup atau matikan Auto Presence")
    @bridge.bridge_option("state", str, description="Keadaan Auto", choices=["on", "off"])
    @bridge.bridge_option(
        "interval", int,
        description="Sela pertukaran idle, 30–3600 saat",
        min_value=30,
        max_value=3600,
        required=False,
    )
    async def presence_auto(ctx: Any, state: str, interval: int | None = None) -> None:
        if not await _presence_owner_guard(ctx, is_owner):
            return
        selected_state = str(state or "").strip().lower()
        if selected_state not in {"on", "off"}:
            await _respond(ctx, "❌ Keadaan Auto mesti ON atau OFF.")
            return
        enabled = selected_state == "on"
        try:
            interval_seconds = await presence.set_auto(enabled, interval)
        except (TypeError, ValueError) as error:
            await _respond(ctx, f"❌ {error}")
            return
        if enabled:
            await _respond(
                ctx,
                "✅ Auto Presence **ON**. Activity idle bertukar setiap "
                f"**{interval_seconds} saat**. Semasa muzik, Voice reconnect "
                "atau aktiviti chat, Activity mengikut keadaan sebenar. Tetapan ini global.",
            )
        else:
            await _respond(ctx, "✅ Auto Presence **OFF**. Bot kembali menggunakan Activity manual terakhir.")

    @presence_status.command(name="reset", description="Kembalikan Activity kepada Playing /help")
    async def presence_reset(ctx: Any) -> None:
        if not await _presence_owner_guard(ctx, is_owner):
            return
        await presence.reset()
        await _respond(ctx, "✅ Presence direset kepada **Playing /help**. Auto rotation dimatikan.")

    logger.info("Registered initial Pycord commands: ping, prefix, presence.")
