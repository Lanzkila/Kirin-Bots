from __future__ import annotations

import logging
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from runtime.legacy_notify import (
    LegacyNotifyRuntime, migrate_feed_state, migrate_legacy_social, normalize_notify_source, unseen_feed_items,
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

    def test_unseen_checkpoint_order_and_7_day_window(self):
        now = 10_000_000
        feed = {"lastKey": "old", "lastSeenAt": now - 100_000, "lastCheckedAt": now}
        items = [
            {"key": "new", "date": now - 10_000},
            {"key": "middle", "date": now - 50_000},
            {"key": "old", "date": now - 100_000},
            {"key": "stale", "date": now - 8 * 24 * 60 * 60 * 1000},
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
        with patch("runtime.feeds.poller.time.time", return_value=now / 1000):
            await runtime.poll_once()
        self.assertEqual(len(channel.sent), 1)
        self.assertIn("New Release", channel.sent[0]["embed"]["title"])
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
        with patch("runtime.feeds.poller.time.time", return_value=now / 1000):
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
        with patch("runtime.feeds.poller.time.time", return_value=now / 1000):
            await runtime.poll_once()
        self.assertEqual(store.data["feeds"][0]["lastKey"], "offline")
        self.assertEqual(store.data["feeds"][0]["lastSeenAt"], now)


    def test_all_provider_types_are_registered(self):
        from services.feeds import LABELS, PROVIDERS
        self.assertEqual(set(PROVIDERS), {
            "youtube", "twitch", "github", "tiktok", "instagram", "bluesky",
            "mastodon", "medium", "tumblr", "substack", "rss",
        })
        self.assertEqual(set(LABELS), set(PROVIDERS))

    def test_legacy_social_migration_preserves_tiktok_checkpoints(self):
        now = 1_900_000_000_000
        state = {
            "feeds": [{
                "type": "tiktok", "source": "creator", "channelId": "456",
                "lastVideoKey": None, "lastLiveStatus": None,
            }],
            "social": [{
                "type": "tiktok", "source": "creator", "channelId": "456",
                "lastVideoKey": "video-9", "lastVideoSeenAt": now - 90_000,
                "lastLiveStatus": "live", "lastLiveKey": "live-4",
                "lastCheckedAt": now - 1_000, "roleId": "789",
            }],
        }
        self.assertTrue(migrate_legacy_social(state, now_ms=now))
        merged = state["feeds"][0]
        self.assertEqual(merged["lastVideoKey"], "video-9")
        self.assertEqual(merged["lastVideoSeenAt"], now - 90_000)
        self.assertEqual(merged["lastLiveStatus"], "live")
        self.assertEqual(merged["lastLiveKey"], "live-4")
        self.assertEqual(merged["roleId"], "789")
        self.assertEqual(state["socialMigratedAt"], now)
        self.assertFalse(migrate_legacy_social(state, now_ms=now + 1))

    def test_provider_url_resolvers(self):
        from services.feeds.tiktok import resolve as resolve_tiktok, live_status
        from services.feeds.bluesky import resolve as resolve_bluesky
        from services.feeds.mastodon import resolve as resolve_mastodon
        from services.feeds.medium import resolve as resolve_medium
        from services.feeds.tumblr import resolve as resolve_tumblr
        from services.feeds.substack import resolve as resolve_substack
        async def run():
            with patch("services.notification_feed.socket.getaddrinfo", return_value=[
                (2, 1, 6, "", ("93.184.216.34", 443))
            ]):
                tik = await resolve_tiktok("https://www.tiktok.com/@creator")
                blue = await resolve_bluesky("https://bsky.app/profile/alice.bsky.social")
                masto = await resolve_mastodon("https://mastodon.example/@alice")
                medium = await resolve_medium("https://medium.com/@alice")
                tumblr = await resolve_tumblr("https://alice.tumblr.com")
                substack = await resolve_substack("https://alice.substack.com")
            self.assertEqual(tik["source"], "creator")
            self.assertIn("/tiktok/user/", tik["videoFeedUrl"])
            self.assertIn("/tiktok/live/", tik["liveFeedUrl"])
            self.assertEqual(blue["feedUrl"], "https://bsky.app/profile/alice.bsky.social/rss")
            self.assertTrue(masto["feedUrl"].endswith("/users/alice.rss"))
            self.assertTrue(medium["feedUrl"].endswith("/feed/@alice"))
            self.assertEqual(tumblr["feedUrl"], "https://alice.tumblr.com/rss")
            self.assertEqual(substack["feedUrl"], "https://alice.substack.com/feed")
        import asyncio
        asyncio.run(run())
        self.assertEqual(live_status({"key": "creator:2"}), "live")
        self.assertEqual(live_status({"key": "creator:4"}), "offline")

    async def test_tiktok_video_and_live_checkpoints_are_independent(self):
        now = 2_200_000_000_000
        channel = FakeChannel()
        store = FakeStore({"feeds": [{
            "type": "tiktok", "source": "creator", "channelId": "456",
            "lastVideoKey": "old-video", "lastVideoSeenAt": now - 60_000,
            "lastLiveStatus": "offline", "lastLiveKey": "old-live",
            "lastCheckedAt": now - 1_000,
        }]})
        snapshot = {
            "videos": [
                {"key": "new-video", "title": "New TikTok", "author": "@creator",
                 "link": "https://www.tiktok.com/@creator/video/123456789", "date": now - 10_000},
                {"key": "old-video", "title": "Old TikTok",
                 "link": "https://www.tiktok.com/@creator/video/123456780", "date": now - 60_000},
            ],
            "live": {"key": "new-live", "title": "Creator LIVE", "author": "@creator",
                     "link": "https://www.tiktok.com/@creator/live", "date": now - 5_000,
                     "liveStatus": "live", "kind": "live"},
            "errors": [],
        }
        runtime = LegacyNotifyRuntime(
            store, logging.getLogger("test.notify"), discord_module=SimpleNamespace(),
            notification_runtime=FakeNotifications(),
        )
        runtime.client = SimpleNamespace(guilds=[FakeGuild(123, {456: channel})])
        with patch("runtime.feeds.poller.fetch_source", new=AsyncMock(return_value=snapshot)), \
             patch("runtime.feeds.poller.time.time", return_value=now / 1000):
            await runtime.poll_once()
        feed = store.data["feeds"][0]
        self.assertEqual(feed["lastVideoKey"], "new-video")
        self.assertEqual(feed["lastLiveStatus"], "live")
        self.assertEqual(feed["lastLiveKey"], "new-live")
        self.assertEqual(len(channel.sent), 2)
        titles = [entry["embed"]["title"] for entry in channel.sent]
        self.assertIn("New TikTok", titles)
        self.assertIn("LIVE BERMULA", titles)



    def test_notification_history_accepts_custom_provider_hosts_only_as_https(self):
        import tempfile
        from pathlib import Path
        from storage.notification_feed_store import NotificationFeedStore
        with tempfile.TemporaryDirectory() as directory:
            store = NotificationFeedStore(Path(directory) / "notification-feed.json")
            item = store.record({
                "platform": "mastodon",
                "title": "Public post",
                "source": "https://mastodon.example/@alice",
                "url": "https://mastodon.example/@alice/123",
                "imageUrl": "https://media.mastodon.example/image.png",
                "key": "post-123",
            }, now=1_900_000_000_000)
            self.assertEqual(item["url"], "https://mastodon.example/@alice/123")
            self.assertEqual(item["imageUrl"], "https://media.mastodon.example/image.png")
            self.assertEqual(store.list()[0]["platform"], "mastodon")
            blocked = store.record({
                "platform": "rss", "title": "Unsafe link",
                "url": "https://127.0.0.1/admin", "key": "unsafe",
            }, now=1_900_000_000_000)
            self.assertIsNone(blocked["url"])



    async def test_poll_migrates_social_before_loading_feed_list_and_keeps_role_ping(self):
        now = 2_300_000_000_000
        channel = FakeChannel()
        store = FakeStore({"social": [{
            "type": "github",
            "source": "owner/repo",
            "channelId": "456",
            "roleId": "789",
            "lastKey": "old-release",
            "lastSeenAt": now - 60_000,
            "lastCheckedAt": now - 30_000,
        }]})
        notifications = FakeNotifications()
        runtime = LegacyNotifyRuntime(
            store,
            logging.getLogger("test.notify"),
            discord_module=SimpleNamespace(),
            social_sources=FakeSources([{
                "key": "new-release",
                "title": "Migrated release",
                "author": "owner/repo",
                "link": "https://github.com/owner/repo/releases/tag/v3",
                "date": now - 5_000,
            }]),
            notification_runtime=notifications,
        )
        runtime.client = SimpleNamespace(guilds=[FakeGuild(123, {456: channel})])
        with patch("runtime.feeds.poller.time.time", return_value=now / 1000):
            await runtime.poll_once()
        self.assertEqual(store.data["socialMigratedAt"], now)
        self.assertEqual(len(store.data["feeds"]), 1)
        self.assertEqual(store.data["feeds"][0]["lastKey"], "new-release")
        self.assertEqual(len(channel.sent), 1)
        payload = channel.sent[0]
        self.assertEqual(payload["content"], "<@&789>")
        self.assertEqual(payload["allowed_mentions"], {"parse": [], "roles": ["789"]})
        self.assertEqual(payload["embed"]["title"], "Migrated release")



if __name__ == "__main__":
    unittest.main()
