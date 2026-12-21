from __future__ import annotations

import asyncio
import logging
import unittest
from types import SimpleNamespace

from runtime.anilist import (
    AnimeIntegrationsRuntime,
    _embed_colour,
    normalize_anime_state,
    normalize_mal_state,
)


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

    def send(self, **kwargs):
        self.sent.append(kwargs)
        return asyncio.sleep(0)


class FakeGuild:
    def __init__(self, guild_id, channels):
        self.id = guild_id
        self._channels = channels

    def get_channel(self, channel_id):
        return self._channels.get(channel_id)


class FakeDiscord:
    class Embed:
        def __init__(self, **kwargs):
            self.kwargs = kwargs
            self.fields = []
        def set_author(self, **kwargs): self.author = kwargs
        def add_field(self, **kwargs): self.fields.append(kwargs)
        def set_thumbnail(self, **kwargs): self.thumbnail = kwargs
        def set_footer(self, **kwargs): self.footer = kwargs

    class ButtonStyle:
        link = "link"
        primary = "primary"
        secondary = "secondary"

    class ui:
        class View:
            def __init__(self, *, timeout=None):
                self.timeout = timeout
                self.children = []
            def add_item(self, item):
                self.children.append(item)

        class Button:
            def __init__(self, *, style, label=None, url=None, emoji=None, custom_id=None):
                self.style = style
                self.label = label
                self.url = url
                self.emoji = emoji
                self.custom_id = custom_id
                self.callback = None

    class AllowedMentions:
        @staticmethod
        def none(): return "none"
        def __init__(self, **kwargs): self.kwargs = kwargs


class FakeAniList:
    def __init__(self, schedules=None, media=None):
        self.schedules = schedules or []
        self.media = media or {}
    async def recent_schedules(self):
        return list(self.schedules)
    async def find_anime(self, media_id):
        return self.media.get(media_id)


class FakeMal:
    def __init__(self, items=None):
        self.items = items or []
    async def latest(self):
        return list(self.items)
    async def enrich(self, item):
        return dict(item)


class AnimeStateTests(unittest.TestCase):
    def test_embed_colour_accepts_anilist_hex_and_rejects_bad_colours(self):
        self.assertEqual(_embed_colour("#abc"), 0xAABBCC)
        self.assertEqual(_embed_colour("#12abef"), 0x12ABEF)
        self.assertEqual(_embed_colour("not-a-colour"), 0x4169E1)
        self.assertEqual(_embed_colour(True), 0x4169E1)

    def test_anime_state_preserves_js_fields_and_deduplicates_ids(self):
        cleaned = normalize_anime_state({
            "channelId": "123456789012345678",
            "roleId": "123456789012345679",
            "subscriptions": [
                {"id": 21, "title": "Anime"},
                {"id": 21, "title": "Duplicate"},
                {"id": -1, "title": "Invalid"},
            ],
            "sent": {"10": 1234, "bad": "timestamp"},
            "userSubscriptions": {
                "123456789012345678": [
                    {"id": 21, "title": "Anime", "channelId": "123456789012345678"},
                ],
            },
            "userSent": {"owner:20": 3000},
            "customLegacyField": {"keep": True},
        })
        self.assertEqual(len(cleaned["subscriptions"]), 1)
        self.assertEqual(cleaned["sent"], {"10": 1234})
        self.assertEqual(cleaned["userSubscriptions"]["123456789012345678"][0]["id"], 21)
        self.assertEqual(cleaned["userSent"], {"owner:20": 3000})
        self.assertEqual(cleaned["customLegacyField"], {"keep": True})

    def test_anime_state_ignores_corrupt_optional_timestamps(self):
        cleaned = normalize_anime_state({
            "subscriptions": [{"id": 21, "addedAt": "not-a-time"}],
            "userSubscriptions": {
                "123456789012345678": [{
                    "id": 21,
                    "channelId": "123456789012345678",
                    "addedAt": "Infinity",
                }],
            },
        })
        self.assertEqual(cleaned["subscriptions"][0]["addedAt"], 0)
        self.assertEqual(
            cleaned["userSubscriptions"]["123456789012345678"][0]["addedAt"],
            0,
        )

    def test_mal_state_keeps_checkpoint_and_sanitizes_channel(self):
        cleaned = normalize_mal_state({
            "channelId": "123456789012345678",
            "roleId": "bad",
            "lastGuid": "article-guid",
            "lastSeenAt": "12345",
        })
        self.assertEqual(cleaned["channelId"], "123456789012345678")
        self.assertIsNone(cleaned["roleId"])
        self.assertEqual(cleaned["lastGuid"], "article-guid")
        self.assertEqual(cleaned["lastSeenAt"], 12345)


class AnimePollingTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.store = FakeStore()
        self.channel = FakeChannel()
        self.guild = FakeGuild(123456789012345678, {987654321098765432: self.channel})
        self.client = SimpleNamespace(
            guilds=[self.guild],
            get_guild=lambda _guild_id: self.guild,
        )
        self.runtime = AnimeIntegrationsRuntime(
            self.store,
            logging.getLogger("test.anime"),
            discord_module=FakeDiscord,
            anilist_client=FakeAniList(),
            mal_client=FakeMal(),
            poll_interval=60,
            mal_poll_interval=600,
        )
        self.runtime.client = self.client

    async def test_animeairing_embed_shows_relative_episode_and_window(self):
        embed = self.runtime._airing_embed([{
            "airingAt": 1_800_000_100,
            "episode": 7,
            "media": {
                "title": {"english": "Example Anime"},
                "siteUrl": "https://anilist.co/anime/21",
            },
        }], 24)
        self.assertEqual(embed.kwargs["title"], "📅 Anime Akan Airing")
        self.assertIn("<t:1800000100:R>", embed.kwargs["description"])
        self.assertIn("Ep 7", embed.kwargs["description"])
        self.assertIn("Example Anime", embed.kwargs["description"])
        self.assertIn("Dalam 24 jam", embed.footer["text"])

    async def test_anilist_server_subscription_sends_once_and_checkpoints(self):
        self.store.update_guild_fields(self.guild.id, {
            "anime": {
                "channelId": "987654321098765432",
                "roleId": None,
                "subscriptions": [{"id": 21, "title": "Example"}],
            },
        })
        schedule = {
            "id": 55,
            "airingAt": 1_800_000_000,
            "episode": 3,
            "media": {
                "id": 21, "idMal": 1, "type": "ANIME", "isAdult": False,
                "countryOfOrigin": "JP", "episodes": 12,
                "title": {"english": "Example"},
                "coverImage": {"large": "https://img.example.test/example.jpg"},
            },
        }
        await self.runtime._poll_anilist_guild(str(self.guild.id), [schedule], 1_800_000_000_000)
        await self.runtime._poll_anilist_guild(str(self.guild.id), [schedule], 1_800_000_001_000)
        self.assertEqual(len(self.channel.sent), 1)
        state = self.store.guild(self.guild.id)["anime"]
        self.assertIn("55", state["sent"])
        self.assertEqual(self.channel.sent[0]["allowed_mentions"], "none")
        self.assertEqual([button.label for button in self.channel.sent[0]["view"].children], ["AniList", "MAL", "Ikuti", "More Info"])
        self.assertTrue(callable(self.channel.sent[0]["view"].children[-1].callback))

    async def test_anilist_personal_subscription_uses_user_ping_and_unique_checkpoint(self):
        self.store.update_guild_fields(self.guild.id, {
            "anime": {
                "userSubscriptions": {
                    "123456789012345679": [{
                        "id": 21, "title": "Example", "channelId": "987654321098765432"
                    }],
                },
            },
        })
        schedule = {
            "id": 56, "airingAt": 1_800_000_000, "episode": 2,
            "media": {
                "id": 21, "type": "ANIME", "isAdult": False, "countryOfOrigin": "JP",
                "episodes": 12, "title": {"romaji": "Example"},
            },
        }
        await self.runtime._poll_anilist_guild(str(self.guild.id), [schedule], 1_800_000_000_000)
        self.assertEqual(len(self.channel.sent), 1)
        self.assertEqual(self.channel.sent[0]["content"], "<@123456789012345679>")
        self.assertEqual(self.channel.sent[0]["view"].children[-2].label, "Berhenti ikut")
        self.assertEqual(self.channel.sent[0]["view"].children[-1].label, "More Info")
        self.assertEqual(
            self.channel.sent[0]["allowed_mentions"].kwargs["users"],
            True,
        )

    async def test_mal_initial_poll_sets_baseline_without_posting_history(self):
        state = {"channelId": "987654321098765432"}
        await self.runtime._save_state(self.guild.id, "malNews", state)
        items = [{
            "title": "MAL article",
            "link": "https://myanimelist.net/news/123",
            "guid": "article-123",
            "publishedAt": 1_800_000_000_000,
            "description": "A news summary",
            "tags": [],
        }]
        await self.runtime._poll_mal_guild(
            str(self.guild.id), items, "article-123", 1_800_000_000_000, 1_799_800_000_000
        )
        saved = self.store.guild(self.guild.id)["malNews"]
        self.assertEqual(saved["lastGuid"], "article-123")
        self.assertEqual(self.channel.sent, [])

    async def test_mal_new_article_posts_and_advances_checkpoint(self):
        await self.runtime._save_state(self.guild.id, "malNews", {
            "channelId": "987654321098765432",
            "lastGuid": "old-guid",
            "lastSeenAt": 1_799_999_000_000,
        })
        items = [
            {
                "title": "New article",
                "link": "https://myanimelist.net/news/124",
                "guid": "new-guid",
                "publishedAt": 1_800_000_000_000,
                "description": "A news summary",
                "tags": [{"name": "New Anime", "group": 1}],
            },
            {
                "title": "Old article",
                "link": "https://myanimelist.net/news/123",
                "guid": "old-guid",
                "publishedAt": 1_799_999_000_000,
                "description": "Old summary",
                "tags": [],
            },
        ]
        await self.runtime._poll_mal_guild(
            str(self.guild.id), items, "new-guid", 1_800_000_000_000, 1_799_800_000_000
        )
        self.assertEqual(len(self.channel.sent), 1)
        saved = self.store.guild(self.guild.id)["malNews"]
        self.assertEqual(saved["lastGuid"], "new-guid")
        self.assertEqual(self.channel.sent[0]["embed"].kwargs["url"], "https://myanimelist.net/news/124")
        self.assertEqual(
            [button.label for button in self.channel.sent[0]["view"].children],
            ["Baca di MAL", "More Info"],
        )
        self.assertEqual(
            self.channel.sent[0]["view"].children[0].url,
            "https://myanimelist.net/news/124",
        )
        self.assertEqual(self.channel.sent[0]["view"].children[1].emoji, "ℹ️")
        self.assertTrue(callable(self.channel.sent[0]["view"].children[1].callback))

    async def test_shutdown_cancels_background_poll_task(self):
        await self.runtime.on_ready(self.client)
        task = self.runtime._poll_task
        await self.runtime.shutdown()
        self.assertTrue(task.done())

    async def test_anilist_failure_does_not_block_mal_poll(self):
        calls = []
        async def fail_anilist():
            raise RuntimeError("AniList unavailable")
        async def poll_mal():
            calls.append("mal")
        self.runtime._poll_anilist = fail_anilist
        self.runtime._poll_mal_news = poll_mal
        self.runtime._last_mal_poll = -1_000_000.0
        await self.runtime.poll_once()
        self.assertEqual(calls, ["mal"])


if __name__ == "__main__":
    unittest.main()
