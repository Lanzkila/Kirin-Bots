from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from services.social_sources import SocialSourceError, _feed_items, parse_social_link, safe_http_url
from storage.notification_feed_store import NotificationFeedStore


class SocialLinkTests(unittest.TestCase):
    def test_parse_youtube_channel_forms(self):
        direct = parse_social_link("https://www.youtube.com/channel/UC12345678901234567890")
        self.assertEqual((direct["type"], direct["source"]), ("youtube", "UC12345678901234567890"))
        handle = parse_social_link("https://youtube.com/@KirinChannel")
        self.assertEqual(handle["type"], "youtube")
        self.assertTrue(handle["source"].startswith("https://youtube.com/"))

    def test_parse_twitch_and_github_links(self):
        twitch = parse_social_link("https://www.twitch.tv/Kirin_Stream")
        self.assertEqual(twitch["source"], "kirin_stream")
        github = parse_social_link("https://github.com/Owner/Repo.git")
        self.assertEqual(github["source"], "Owner/Repo")

    def test_reject_unsafe_links(self):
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
        self.assertEqual(items[0]["date"], 1_797_741_600_000)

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

    def test_reject_dtd_and_unsafe_link(self):
        with self.assertRaises(SocialSourceError):
            _feed_items(b'<!DOCTYPE rss [<!ENTITY x "bad">]><rss/>', feed_type="github")
        payload = b'<rss><channel><item><title>Bad</title><link>javascript:alert(1)</link></item></channel></rss>'
        self.assertEqual(_feed_items(payload, feed_type="github"), [])


class NotificationFeedStoreTests(unittest.TestCase):
    def test_normalize_deduplicate_and_cap_entries(self):
        with tempfile.TemporaryDirectory() as directory:
            store = NotificationFeedStore(Path(directory) / "notification-feed.json")
            first = store.record({
                "platform": "youtube", "title": "Video @mention", "source": "Channel",
                "key": "video-1", "url": "https://youtube.com/watch?v=video1",
                "imageUrl": "https://evil.example.test/image.jpg",
            }, now=1000)
            duplicate = store.record({
                "platform": "youtube", "title": "Video updated", "source": "Channel",
                "key": "video-1", "url": "https://youtube.com/watch?v=video1",
            }, now=2000)
            self.assertEqual(first["id"], duplicate["id"])
            self.assertIsNone(duplicate["imageUrl"])
            self.assertEqual(duplicate["title"], "Video updated")
            for index in range(125):
                store.record({
                    "platform": "github", "title": f"Release {index}",
                    "source": "owner/repo", "key": f"release-{index}",
                    "url": f"https://github.com/owner/repo/releases/{index}",
                }, now=3000 + index)
            self.assertEqual(len(store.list()), 120)

    def test_reject_unsupported_platform_and_empty_title(self):
        with tempfile.TemporaryDirectory() as directory:
            store = NotificationFeedStore(Path(directory) / "feed.json")
            with self.assertRaises(ValueError):
                store.record({"platform": "discord", "title": "x"})
            with self.assertRaises(ValueError):
                store.record({"platform": "youtube", "title": " "})


if __name__ == "__main__":
    unittest.main()
