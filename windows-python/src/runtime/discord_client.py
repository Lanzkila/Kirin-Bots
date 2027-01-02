"""Pycord Gateway adapter and composition root for the Python runtime."""
from __future__ import annotations

import asyncio
import logging
import re
import time
from collections.abc import Callable, Mapping
from typing import Any

from config import Settings
from core.prefix import DEFAULT_PREFIX, is_valid_prefix
from runtime.music_player import DiscordMusicPlayer
from runtime.music_queue import MusicQueueManager
from runtime.music_panel import MusicPanelManager
from runtime.radio import RadioRuntime, register_radio_commands
from runtime.notification_center import NotificationRuntime, register_notification_commands
from services.yt_dlp import YtDlpClient
from services.music_lyrics import MusicLyricsService
from storage.advanced_store import AdvancedStore
from storage.feature_store import FeatureStore
from storage.music_store import MusicStore
from storage.notification_store import NotificationStore
from storage.settings_warning_store import SettingsWarningStore
from .commands import handle_prefix_message, register_core_commands
from .command_families import register_command_families
from .utility import register_utility_commands
from .advanced import register_advanced_commands
from .community import register_community_commands
from .music_commands import register_music_commands
from .anilist import register_anime_commands
from .anime_tools import register_anime_tools_commands
from .publishers import register_publisher_commands
from .auto_link_publisher import AutoLinkPublisher
from .video import register_video_commands
from .youtube import register_youtube_commands
from .telegram_bridge import register_telegram_commands
from .health_watch import register_healthwatch_commands
from .help import register_help_command
from .system import register_system_commands
from .error_log import ErrorLogRuntime
from .legacy_notify import register_legacy_notify_commands
from .feature_commands import register_admin_commands
from services.social_sources import SocialSourcesClient
from services.telegram_api import TelegramBotApi
from storage.telegram_store import TelegramStore
from storage.notification_feed_store import NotificationFeedStore
from .presence import PresenceManager

MusicSnapshotProvider = Callable[[], Mapping[str, Any] | None]


def resolve_owner_ids(value: object) -> set[str]:
    """Parse BOT_OWNER_ID using whitespace, comma or semicolon separators."""
    if not isinstance(value, str):
        return set()
    return {item for item in re.split(r"[\s,;]+", value.strip()) if item}


async def is_bot_owner(
    bot: Any,
    user_id: int | str,
    configured_owner_ids: set[str] | None = None,
) -> bool:
    """Resolve configured owner IDs first, then Discord application owner/team."""
    configured = configured_owner_ids or set()
    if configured:
        return str(user_id) in configured

    known_ids: set[str] = set()
    owner_id = getattr(bot, "owner_id", None)
    owner_ids = getattr(bot, "owner_ids", None)
    if owner_id is not None:
        known_ids.add(str(owner_id))
    if owner_ids:
        known_ids.update(str(item) for item in owner_ids)
    if known_ids:
        return str(user_id) in known_ids

    try:
        application = await bot.application_info()
    except Exception:
        return False

    owner = getattr(application, "owner", None)
    owner_user_id = getattr(owner, "id", None)
    if owner_user_id is not None:
        return str(owner_user_id) == str(user_id)

    team = getattr(application, "team", None)
    members = getattr(team, "members", None)
    if members:
        return any(str(getattr(member, "id", "")) == str(user_id) for member in members)
    return False


async def remove_global_shadowed_guild_commands(
    bot: Any,
    guild_ids: list[int] | None = None,
) -> tuple[int, int]:
    """Remove guild-scoped chat-input commands that duplicate global commands."""
    user = getattr(bot, "user", None)
    http = getattr(bot, "http", None)
    application_id = getattr(user, "id", None)
    if application_id is None or http is None:
        raise RuntimeError("Discord application identity is not ready for command cleanup.")

    global_commands = await http.get_global_commands(application_id)
    global_slash_names = {
        str(command.get("name", "")).strip().casefold()
        for command in global_commands
        if int(command.get("type", 1)) == 1
    }

    target_guild_ids = guild_ids
    if target_guild_ids is None:
        target_guild_ids = [int(guild.id) for guild in getattr(bot, "guilds", ())]

    checked_guilds = 0
    removed_commands = 0
    logger = getattr(bot, "_kirin_logger", logging.getLogger("kirin_bot.discord"))

    for guild_id in sorted({int(value) for value in target_guild_ids}):
        guild_commands = await http.get_guild_commands(application_id, guild_id)
        checked_guilds += 1
        for command in guild_commands:
            command_name = str(command.get("name", "")).strip().casefold()
            command_type = int(command.get("type", 1))
            if command_type != 1 or command_name not in global_slash_names:
                continue
            await http.delete_guild_command(
                application_id,
                guild_id,
                command["id"],
            )
            removed_commands += 1
            logger.info(
                "Removed duplicate guild-scoped slash command /%s from guild %s; "
                "the global command remains active.",
                command_name,
                guild_id,
            )

    return checked_guilds, removed_commands


async def resolve_prefix(message: Any, store: AdvancedStore) -> str:
    """Resolve a guild prefix without blocking the Gateway event loop."""
    guild = getattr(message, "guild", None)
    guild_id = getattr(guild, "id", None) if guild is not None else None
    if guild_id is None:
        return DEFAULT_PREFIX

    try:
        value = await asyncio.to_thread(store.get_prefix, guild_id, DEFAULT_PREFIX)
    except Exception:
        logging.getLogger("kirin_bot.discord").exception(
            "Gagal membaca prefix untuk guild %s; prefix default digunakan.",
            guild_id,
        )
        return DEFAULT_PREFIX
    return value if is_valid_prefix(value) else DEFAULT_PREFIX


def create_bot(
    settings: Settings,
    *,
    advanced_store: AdvancedStore | None = None,
    presence_manager: PresenceManager | None = None,
    music_snapshot_provider: MusicSnapshotProvider | None = None,
    music_store: MusicStore | None = None,
    music_queue: MusicQueueManager | None = None,
    music_player: DiscordMusicPlayer | None = None,
    notification_runtime: NotificationRuntime | None = None,
    logger: logging.Logger | None = None,
) -> Any:
    """Create the Pycord bot and wire the music runtime to Gateway commands.

    Pycord is imported lazily so storage and core tests do not require optional
    Discord packages. Voice support is activated when the first voice command
    connects; install the project's voice extra for actual playback.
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
    resolved_music_store = music_store or MusicStore(settings.data_dir / "music.json")
    settings_warning_store = SettingsWarningStore(settings.data_dir)
    queue = music_queue or MusicQueueManager(resolved_music_store, logger=resolved_logger)
    ytdlp = YtDlpClient(settings.yt_dlp_path, logger=resolved_logger)
    player = music_player or DiscordMusicPlayer(
        queue,
        ytdlp,
        ffmpeg_path=settings.ffmpeg_path,
        settings_provider=lambda guild_id: resolved_music_store.settings(guild_id),
        logger=resolved_logger,
    )

    set_presence_listener = getattr(player, "set_presence_listener", None)
    if callable(set_presence_listener):
        set_presence_listener(presence.refresh)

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
            self._kirin_music_snapshot = music_snapshot_provider or queue.presence_snapshot_cached
            self._kirin_music_store = resolved_music_store
            self._kirin_music_queue = queue
            self._kirin_music_player = player
            self._kirin_music_panel: MusicPanelManager | None = None
            self._kirin_radio: RadioRuntime | None = None
            self._kirin_notifications = notification_runtime
            self._kirin_anime: Any = None
            self._kirin_social: Any = None
            self._kirin_video: Any = None
            self._kirin_telegram: Any = None
            self._kirin_healthwatch: Any = None
            self._kirin_auto_link: AutoLinkPublisher | None = None
            self._kirin_ytdlp = ytdlp
            self._kirin_logger = resolved_logger
            self._kirin_started_monotonic = time.monotonic()
            self._kirin_command_scope_cleanup_complete = False

        async def _apply_presence(self, activity: dict[str, str]) -> None:
            activity_type = getattr(discord.ActivityType, activity["type"])
            payload = discord.Activity(type=activity_type, name=activity["text"])
            await self.change_presence(activity=payload)

        async def on_guild_join(self, guild: Any) -> None:
            try:
                checked_guilds, removed_commands = await remove_global_shadowed_guild_commands(
                    self,
                    [int(guild.id)],
                )
                self._kirin_logger.info(
                    "Global slash-command scope checked for newly joined guild %s; "
                    "removed %s duplicate guild command(s).",
                    guild.id,
                    removed_commands,
                )
            except Exception:
                self._kirin_logger.exception(
                    "Could not clean duplicate guild slash commands for newly joined guild %s.",
                    getattr(guild, "id", "unknown"),
                )

        async def on_ready(self) -> None:
            if not self._kirin_command_scope_cleanup_complete:
                try:
                    checked_guilds, removed_commands = await remove_global_shadowed_guild_commands(self)
                    self._kirin_command_scope_cleanup_complete = True
                    self._kirin_logger.info(
                        "Global slash-command scope checked in %s guild(s); removed %s duplicate guild command(s).",
                        checked_guilds,
                        removed_commands,
                    )
                except Exception:
                    self._kirin_logger.exception(
                        "Global slash-command scope cleanup failed; duplicate guild commands may remain."
                    )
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
            notifications = getattr(self, "_kirin_notifications", None)
            if notifications is not None:
                await notifications.on_ready(self)
            music_panel = getattr(self, "_kirin_music_panel", None)
            if music_panel is not None:
                try:
                    await music_panel.on_ready(self)
                except Exception:
                    self._kirin_logger.exception("[Music] Panel/session restore gagal semasa READY.")
            anime = getattr(self, "_kirin_anime", None)
            if anime is not None:
                try:
                    await anime.on_ready(self)
                except Exception:
                    self._kirin_logger.exception("[Anime] Runtime feed gagal dimulakan.")
            social = getattr(self, "_kirin_social", None)
            if social is not None:
                try:
                    await social.on_ready(self)
                except Exception:
                    self._kirin_logger.exception("[Social] Runtime feed gagal dimulakan.")
            notify = getattr(self, "_kirin_legacy_notify", None)
            if notify is not None:
                try:
                    await notify.on_ready(self)
                except Exception:
                    self._kirin_logger.exception("[Notify] Runtime feed gagal dimulakan.")
            telegram = getattr(self, "_kirin_telegram", None)
            if telegram is not None:
                try:
                    await telegram.on_ready(self)
                except Exception:
                    self._kirin_logger.exception("[Telegram] Bridge gagal dimulakan.")
            healthwatch = getattr(self, "_kirin_healthwatch", None)
            if healthwatch is not None:
                try:
                    await healthwatch.on_ready(self)
                except Exception:
                    self._kirin_logger.exception("[Health Watch] Runtime gagal dimulakan.")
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
            notifications = getattr(self, "_kirin_notifications", None)
            if notifications is not None:
                await notifications.on_resumed(self)
            music_panel = getattr(self, "_kirin_music_panel", None)
            if music_panel is not None:
                try:
                    await music_panel.on_gateway_resumed()
                except Exception:
                    self._kirin_logger.exception("[Music] Voice recovery gagal selepas Gateway resume.")
            anime = getattr(self, "_kirin_anime", None)
            if anime is not None:
                try:
                    await anime.on_resumed()
                except Exception:
                    self._kirin_logger.exception("[Anime] Poller tidak dapat dipulihkan selepas Gateway resume.")
            social = getattr(self, "_kirin_social", None)
            if social is not None:
                try:
                    await social.on_resumed()
                except Exception:
                    self._kirin_logger.exception("[Social] Poller tidak dapat dipulihkan selepas Gateway resume.")
            notify = getattr(self, "_kirin_legacy_notify", None)
            if notify is not None:
                try:
                    await notify.on_resumed()
                except Exception:
                    self._kirin_logger.exception("[Notify] Poller gagal disambung semula.")
            telegram = getattr(self, "_kirin_telegram", None)
            if telegram is not None:
                try:
                    await telegram.on_resumed()
                except Exception:
                    self._kirin_logger.exception("[Telegram] Poller gagal disambung semula.")
            healthwatch = getattr(self, "_kirin_healthwatch", None)
            if healthwatch is not None:
                try:
                    await healthwatch.on_resumed()
                except Exception:
                    self._kirin_logger.exception("[Health Watch] Poller gagal disambung semula.")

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
            guild = getattr(message, "guild", None)
            community = getattr(self, "_kirin_community", None)
            if community is not None and guild is not None:
                try:
                    if await community.on_message(message):
                        return
                except Exception as error:
                    self._kirin_logger.exception("[AutoMod] Pemprosesan mesej gagal.")
                    error_log = getattr(self, "_kirin_error_log", None)
                    if error_log is not None:
                        try:
                            await error_log.report(getattr(guild, "id", None), "AutoMod", error)
                        except Exception:
                            self._kirin_logger.exception("[Error Log] Gagal melaporkan ralat AutoMod.")

            auto_link = getattr(self, "_kirin_auto_link", None)
            if auto_link is not None and guild is not None:
                try:
                    if await auto_link.on_message(message):
                        return
                except Exception as error:
                    self._kirin_logger.exception("[Auto Link Publisher] Pemprosesan pautan gagal.")
                    error_log = getattr(self, "_kirin_error_log", None)
                    if error_log is not None:
                        try:
                            await error_log.report(
                                getattr(guild, "id", None),
                                "Auto link publisher",
                                error,
                                str(getattr(message, "content", ""))[:500],
                            )
                        except Exception:
                            self._kirin_logger.exception("[Error Log] Gagal melaporkan ralat Auto-Link.")
            if guild is not None:
                try:
                    if await handle_prefix_message(message, store):
                        return
                except Exception as error:
                    self._kirin_logger.exception("[Prefix] Shortcut mesej gagal.")
                    error_log = getattr(self, "_kirin_error_log", None)
                    if error_log is not None:
                        try:
                            await error_log.report(
                                getattr(guild, "id", None),
                                "Prefix message shortcut",
                                error,
                                str(getattr(message, "content", ""))[:300],
                            )
                        except Exception:
                            self._kirin_logger.exception("[Error Log] Gagal melaporkan ralat Prefix.")

            advanced = getattr(self, "_kirin_advanced", None)
            if advanced is not None and getattr(message, "guild", None) is not None:
                prefix = await resolve_prefix(message, store)
                if not str(getattr(message, "content", "")).startswith(prefix):
                    await advanced.on_message(message)
            await self.process_commands(message)

        async def on_voice_state_update(self, member: Any, before: Any, after: Any) -> None:
            radio = getattr(self, "_kirin_radio", None)
            if radio is not None:
                try:
                    await radio.on_voice_state_update(member, before, after)
                except Exception:
                    self._kirin_logger.exception("[Radio] Voice-state recovery gagal.")
            music_panel = getattr(self, "_kirin_music_panel", None)
            if music_panel is not None:
                try:
                    await music_panel.on_voice_state_update(member, before, after)
                except Exception:
                    self._kirin_logger.exception("[Music] Voice-state recovery gagal.")
            advanced = getattr(self, "_kirin_advanced", None)
            if advanced is not None:
                await advanced.on_voice_state_update(member, before, after)

        async def close(self) -> None:
            advanced = getattr(self, "_kirin_advanced", None)
            if advanced is not None:
                try:
                    await advanced.shutdown()
                except Exception:
                    self._kirin_logger.exception("[Advanced] Shutdown gagal checkpoint voice.")
            community = getattr(self, "_kirin_community", None)
            if community is not None:
                try:
                    await community.shutdown()
                except Exception:
                    self._kirin_logger.exception("[Community] Shutdown gagal membersihkan tugas.")
            notifications = getattr(self, "_kirin_notifications", None)
            if notifications is not None:
                try:
                    await notifications.shutdown()
                except Exception:
                    self._kirin_logger.exception("[Notification] Shutdown gagal checkpoint queue.")
            anime = getattr(self, "_kirin_anime", None)
            if anime is not None:
                try:
                    await anime.shutdown()
                except Exception:
                    self._kirin_logger.exception("[Anime] Shutdown gagal membersihkan poller.")
            notify = getattr(self, "_kirin_legacy_notify", None)
            if notify is not None:
                try:
                    await notify.shutdown()
                except Exception:
                    self._kirin_logger.exception("[Notify] Shutdown gagal membersihkan poller.")
            social = getattr(self, "_kirin_social", None)
            if social is not None:
                try:
                    await social.shutdown()
                except Exception:
                    self._kirin_logger.exception("[Social] Shutdown gagal membersihkan poller.")
            telegram = getattr(self, "_kirin_telegram", None)
            if telegram is not None:
                try:
                    await telegram.shutdown()
                except Exception:
                    self._kirin_logger.exception("[Telegram] Shutdown gagal membersihkan poller.")
            healthwatch = getattr(self, "_kirin_healthwatch", None)
            if healthwatch is not None:
                try:
                    await healthwatch.shutdown()
                except Exception:
                    self._kirin_logger.exception("[Health Watch] Shutdown gagal membersihkan poller.")
            radio = getattr(self, "_kirin_radio", None)
            if radio is not None:
                try:
                    await radio.shutdown()
                except Exception:
                    self._kirin_logger.exception("[Radio] Shutdown gagal membersihkan stream radio.")
            try:
                await self._kirin_music_player.shutdown()
            except Exception:
                self._kirin_logger.exception("[Music] Shutdown gagal membersihkan voice player.")
            try:
                await self._kirin_presence.stop()
            finally:
                await super().close()

    bot = KirinDiscordBot()
    lyrics = MusicLyricsService(logger=resolved_logger)
    music_panel = MusicPanelManager(
        bot,
        player,
        queue,
        resolved_music_store,
        lyrics,
        discord_module=discord,
        presence_manager=presence,
        logger=resolved_logger,
    )
    set_panel_manager = getattr(player, "set_panel_manager", None)
    if callable(set_panel_manager):
        set_panel_manager(music_panel)
    bot._kirin_music_panel = music_panel
    radio = RadioRuntime(
        settings.data_dir / "radio-stations.json",
        ffmpeg_path=settings.ffmpeg_path,
        queue=queue,
        music_player=player,
        discord_module=discord,
        logger=resolved_logger,
    )
    music_panel.set_external_audio_guard(radio.is_active)
    bot._kirin_radio = radio
    register_radio_commands(
        bot,
        bridge,
        radio,
        discord_module=discord,
        logger=resolved_logger,
    )
    configured_owner_ids = resolve_owner_ids(settings.bot_owner_id)

    async def owner_check(user_id: int) -> bool:
        return await is_bot_owner(bot, user_id, configured_owner_ids)

    register_core_commands(
        bot,
        bridge,
        store,
        presence,
        owner_check,
        resolved_logger,
    )
    register_utility_commands(bot, bridge, discord_module=discord)
    register_music_commands(
        bot,
        bridge,
        player,
        queue,
        resolved_music_store,
        presence,
        resolved_logger,
        discord_module=discord,
        panel_manager=music_panel,
    )
    advanced = register_advanced_commands(
        bot,
        bridge,
        store,
        settings,
        resolved_logger,
        discord_module=discord,
    )
    bot._kirin_advanced = advanced
    bot.add_listener(advanced.on_ready, "on_ready")
    bot.add_listener(advanced.on_voice_state_update, "on_voice_state_update")
    anime_integrations = register_anime_commands(
        bot,
        bridge,
        store,
        resolved_logger,
        discord_module=discord,
    )
    bot._kirin_anime = anime_integrations
    feature_store = FeatureStore(settings.data_dir / "features.json")
    register_anime_tools_commands(
        bot, bridge, feature_store, resolved_logger, discord_module=discord,
    )
    register_publisher_commands(
        bot, bridge, resolved_logger, discord_module=discord,
    )
    bot._kirin_auto_link = AutoLinkPublisher(resolved_logger, discord_module=discord)
    community = register_community_commands(
        bot,
        bridge,
        feature_store,
        settings_warning_store,
        resolved_logger,
        discord_module=discord,
    )
    bot._kirin_community = community
    bot.add_listener(community.on_ready, "on_ready")
    bot.add_listener(community.on_member_join, "on_member_join")
    bot.add_listener(community.on_member_remove, "on_member_remove")

    notifications = notification_runtime or register_notification_commands(
        bot,
        bridge,
        NotificationStore(settings.data_dir, default_timezone=settings.bot_timezone),
        settings_warning_store,
        resolved_logger,
        discord_module=discord,
        owner_check=owner_check,
        advanced_store=store,
    )
    if notification_runtime is not None:
        notifications.register_commands(bot, bridge)
    bot._kirin_notifications = notifications
    social_sources = SocialSourcesClient(
        twitch_client_id=getattr(settings, "twitch_client_id", ""),
        twitch_client_secret=getattr(settings, "twitch_client_secret", ""),
    )
    notification_feed_store = NotificationFeedStore(settings.data_dir / "notification-feed.json")
    legacy_notify = register_legacy_notify_commands(
        bot,
        bridge,
        store,
        resolved_logger,
        discord_module=discord,
        social_sources=social_sources,
        notification_runtime=notifications,
        feed_store=notification_feed_store,
    )
    bot._kirin_legacy_notify = legacy_notify
    video_runtime = register_video_commands(
        bot,
        bridge,
        ytdlp,
        resolved_logger,
        discord_module=discord,
    )
    bot._kirin_video = video_runtime
    youtube_runtime = register_youtube_commands(
        bot,
        bridge,
        ytdlp,
        resolved_logger,
        discord_module=discord,
        ffmpeg_path=settings.ffmpeg_path,
        max_upload_bytes=settings.youtube_max_upload_bytes,
        max_source_bytes=settings.youtube_max_source_bytes,
    )
    bot._kirin_youtube = youtube_runtime
    telegram_runtime = register_telegram_commands(
        bot, bridge, TelegramStore(settings.data_dir / 'telegram.json'),
        TelegramBotApi(settings.telegram_bot_token),
        NotificationFeedStore(settings.data_dir / 'notification-feed.json'),
        resolved_logger, discord_module=discord, notification_runtime=notifications,
    )
    bot._kirin_telegram = telegram_runtime
    healthwatch_runtime = register_healthwatch_commands(
        bot, bridge, store, settings, resolved_logger,
        discord_module=discord, notification_runtime=notifications,
    )
    bot._kirin_healthwatch = healthwatch_runtime
    error_log = ErrorLogRuntime(store, resolved_logger, discord_module=discord)
    error_log.register(bot)
    bot._kirin_error_log = error_log
    register_system_commands(bot, bridge, resolved_logger, discord_module=discord)
    register_help_command(bot, store, resolved_logger, discord_module=discord)
    register_admin_commands(
        bot,
        bridge,
        settings_store=settings_warning_store,
        music_store=resolved_music_store,
        feature_store=feature_store,
        advanced_store=store,
        music_queue=queue,
        health_watch=healthwatch_runtime,
        owner_check=owner_check,
        logger=resolved_logger,
        discord_module=discord,
    )

    # Consolidate only the slash variants into command families. Pycord's Bridge
    # prefix variants remain registered under their original names and callbacks.
    register_command_families(bot, discord_module=discord, logger=resolved_logger)

    # Bridge commands are the slash-command registry exposed to Discord.
    # Validate once after every feature module has registered its commands so
    # duplicate root names cannot silently enter the application command list.
    bridge_commands = tuple(getattr(bot, "bridge_commands", ()) or ())
    seen_command_names = set()
    duplicate_command_names = set()
    for command in bridge_commands:
        command_name = str(getattr(command, "name", "")).strip().casefold()
        if not command_name:
            continue
        if command_name in seen_command_names:
            duplicate_command_names.add(command_name)
        else:
            seen_command_names.add(command_name)

    if duplicate_command_names:
        duplicates = ", ".join(f"/{name}" for name in sorted(duplicate_command_names))
        resolved_logger.error("Duplicate slash command registrations detected: %s", duplicates)
        raise RuntimeError(f"Duplicate slash command registrations: {duplicates}")

    return bot
