from __future__ import annotations

import asyncio
import importlib.util
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock
from types import SimpleNamespace

from config import Settings
from core.prefix import DEFAULT_PREFIX
from runtime.discord_client import create_bot, is_bot_owner, resolve_prefix, resolve_owner_ids, remove_global_shadowed_guild_commands
from runtime.presence import PresenceManager


class FakeAdvancedStore:
    def __init__(self, prefixes=None):
        self.prefixes = prefixes or {}

    def get_prefix(self, guild_id, default=DEFAULT_PREFIX):
        return self.prefixes.get(str(guild_id), default)

    def set_prefix(self, guild_id, prefix):
        self.prefixes[str(guild_id)] = prefix

    def read(self):
        return {"guilds": {}}

    def guild(self, guild_id):
        return {}

    def update_guild_fields(self, guild_id, patch):
        return dict(patch)


class GlobalGuildCommandCleanupTests(unittest.IsolatedAsyncioTestCase):
    async def test_removes_only_guild_chat_input_commands_that_duplicate_global(self):
        http = SimpleNamespace(
            get_global_commands=AsyncMock(return_value=[
                {"id": "global-1", "name": "ping", "type": 1},
                {"id": "global-2", "name": "help", "type": 1},
                {"id": "global-context", "name": "help", "type": 2},
            ]),
            get_guild_commands=AsyncMock(return_value=[
                {"id": "guild-1", "name": "ping", "type": 1},
                {"id": "guild-2", "name": "guildonly", "type": 1},
                {"id": "guild-context", "name": "help", "type": 2},
            ]),
            delete_guild_command=AsyncMock(),
        )
        bot = SimpleNamespace(
            user=SimpleNamespace(id=123),
            http=http,
            guilds=[SimpleNamespace(id=456)],
            _kirin_logger=SimpleNamespace(info=lambda *args, **kwargs: None),
        )

        checked, removed = await remove_global_shadowed_guild_commands(bot)

        self.assertEqual((checked, removed), (1, 1))
        http.get_global_commands.assert_awaited_once_with(123)
        http.get_guild_commands.assert_awaited_once_with(123, 456)
        http.delete_guild_command.assert_awaited_once_with(123, 456, "guild-1")

    async def test_does_not_remove_commands_without_global_conflict(self):
        http = SimpleNamespace(
            get_global_commands=AsyncMock(return_value=[
                {"id": "global-context", "name": "context", "type": 2},
            ]),
            get_guild_commands=AsyncMock(return_value=[
                {"id": "guild-1", "name": "guildonly", "type": 1},
                {"id": "guild-2", "name": "context", "type": 2},
            ]),
            delete_guild_command=AsyncMock(),
        )
        bot = SimpleNamespace(
            user=SimpleNamespace(id=123),
            http=http,
            guilds=[SimpleNamespace(id=456)],
            _kirin_logger=SimpleNamespace(info=lambda *args, **kwargs: None),
        )

        checked, removed = await remove_global_shadowed_guild_commands(bot)

        self.assertEqual((checked, removed), (1, 0))
        http.delete_guild_command.assert_not_awaited()


class OwnerIdResolverTests(unittest.TestCase):
    def test_owner_ids_support_separators_and_ignore_empty_values(self):
        self.assertEqual(resolve_owner_ids("123 456,789; 123"), {"123", "456", "789"})
        self.assertEqual(resolve_owner_ids(""), set())
        self.assertEqual(resolve_owner_ids(None), set())


class PrefixResolverTests(unittest.TestCase):
    def test_resolves_guild_prefix_and_falls_back_for_invalid_or_dm_prefixes(self):
        async def scenario():
            store = FakeAdvancedStore({
                "guild-a": "!!",
                "guild-b": "invalid",
                "guild-c": "",
            })
            self.assertEqual(
                await resolve_prefix(SimpleNamespace(guild=SimpleNamespace(id="guild-a")), store),
                "!!",
            )
            self.assertEqual(
                await resolve_prefix(SimpleNamespace(guild=SimpleNamespace(id="guild-b")), store),
                DEFAULT_PREFIX,
            )
            self.assertEqual(
                await resolve_prefix(SimpleNamespace(guild=SimpleNamespace(id="guild-c")), store),
                DEFAULT_PREFIX,
            )
            self.assertEqual(
                await resolve_prefix(SimpleNamespace(guild=None), store),
                DEFAULT_PREFIX,
            )

        asyncio.run(scenario())


@unittest.skipIf(
    importlib.util.find_spec("discord") is None,
    "Install the optional Pycord extra to test the Gateway adapter.",
)
class PycordBotFactoryTests(unittest.IsolatedAsyncioTestCase):
    async def test_gateway_typing_and_message_events_update_auto_presence(self):
        with tempfile.TemporaryDirectory() as tmp:
            presence = PresenceManager(Path(tmp) / "presence.json")
            await presence.set_mode("auto")
            bot = create_bot(
                Settings("test-token", Path(tmp)),
                advanced_store=FakeAdvancedStore(),
                presence_manager=presence,
            )
            bot.change_presence = AsyncMock()
            bot.process_commands = AsyncMock()
            try:
                await bot.on_ready()
                self.assertTrue(presence.running)

                await bot.on_typing(None, SimpleNamespace(bot=False), None)
                self.assertEqual(presence.current_activity()["type"], "watching")
                self.assertEqual(presence.current_activity()["text"], "Discord Chat")
                self.assertEqual(presence.current_activity()["state"], "typing")

                message = SimpleNamespace(
                    author=SimpleNamespace(bot=False),
                    guild=SimpleNamespace(id=123),
                    content="hello",
                )
                await bot.on_message(message)
                self.assertEqual(presence.current_activity()["type"], "playing")
                self.assertEqual(presence.current_activity()["state"], "message")
                bot.process_commands.assert_awaited_once_with(message)

                await bot.on_typing(None, SimpleNamespace(bot=True), None)
                self.assertEqual(presence.current_activity()["state"], "message")
                bot.change_presence.assert_awaited()
            finally:
                await bot.close()

    async def test_automod_failure_is_reported_and_message_pipeline_continues(self):
        with tempfile.TemporaryDirectory() as tmp:
            bot = create_bot(Settings("test-token", Path(tmp)), advanced_store=FakeAdvancedStore())
            error = RuntimeError("automod fixture failure")
            bot._kirin_community.on_message = AsyncMock(side_effect=error)
            bot._kirin_auto_link.on_message = AsyncMock(return_value=False)
            bot._kirin_advanced.on_message = AsyncMock()
            bot._kirin_error_log.report = AsyncMock(return_value=True)
            bot.process_commands = AsyncMock()
            message = SimpleNamespace(
                author=SimpleNamespace(bot=False),
                guild=SimpleNamespace(id=123),
                content="ordinary message",
            )
            try:
                await bot.on_message(message)
                bot._kirin_error_log.report.assert_awaited_once_with(123, "AutoMod", error)
                bot._kirin_auto_link.on_message.assert_awaited_once_with(message)
                bot._kirin_advanced.on_message.assert_awaited_once_with(message)
                bot.process_commands.assert_awaited_once_with(message)
            finally:
                await bot.close()

    async def test_auto_link_failure_is_reported_with_bounded_message_context(self):
        with tempfile.TemporaryDirectory() as tmp:
            bot = create_bot(Settings("test-token", Path(tmp)), advanced_store=FakeAdvancedStore())
            error = RuntimeError("auto-link fixture failure")
            bot._kirin_community.on_message = AsyncMock(return_value=False)
            bot._kirin_auto_link.on_message = AsyncMock(side_effect=error)
            bot._kirin_advanced.on_message = AsyncMock()
            bot._kirin_error_log.report = AsyncMock(return_value=True)
            bot.process_commands = AsyncMock()
            content = "https://example.test/" + ("x" * 600)
            message = SimpleNamespace(
                author=SimpleNamespace(bot=False),
                guild=SimpleNamespace(id=456),
                content=content,
            )
            try:
                await bot.on_message(message)
                bot._kirin_error_log.report.assert_awaited_once_with(
                    456, "Auto link publisher", error, content[:500]
                )
                bot._kirin_advanced.on_message.assert_awaited_once_with(message)
                bot.process_commands.assert_awaited_once_with(message)
            finally:
                await bot.close()

    async def test_message_prefix_shortcut_runs_before_command_dispatch(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = FakeAdvancedStore()
            bot = create_bot(Settings("test-token", Path(tmp)), advanced_store=store)
            bot.change_presence = AsyncMock()
            bot._kirin_community.on_message = AsyncMock(return_value=False)
            bot._kirin_auto_link.on_message = AsyncMock(return_value=False)
            bot._kirin_advanced.on_message = AsyncMock()
            bot.process_commands = AsyncMock()
            message = SimpleNamespace(
                author=SimpleNamespace(
                    bot=False,
                    guild_permissions=SimpleNamespace(manage_guild=True),
                ),
                guild=SimpleNamespace(id="123"),
                content="~ ke !!",
                reply=AsyncMock(),
            )
            try:
                await bot.on_message(message)
                self.assertEqual(store.prefixes["123"], "!!")
                message.reply.assert_awaited_once()
                bot.process_commands.assert_not_awaited()
                bot._kirin_advanced.on_message.assert_not_awaited()
            finally:
                await bot.close()

    async def test_factory_creates_bridge_bot_with_original_gateway_intents(self):
        from discord.ext import bridge

        with tempfile.TemporaryDirectory() as tmp:
            settings = Settings("test-token", Path(tmp))
            bot = create_bot(settings, advanced_store=FakeAdvancedStore({"g": "!!"}))
            try:
                self.assertIsInstance(bot, bridge.Bot)
                self.assertTrue(bot.intents.guilds)
                self.assertTrue(bot.intents.members)
                self.assertTrue(bot.intents.messages)
                self.assertTrue(bot.intents.guild_typing)
                self.assertTrue(bot.intents.message_content)
                self.assertTrue(bot.intents.voice_states)
                message = SimpleNamespace(guild=SimpleNamespace(id="g"))
                self.assertEqual(await bot.get_prefix(message), "!!")
                bridge_names = [
                    str(command.name).strip().casefold()
                    for command in bot.bridge_commands
                ]
                self.assertEqual(
                    len(bridge_names),
                    len(set(bridge_names)),
                    f"Duplicate slash command names: {bridge_names}",
                )
                registered = set(bridge_names)
                self.assertTrue({"ping", "prefix", "presence", "system", "moderation", "anilist", "notify", "video", "radio", "play", "queue", "nowplaying", "skip", "pause", "resume", "stop", "volume", "loop", "shuffle", "suggest", "suggestconfig", "suggeststatus", "ticket", "caseadmin", "automod", "rolemenu", "setup", "rank", "leaderboard", "reminder", "serverstats", "setaichannel", "settempvoice", "ai", "backup", "owner"}.issubset(registered))
                self.assertLessEqual(len(bot.bridge_commands), 100)
                radio_group = next(command for command in bot.bridge_commands if command.name == "radio")
                self.assertEqual({command.name for command in radio_group.subcommands}, {"list", "play", "nowplaying", "reconnect", "stop", "add", "remove"})
                self.assertIsNotNone(bot._kirin_radio)
                prefix_group = next(command for command in bot.bridge_commands if command.name == "prefix")
                presence_group = next(command for command in bot.bridge_commands if command.name == "presence")
                suggestion_group = next(command for command in bot.bridge_commands if command.name == "suggestconfig")
                ticket_group = next(command for command in bot.bridge_commands if command.name == "ticket")
                automod_group = next(command for command in bot.bridge_commands if command.name == "automod")
                role_menu_group = next(command for command in bot.bridge_commands if command.name == "rolemenu")
                case_admin_group = next(command for command in bot.bridge_commands if command.name == "caseadmin")
                notify_group = next(command for command in bot.bridge_commands if command.name == "notify")
                notify_children = {command.name: command for command in notify_group.subcommands}
                quiet_group = notify_children["quiet"]
                moderation_group = next(command for command in bot.bridge_commands if command.name == "moderation")
                system_group = next(command for command in bot.bridge_commands if command.name == "system")
                anilist_group = next(command for command in bot.bridge_commands if command.name == "anilist")
                malnews_group = notify_children["malnews"]
                telegram_group = notify_children["telegram"]
                health_group = notify_children["healthwatch"]
                self.assertEqual({command.name for command in prefix_group.subcommands}, {"set", "reset"})
                self.assertEqual({command.name for command in presence_group.subcommands}, {"set", "auto", "reset"})
                self.assertEqual({command.name for command in suggestion_group.subcommands}, {"setchannel", "removechannel"})
                self.assertEqual({command.name for command in ticket_group.subcommands}, {"panel", "close"})
                self.assertEqual({command.name for command in automod_group.subcommands}, {"spam", "duplicates", "mentions", "invites", "caps"})
                self.assertEqual({command.name for command in role_menu_group.subcommands}, {"create"})
                self.assertEqual({command.name for command in case_admin_group.subcommands}, {"delete"})
                self.assertEqual({command.name for command in quiet_group.subcommands}, {"status", "set", "off", "flush"})
                self.assertEqual(
                    {command.name for command in moderation_group.subcommands},
                    {"case", "cases", "temprole", "warn", "warnings", "clearwarnings", "timeout", "kick", "ban", "unban", "purge", "lock", "unlock", "slowmode"},
                )
                self.assertEqual(
                    {command.name for command in system_group.subcommands},
                    {"status", "userinfo", "serverinfo", "avatar"},
                )
                for prefix_name in {"case", "cases", "temprole", "warn", "warnings", "clearwarnings", "timeout", "kick", "ban", "unban", "purge", "lock", "unlock", "slowmode", "status", "userinfo", "serverinfo", "avatar"}:
                    self.assertIsNotNone(bot.get_command(prefix_name), f"Missing legacy prefix command: {prefix_name}")
                self.assertEqual(
                    {command.name for command in anilist_group.subcommands},
                    {"setchannel", "removechannel", "setrole", "removerole", "add", "remove", "clear", "test", "follow", "unfollow", "mylist", "seasonal", "schedule", "studio", "manga", "staff", "trending"},
                )
                self.assertEqual(
                    {command.name for command in malnews_group.subcommands},
                    {"setchannel", "removechannel", "setrole", "removerole", "test"},
                )
                self.assertIsNotNone(bot._kirin_anime)
                self.assertEqual(
                    {command.name for command in notify_group.subcommands},
                    {"list", "add", "remove", "malnews", "telegram", "quiet", "healthwatch", "notiftest", "sources"},
                )
                self.assertNotIn("social", notify_children)
                self.assertIsNone(bot._kirin_social)
                self.assertIsNotNone(bot._kirin_legacy_notify)
                self.assertIsNotNone(bot._kirin_video)
                self.assertIs(bot._kirin_ytdlp, bot._kirin_video.ytdlp)
                self.assertEqual({command.name for command in telegram_group.subcommands}, {"add", "remove", "discover", "test", "status"})
                self.assertIsNotNone(bot._kirin_telegram)
                self.assertEqual({command.name for command in health_group.subcommands}, {"test"})
                self.assertIsNotNone(bot._kirin_healthwatch)
            finally:
                await bot.close()


class BotOwnerAuthorizationTests(unittest.IsolatedAsyncioTestCase):
    async def test_configured_owner_ids_take_precedence(self):
        bot = SimpleNamespace(owner_id=111)

        self.assertTrue(await is_bot_owner(bot, 222, {"222"}))
        self.assertFalse(await is_bot_owner(bot, 111, {"222"}))

    async def test_bot_owner_id_and_owner_ids_are_supported(self):
        self.assertTrue(await is_bot_owner(SimpleNamespace(owner_id=123), 123))
        self.assertTrue(await is_bot_owner(SimpleNamespace(owner_ids={123, 456}), 456))
        self.assertFalse(await is_bot_owner(SimpleNamespace(owner_ids={123, 456}), 789))

    async def test_application_owner_and_team_fallback(self):
        owner_bot = SimpleNamespace(
            owner_id=None,
            owner_ids=None,
            application_info=lambda: asyncio.sleep(
                0, result=SimpleNamespace(owner=SimpleNamespace(id=321), team=None)
            ),
        )
        self.assertTrue(await is_bot_owner(owner_bot, 321))
        self.assertFalse(await is_bot_owner(owner_bot, 999))

        team_bot = SimpleNamespace(
            owner_id=None,
            owner_ids=None,
            application_info=lambda: asyncio.sleep(
                0,
                result=SimpleNamespace(
                    owner=None,
                    team=SimpleNamespace(members=[SimpleNamespace(id=654)]),
                ),
            ),
        )
        self.assertTrue(await is_bot_owner(team_bot, 654))

    async def test_application_lookup_errors_fail_closed(self):
        async def unavailable():
            raise RuntimeError("Discord API unavailable")

        bot = SimpleNamespace(owner_id=None, owner_ids=None, application_info=unavailable)
        self.assertFalse(await is_bot_owner(bot, 123))


if __name__ == "__main__":
    unittest.main()
