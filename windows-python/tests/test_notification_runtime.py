from __future__ import annotations

import asyncio
import logging
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from runtime.notification_center import NotificationRuntime, _defer
from storage.notification_store import NotificationStore
from storage.settings_warning_store import SettingsWarningStore


class FakeFile:
    def __init__(self, fp, filename):
        self.fp = fp
        self.filename = filename

    def close(self):
        self.fp.close()


class FakeEmbed:
    @classmethod
    def from_dict(cls, value):
        return {"embed": dict(value)}


class FakeAllowedMentions:
    def __init__(self, **kwargs):
        self.values = kwargs

    @classmethod
    def none(cls):
        return cls(everyone=False, users=False, roles=False, replied_user=False)


class FakeMessageable:
    async def send(self, *args, **kwargs):
        captures = dict(kwargs)
        if args:
            captures["content"] = args[0]
        file_values = captures.get("files")
        if file_values is None and captures.get("file") is not None:
            file_values = [captures["file"]]
        captures["file_bytes"] = [file.fp.read() for file in (file_values or [])]
        self.messages.append((args, captures))
        return SimpleNamespace(id=f"message-{len(self.messages)}")


class FakeDiscord:
    File = FakeFile
    Embed = FakeEmbed
    AllowedMentions = FakeAllowedMentions
    Object = lambda **kwargs: SimpleNamespace(**kwargs)
    abc = SimpleNamespace(Messageable=FakeMessageable)


class FakeChannel:
    def __init__(self, channel_id="20", guild=None):
        self.id = channel_id
        self.guild = guild
        self.guild_id = getattr(guild, "id", None)
        self.messages = []

    async def send(self, *args, **kwargs):
        captures = dict(kwargs)
        files = captures.get("files")
        if files is None and captures.get("file") is not None:
            files = [captures["file"]]
        captures["file_bytes"] = [
            file.fp.read() for file in (files or [])
        ]
        self.messages.append((args, captures))
        return SimpleNamespace(id=f"message-{len(self.messages)}")


class FakeGlobalChannel(FakeMessageable):
    def __init__(self, channel_id, guild):
        self.id = channel_id
        self.guild = guild
        self.guild_id = guild.id
        self.messages = []


class FakeGuild:
    def __init__(self, guild_id="10"):
        self.id = guild_id
        self.channels = {}

    def add_channel(self, channel):
        self.channels[str(channel.id)] = channel
        channel.guild = self
        channel.guild_id = self.id

    def get_channel(self, channel_id):
        return self.channels.get(str(channel_id))


class FakeClient:
    def __init__(self, guild):
        self.guilds = [guild]

    def get_guild(self, guild_id):
        return next((guild for guild in self.guilds if str(guild.id) == str(guild_id)), None)


class NotificationRuntimeTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addAsyncCleanup(self._cleanup)
        data_dir = Path(self.temp.name)
        self.store = NotificationStore(data_dir)
        self.settings = SettingsWarningStore(data_dir)
        self.logger = logging.getLogger("test.notification")
        self.runtime = NotificationRuntime(
            self.store,
            self.settings,
            self.logger,
            discord_module=FakeDiscord,
            poll_interval=5,
        )
        self.guild = FakeGuild()
        self.channel = FakeChannel(guild=self.guild)
        self.guild.add_channel(self.channel)
        self.client = FakeClient(self.guild)

    async def _cleanup(self):
        runtime = getattr(self, "runtime", None)
        if runtime is not None:
            await runtime.shutdown()
        temp = getattr(self, "temp", None)
        if temp is not None:
            temp.cleanup()

    async def test_slow_application_commands_can_defer_ephemerally(self):
        calls = []

        class Context:
            is_app = True

            async def defer(self, **kwargs):
                calls.append(kwargs)

        await _defer(Context())
        self.assertEqual(calls, [{"ephemeral": True}])

        await _defer(SimpleNamespace())
        self.assertEqual(calls, [{"ephemeral": True}])

    async def test_global_messageable_send_is_automatically_queued_and_restored(self):
        channel = FakeGlobalChannel("21", self.guild)
        self.assertTrue(self.runtime.install_channel_send())
        try:
            with patch.object(self.store, "is_quiet", return_value=True):
                queued = await channel.send("automatic quiet message")
            self.assertTrue(queued["queued"])
            self.assertEqual(channel.messages, [])
            item = self.store.pending_items()[0]
            self.assertEqual(item["payload"]["content"], "automatic quiet message")
            self.assertTrue(item["source"].startswith("Channel/"))

            with patch.object(self.store, "is_quiet", return_value=False):
                sent = await channel.send("normal delivery")
            self.assertEqual(sent.id, "message-1")
            self.assertEqual(channel.messages[0][1]["content"], "normal delivery")
        finally:
            self.runtime._restore_channel_send()

    async def test_explicit_notification_sender_uses_original_send_without_recursion(self):
        channel = FakeGlobalChannel("22", self.guild)
        self.runtime.install_channel_send()
        try:
            with patch.object(self.store, "is_quiet", return_value=False):
                result = await self.runtime.send_or_queue(channel, {"content": "explicit"}, "Social")
            self.assertEqual(result.id, "message-1")
            self.assertEqual(channel.messages[0][1]["content"], "explicit")
        finally:
            self.runtime._restore_channel_send()

    async def test_send_or_queue_stores_quiet_notification_without_sending(self):
        with patch.object(self.store, "is_quiet", return_value=True):
            result = await self.runtime.send_or_queue(
                self.channel,
                {"content": "queued", "embeds": [{"title": "Test"}]},
                "AniList",
            )
        self.assertTrue(result["queued"])
        self.assertEqual(self.channel.messages, [])
        item = self.store.pending_items()[0]
        self.assertEqual(item["payload"]["content"], "queued")
        self.assertEqual(item["source"], "AniList")

    async def test_send_or_queue_delivers_immediately_and_logs_success(self):
        result = await self.runtime.send_or_queue(
            self.channel, {"content": "now"}, "Social"
        )
        self.assertEqual(result.id, "message-1")
        self.assertEqual(self.channel.messages[0][1]["content"], "now")
        self.assertEqual(self.store.stats("10")["sent"], 1)

    async def test_guild_force_flush_is_not_blocked_by_other_guild_queue(self):
        for index in range(125):
            self.store.enqueue(
                "other-guild",
                str(1000 + index),
                "other",
                {"content": f"unrelated-{index}"},
            )
        target = self.store.enqueue("10", "20", "target", {"content": "target"})
        result = await self.runtime.flush(self.client, guild_id="10", force=True)
        self.assertEqual(result, {"sent": 1, "expired": 0, "failed": 0})
        self.assertEqual(self.channel.messages[0][1]["content"], "target")
        self.assertNotIn(target["id"], [item["id"] for item in self.store.pending_items()])

    async def test_flush_restores_payload_and_removes_queue_entry(self):
        with patch.object(self.store, "is_quiet", return_value=True):
            await self.runtime.send_or_queue(self.channel, {"content": "back online"}, "feed")
        with patch.object(self.store, "is_quiet", return_value=False):
            result = await self.runtime.flush(self.client)
        self.assertEqual(result, {"sent": 1, "expired": 0, "failed": 0})
        self.assertEqual(self.channel.messages[0][1]["content"], "back online")
        self.assertEqual(self.store.pending_items(), [])
        self.assertEqual(self.store.stats("10")["restored"], 1)

    async def test_flush_restores_attachments_and_closes_files(self):
        with patch.object(self.store, "is_quiet", return_value=True):
            await self.runtime.send_or_queue(
                self.channel,
                {"content": "attachment", "file": {"name": "log.txt", "attachment": b"data"}},
                "test",
            )
        with patch.object(self.store, "is_quiet", return_value=False):
            result = await self.runtime.flush(self.client)
        self.assertEqual(result["sent"], 1)
        self.assertEqual(self.channel.messages[0][1]["file_bytes"], [b"data"])
        self.assertEqual(self.store.pending_items(), [])

    async def test_oversized_attachment_is_rejected_before_queue_write(self):
        with patch.object(self.store, "is_quiet", return_value=True):
            with patch("runtime.notification_center.MAX_ATTACHMENT_BYTES", 5):
                with self.assertRaisesRegex(ValueError, "melebihi had 25 MiB"):
                    await self.runtime.send_or_queue(
                        self.channel,
                        {"content": "large", "file": {"name": "big.bin", "attachment": b"123456"}},
                        "test",
                    )
        self.assertEqual(self.store.pending_items(), [])

    async def test_nonportable_interactive_view_is_rejected_instead_of_lost(self):
        with patch.object(self.store, "is_quiet", return_value=True):
            with self.assertRaisesRegex(ValueError, "callback View"):
                await self.runtime.send_or_queue(
                    self.channel, {"content": "button", "view": object()}, "test"
                )
        self.assertEqual(self.store.pending_items(), [])

    async def test_missing_channel_increments_retry_without_dropping_item(self):
        item = self.store.enqueue("10", "404", "test", {"content": "missing"})
        result = await self.runtime.flush(self.client)
        self.assertEqual(result["failed"], 1)
        current = self.store.pending_items()[0]
        self.assertEqual(current["id"], item["id"])
        self.assertEqual(current["attempts"], 1)
        self.assertIn("channel", current["lastError"])

    async def test_flush_skips_quiet_guild_until_forced(self):
        self.store.set_quiet_hours("10", enabled=True, start="23:00", end="07:00")
        item = self.store.enqueue("10", "20", "test", {"content": "deferred"})
        with patch.object(self.store, "is_quiet", return_value=True):
            normal = await self.runtime.flush(self.client)
        self.assertEqual(normal["sent"], 0)
        self.assertEqual(self.store.pending_items()[0]["id"], item["id"])
        forced = await self.runtime.flush(self.client, force=True)
        self.assertEqual(forced["sent"], 1)

    async def test_startup_lifecycle_and_shutdown_checkpoint(self):
        await self.runtime.on_ready(self.client)
        self.assertIsNotNone(self.runtime._poll_task)
        await self.runtime.shutdown()
        self.assertIsNone(self.runtime._poll_task)
        self.assertIsNotNone(self.store.read()["runtime"]["lastHeartbeatAt"])


if __name__ == "__main__":
    unittest.main()
