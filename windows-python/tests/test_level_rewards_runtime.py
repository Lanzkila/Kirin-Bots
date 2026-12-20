from __future__ import annotations

import logging
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from runtime.level_rewards import LevelRewardRuntime
from storage.advanced_store import AdvancedStore


class FakePermissions:
    def __init__(self, value=0, **flags):
        self.value = value
        for name, enabled in flags.items():
            setattr(self, name, enabled)


class FakeRole:
    def __init__(self, guild, role_id, name, position, *, permissions=0, managed=False):
        self.guild, self.id, self.name, self.position = guild, role_id, name, position
        self.permissions = FakePermissions(permissions)
        self.managed = managed

    async def edit(self, *, name, reason=None):
        self.name = name
        return self


class FakeMember:
    def __init__(self, guild, user_id, roles=None, *, bot=False, top_role=None, manage_roles=False):
        self.guild, self.id, self.roles = guild, user_id, list(roles or [])
        self.bot, self.user = bot, SimpleNamespace(bot=bot)
        self.top_role = top_role
        self.guild_permissions = FakePermissions(manage_roles=manage_roles)
        self.display_name = f"Member {user_id}"
        self.add_calls, self.remove_calls = [], []

    async def add_roles(self, role, *, reason=None):
        self.add_calls.append((role.id, reason))
        if role not in self.roles:
            self.roles.append(role)

    async def remove_roles(self, role, *, reason=None):
        self.remove_calls.append((role.id, reason))
        self.roles = [item for item in self.roles if item.id != role.id]


class FakeChannel:
    def __init__(self, channel_id):
        self.id, self.sent = channel_id, []

    def permissions_for(self, _member):
        return FakePermissions(view_channel=True, send_messages=True, embed_links=True)

    async def send(self, **kwargs):
        self.sent.append(kwargs)


class FakeGuild:
    def __init__(self, guild_id=123):
        self.id = guild_id
        self.roles, self.members, self.channels = [], {}, {}
        self.default_role = FakeRole(self, guild_id, "@everyone", 0)
        self.bot_top_role = FakeRole(self, 9000, "Kirin Bot", 100)
        self.roles.extend([self.default_role, self.bot_top_role])
        self.me = FakeMember(self, 9001, [self.default_role, self.bot_top_role],
                             bot=True, top_role=self.bot_top_role, manage_roles=True)

    async def fetch_roles(self):
        return list(self.roles)

    def get_role(self, role_id):
        return next((role for role in self.roles if int(role.id) == int(role_id)), None)

    async def create_role(self, *, name, permissions, colour, mentionable, hoist, reason=None):
        role = FakeRole(self, 10000 + len(self.roles), name, len(self.roles) + 1, permissions=permissions.value)
        self.roles.append(role)
        return role

    def get_channel(self, channel_id):
        return self.channels.get(int(channel_id))

    async def fetch_channel(self, channel_id):
        return self.channels[int(channel_id)]

    async def fetch_member(self, user_id):
        return self.members[int(user_id)]


class FakeEmbed:
    def __init__(self, **kwargs):
        self.kwargs, self.fields, self.footer = kwargs, [], None

    def add_field(self, **kwargs):
        self.fields.append(kwargs)

    def set_footer(self, **kwargs):
        self.footer = kwargs


class FakeAllowedMentions:
    @staticmethod
    def none():
        return "no-pings"


class FakeDiscord:
    Embed = FakeEmbed
    AllowedMentions = FakeAllowedMentions
    Permissions = SimpleNamespace(none=lambda: FakePermissions(0))


class LevelRewardRuntimeTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.store = AdvancedStore(Path(self.temp.name) / "advanced.json")
        self.guild = FakeGuild()
        self.channel = FakeChannel(777)
        self.guild.channels[777] = self.channel
        self.runtime = LevelRewardRuntime(self.store, logging.getLogger("test.level-rewards"), discord_module=FakeDiscord)
        self.runtime.bot = SimpleNamespace(guilds=[self.guild])

    async def asyncTearDown(self):
        self.temp.cleanup()

    async def test_setup_creates_twenty_tiers_and_reuses_existing_rank_role(self):
        existing = FakeRole(self.guild, 100, "Rank E", 5)
        self.guild.roles.append(existing)
        config = await self.runtime.setup(self.guild)
        self.assertTrue(config["enabled"])
        self.assertEqual(len(config["roles"]), 20)
        self.assertEqual(config["roles"]["5"], "100")
        self.assertEqual(len(self.guild.roles), 22)
        self.assertTrue(all(role.permissions.value == 0 for role in self.guild.roles[2:]))

    async def test_sync_assigns_highest_tier_and_preserves_unrelated_roles(self):
        low = FakeRole(self.guild, 101, "Rank E", 5)
        high = FakeRole(self.guild, 102, "Rank D", 6)
        unrelated = FakeRole(self.guild, 103, "Member", 7)
        self.guild.roles.extend([low, high, unrelated])
        self.store.update_guild_fields("123", {"levelRewards": {
            "enabled": True, "roles": {"5": "101", "10": "102"}, "channelId": None,
        }})
        self.store.add_xp("123", "456", 10000, "chat")
        member = FakeMember(self.guild, 456, [low, unrelated])
        self.guild.members[456] = member
        result = await self.runtime.sync(member)
        self.assertTrue(result["ok"])
        self.assertEqual({role.id for role in member.roles}, {102, 103})
        self.assertEqual(member.add_calls[0][0], 102)
        self.assertEqual(member.remove_calls[0][0], 101)
        state = self.store.user("123", "456")["levelReward"]
        self.assertEqual(state["assignedLevel"], 10)
        self.assertEqual(state["roleId"], "102")

    async def test_sync_sends_one_non_mentioning_tier_notice(self):
        role = FakeRole(self.guild, 105, "Rank E", 5)
        self.guild.roles.append(role)
        self.store.update_guild_fields("123", {"levelRewards": {
            "enabled": True, "roles": {"5": "105"}, "channelId": "777",
        }})
        self.store.add_xp("123", "456", 2500, "chat")
        member = FakeMember(self.guild, 456)
        self.guild.members[456] = member
        await self.runtime.sync(member)
        await self.runtime.sync(member)
        self.assertEqual(len(self.channel.sent), 1)
        self.assertEqual(self.channel.sent[0]["allowed_mentions"], "no-pings")
        self.assertEqual(self.store.user("123", "456")["levelReward"]["notifiedLevel"], 5)

    async def test_missing_role_records_error_and_retry_backoff(self):
        self.store.update_guild_fields("123", {"levelRewards": {"enabled": True, "roles": {}, "channelId": None}})
        self.store.add_xp("123", "456", 2500, "chat")
        member = FakeMember(self.guild, 456)
        result = await self.runtime.sync(member)
        self.assertFalse(result["ok"])
        state = self.store.user("123", "456")["levelReward"]
        self.assertIn("Role", state["error"])
        self.assertGreater(state["retryAt"], 0)
        self.assertTrue((await self.runtime.sync(member))["retry"])

    async def test_paused_rewards_leave_existing_roles_unchanged(self):
        role = FakeRole(self.guild, 101, "Rank E", 5)
        self.guild.roles.append(role)
        self.store.update_guild_fields("123", {"levelRewards": {"enabled": False, "roles": {"5": "101"}}})
        member = FakeMember(self.guild, 456, [role])
        self.assertTrue((await self.runtime.sync(member))["skipped"])
        self.assertEqual([item.id for item in member.roles], [101])

    async def test_setup_rejects_reward_role_above_bot_hierarchy(self):
        unsafe = FakeRole(self.guild, 106, "Rank E", 101)
        self.guild.roles.append(unsafe)
        self.store.update_guild_fields("123", {"levelRewards": {"roles": {"5": "106"}, "enabled": True}})
        with self.assertRaisesRegex(RuntimeError, "di atas"):
            await self.runtime.setup(self.guild)
        self.assertFalse(self.store.guild("123")["levelRewards"]["enabled"])


if __name__ == "__main__":
    unittest.main()
