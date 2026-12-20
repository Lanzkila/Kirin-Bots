from __future__ import annotations

import unittest

from services.anime_discovery import (
    AniListDiscovery,
    AnimeComparisonService,
    anime_from_mal,
    duration_minutes,
)


class FakeAniList:
    def __init__(self, *, anime=None, character=None, staff=None, page=None, error=False):
        self.anime = anime
        self.character = character
        self.staff = staff
        self.page = page
        self.error = error
        self.calls = []

    async def request(self, query, variables=None):
        self.calls.append((query, variables or {}))
        if self.error:
            raise RuntimeError("AniList unavailable")
        if "Character(" in query:
            return {"Character": self.character}
        if "Staff(" in query:
            return {"Staff": self.staff}
        if "Page(" in query:
            return {"Page": {"media": self.page or []}}
        return {"Media": self.anime}


class FakeJikan:
    def __init__(self, item=None, *, error=False):
        self.item = item
        self.error = error
        self.ids = []
        self.searches = []

    async def anime_by_id(self, mal_id):
        self.ids.append(mal_id)
        if self.error:
            raise RuntimeError("Jikan unavailable")
        return self.item

    async def search_anime(self, name):
        self.searches.append(name)
        if self.error:
            raise RuntimeError("Jikan unavailable")
        return self.item


class AnimeDiscoveryTests(unittest.IsolatedAsyncioTestCase):
    async def test_character_query_returns_validated_record(self):
        client = FakeAniList(character={
            "id": 42,
            "name": {"full": "Kirin", "native": "キリン"},
            "favourites": 120,
            "media": {"nodes": []},
        })
        result = await AniListDiscovery(client).find_character(" Kirin ")
        self.assertEqual(result["id"], 42)
        self.assertEqual(client.calls[0][1], {"search": "Kirin"})

    async def test_staff_query_returns_record(self):
        client = FakeAniList(staff={"id": 84, "name": {"full": "Voice Actor"}})
        self.assertEqual((await AniListDiscovery(client).find_staff("Voice Actor"))["id"], 84)

    async def test_random_anime_filters_adult_entries(self):
        client = FakeAniList(page=[
            {"id": 1, "isAdult": True, "title": {"romaji": "Adult"}},
            {"id": 2, "isAdult": False, "title": {"romaji": "Safe"}},
        ])
        result = await AniListDiscovery(client).random_anime(min_score=50)
        self.assertEqual(result["id"], 2)
        query = client.calls[0][0]
        self.assertIn("isAdult:false", query)

    async def test_comparison_uses_linked_mal_id_not_an_unrelated_title_search(self):
        ani = {"id": 11, "idMal": 222, "title": {"romaji": "Anime"}, "isAdult": False}
        mal = {"mal_id": 222, "title": "Anime", "status": "Finished Airing", "duration": "24 min"}
        jikan = FakeJikan(mal)
        result = await AnimeComparisonService(AniListDiscovery(FakeAniList(anime=ani)), jikan).compare("Anime")
        self.assertEqual(jikan.ids, [222])
        self.assertEqual(jikan.searches, [])
        self.assertEqual(result["malMapped"]["duration"], 24)

    async def test_comparison_falls_back_to_jikan_only_when_anilist_is_unavailable(self):
        mal = {"mal_id": 333, "title": "Anime", "status": "Currently Airing"}
        jikan = FakeJikan(mal)
        result = await AnimeComparisonService(AniListDiscovery(FakeAniList(error=True)), jikan).compare("Anime")
        self.assertIsNone(result["ani"])
        self.assertEqual(jikan.searches, ["Anime"])
        self.assertEqual(result["malMapped"]["idMal"], 333)

    async def test_missing_sources_raise_a_clear_error(self):
        with self.assertRaisesRegex(ValueError, "tidak dijumpai"):
            await AnimeComparisonService(
                AniListDiscovery(FakeAniList(error=True)),
                FakeJikan(error=True),
            ).compare("Not found")


class AnimeMappingTests(unittest.TestCase):
    def test_duration_parser_and_mal_mapping(self):
        self.assertEqual(duration_minutes("1 hr 24 min"), 84)
        self.assertEqual(duration_minutes("24 min"), 24)
        self.assertIsNone(duration_minutes("Unknown"))
        result = anime_from_mal({
            "mal_id": 55, "title": "Name", "title_english": "English",
            "status": "Finished Airing", "studios": [{"name": "Studio"}],
            "genres": [{"name": "Action"}], "duration": "24 min",
        })
        self.assertEqual(result["idMal"], 55)
        self.assertEqual(result["status"], "FINISHED")
        self.assertEqual(result["genres"], ["Action"])


if __name__ == "__main__":
    unittest.main()
