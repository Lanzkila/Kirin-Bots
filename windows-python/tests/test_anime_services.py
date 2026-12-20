from __future__ import annotations

import unittest
from unittest.mock import patch

from services.anilist import (
    AniListClient,
    AniListError,
    _decode_payload,
    _safe_positive_int,
)
from services.mal_news import (
    MalNewsClient,
    MalNewsError,
    _extract_article_tags,
    article_url,
    normalize_tags,
    parse_item_time,
    parse_rss,
)


class AniListClientTests(unittest.IsolatedAsyncioTestCase):
    async def test_schedule_filtering_deduplicates_and_orders_pages(self):
        class Client(AniListClient):
            async def request(self, query, variables=None):
                now = 1_800_000_000
                if variables["page"] == 1:
                    rows = [
                        {"id": 2, "airingAt": now, "episode": 2, "media": {
                            "id": 21, "isAdult": False, "countryOfOrigin": "JP",
                        }},
                        {"id": 1, "airingAt": now - 10, "episode": 1, "media": {
                            "id": 22, "isAdult": False, "countryOfOrigin": "JP",
                        }},
                        {"id": 3, "airingAt": now, "episode": 1, "media": {
                            "id": 23, "isAdult": True, "countryOfOrigin": "JP",
                        }},
                        {"id": 4, "airingAt": now, "episode": 1, "media": {
                            "id": 24, "isAdult": False, "countryOfOrigin": "US",
                        }},
                        {"id": 5, "airingAt": now - 200_000, "episode": 1, "media": {
                            "id": 25, "isAdult": False, "countryOfOrigin": "JP",
                        }},
                    ]
                    return {"Page": {"airingSchedules": rows, "pageInfo": {"hasNextPage": True}}}
                return {"Page": {"airingSchedules": [
                    {"id": 2, "airingAt": now, "episode": 2, "media": {
                        "id": 21, "isAdult": False, "countryOfOrigin": "JP",
                    }},
                ], "pageInfo": {"hasNextPage": False}}}

        result = await Client().recent_schedules(now_seconds=1_800_000_000)
        self.assertEqual([item["id"] for item in result], [1, 2])
        self.assertEqual([item["media"]["id"] for item in result], [22, 21])

    async def test_upcoming_schedules_uses_requested_hours_and_filters_results(self):
        now = 1_800_000_000

        class Client(AniListClient):
            def __init__(self):
                self.variables = []

            async def request(self, query, variables=None):
                self.variables.append(dict(variables or {}))
                rows = [
                    {"id": 2, "airingAt": now + 3600, "episode": 2, "media": {"id": 21, "isAdult": False, "countryOfOrigin": "JP"}},
                    {"id": 1, "airingAt": now + 1800, "episode": 1, "media": {"id": 22, "isAdult": False, "countryOfOrigin": "JP"}},
                    {"id": 3, "airingAt": now + 3600, "episode": 3, "media": {"id": 23, "isAdult": True, "countryOfOrigin": "JP"}},
                    {"id": 4, "airingAt": now + 3600, "episode": 4, "media": {"id": 24, "isAdult": False, "countryOfOrigin": "US"}},
                    {"id": 5, "airingAt": now + 7 * 3600, "episode": 5, "media": {"id": 25, "isAdult": False, "countryOfOrigin": "JP"}},
                    {"id": 6, "airingAt": now - 1, "episode": 6, "media": {"id": 26, "isAdult": False, "countryOfOrigin": "JP"}},
                    {"id": 2, "airingAt": now + 3600, "episode": 2, "media": {"id": 21, "isAdult": False, "countryOfOrigin": "JP"}},
                ]
                return {"Page": {"airingSchedules": rows, "pageInfo": {"hasNextPage": False}}}

        client = Client()
        result = await client.upcoming_schedules(6, now_seconds=now)
        self.assertEqual(client.variables, [{"page": 1, "from": now, "to": now + 6 * 3600}])
        self.assertEqual([item["id"] for item in result], [1, 2])
        self.assertEqual([item["media"]["id"] for item in result], [22, 21])

    async def test_upcoming_schedules_rejects_invalid_hour_windows(self):
        client = AniListClient()
        for value in (0, 169, True, "24.5", "invalid"):
            with self.subTest(hours=value), self.assertRaises(ValueError):
                await client.upcoming_schedules(value, now_seconds=1_800_000_000)

    async def test_find_anime_validates_id_and_normalizes_result(self):
        class Client(AniListClient):
            async def request(self, query, variables=None):
                return {"Media": {"id": variables["id"], "type": "ANIME"}}

        client = Client()
        with self.assertRaises(ValueError):
            await client.find_anime(True)
        self.assertEqual(await client.find_anime(21), {"id": 21, "type": "ANIME"})

    async def test_anilist_discovery_methods_preserve_node_query_contract(self):
        class Client(AniListClient):
            def __init__(self):
                self.calls = []
            async def request(self, query, variables=None):
                self.calls.append((query, dict(variables or {})))
                if "Studio(search" in query:
                    return {"Studio": {"id": 1, "name": "Studio"}}
                if "Media(search" in query:
                    return {"Media": {"id": 2, "type": "MANGA"}}
                if "Staff(search" in query:
                    return {"Staff": {"id": 3, "name": {"full": "Staff"}}}
                if "TRENDING_DESC" in query:
                    return {"Page": {"media": [{"id": 4}]}}
                return {"Page": {"media": [{"id": 5}]}}

        client = Client()
        self.assertEqual((await client.find_studio("  Kyoto Animation "))["id"], 1)
        self.assertEqual((await client.find_manga("Frieren"))["id"], 2)
        self.assertEqual((await client.find_staff("Yuki Kaji"))["id"], 3)
        self.assertEqual((await client.trending("MANGA"))[0]["id"], 4)
        self.assertEqual((await client.seasonal_anime("WINTER", 2026))[0]["id"], 5)
        self.assertEqual((await client.season_schedule("SPRING", 2026))[0]["id"], 5)
        self.assertEqual(client.calls[0][1], {"name": "Kyoto Animation"})
        self.assertEqual(client.calls[3][1], {"type": "MANGA"})

    async def test_anilist_discovery_rejects_invalid_parameters_before_network(self):
        client = AniListClient()
        with self.assertRaises(ValueError):
            await client.find_staff(" " * 90)
        with self.assertRaises(ValueError):
            await client.trending("Adult")
        with self.assertRaises(ValueError):
            await client.seasonal_anime("MONSOON", 2026)

    async def test_graphql_errors_fail_closed(self):
        with self.assertRaises(AniListError):
            _decode_payload(b'{"errors":[{"message":"Invalid query"}]}')
        self.assertEqual(_safe_positive_int(True), None)
        self.assertEqual(_safe_positive_int(-1), None)
        self.assertEqual(_safe_positive_int("21"), 21)


class MalNewsParserTests(unittest.IsolatedAsyncioTestCase):
    def test_rss_parser_reads_content_encoded_and_sorts_by_publish_time(self):
        rss = b'''<?xml version="1.0" encoding="UTF-8"?>
        <rss version="2.0"
             xmlns:content="http://purl.org/rss/1.0/modules/content/"
             xmlns:media="http://search.yahoo.com/mrss/">
          <channel>
            <item>
              <title>Older item</title>
              <link>https://myanimelist.net/news/123</link>
              <guid>older</guid>
              <pubDate>Mon, 01 Dec 2025 10:00:00 GMT</pubDate>
              <description>Summary</description>
            </item>
            <item>
              <title>Newer item</title>
              <link>https://myanimelist.net/news/124</link>
              <guid>newer</guid>
              <pubDate>Tue, 02 Dec 2025 10:00:00 GMT</pubDate>
              <content:encoded><![CDATA[<p>Full <b>article</b> summary</p>]]></content:encoded>
              <media:thumbnail url="https://cdn.example.test/image.jpg" />
              <category>New Anime</category>
            </item>
          </channel>
        </rss>'''
        items = parse_rss(rss)
        self.assertEqual([item["guid"] for item in items], ["newer", "older"])
        self.assertEqual(items[0]["description"], "Full article summary")
        self.assertEqual(items[0]["thumbnail"], "https://cdn.example.test/image.jpg")
        self.assertEqual(items[0]["tags"], [{"name": "New Anime", "group": 1}])

    def test_rejects_doctype_and_oversized_payload(self):
        with self.assertRaises(MalNewsError):
            parse_rss(b'<!DOCTYPE rss [<!ENTITY x "bad">]><rss/>')
        with patch("services.mal_news.MAX_FEED_BYTES", 4):
            with self.assertRaises(MalNewsError):
                parse_rss(b"<rss/>")

    def test_article_url_requires_the_mal_news_route(self):
        self.assertEqual(
            article_url("https://myanimelist.net/news/123?ref=feed"),
            "https://myanimelist.net/news/123",
        )
        self.assertIsNone(article_url("https://example.test/news/123"))
        self.assertIsNone(article_url("javascript:alert(1)"))
        self.assertIsNone(article_url("https://myanimelist.net/anime/123"))

    def test_tag_extraction_uses_article_tag_group_only(self):
        html = """
        <div class="tags">
          <a class="tag-color1">New Anime</a>
          <a class="tag-color2">Series End</a>
        </div>
        """
        self.assertEqual(
            _extract_article_tags(html),
            [
                {"name": "New Anime", "group": 1},
                {"name": "Series End", "group": 2},
            ],
        )

    def test_tag_normalization_deduplicates_limits_and_assigns_groups(self):
        tags = normalize_tags(["New Anime", "new anime", "Interview", "A" * 100])
        self.assertEqual(tags[0], {"name": "New Anime", "group": 1})
        self.assertEqual(tags[1], {"name": "Interview", "group": 3})
        self.assertEqual(len(tags[2]["name"]), 80)

    def test_invalid_date_is_null_and_valid_rfc_date_is_ms(self):
        self.assertIsNone(parse_item_time("not a date"))
        self.assertEqual(
            parse_item_time("Tue, 02 Dec 2025 10:00:00 GMT"),
            1_764_669_600_000,
        )

    async def test_tag_cache_is_reused(self):
        client = MalNewsClient()
        link = "https://myanimelist.net/news/123"
        expected = [{"name": "Anime", "group": 1}]
        client._tag_cache[link] = (9_999_999_999_999, expected)
        second = await client.enrich({"link": link})
        self.assertEqual(second["tags"], expected)


if __name__ == "__main__":
    unittest.main()
