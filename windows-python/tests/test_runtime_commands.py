from __future__ import annotations

import asyncio
import logging
import tempfile
import unittest
from unittest.mock import AsyncMock
from pathlib import Path
from types import SimpleNamespace

from runtime.commands import _is_manage_guild, _presence_status, register_core_commands
from runtime.presence import PresenceManager
from storage.advanced_store import AdvancedStore


class FakeBridgeGroup:
    def __init__(self, name):
        self.name = name
        self.subcommands = []

    def command(self, name=None, description=None):
        def decorator(function):
            self.subcommands.append(SimpleNamespace(name=name or function.__name__, callback=function))
            return function
        return decorator


class FakeBot:
    def __init__(self):
        self.bridge_commands = []
        self.latency = 0.125

    def bridge_command(self, name=None, description=None):
        def decorator(function):
            self.bridge_commands.append(SimpleNamespace(name=name or function.__name__, callback=function))
            return function
        return decorator

    def bridge_group(self, name=None, description=None, invoke_without_command=False):
        def decorator(function):
            group = FakeBridgeGroup(name or function.__name__)
            group.callback = function
            self.bridge_commands.append(group)
            return group
        return decorator


class FakeBridge:
    @staticmethod
    def map_to(name):
        def decorate(callback):
            callback.__kirin_map_to__ = name
            return callback
        return decorate

    @staticmethod
    def bridge_option(_name, input_type=None, **_kwargs):
        return lambda callback: callback


class CommandRegistrationTests(unittest.TestCase):
    def test_initial_core_command_groups_are_registered(self):
        bot = FakeBot()
        with tempfile.TemporaryDirectory() as tmp:
            presence = PresenceManager(Path(tmp) / "presence.json")
            register_core_commands(
                bot,
                FakeBridge,
                AdvancedStore(Path(tmp) / "advanced.json"),
                presence,
                lambda _user_id: asyncio.sleep(0, result=True),
                logging.getLogger("test"),
            )

        self.assertEqual({item.name for item in bot.bridge_commands}, {"ping", "prefix", "presence"})
        groups = {
            item.name: {sub.name for sub in item.subcommands}
            for item in bot.bridge_commands if hasattr(item, "subcommands")
        }
        self.assertEqual(groups["prefix"], {"set", "reset"})
        self.assertEqual(groups["presence"], {"set", "auto", "reset"})
        presence_group = next(item for item in bot.bridge_commands if item.name == "presence")
        self.assertEqual(getattr(presence_group.callback, "__kirin_map_to__", None), "status")

    def test_presence_auto_uses_atomic_manager_update_and_checks_guild_owner(self):
        async def scenario():
            bot = FakeBot()
            with tempfile.TemporaryDirectory() as tmp:
                manager = SimpleNamespace(
                    config={"mode": "manual", "manual": {"type": "playing", "text": "/help"},
                            "auto": {"intervalSeconds": 75}},
                    set_auto=AsyncMock(return_value=120),
                    set_interval=AsyncMock(),
                    set_mode=AsyncMock(),
                    set_manual=AsyncMock(),
                    reset=AsyncMock(),
                    current_activity=lambda: {"type": "playing", "text": "/help", "source": "manual"},
                    running=True,
                )

                async def owner_check(_user_id):
                    return True

                register_core_commands(
                    bot, FakeBridge, AdvancedStore(Path(tmp) / "advanced.json"),
                    manager, owner_check, logging.getLogger("test.presence.auto"),
                )
                group = next(item for item in bot.bridge_commands if item.name == "presence")
                command = next(item.callback for item in group.subcommands if item.name == "auto")

                ctx = SimpleNamespace(
                    guild=SimpleNamespace(id=123),
                    author=SimpleNamespace(id=456),
                    is_app=True,
                    respond=AsyncMock(),
                )
                await command(ctx, "on", 120)
                manager.set_auto.assert_awaited_once_with(True, 120)
                manager.set_interval.assert_not_awaited()
                manager.set_mode.assert_not_awaited()
                self.assertIn("120 saat", ctx.respond.await_args.args[0])

                dm = SimpleNamespace(
                    guild=None,
                    author=SimpleNamespace(id=456),
                    is_app=True,
                    respond=AsyncMock(),
                )
                await command(dm, "on", None)
                self.assertEqual(manager.set_auto.await_count, 1)
                self.assertIn("dalam server", dm.respond.await_args.args[0])

                async def not_owner(_user_id):
                    return False

                other_bot = FakeBot()
                register_core_commands(
                    other_bot, FakeBridge, AdvancedStore(Path(tmp) / "other-advanced.json"),
                    manager, not_owner, logging.getLogger("test.presence.non-owner"),
                )
                other_group = next(item for item in other_bot.bridge_commands if item.name == "presence")
                other_auto = next(item.callback for item in other_group.subcommands if item.name == "auto")
                non_owner = SimpleNamespace(
                    guild=SimpleNamespace(id=123),
                    author=SimpleNamespace(id=999),
                    is_app=True,
                    respond=AsyncMock(),
                )
                await other_auto(non_owner, "off", None)
                self.assertEqual(manager.set_auto.await_count, 1)
                self.assertIn("pemilik bot", non_owner.respond.await_args.args[0])

        asyncio.run(scenario())

    def test_message_prefix_shortcut_updates_prefix_for_manage_guild(self):
        class Store:
            prefix = "~"

            def get_prefix(self, _guild_id, default):
                return self.prefix or default

            def set_prefix(self, _guild_id, value):
                self.prefix = value

        async def scenario():
            from runtime.commands import handle_prefix_message

            store = Store()
            reply = AsyncMock()
            message = SimpleNamespace(
                guild=SimpleNamespace(id=123),
                author=SimpleNamespace(guild_permissions=SimpleNamespace(manage_guild=True)),
                content="  ~ ke !!  ",
                reply=reply,
            )
            self.assertTrue(await handle_prefix_message(message, store))
            self.assertEqual(store.prefix, "!!")
            reply.assert_awaited_once()
            self.assertIn("ditukar daripada", reply.await_args.args[0])

        asyncio.run(scenario())

    def test_message_prefix_shortcut_consumes_denied_and_invalid_requests(self):
        class Store:
            prefix = "~"
            writes = []

            def get_prefix(self, _guild_id, default):
                return self.prefix or default

            def set_prefix(self, _guild_id, value):
                self.writes.append(value)
                self.prefix = value

        async def scenario():
            from runtime.commands import handle_prefix_message

            store = Store()
            denied_reply = AsyncMock()
            denied = SimpleNamespace(
                guild=SimpleNamespace(id=123),
                author=SimpleNamespace(guild_permissions=SimpleNamespace(manage_guild=False)),
                content="~ ke !!",
                reply=denied_reply,
            )
            self.assertTrue(await handle_prefix_message(denied, store))
            self.assertIn("Manage Server", denied_reply.await_args.args[0])
            self.assertEqual(store.writes, [])

            invalid_reply = AsyncMock()
            invalid = SimpleNamespace(
                guild=SimpleNamespace(id=123),
                author=SimpleNamespace(guild_permissions=SimpleNamespace(manage_guild=True)),
                content="~ ke abc",
                reply=invalid_reply,
            )
            self.assertTrue(await handle_prefix_message(invalid, store))
            self.assertIn("1–3 simbol", invalid_reply.await_args.args[0])
            self.assertEqual(store.writes, [])

            unrelated = SimpleNamespace(
                guild=SimpleNamespace(id=123),
                author=SimpleNamespace(guild_permissions=SimpleNamespace(manage_guild=True)),
                content="~play song",
                reply=AsyncMock(),
            )
            self.assertFalse(await handle_prefix_message(unrelated, store))
            unrelated.reply.assert_not_awaited()

        asyncio.run(scenario())

    def test_manage_guild_permission_check(self):
        allowed = SimpleNamespace(author=SimpleNamespace(guild_permissions=SimpleNamespace(manage_guild=True)))
        denied = SimpleNamespace(author=SimpleNamespace(guild_permissions=SimpleNamespace(manage_guild=False)))
        missing = SimpleNamespace(author=SimpleNamespace())
        self.assertTrue(_is_manage_guild(allowed))
        self.assertFalse(_is_manage_guild(denied))
        self.assertFalse(_is_manage_guild(missing))

    def test_presence_status_uses_manager_config_and_current_activity(self):
        manager = SimpleNamespace(
            config={
                "mode": "auto",
                "manual": {"type": "playing", "text": "/help"},
                "auto": {"intervalSeconds": 60},
            },
            current_activity=lambda: {
                "type": "listening", "text": "A Song", "source": "runtime", "state": "playing"
            },
            running=True,
        )
        status = _presence_status(manager)
        self.assertIn("Auto • playing", status)
        self.assertIn("Listening", status)
        self.assertIn("A Song", status)
        self.assertIn("60 saat", status)


if __name__ == "__main__":
    unittest.main()
