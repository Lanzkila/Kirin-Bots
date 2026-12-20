"""Throttled Discord Error Log reporter for the Python runtime."""
from __future__ import annotations

import asyncio
import logging
import time
import traceback
from collections.abc import Mapping
from datetime import datetime, timezone
from typing import Any

_EXPECTED_COMMAND_ERRORS = frozenset({
    "BadArgument",
    "BotMissingPermissions",
    "CheckFailure",
    "CommandNotFound",
    "CommandOnCooldown",
    "MissingPermissions",
    "MissingRequiredArgument",
    "MemberNotFound",
    "RoleNotFound",
    "UserInputError",
    "UserNotFound",
})
_THROTTLE_SECONDS = 600.0
_MAX_SIGNATURES = 500


def _safe(value: object, limit: int = 1000) -> str:
    text = " ".join(str(value or "").replace("@", "@\u200b").split())
    return text if len(text) <= limit else text[: max(0, limit - 1)].rstrip() + "…"


def _error_text(error: BaseException, limit: int = 3000) -> str:
    original = getattr(error, "original", None)
    selected = original if isinstance(original, BaseException) else error
    try:
        rendered = "".join(traceback.format_exception(type(selected), selected, selected.__traceback__))
    except Exception:
        rendered = f"{type(selected).__name__}: {selected}"
    return _safe(rendered, limit) or "Ralat tidak diketahui"


class ErrorLogRuntime:
    """Send command failures to a guild's configured Error Log channel."""

    def __init__(
        self,
        store: Any,
        logger: logging.Logger,
        *,
        discord_module: Any,
        throttle_seconds: float = _THROTTLE_SECONDS,
        max_signatures: int = _MAX_SIGNATURES,
    ) -> None:
        self.store = store
        self.logger = logger
        self.discord = discord_module
        self.throttle_seconds = max(1.0, min(float(throttle_seconds), 3600.0))
        self.max_signatures = max(50, min(int(max_signatures), 5000))
        self.client: Any = None
        self._recent: dict[str, float] = {}
        self._lock = asyncio.Lock()

    def register(self, bot: Any) -> None:
        self.client = bot
        add_listener = getattr(bot, "add_listener", None)
        if not callable(add_listener):
            raise TypeError("Discord bot mesti menyokong add_listener.")
        add_listener(self.on_bridge_command_error, "on_bridge_command_error")

    async def _channel_for_guild(self, guild_id: str) -> Any:
        try:
            guild_data = await asyncio.to_thread(self.store.guild, guild_id)
        except Exception:
            self.logger.exception("[Error Log] Gagal membaca tetapan guild %s.", guild_id)
            return None
        channel_id = guild_data.get("errorLogChannelId") if isinstance(guild_data, Mapping) else None
        channel_text = str(channel_id or "")
        if not channel_text.isdigit() or len(channel_text) > 20 or int(channel_text) <= 0:
            return None

        getter = getattr(self.client, "get_guild", None)
        guild = getter(int(guild_id)) if callable(getter) else None
        if guild is None:
            return None
        channel_getter = getattr(guild, "get_channel", None)
        channel = channel_getter(int(channel_text)) if callable(channel_getter) else None
        if channel is None:
            client_getter = getattr(self.client, "get_channel", None)
            channel = client_getter(int(channel_text)) if callable(client_getter) else None
        if channel is None or not callable(getattr(channel, "send", None)):
            return None
        is_text_based = getattr(channel, "is_text_based", None)
        if callable(is_text_based) and not is_text_based():
            return None
        return channel

    async def report(
        self,
        guild_id: object,
        source: object,
        error: BaseException | object,
        details: object = None,
    ) -> bool:
        if self.client is None:
            return False
        gid = str(guild_id or "").strip()
        if not gid.isdigit() or int(gid) <= 0:
            return False

        source_text = _safe(source or "Unknown", 180)
        error_object = error if isinstance(error, BaseException) else RuntimeError(_safe(error, 300))
        error_name = type(getattr(error_object, "original", None) or error_object).__name__
        error_message = _safe(getattr(getattr(error_object, "original", None), "args", None) or str(error_object), 180)
        signature = f"{gid}:{source_text}:{error_name}:{error_message}"
        now = time.monotonic()
        async with self._lock:
            last_seen = self._recent.get(signature)
            if last_seen is not None and now - last_seen < self.throttle_seconds:
                return False
            self._recent[signature] = now
            if len(self._recent) > self.max_signatures:
                cutoff = now - self.throttle_seconds
                self._recent = {key: stamp for key, stamp in self._recent.items() if stamp >= cutoff}
                while len(self._recent) > self.max_signatures:
                    self._recent.pop(next(iter(self._recent)))

        channel = await self._channel_for_guild(gid)
        if channel is None:
            return False

        embed = self.discord.Embed(
            title="⚠️ Bot Error",
            color=0xED4245,
            timestamp=datetime.now(timezone.utc),
        )
        embed.add_field(name="Source", value=source_text or "Unknown", inline=True)
        error_text = _error_text(error_object)
        for index in range(0, len(error_text), 1000):
            chunk = error_text[index : index + 1000]
            part = index // 1000 + 1
            embed.add_field(name=f"Error ({part})", value=chunk or "Ralat tidak diketahui", inline=False)
        if details is not None:
            detail_text = _safe(details, 800)
            if detail_text:
                embed.add_field(name="Context", value=detail_text, inline=False)

        try:
            await channel.send(
                embed=embed,
                allowed_mentions=self.discord.AllowedMentions.none(),
            )
            return True
        except asyncio.CancelledError:
            raise
        except Exception:
            self.logger.exception("[Error Log] Gagal menghantar laporan untuk guild %s.", gid)
            return False

    async def on_bridge_command_error(self, ctx: Any, error: BaseException) -> None:
        """Handle unexpected failures from slash and prefix Bridge commands."""
        error_name = type(error).__name__
        original = getattr(error, "original", None)
        if error_name in _EXPECTED_COMMAND_ERRORS or type(original).__name__ in _EXPECTED_COMMAND_ERRORS:
            return
        guild = getattr(ctx, "guild", None)
        guild_id = getattr(guild, "id", None) or getattr(ctx, "guild_id", None)
        if guild_id is None:
            return
        command = getattr(ctx, "command", None)
        command_name = getattr(command, "qualified_name", None) or getattr(command, "name", None) or "unknown"
        prefix = "Slash command" if bool(getattr(ctx, "is_app", False)) else "Prefix command"
        await self.report(guild_id, f"{prefix}: {command_name}", error)
