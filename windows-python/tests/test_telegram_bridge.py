from __future__ import annotations

import asyncio
import logging
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from runtime.telegram_bridge import TelegramBridgeRuntime
from services.telegram_api import TelegramApiError, TelegramBotApi, normalize_telegram_source
from storage.notification_feed_store import NotificationFeedStore
from storage.telegram_store import TelegramStore


class TelegramSourceTests(unittest.TestCase):
    def test_normalizes_username_links_and_numeric_chat_ids(self):
        self.assertEqual(normalize_telegram_source("@KirinChannel"), "@KirinChannel")
        self.assertEqual(normalize_telegram_source("https://t.me/KirinChannel"), "@KirinChannel")
        self.assertEqual(normalize_telegram_source("-1001234567890"), "-1001234567890")

    def test_rejects_private_invites_unsafe_hosts_and_invalid_usernames(self):
        for value in (
            "https://t.me/+privateInvite",
            "https://t.me/joinchat/secret",
            "http://t.me/channelname",
            "https://evil.example/channelname",
            "@abc",
        ):
            with self.subTest(value=value), self.assertRaises(ValueError):
                normalize_telegram_source(value)

    def test_api_never_includes_secret_in_configuration_errors(self):
        api = TelegramBotApi("top-secret-token")
        with self.assertRaises(TelegramApiError) as caught:
            TelegramBotApi("")._json_request("getMe")
        self.assertNotIn("top-secret-token", str(caught.exception))
        self.assertTrue(api.configured)


class TelegramStoreTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.store = TelegramStore(Path(self.temp.name) / "telegram.json")
        self.store.add_bridge("123456789012345678", {
            "id": "bridge-1",
            "telegramChatId": "-1001234567890",
            "chatTitle": "Kirin Updates",
            "chatUsername": "KirinUpdates",
            "chatType": "channel",
            "discordChannelId": "987654321098765432",
            "roleId": None,
            "enabled": True,
            "lastDeliveredUpdateId": -1,
            "createdAt": 1000,
        })

    def tearDown(self):
        self.temp.cleanup()

    def update(self, update_id=8, date=1_800_000_000, message_id=55):
        return {
            "update_id": update_id,
            "channel_post": {
                "message_id": message_id,
                "date": date,
                "chat": {
                    "id": -1001234567890,
                    "type": "channel",
                    "title": "Kirin Updates",
                    "username": "KirinUpdates",
                },
                "text": "New post",
                "photo": [{"file_id": "photo-small"}, {"file_id": "photo-large", "file_size": 1024}],
            },
        }

    def test_queue_fanout_dedup_media_and_delivery_checkpoint(self):
        first = self.store.enqueue_update(self.update(), now_ms=1_800_000_005_000)
        duplicate = self.store.enqueue_update(self.update(), now_ms=1_800_000_005_000)
        self.assertEqual(first, 1)
        self.assertEqual(duplicate, 0)
        pending = self.store.pending()
        self.assertEqual(len(pending), 1)
        self.assertEqual(pending[0]["message"]["media"]["fileId"], "photo-large")
        self.store.mark_delivered(pending[0]["id"])
        self.assertEqual(self.store.read()["pending"], [])
        bridge = self.store.read()["guilds"]["123456789012345678"]["bridges"][0]
        self.assertEqual(bridge["lastDeliveredUpdateId"], 8)

    def test_expired_update_advances_offset_without_queueing(self):
        added = self.store.enqueue_update(
            self.update(update_id=12, date=1_700_000_000),
            now_ms=1_800_000_005_000,
        )
        self.assertEqual(added, 0)
        self.assertEqual(self.store.read()["lastUpdateId"], 12)
        self.assertEqual(self.store.pending(), [])

    def test_bridge_removal_clears_only_its_pending_rows(self):
        self.store.enqueue_update(self.update(), now_ms=1_800_000_005_000)
        removed = self.store.remove_bridge("123456789012345678", "bridge-1")
        self.assertIsNotNone(removed)
        self.assertEqual(self.store.pending(), [])
        self.assertEqual(self.store.read()["guilds"]["123456789012345678"]["bridges"], [])


class FakeEmbed:
    def __init__(self, **kwargs):
        self.kwargs = kwargs
    def set_author(self, **kwargs):
        self.author = kwargs
    def set_footer(self, **kwargs):
        self.footer = kwargs
    def set_image(self, **kwargs):
        self.image = kwargs
    def add_field(self, **kwargs):
        pass


class FakeDiscord:
    Embed = FakeEmbed

    class ButtonStyle:
        link = "link"

    class ui:
        class View:
            def __init__(self, *, timeout=None):
                self.timeout = timeout
                self.children = []
            def add_item(self, item):
                self.children.append(item)

        class Button:
            def __init__(self, *, style, label, url):
                self.style = style
                self.label = label
                self.url = url


class FakeChannel:
    def __init__(self):
        self.sent = []
    async def send(self, **kwargs):
        self.sent.append(kwargs)
        return SimpleNamespace(id="1")


class FakeApi:
    configured = True
    async def get_updates(self, offset=None):
        return []
    async def download_media(self, file_id, *, maximum):
        return b"image-bytes", "image.jpg"
    async def get_me(self):
        return {"is_bot": True, "username": "KirinBot"}


class TelegramRuntimeTests(unittest.IsolatedAsyncioTestCase):
    async def test_pending_message_sends_embed_attachment_and_checkpoints(self):
        with tempfile.TemporaryDirectory() as directory:
            store = TelegramStore(Path(directory) / "telegram.json")
            store.add_bridge("123456789012345678", {
                "id": "bridge-1",
                "telegramChatId": "-1001234567890",
                "chatTitle": "Kirin Updates",
                "chatUsername": "KirinUpdates",
                "chatType": "channel",
                "discordChannelId": "987654321098765432",
                "roleId": None,
                "enabled": True,
                "lastDeliveredUpdateId": -1,
                "createdAt": 1000,
            })
            store.enqueue_update({
                "update_id": 3,
                "channel_post": {
                    "message_id": 6,
                    "date": 1_800_000_000,
                    "chat": {"id": -1001234567890, "type": "channel", "title": "Kirin Updates", "username": "KirinUpdates"},
                    "caption": "Photo caption",
                    "photo": [{"file_id": "photo-1", "file_size": 500}],
                },
            }, now_ms=1_800_000_010_000)
            channel = FakeChannel()
            guild = SimpleNamespace(get_channel=lambda _id: channel)
            client = SimpleNamespace(get_guild=lambda _id: guild, get_channel=lambda _id: channel)
            feed = NotificationFeedStore(Path(directory) / "notification-feed.json")
            runtime = TelegramBridgeRuntime(
                store, FakeApi(), feed, logging.getLogger("test.telegram"),
                discord_module=FakeDiscord,
            )
            runtime.client = client
            await runtime.deliver_pending()
            self.assertEqual(len(channel.sent), 1)
            self.assertEqual(channel.sent[0]["files"][0]["attachment"], b"image-bytes")
            self.assertTrue(channel.sent[0]["embed"].image["url"].startswith("attachment://"))
            self.assertEqual(channel.sent[0]["view"].children[0].label, "Buka di Telegram")
            self.assertEqual(channel.sent[0]["view"].children[0].url, "https://t.me/KirinUpdates/6")
            self.assertEqual(store.pending(), [])
            self.assertEqual(feed.list()[0]["platform"], "telegram")


if __name__ == "__main__":
    unittest.main()
