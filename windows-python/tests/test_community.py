from __future__ import annotations

import asyncio
import logging
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

from runtime.community import CommunityRuntime
from storage.feature_store import FeatureStore
from storage.settings_warning_store import SettingsWarningStore


class FakeEmbed:
    def __init__(self, **kwargs):
        self.kwargs = kwargs


class FakeAllowedMentions:
    @staticmethod
    def none():
        return None


class FakeDiscord:
    Embed = FakeEmbed
    AllowedMentions = FakeAllowedMentions


class FakeNotice:
    def __init__(self):
        self.delete = AsyncMock()


class FakeChannel:
    def __init__(self):
        self.send = AsyncMock(side_effect=lambda **_kwargs: FakeNotice())


class CommunityAutomodTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        root = Path(self.temp.name)
        self.features = FeatureStore(root / "features.json")
        self.settings = SettingsWarningStore(root)
        self.runtime = CommunityRuntime(
            self.features,
            self.settings,
            logging.getLogger("test.community"),
            discord_module=FakeDiscord,
        )

    def tearDown(self):
        self.temp.cleanup()

    def test_spam_rule_uses_six_second_window_and_seven_messages(self):
        settings = {"spam": True}
        for index in range(6):
            self.assertIsNone(
                self.runtime._automod_reason("g", "u", f"message {index}", 0, settings, float(index) * 0.5)
            )
        self.assertEqual(
            self.runtime._automod_reason("g", "u", "message 7", 0, settings, 3.0),
            "spam terlalu cepat",
        )

    def test_duplicate_rule_counts_three_consecutive_matching_messages(self):
        settings = {"duplicates": True}
        self.assertIsNone(self.runtime._automod_reason("g", "u", "same message", 0, settings, 1.0))
        self.assertIsNone(self.runtime._automod_reason("g", "u", "same message", 0, settings, 2.0))
        self.assertEqual(
            self.runtime._automod_reason("g", "u", "same message", 0, settings, 3.0),
            "mesej duplicate berulang",
        )
        self.assertIsNone(self.runtime._automod_reason("g", "u", "different message", 0, settings, 4.0))

    def test_invite_caps_and_mention_rules(self):
        self.assertEqual(
            self.runtime._automod_reason("g", "invite", "Join https://discord.gg/example", 0, {"invites": True}, 1.0),
            "Discord invite tidak dibenarkan",
        )
        self.assertEqual(
            self.runtime._automod_reason("g", "caps", "THIS MESSAGE IS WAY TOO LOUD", 0, {"caps": True}, 1.0),
            "terlalu banyak huruf besar",
        )
        self.assertEqual(
            self.runtime._automod_reason("g", "mentions", "hello", 6, {"mentions": True}, 1.0),
            "terlalu banyak mention",
        )

    def test_on_message_deletes_spam_and_records_a_moderation_case(self):
        async def scenario():
            await asyncio.to_thread(self.features.update_settings, "123", {"automod": {"spam": True}})
            channel = FakeChannel()
            author = SimpleNamespace(
                id=456,
                bot=False,
                mention="<@456>",
                guild_permissions=SimpleNamespace(manage_messages=False),
            )
            mentions = SimpleNamespace(users=[], roles=[])
            messages = []
            results = []
            for _ in range(7):
                message = SimpleNamespace(
                    guild=SimpleNamespace(id=123),
                    author=author,
                    content="repeated fast message",
                    mentions=mentions,
                    channel=channel,
                    delete=AsyncMock(),
                )
                messages.append(message)
                results.append(await self.runtime.on_message(message))

            self.assertEqual(results, [False, False, False, False, False, False, True])
            messages[-1].delete.assert_awaited_once()
            channel.send.assert_awaited_once()
            cases = await asyncio.to_thread(self.features.cases_for, "123", "456")
            self.assertEqual(len(cases), 1)
            self.assertEqual(cases[0]["type"], "AUTOMOD")
            self.assertEqual(cases[0]["reason"], "spam terlalu cepat")
            await self.runtime.shutdown()

        asyncio.run(scenario())


if __name__ == "__main__":
    unittest.main()
