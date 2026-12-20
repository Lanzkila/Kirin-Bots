from __future__ import annotations

import asyncio
import logging
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

from config import Settings
from runtime.advanced import AdvancedRuntime
from storage.advanced_store import AdvancedStore


class FakeEmbed:
    def __init__(self, **kwargs):
        self.kwargs = kwargs
        self.fields = []

    def add_field(self, **kwargs):
        self.fields.append(kwargs)

    def set_thumbnail(self, **kwargs):
        return self

    def set_footer(self, **kwargs):
        return self


class FakePermissionOverwrite:
    def __init__(self, **kwargs):
        self.values = kwargs


class FakeAllowedMentions:
    def __init__(self, **kwargs):
        self.values = kwargs

    @staticmethod
    def none():
        return None


class FakeObject:
    def __init__(self, id):
        self.id = id


class HashableNamespace(SimpleNamespace):
    __hash__ = object.__hash__


class FakeDiscord:
    Embed = FakeEmbed
    PermissionOverwrite = FakePermissionOverwrite
    AllowedMentions = FakeAllowedMentions
    Object = FakeObject


class AdvancedRuntimeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.store = AdvancedStore(Path(self.temp.name) / "advanced.json")
        self.settings = Settings("token", Path(self.temp.name))
        self.runtime = AdvancedRuntime(
            self.store,
            self.settings,
            logging.getLogger("test.advanced"),
            discord_module=FakeDiscord,
        )

    def tearDown(self):
        self.temp.cleanup()

    def test_rank_snapshot_sorts_xp_then_voice_xp_then_user_id(self):
        self.store.add_xp("g", "user-b", 100, "chat")
        self.store.add_xp("g", "user-a", 100, "chat")
        self.store.add_xp("g", "user-c", 100, "voice")
        data = self.store.guild("g")
        selected, rank, entries = self.runtime._rank_data(data, "user-a")
        self.assertEqual([item[0] for item in entries], ["user-c", "user-a", "user-b"])
        self.assertEqual(rank, 2)
        self.assertEqual(selected["xp"], 100)

    def test_voice_checkpoint_awards_only_full_online_minutes_and_clears_orphans(self):
        async def scenario():
            now = int(__import__("time").time() * 1000)
            self.store.start_voice_session("g", "u", "voice", now - 125_000)
            channel = SimpleNamespace(id="voice")
            member = SimpleNamespace(
                id="u",
                bot=False,
                voice=SimpleNamespace(channel=channel),
            )
            guild = SimpleNamespace(id="g", members=[member])
            self.runtime.bot = SimpleNamespace(guilds=[guild])

            await self.runtime.checkpoint_voice()
            data = self.store.user("g", "u")
            self.assertEqual(data["voiceXp"], 10)
            session = self.store.get_voice_session("g", "u")
            self.assertIsNotNone(session)
            self.assertGreaterEqual(session["checkpointAt"], now - 10_000)

            member.voice = SimpleNamespace(channel=None)
            await self.runtime.checkpoint_voice()
            self.assertIsNone(self.store.get_voice_session("g", "u"))

        asyncio.run(scenario())

    def test_temporary_voice_channel_is_created_tracked_and_removed_when_empty(self):
        async def scenario():
            created = SimpleNamespace(id=9001, members=[], delete=AsyncMock())
            guild = SimpleNamespace(
                id=123,
                create_voice_channel=AsyncMock(return_value=created),
            )
            creator = SimpleNamespace(id=456, category=SimpleNamespace(id=77))
            member = HashableNamespace(
                id=789,
                bot=False,
                guild=guild,
                display_name="Kirin Member",
                move_to=AsyncMock(),
            )
            self.store.update_guild_fields("123", {"tempCreatorId": "456", "tempChannels": []})

            await self.runtime.on_voice_state_update(
                member,
                SimpleNamespace(channel=None),
                SimpleNamespace(channel=creator),
            )
            self.assertEqual(self.store.guild("123")["tempChannels"], ["9001"])
            guild.create_voice_channel.assert_awaited_once()
            member.move_to.assert_awaited_once_with(created, reason="Kirin temporary voice channel")

            await self.runtime.on_voice_state_update(
                member,
                SimpleNamespace(channel=created),
                SimpleNamespace(channel=None),
            )
            created.delete.assert_awaited_once()
            self.assertEqual(self.store.guild("123")["tempChannels"], [])

        asyncio.run(scenario())

    def test_reminder_poll_delivers_due_reminders_and_removes_claimed_rows(self):
        async def scenario():
            now = int(__import__("time").time() * 1000)
            self.store.add_reminder({
                "guildId": "123",
                "channelId": "456",
                "userId": "789",
                "text": "Test reminder",
                "at": now - 100,
            })
            channel = SimpleNamespace(send=AsyncMock())
            self.runtime.bot = SimpleNamespace(
                get_channel=lambda channel_id: channel if channel_id == 456 else None,
                fetch_channel=AsyncMock(),
            )
            await self.runtime.poll_reminders()
            channel.send.assert_awaited_once()
            self.assertIn("<@789>", channel.send.await_args.args[0])
            self.assertEqual(self.store.read()["reminders"], [])

        asyncio.run(scenario())

    def test_chat_xp_award_triggers_level_reward_sync_when_awarded(self):
        async def scenario():
            member = SimpleNamespace(id="u", bot=False, guild=SimpleNamespace(id="g"), display_name="Member")
            message = SimpleNamespace(
                guild=SimpleNamespace(id="g"), author=member, mentions=[],
                channel=SimpleNamespace(id="c"), content="ordinary message",
            )
            self.runtime.bot = SimpleNamespace(user=SimpleNamespace(id="bot"))
            self.runtime.level_rewards.sync = AsyncMock(return_value={"ok": True})
            self.store.update_user_fields("g", "u", {"lastChat": 0})
            await self.runtime.on_message(message)
            self.runtime.level_rewards.sync.assert_awaited_once_with(member, notify=True)

        asyncio.run(scenario())

    def test_voice_state_update_triggers_level_reward_sync(self):
        async def scenario():
            member = HashableNamespace(id=456, bot=False, guild=SimpleNamespace(id=123), voice=SimpleNamespace(channel=None))
            self.runtime.level_rewards.sync = AsyncMock(return_value={"ok": True})
            self.runtime._sync_temporary_voice = AsyncMock()
            await self.runtime.on_voice_state_update(
                member, SimpleNamespace(channel=None), SimpleNamespace(channel=SimpleNamespace(id=789))
            )
            self.runtime.level_rewards.sync.assert_awaited_once_with(member, notify=True)
            self.runtime._sync_temporary_voice.assert_awaited_once()

        asyncio.run(scenario())

    def test_ai_requires_configured_api_key_without_exposing_it(self):
        async def scenario():
            with self.assertRaisesRegex(RuntimeError, "GEMINI_API_KEY"):
                await self.runtime.ask_ai("test", "tester")

        asyncio.run(scenario())


if __name__ == "__main__":
    unittest.main()
