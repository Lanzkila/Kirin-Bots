"""Pycord Gateway adapter; command handlers and voice player remain separate."""
from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable, Mapping
from typing import Any

from config import Settings
from core.prefix import DEFAULT_PREFIX, is_valid_prefix
from storage.advanced_store import AdvancedStore
from .presence import PresenceManager

MusicSnapshotProvider = Callable[[], Mapping[str, Any] | None]


async def resolve_prefix(message: Any, store: AdvancedStore) -> str:
    """Resolve a guild-specific prefix without blocking the Gateway event loop."""
    guild = getattr(message, "guild", None)
    guild_id = getattr(guild, "id", None) if guild is not None else None
    if guild_id is None:
        return DEFAULT_PREFIX

    value = await asyncio.to_thread(store.get_prefix, guild_id, DEFAULT_PREFIX)
    return value if is_valid_prefix(value) else DEFAULT_PREFIX


def create_bot(
    settings: Settings,
    *,
    advanced_store: AdvancedStore | None = None,
    presence_manager: PresenceManager | None = None,
    music_snapshot_provider: MusicSnapshotProvider | None = None,
    logger: logging.Logger | None = None,
) -> Any:
    """Create a Pycord bridge bot using the original Node.js Gateway intents.

    Pycord is imported lazily so core/storage tooling works without optional
    Discord packages installed.
    """
    try:
        import discord
        from discord.ext import bridge
    except ImportError as error:
        raise RuntimeError(
            'Pycord is missing. Install it with '
            'python -m pip install -e ".[discord]".'
        ) from error

    resolved_logger = logger or logging.getLogger("kirin_bot.discord")
    store = advanced_store or AdvancedStore(settings.data_dir / "advanced.json")
    presence = presence_manager or PresenceManager(
        settings.data_dir / "presence.json",
        logger=resolved_logger,
    )

    async def command_prefix(_bot: Any, message: Any) -> str:
        return await resolve_prefix(message, store)

    intents = discord.Intents.default()
    intents.guilds = True
    intents.members = True
    intents.messages = True
    intents.guild_typing = True
    intents.message_content = True
    intents.voice_states = True

    class KirinDiscordBot(bridge.Bot):
        def __init__(self) -> None:
            super().__init__(
                command_prefix=command_prefix,
                intents=intents,
                help_command=None,
                case_insensitive=True,
            )
            self._kirin_presence = presence
            self._kirin_music_snapshot = music_snapshot_provider or (lambda: {"state": "idle"})
            self._kirin_logger = resolved_logger

        async def _apply_presence(self, activity: dict[str, str]) -> None:
            activity_type = getattr(discord.ActivityType, activity["type"])
            payload = discord.Activity(type=activity_type, name=activity["text"])
            await self.change_presence(activity=payload)

        async def on_ready(self) -> None:
            try:
                if self._kirin_presence.running:
                    await self._kirin_presence.refresh(force=True)
                else:
                    await self._kirin_presence.start(
                        self._apply_presence,
                        self._kirin_music_snapshot,
                    )
            except Exception:
                self._kirin_logger.exception("[Discord] Presence gagal dimulakan.")
            user = self.user
            self._kirin_logger.info(
                "Kirin Bots connected as %s",
                str(user) if user is not None else "unknown user",
            )

        async def on_resumed(self) -> None:
            try:
                await self._kirin_presence.refresh(force=True)
            except Exception:
                self._kirin_logger.exception("[Discord] Presence resume gagal.")

        async def on_typing(self, channel: Any, user: Any, when: Any) -> None:
            if getattr(user, "bot", False):
                return
            try:
                await self._kirin_presence.notify_chat_activity("typing")
            except Exception:
                self._kirin_logger.exception("[Discord] Presence typing gagal.")

        async def on_message(self, message: Any) -> None:
            if getattr(getattr(message, "author", None), "bot", False):
                return
            try:
                await self._kirin_presence.notify_chat_activity("message")
            except Exception:
                self._kirin_logger.exception("[Discord] Presence message gagal.")
            await self.process_commands(message)

        async def close(self) -> None:
            try:
                await self._kirin_presence.stop()
            finally:
                await super().close()

    return KirinDiscordBot()
