from __future__ import annotations

import asyncio
import logging
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace

from runtime.social import (
    SocialIntegrationsRuntime,
    normalize_social_sources,
    unseen_social_items,
)
from services.social_sources import SocialSourceError, _feed_items, parse_social_link, safe_http_url
from storage.notification_feed_store import NotificationFeedStore


class SocialLinkTests(unittest.TestCase):
    def test_parse_supported_source_links(self):
        youtube = parse_social_link("https://www.youtube.com/channel/UC12345678901234567890")
        self.assertEqual((youtube["type"], youtube["source"]), ("youtube", "UC12345678901234567890"))
        handle = parse_social_link("https://youtube.com/@KirinChannel")
        self.assertEqual(handle["type"], "youtube")
        self.assertTrue(handle["source"].startswith("https://youtube.com/"))
        twitch = parse_social_link("https://www.twitch.tv/Kirin_Stream")
        self.assertEqual((twitch["type"], twitch["source"]), ("twitch", "kirin_stream"))
        github = parse_social_link("https://github.com/Owner/Repo.git")
        self.assertEqual((github["type"], github["source"]), ("github", "Owner/Repo"))

    def test_reject_unsafe_or_malformed_links(self):
        for value in (
            "http://youtube.com/@KirinChannel",
            "https://user:pass@github.com/owner/repo",
            "https://twitch.tv/directory",
            "https://github.com/owner",
            "https://example.test/owner/repo",
        ):
            with self.subTest(value=value), self.assertRaises(ValueError):
                parse_social_link(value)
        self.assertIsNone(safe_http_url("https://youtube.com/", hosts={"github.com"}))


class SocialFeedParserTests(unittest.TestCase):
    def test_youtube_atom_maps_video_and_thumbnail(self):
        payload = b'''<?xml version="1.0"?>
        <feed xmlns="http://www.w3.org/2005/Atom" xmlns:yt="http://www.youtube.com/xml/schemas/2015">
          <entry>
            <id>yt:video:abc12345678</id><yt:videoId>abc12345678</yt:videoId>
            <title>New Video</title><author><name>Kirin Channel</name></author>
            <link rel="alternate" href="https://www.youtube.com/watch?v=abc12345678"/>
            <published>2026-12-20T02:00:00+00:00</published><summary>Video description</summary>
          </entry>
        </feed>'''
        items = _feed_items(payload, feed_type="youtube")
        self.assertEqual(items[0]["title"], "New Video")
        self.assertEqual(items[0]["author"], "Kirin Channel")
        self.assertEqual(items[0]["image"], "https://i.ytimg.com/vi/abc12345678/hqdefault.jpg")
        self.assertIsInstance(items[0]["date"], int)

    def test_github_atom_maps_release(self):
        payload = b'''<?xml version="1.0"?>
        <feed xmlns="http://www.w3.org/2005/Atom">
          <entry><id>release-1</id><title>v1.0 Release</title>
          <author><name>owner/repo</name></author>
          <link rel="alternate" href="https://github.com/owner/repo/releases/tag/v1.0"/>
          <updated>2026-12-20T03:00:00Z</updated><content>Release notes</content></entry>
        </feed>'''
        items = _feed_items(payload, feed_type="github", repository="owner/repo")
        self.assertEqual(items[0]["title"], "v1.0 Release")
        self.assertEqual(items[0]["description"], "Release notes")

    def test_rejects_dtd_and_unsafe_links(self):
        with self.assertRaises(SocialSourceError):
            _feed_items(b'<!DOCTYPE rss [<!ENTITY x "bad">]><rss/>', feed_type="github")
        payload = b'<rss><channel><item><title>Bad</title><link>javascript:alert(1)</link></item></channel></rss>'
        self.assertEqual(_feed_items(payload, feed_type="github"), [])


class SocialStateTests(unittest.TestCase):
    def test_normalize_source_state_and_deduplicate_sources(self):
        rows = normalize_social_sources([
            {"type": "youtube", "source": "UC12345678901234567890", "channelId": "123456789012345678", "lastKey": "video"},
            {"type": "youtube", "source": "UC12345678901234567890", "channelId": "123456789012345678"},
            {"type": "unknown", "source": "abc", "channelId": "123456789012345678"},
            {"type": "github", "source": "owner/repo", "channelId": "bad"},
        ])
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["lastKey"], "video")

    def test_unseen_items_are_oldest_first_and_catchup_bounded(self):
        now = 2_000_000_000_000
        items = [
            {"key": "c", "date": now - 1_000},
            {"key": "b", "date": now - 2_000},
            {"key": "a", "date": now - 3_000},
            {"key": "old", "date": now - 200_000_000},
        ]
        result = unseen_social_items({"lastKey": "a", "lastSeenAt": now - 3_000}, items, now_ms=now)
        self.assertEqual([item["key"] for item in result], ["b", "c"])


class FakeStore:
    def __init__(self):
        self.root = {"guilds": {}}

    def read(self):
        return self.root

    def guild(self, guild_id):
        return self.root["guilds"].get(str(guild_id), {})

    def update_guild_fields(self, guild_id, patch):
        self.root["guilds"].setdefault(str(guild_id), {}).update(patch)


class FakeChannel:
    def __init__(self):
        self.sent = []

    async def send(self, **payload):
        self.sent.append(payload)
        return SimpleNamespace(id=str(len(self.sent)))


class FakeEmbed:
    def __init__(self, **kwargs):
        self.kwargs = kwargs
        self.footer = None
        self.author = None

    def set_author(self, **kwargs):
        self.author = kwargs

    def set_footer(self, **kwargs):
        self.footer = kwargs

    def set_thumbnail(self, **kwargs):
        self.thumbnail = kwargs


class FakeDiscord:
    Embed = FakeEmbed

    class ButtonStyle:
        link = "link"
        secondary = "secondary"

    class ui:
        class View:
            def __init__(self, *, timeout=None):
                self.timeout = timeout
                self.children = []
            def add_item(self, item):
                self.children.append(item)

        class Button:
            def __init__(self, *, style, label, url=None, emoji=None):
                self.style = style
                self.label = label
                self.url = url
                self.emoji = emoji
                self.callback = None

    class AllowedMentions:
        @staticmethod
        def none():
            return None


class FakeSources:
    def __init__(self, items):
        self.items = items

    async def get_items(self, source):
        return list(self.items)


class SocialRuntimeTests(unittest.IsolatedAsyncioTestCase):
    async def test_poll_source_delivers_and_checkpoints_after_each_item(self):
        with tempfile.TemporaryDirectory() as directory:
            store = FakeStore()
            channel = FakeChannel()
            guild = SimpleNamespace(id=123456789012345678, get_channel=lambda _id: channel)
            client = SimpleNamespace(
                get_guild=lambda _id: guild,
                get_channel=lambda _id: channel,
            )
            feed = NotificationFeedStore(Path(directory) / "feed.json")
            now_ms = int(time.time() * 1000)
            runtime = SocialIntegrationsRuntime(
                store,
                feed,
                SimpleNamespace(twitch_client_id="", twitch_client_secret=""),
                logging.getLogger("test.social"),
                discord_module=FakeDiscord,
                client_adapter=FakeSources([
                    {"key": "new", "title": "Newest", "author": "Channel", "link": "https://youtube.com/watch?v=new", "date": now_ms + 1_000, "description": "Summary"},
                    {"key": "old", "title": "Older", "author": "Channel", "link": "https://youtube.com/watch?v=old", "date": now_ms, "description": "Summary"},
                ]),
            )
            runtime.client = client
            source = {
                "type": "youtube",
                "source": "UC12345678901234567890",
                "url": "https://youtube.com/channel/UC12345678901234567890",
                "channelId": "987654321098765432",
                "roleId": None,
                "lastKey": "baseline",
                "lastSeenAt": now_ms - 1_000,
            }
            all_sources = [source]
            await runtime._poll_source("123456789012345678", source, all_sources)
            self.assertEqual([item["embed"].kwargs["title"] for item in channel.sent], ["Older", "Newest"])
            self.assertEqual([button.label for button in channel.sent[0]["view"].children], ["Tonton Video", "More Info"])
            self.assertEqual(channel.sent[0]["view"].children[0].url, "https://youtube.com/watch?v=old")
            self.assertTrue(callable(channel.sent[0]["view"].children[1].callback))
            self.assertEqual(source["lastKey"], "new")
            self.assertEqual(len(feed.list()), 2)

    async def test_twitch_offline_transition_is_checkpointed_without_spam(self):
        with tempfile.TemporaryDirectory() as directory:
            store = FakeStore()
            channel = FakeChannel()
            guild = SimpleNamespace(get_channel=lambda _id: channel)
            runtime = SocialIntegrationsRuntime(
                store, NotificationFeedStore(Path(directory) / "feed.json"),
                SimpleNamespace(twitch_client_id="", twitch_client_secret=""),
                logging.getLogger("test.social"), discord_module=FakeDiscord,
                client_adapter=FakeSources([]),
            )
            runtime.client = SimpleNamespace(get_guild=lambda _id: guild, get_channel=lambda _id: channel)
            source = {"type": "twitch", "source": "kirin_stream", "channelId": "987654321098765432", "lastKey": "live-1"}
            await runtime._poll_source("123456789012345678", source, [source])
            self.assertEqual(source["lastKey"], "offline")
            self.assertEqual(channel.sent, [])


if __name__ == "__main__":
    unittest.main()
