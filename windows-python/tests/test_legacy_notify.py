from __future__ import annotations

import logging
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from runtime.legacy_notify import (
    LegacyNotifyRuntime, migrate_feed_state, normalize_notify_source, unseen_feed_items,
)
from services.notification_feed import normalize_public_feed_url
from services.social_sources import _feed_items


class FakeChannel:
    def __init__(self):
        self.sent = []

    async def send(self, message):
        self.sent.append(message)
        return SimpleNamespace(id="message-1")


class FakeGuild:
    def __init__(self, guild_id, channels):
        self.id, self.channels = guild_id, channels

    def get_channel(self, channel_id):
        return self.channels.get(int(channel_id))


class FakeStore:
    def __init__(self, data):
        self.data, self.saved = data, []

    def guild(self, _guild_id):
        return self.data

    def update_guild_fields(self, _guild_id, patch):
        self.data.update(patch)
        self.saved.append(patch)


class FakeSources:
    def __init__(self, items):
        self.items = items

    async def get_items(self, _source):
        return list(self.items)


class FakeNotifications:
    def __init__(self):
        self.sent = []

    async def send_or_queue(self, channel, message, *, source):
        self.sent.append((source, message))
        return await channel.send(message)


class LegacyNotifyTests(unittest.IsolatedAsyncioTestCase):
    def test_source_validation(self):
        self.assertEqual(normalize_notify_source("twitch", "Example_123")["source"], "example_123")
        self.assertEqual(normalize_notify_source("github", "owner/repo")["source"], "owner/repo")
        self.assertEqual(normalize_notify_source("youtube", "UC" + "a" * 22)["type"], "youtube")
        with self.assertRaises(ValueError):
            normalize_notify_source("twitch", "bad login")
        with self.assertRaises(ValueError):
            normalize_notify_source("invalid", "example")

    def test_unsafe_rss_urls_are_rejected(self):
        for url in ("http://example.com/feed", "https://localhost/feed", "https://127.0.0.1/feed"):
            with self.assertRaises(ValueError):
                normalize_public_feed_url(url)
        with patch("services.notification_feed.socket.getaddrinfo", return_value=[
            (2, 1, 6, "", ("10.0.0.5", 443))
        ]):
            with self.assertRaises(ValueError):
                normalize_public_feed_url("https://private.example/feed")
        ipv6 = normalize_public_feed_url("https://[2606:4700:4700::1111]/feed.xml")
        self.assertEqual(ipv6, "https://[2606:4700:4700::1111]/feed.xml")

    def test_rss_parser_maps_entries_and_rejects_entities(self):
        fixture = b"""<?xml version="1.0"?><rss version="2.0"><channel><item><title>Release A</title><link>https://example.com/release</link><guid>release-a</guid><pubDate>Sun, 20 Dec 2026 10:00:00 GMT</pubDate></item></channel></rss>"""
        parsed = _feed_items(fixture, feed_type="rss")
        self.assertEqual(parsed[0]["key"], "release-a")
        self.assertEqual(parsed[0]["title"], "Release A")
        with self.assertRaises(Exception):
            _feed_items(b"<!DOCTYPE rss [<!ENTITY x SYSTEM 'file:///etc/passwd'>]><rss><channel/></rss>", feed_type="rss")

    def test_unseen_checkpoint_order_and_48_hour_window(self):
        now = 10_000_000
        feed = {"lastKey": "old", "lastSeenAt": now - 100_000, "lastCheckedAt": now}
        items = [
            {"key": "new", "date": now - 10_000},
            {"key": "middle", "date": now - 50_000},
            {"key": "old", "date": now - 100_000},
            {"key": "stale", "date": now - 50 * 60 * 60 * 1000},
        ]
        self.assertEqual([item["key"] for item in unseen_feed_items(feed, items, now_ms=now)], ["middle", "new"])

    def test_legacy_seen_checkpoint_is_migrated(self):
        state = {"seen": {"0:older": 100, "0:newer": 250}}
        feed = {"type": "rss", "createdAt": 50}
        self.assertTrue(migrate_feed_state(state, 0, feed))
        self.assertEqual(feed["lastKey"], "newer")
        self.assertEqual(feed["lastSeenAt"], 250)

    async def test_poll_delivers_through_quiet_hours_and_saves_checkpoint(self):
        now = 1_900_000_000_000
        channel = FakeChannel()
        guild = FakeGuild(123, {456: channel})
        store = FakeStore({"feeds": [{
            "type": "github", "source": "owner/repo", "channelId": "456",
            "lastKey": "old", "lastSeenAt": now - 100_000, "lastCheckedAt": now - 1_000,
        }]})
        items = [
            {"key": "new", "title": "New Release", "link": "https://github.com/owner/repo/releases/tag/v2", "date": now - 10_000},
            {"key": "old", "title": "Old Release", "link": "https://github.com/owner/repo/releases/tag/v1", "date": now - 100_000},
        ]
        notifications = FakeNotifications()
        runtime = LegacyNotifyRuntime(
            store, logging.getLogger("test.notify"), discord_module=SimpleNamespace(),
            social_sources=FakeSources(items), notification_runtime=notifications,
        )
        runtime.client = SimpleNamespace(guilds=[guild])
        with patch("runtime.legacy_notify.time.time", return_value=now / 1000):
            await runtime.poll_once()
        self.assertEqual(len(channel.sent), 1)
        self.assertIn("New Release", channel.sent[0])
        self.assertEqual(notifications.sent[0][0], "Notify/GITHUB")
        self.assertEqual(store.data["feeds"][0]["lastKey"], "new")
        self.assertTrue(store.saved)

    async def test_new_feed_uses_existing_items_as_baseline(self):
        now = 2_000_000_000_000
        channel = FakeChannel()
        store = FakeStore({"feeds": [{
            "type": "github", "source": "owner/repo", "channelId": "456",
            "lastKey": None, "lastSeenAt": now, "createdAt": now, "lastCheckedAt": now,
        }]})
        runtime = LegacyNotifyRuntime(
            store, logging.getLogger("test.notify"), discord_module=SimpleNamespace(),
            social_sources=FakeSources([{
                "key": "old", "title": "Old Release", "link": "https://example.com/old", "date": now - 60_000,
            }]),
        )
        runtime.client = SimpleNamespace(guilds=[FakeGuild(123, {456: channel})])
        with patch("runtime.legacy_notify.time.time", return_value=now / 1000):
            await runtime.poll_once()
        self.assertEqual(channel.sent, [])
        self.assertEqual(store.data["feeds"][0]["lastKey"], "old")

    async def test_empty_twitch_updates_offline_checkpoint(self):
        now = 2_100_000_000_000
        store = FakeStore({"feeds": [{
            "type": "twitch", "source": "example", "channelId": "456",
            "lastKey": "live", "lastSeenAt": now - 1000, "lastCheckedAt": now - 1000,
        }]})
        runtime = LegacyNotifyRuntime(
            store, logging.getLogger("test.notify"), discord_module=SimpleNamespace(),
            social_sources=FakeSources([]),
        )
        runtime.client = SimpleNamespace(guilds=[FakeGuild(123, {456: FakeChannel()})])
        with patch("runtime.legacy_notify.time.time", return_value=now / 1000):
            await runtime.poll_once()
        self.assertEqual(store.data["feeds"][0]["lastKey"], "offline")
        self.assertEqual(store.data["feeds"][0]["lastSeenAt"], now)


if __name__ == "__main__":
    unittest.main()
