from __future__ import annotations

import logging
import unittest
from types import SimpleNamespace

from runtime.error_log import ErrorLogRuntime, _error_text, _safe


class FakeEmbed:
    def __init__(self, **kwargs):
        self.__dict__.update(kwargs)
        self.fields = []

    def add_field(self, **kwargs):
        self.fields.append(kwargs)


class FakeAllowedMentions:
    @staticmethod
    def none():
        return "no-mentions"


class FakeDiscord:
    Embed = FakeEmbed
    AllowedMentions = FakeAllowedMentions


class FakeChannel:
    def __init__(self, text_based=True):
        self.text_based = text_based
        self.sent = []

    def is_text_based(self):
        return self.text_based

    async def send(self, **kwargs):
        self.sent.append(kwargs)


class FakeGuild:
    def __init__(self, channel):
        self.channel = channel

    def get_channel(self, _channel_id):
        return self.channel


class FakeBot:
    def __init__(self, guild):
        self.guild = guild
        self.listeners = {}

    def add_listener(self, callback, name):
        self.listeners[name] = callback

    def get_guild(self, _guild_id):
        return self.guild


class FakeStore:
    def __init__(self, channel_id="123456789012345678"):
        self.channel_id = channel_id

    def guild(self, _guild_id):
        return {"errorLogChannelId": self.channel_id}


class ErrorLogTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.channel = FakeChannel()
        self.bot = FakeBot(FakeGuild(self.channel))
        self.runtime = ErrorLogRuntime(
            FakeStore(), logging.getLogger("test.error-log"),
            discord_module=FakeDiscord, throttle_seconds=600,
        )
        self.runtime.register(self.bot)

    async def test_reports_unexpected_error_with_mentions_disabled(self):
        error = RuntimeError("@everyone database failed")
        sent = await self.runtime.report(987654321012345678, "Slash command: ping", error)
        self.assertTrue(sent)
        self.assertEqual(len(self.channel.sent), 1)
        payload = self.channel.sent[0]
        self.assertEqual(payload["allowed_mentions"], "no-mentions")
        self.assertEqual(payload["embed"].title, "⚠️ Bot Error")
        fields = {field["name"]: field["value"] for field in payload["embed"].fields}
        self.assertIn("Source", fields)
        self.assertIn("@\u200beveryone", fields["Error (1)"])

    async def test_throttles_repeated_error_signature(self):
        error = RuntimeError("same failure")
        first = await self.runtime.report(987654321012345678, "Bridge command: ping", error)
        second = await self.runtime.report(987654321012345678, "Bridge command: ping", error)
        self.assertTrue(first)
        self.assertFalse(second)
        self.assertEqual(len(self.channel.sent), 1)

    async def test_missing_or_non_text_error_channel_is_safe(self):
        runtime = ErrorLogRuntime(
            FakeStore(channel_id="not-a-channel"), logging.getLogger("test.error-log"),
            discord_module=FakeDiscord,
        )
        runtime.register(self.bot)
        self.assertFalse(await runtime.report(987654321012345678, "command", RuntimeError("x")))

        self.runtime.client = FakeBot(FakeGuild(FakeChannel(text_based=False)))
        self.assertFalse(await self.runtime.report(987654321012345678, "command", RuntimeError("x")))

    async def test_expected_command_input_errors_are_not_reported(self):
        class MissingPermissions(Exception):
            pass

        context = SimpleNamespace(
            guild=SimpleNamespace(id=987654321012345678),
            command=SimpleNamespace(qualified_name="ban"),
            is_app=True,
        )
        await self.runtime.on_bridge_command_error(context, MissingPermissions("permission denied"))
        self.assertEqual(self.channel.sent, [])

    async def test_bridge_error_listener_is_registered(self):
        self.assertIn("on_bridge_command_error", self.bot.listeners)
        self.assertEqual(self.bot.listeners["on_bridge_command_error"], self.runtime.on_bridge_command_error)

    def test_safe_text_and_error_stack_are_bounded(self):
        self.assertNotIn("@everyone", _safe("@everyone", 30))
        long_error = RuntimeError("x" * 5000)
        self.assertLessEqual(len(_error_text(long_error)), 3000)


if __name__ == "__main__":
    unittest.main()
