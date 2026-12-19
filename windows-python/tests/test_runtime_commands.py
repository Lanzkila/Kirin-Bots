from __future__ import annotations

import asyncio
import logging
import tempfile
import unittest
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
    def map_to(_name):
        return lambda callback: callback


class FakeDiscord:
    @staticmethod
    def option(_name, **_kwargs):
        return lambda callback: callback


class CommandRegistrationTests(unittest.TestCase):
    def test_initial_core_command_groups_are_registered(self):
        bot = FakeBot()
        with tempfile.TemporaryDirectory() as tmp:
            presence = PresenceManager(Path(tmp) / "presence.json")
            register_core_commands(
                bot,
                FakeDiscord,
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
