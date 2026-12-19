from __future__ import annotations

import asyncio
import importlib.util
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from config import Settings
from core.prefix import DEFAULT_PREFIX
from runtime.discord_client import create_bot, resolve_prefix


class FakeAdvancedStore:
    def __init__(self, prefixes=None):
        self.prefixes = prefixes or {}

    def get_prefix(self, guild_id, default=DEFAULT_PREFIX):
        return self.prefixes.get(str(guild_id), default)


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
            finally:
                await bot.close()


if __name__ == "__main__":
    unittest.main()
