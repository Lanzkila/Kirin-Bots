from __future__ import annotations

import asyncio
import logging
import tempfile
import time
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


class FakeButton:
    def __init__(self, **kwargs):
        self.__dict__.update(kwargs)
        self.callback = None

class FakeView:
    def __init__(self, *, timeout=None):
        self.timeout = timeout
        self.children = []
    def add_item(self, item):
        self.children.append(item)

class FakeUI:
    View = FakeView
    Button = FakeButton

class FakeButtonStyles:
    success = "success"
    danger = "danger"

class FakeDiscord:
    Embed = FakeEmbed
    AllowedMentions = FakeAllowedMentions
    ui = FakeUI
    ButtonStyle = FakeButtonStyles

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

    def test_suggestion_buttons_match_counts_and_lock_closed_items(self):
        pending = self.runtime._suggestion_view({
            "id": 17, "status": "pending", "up": [1, 2, 3], "down": [4],
        })
        self.assertEqual([button.label for button in pending.children], ["👍 3", "👎 1"])
        self.assertTrue(all(not button.disabled for button in pending.children))
        closed = self.runtime._suggestion_view({
            "id": 17, "status": "accepted", "up": [1, 2, 3], "down": [4],
        })
        self.assertTrue(all(button.disabled for button in closed.children))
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


class FakeRole:
    def __init__(self, role_id: int):
        self.id = role_id


class FakeLifecycleMember:
    def __init__(self, role: FakeRole):
        self.roles = [role]
        self.remove_attempts = 0

    async def remove_roles(self, role, *, reason=None):
        self.remove_attempts += 1
        if self.remove_attempts == 1:
            raise RuntimeError("temporary Discord API failure")
        if role in self.roles:
            self.roles.remove(role)


class FakeDeleteChannel:
    def __init__(self):
        self.delete_attempts = 0
        self.deleted = False

    async def delete(self, *, reason=None):
        self.delete_attempts += 1
        if self.delete_attempts == 1:
            raise RuntimeError("temporary Discord API failure")
        self.deleted = True


class FakeNotFound(Exception):
    status = 404


class FakeLifecycleGuild:
    def __init__(self, guild_id: int, *, channel=None, member=None, role=None):
        self.id = guild_id
        self._channel = channel
        self._member = member
        self._role = role
        self.fetch_channel_error = None

    def get_channel(self, channel_id):
        return self._channel if self._channel and self._channel_id == int(channel_id) else None

    async def fetch_channel(self, channel_id):
        if self.fetch_channel_error is not None:
            raise self.fetch_channel_error
        return self.get_channel(channel_id)

    def get_member(self, user_id):
        return self._member if self._member and self._member_id == int(user_id) else None

    async def fetch_member(self, user_id):
        return self.get_member(user_id)

    def get_role(self, role_id):
        return self._role if self._role and self._role.id == int(role_id) else None

    def configure_ids(self, *, channel_id=None, member_id=None):
        self._channel_id = channel_id
        self._member_id = member_id


class FakeLifecycleBot:
    def __init__(self, guild):
        self.guild = guild

    def get_guild(self, guild_id):
        return self.guild if self.guild.id == int(guild_id) else None


class CommunityLifecycleTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        root = Path(self.temp.name)
        self.features = FeatureStore(root / "features.json")
        self.settings = SettingsWarningStore(root)
        self.runtime = CommunityRuntime(
            self.features,
            self.settings,
            logging.getLogger("test.community.lifecycle"),
            discord_module=FakeDiscord,
        )

    def tearDown(self):
        self.temp.cleanup()

    GUILD_ID = 123456789012345678
    USER_ID = 234567890123456789
    ROLE_ID = 345678901234567890
    CHANNEL_ID = 456789012345678901

    def _attach_guild(self, *, channel=None, member=None, role=None):
        if channel is not None:
            channel.id = self.CHANNEL_ID
        guild = FakeLifecycleGuild(
            self.GUILD_ID,
            channel=channel,
            member=member,
            role=role,
        )
        guild.configure_ids(channel_id=self.CHANNEL_ID, member_id=self.USER_ID)
        self.runtime.bot = FakeLifecycleBot(guild)
        self.runtime._last_cleanup = time.monotonic()
        return guild

    def test_expired_temp_role_is_kept_after_api_failure_and_retried(self):
        async def scenario():
            role = FakeRole(self.ROLE_ID)
            member = FakeLifecycleMember(role)
            self._attach_guild(member=member, role=role)
            item = {
                "guildId": str(self.GUILD_ID),
                "userId": str(self.USER_ID),
                "roleId": str(self.ROLE_ID),
                "expiresAt": 0,
            }
            self.features.add_temp_role(item)

            await self.runtime.poll()
            self.assertEqual(len(self.features.due_temp_roles()), 1)
            self.assertIn(role, member.roles)

            await self.runtime.poll()
            self.assertEqual(self.features.due_temp_roles(), [])
            self.assertNotIn(role, member.roles)
            self.assertEqual(member.remove_attempts, 2)

        asyncio.run(scenario())

    def test_pending_ticket_delete_is_kept_after_api_failure_and_retried(self):
        async def scenario():
            channel = FakeDeleteChannel()
            self._attach_guild(channel=channel)
            item = {
                "guildId": str(self.GUILD_ID),
                "channelId": str(self.CHANNEL_ID),
                "at": 0,
                "reason": "Test ticket close",
            }
            self.features.add_pending_delete(item)

            await self.runtime.poll()
            self.assertEqual(len(self.features.due_pending_deletes()), 1)
            self.assertFalse(channel.deleted)

            await self.runtime.poll()
            self.assertEqual(self.features.due_pending_deletes(), [])
            self.assertTrue(channel.deleted)
            self.assertEqual(channel.delete_attempts, 2)

        asyncio.run(scenario())

    def test_expired_temp_role_is_retained_when_guild_is_unavailable(self):
        async def scenario():
            role = FakeRole(self.ROLE_ID)
            member = FakeLifecycleMember(role)
            self._attach_guild(member=member, role=role)
            self.runtime.bot = SimpleNamespace(get_guild=lambda _guild_id: None)
            item = {
                "guildId": str(self.GUILD_ID),
                "userId": str(self.USER_ID),
                "roleId": str(self.ROLE_ID),
                "expiresAt": 0,
            }
            self.features.add_temp_role(item)

            await self.runtime.poll()

            self.assertEqual(self.features.due_temp_roles(), [item])
            self.assertIn(role, member.roles)
            self.assertEqual(member.remove_attempts, 0)

        asyncio.run(scenario())

    def test_pending_ticket_delete_is_retained_when_guild_is_unavailable(self):
        async def scenario():
            channel = FakeDeleteChannel()
            self._attach_guild(channel=channel)
            self.runtime.bot = SimpleNamespace(get_guild=lambda _guild_id: None)
            item = {
                "guildId": str(self.GUILD_ID),
                "channelId": str(self.CHANNEL_ID),
                "at": 0,
                "reason": "Guild unavailable retry",
            }
            self.features.add_pending_delete(item)

            await self.runtime.poll()

            self.assertEqual(self.features.due_pending_deletes(), [item])
            self.assertFalse(channel.deleted)
            self.assertEqual(channel.delete_attempts, 0)

        asyncio.run(scenario())

    def test_restore_keeps_ticket_when_channel_fetch_fails_transiently(self):
        async def scenario():
            await asyncio.to_thread(
                self.features.open_ticket,
                str(self.GUILD_ID),
                str(self.USER_ID),
                str(self.CHANNEL_ID),
            )
            guild = self._attach_guild()
            guild.fetch_channel_error = RuntimeError("temporary Discord API failure")

            await self.runtime.restore()

            self.assertIsNotNone(
                self.features.ticket_by_channel(self.GUILD_ID, self.CHANNEL_ID)
            )
            self.assertEqual(self.features.read()["pendingDeletes"], [])

        asyncio.run(scenario())

    def test_restore_closes_ticket_only_after_confirmed_channel_not_found(self):
        async def scenario():
            await asyncio.to_thread(
                self.features.open_ticket,
                str(self.GUILD_ID),
                str(self.USER_ID),
                str(self.CHANNEL_ID),
            )
            guild = self._attach_guild()
            guild.fetch_channel_error = FakeNotFound("channel no longer exists")

            await self.runtime.restore()

            self.assertIsNone(
                self.features.ticket_by_channel(self.GUILD_ID, self.CHANNEL_ID)
            )
            self.assertEqual(self.features.read()["pendingDeletes"], [])

        asyncio.run(scenario())

    def test_restore_schedules_persisted_ticket_delete_at_its_deadline(self):
        async def scenario():
            channel = FakeDeleteChannel()
            self._attach_guild(channel=channel)
            item = {
                "guildId": str(self.GUILD_ID),
                "channelId": str(self.CHANNEL_ID),
                "at": int(time.time() * 1000) + 1_000,
                "reason": "Restored ticket close",
            }
            self.features.add_pending_delete(item)

            await self.runtime.restore()
            task = self.runtime._pending_delete_tasks.get(
                (str(self.GUILD_ID), str(self.CHANNEL_ID))
            )
            self.assertIsNotNone(task)
            await asyncio.wait_for(task, timeout=2.0)

            self.assertEqual(channel.delete_attempts, 1)
            self.assertEqual(len(self.features.read()["pendingDeletes"]), 1)

            await self.runtime.poll()

            self.assertEqual(channel.delete_attempts, 2)
            self.assertTrue(channel.deleted)
            self.assertEqual(self.features.read()["pendingDeletes"], [])

        asyncio.run(scenario())

    def test_ticket_close_commits_pending_delete_and_schedules_deadline(self):
        async def scenario():
            channel = FakeDeleteChannel()
            guild = self._attach_guild(channel=channel)
            await asyncio.to_thread(
                self.features.open_ticket,
                str(self.GUILD_ID),
                str(self.USER_ID),
                str(self.CHANNEL_ID),
            )
            actor = SimpleNamespace(
                id=self.USER_ID,
                guild_permissions=SimpleNamespace(
                    manage_messages=False,
                    manage_channels=False,
                ),
            )
            context = SimpleNamespace(
                author=actor,
                is_app=False,
                respond=AsyncMock(),
            )
            started_at = int(time.time() * 1000)

            await self.runtime._close_ticket(guild, channel, None, ctx=context)

            self.assertIsNone(
                self.features.ticket_by_channel(self.GUILD_ID, self.CHANNEL_ID)
            )
            pending = self.features.read()["pendingDeletes"]
            self.assertEqual(len(pending), 1)
            self.assertGreaterEqual(pending[0]["at"], started_at + 2_900)
            self.assertLessEqual(pending[0]["at"], started_at + 3_200)
            self.assertIn(
                (str(self.GUILD_ID), str(self.CHANNEL_ID)),
                self.runtime._pending_delete_tasks,
            )
            context.respond.assert_awaited_once()
            await self.runtime.shutdown()
            self.assertEqual(self.features.read()["pendingDeletes"], pending)

        asyncio.run(scenario())

    def test_shutdown_cancels_delayed_delete_without_losing_persisted_record(self):
        async def scenario():
            channel = FakeDeleteChannel()
            self._attach_guild(channel=channel)
            item = {
                "guildId": str(self.GUILD_ID),
                "channelId": str(self.CHANNEL_ID),
                "at": int(time.time() * 1000) + 60_000,
                "reason": "Shutdown persistence test",
            }
            self.features.add_pending_delete(item)
            self.runtime._schedule_pending_delete(item)
            self.assertTrue(self.runtime._pending_delete_tasks)

            await self.runtime.shutdown()

            self.assertFalse(self.runtime._pending_delete_tasks)
            self.assertEqual(self.features.read()["pendingDeletes"], [item])
            self.assertFalse(channel.deleted)

        asyncio.run(scenario())

    def test_poll_loop_survives_transient_poll_errors(self):
        from unittest.mock import patch

        async def scenario():
            self.runtime.poll = AsyncMock(
                side_effect=[RuntimeError("temporary poll failure"), asyncio.CancelledError()]
            )
            with patch(
                "runtime.community.asyncio.sleep",
                new=AsyncMock(return_value=None),
            ):
                with self.assertRaises(asyncio.CancelledError):
                    await self.runtime._poll_loop()
            self.assertEqual(self.runtime.poll.await_count, 2)

        asyncio.run(scenario())


if __name__ == "__main__":
    unittest.main()
