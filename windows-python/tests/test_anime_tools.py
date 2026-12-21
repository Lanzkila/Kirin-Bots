from __future__ import annotations

import asyncio
import logging
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from runtime.anime_tools import (
    AnimeToolsRuntime,
    _anime_title,
    _media_description,
    _number,
    _positive,
    _safe,
    register_anime_tools_commands,
)


class FakeEmbed:
    def __init__(self, **kwargs):
        self.__dict__.update(kwargs)
        self.fields = []
        self.author = None
        self.thumbnail = None
        self.footer = None

    def set_author(self, **kwargs):
        self.author = kwargs

    def add_field(self, **kwargs):
        self.fields.append(kwargs)

    def set_thumbnail(self, **kwargs):
        self.thumbnail = kwargs

    def set_footer(self, **kwargs):
        self.footer = kwargs


class FakeButton:
    def __init__(self, **kwargs):
        self.__dict__.update(kwargs)
        self.callback = None


class FakeView:
    def __init__(self, *, timeout=None):
        self.timeout = timeout
        self.children = []

    def add_item(self, item):
        self.children.append(item)


class FakeAllowedMentions:
    @staticmethod
    def none():
        return "mentions-disabled"


class FakeDiscord:
    Embed = FakeEmbed
    AllowedMentions = FakeAllowedMentions
    ButtonStyle = SimpleNamespace(link="link", secondary="secondary")
    ui = SimpleNamespace(View=FakeView, Button=FakeButton)


class FakeAniList:
    def __init__(self):
        self.character_calls = []
        self.staff_calls = []
        self.random_calls = []
        self.anime_calls = []
        self.character = {
            "id": 1,
            "siteUrl": "https://anilist.co/character/1/",
            "name": {"full": "Frieren", "native": "フリーレン"},
            "favourites": 1234,
            "description": "An elf mage.",
            "image": {"large": "https://s4.anilist.co/file/anilistcdn/character/1.jpg"},
            "media": {"nodes": [{
                "id": 21,
                "type": "ANIME",
                "title": {"english": "Frieren: Beyond Journey's End"},
            }]},
        }
        self.staff = {
            "id": 2,
            "siteUrl": "https://anilist.co/staff/2/",
            "name": {"full": "Atsumi Tanezaki", "native": "種﨑敦美"},
            "primaryOccupations": ["Voice Actor", "Actor"],
            "favourites": 456,
            "description": "Voice actor biography.",
            "image": {"large": "https://s4.anilist.co/file/anilistcdn/staff/2.jpg"},
            "characters": {"nodes": [{
                "id": 1, "name": {"full": "Frieren"},
            }]},
            "staffMedia": {"nodes": [{
                "id": 21, "type": "ANIME",
                "title": {"english": "Frieren"},
            }]},
        }
        self.anime = {
            "id": 21,
            "idMal": 52991,
            "siteUrl": "https://anilist.co/anime/21/",
            "title": {"english": "Frieren", "romaji": "Sousou no Frieren"},
            "description": "A long fantasy journey.",
            "format": "TV",
            "status": "FINISHED",
            "episodes": 28,
            "averageScore": 91,
            "popularity": 100000,
            "favourites": 20000,
            "genres": ["Adventure", "Fantasy"],
            "coverImage": {"large": "https://s4.anilist.co/file/anilistcdn/media/anime/cover/21.jpg"},
            "nextAiringEpisode": {"airingAt": 1_800_000_100, "episode": 29},
        }

    async def find_character(self, name):
        self.character_calls.append(name)
        return self.character

    async def find_staff(self, name):
        self.staff_calls.append(name)
        return self.staff

    async def random_anime(self, *, genre=None, min_score=60, status=None):
        self.random_calls.append((genre, min_score, status))
        return self.anime

    async def find_anime(self, *, name=None, media_id=None):
        self.anime_calls.append((name, media_id))
        return self.anime


class FakeStore:
    def __init__(self):
        self.items = {}
        self.calls = []

    def watchlist(self, user_id):
        return list(self.items.get(int(user_id), {}).values())

    def add_watch(self, user_id, item):
        user_id = int(user_id)
        self.calls.append(("add", user_id, dict(item)))
        self.items.setdefault(user_id, {})[int(item["id"])] = dict(item)
        return dict(item)

    def remove_watch(self, user_id, media_id):
        self.calls.append(("remove", int(user_id), int(media_id)))
        return self.items.setdefault(int(user_id), {}).pop(int(media_id), None) is not None

    def update_watch(self, user_id, media_id, patch):
        self.calls.append(("update", int(user_id), int(media_id), dict(patch)))
        item = self.items.setdefault(int(user_id), {}).get(int(media_id))
        if item is None:
            return None
        item.update(patch)
        return dict(item)


class FakeGroup:
    def __init__(self, name, callback):
        self.name = name
        self.callback = callback
        self.subcommands = {}

    def command(self, *, name, description):
        def decorate(callback):
            self.subcommands[name] = callback
            return callback
        return decorate


class FakeBot:
    def __init__(self):
        self.commands = {}
        self.groups = {}
        self.prefix_commands = {}

    def command(self, *, name):
        def decorate(callback):
            self.prefix_commands[name] = callback
            return callback
        return decorate

    def bridge_command(self, *, name, description):
        def decorate(callback):
            self.commands[name] = callback
            return callback
        return decorate

    def bridge_group(self, *, name, description, invoke_without_command=False):
        def decorate(callback):
            group = FakeGroup(name, callback)
            callback.command = group.command
            self.groups[name] = group
            return callback
        return decorate


class FakeBridge:
    @staticmethod
    def bridge_option(*_args, **_kwargs):
        return lambda callback: callback

    @staticmethod
    def map_to(name):
        def decorate(callback):
            callback.__kirin_map_to__ = name
            return callback
        return decorate


class FakeContext:
    def __init__(self, user_id=55):
        self.author = SimpleNamespace(id=user_id)
        self.is_app = True
        self.responses = []
        self.defer = AsyncMock()

    async def respond(self, **kwargs):
        self.responses.append(kwargs)


class AnimeToolFormattingTests(unittest.TestCase):
    def test_title_and_description_use_available_metadata_safely(self):
        self.assertEqual(
            _anime_title({"title": {"english": "English", "romaji": "Romaji"}}),
            "English",
        )
        self.assertEqual(_anime_title({"title": None}), "Anime tanpa tajuk")
        self.assertIn(
            "12 episod",
            _media_description({"episodes": 12, "format": "TV", "status": "FINISHED"}),
        )

    def test_input_formatters_handle_untrusted_and_invalid_values(self):
        self.assertEqual(_positive("123"), 123)
        self.assertIsNone(_positive(True))
        self.assertEqual(_number("1,234"), "0")
        self.assertEqual(_safe("@everyone"), "@\u200beveryone")


class AnimeToolsRuntimeTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.store = FakeStore()
        self.anilist = FakeAniList()
        self.runtime = AnimeToolsRuntime(
            self.store,
            logging.getLogger("test.anime-tools"),
            discord_module=FakeDiscord,
            anilist=self.anilist,
            jikan=SimpleNamespace(),
        )

    async def test_character_card_contains_safe_work_links_and_details_button(self):
        embed, view = await self.runtime._character("Frieren", 55)

        self.assertEqual(self.anilist.character_calls, ["Frieren"])
        self.assertEqual(embed.title, "Frieren")
        self.assertEqual(embed.url, "https://anilist.co/character/1/")
        self.assertEqual(embed.author, {"name": "Anime Tools · Watak"})
        self.assertEqual(
            embed.thumbnail["url"],
            "https://s4.anilist.co/file/anilistcdn/character/1.jpg",
        )
        fields = {field["name"]: field["value"] for field in embed.fields}
        self.assertIn("1,234", fields["Kegemaran"])
        self.assertIn(
            "Frieren: Beyond Journey's End",
            fields["Karya popular"],
        )
        self.assertEqual(view.timeout, 1200)
        self.assertEqual(view.children[0].label, "AniList")
        self.assertEqual(view.children[1].emoji, "ℹ️")

        response = SimpleNamespace(send_message=AsyncMock())
        await view.children[1].callback(SimpleNamespace(response=response))
        response.send_message.assert_awaited_once()
        self.assertTrue(response.send_message.await_args.kwargs["ephemeral"])
        self.assertEqual(
            response.send_message.await_args.kwargs["embed"].title,
            "Maklumat watak · Frieren",
        )

    async def test_staff_card_includes_occupations_characters_and_works(self):
        embed, view = await self.runtime._staff("Atsumi Tanezaki", 77)

        self.assertEqual(self.anilist.staff_calls, ["Atsumi Tanezaki"])
        self.assertEqual(embed.title, "Atsumi Tanezaki")
        self.assertEqual(embed.author, {"name": "Anime Tools · Seiyuu / Staff"})
        fields = {field["name"]: field["value"] for field in embed.fields}
        self.assertIn("Voice Actor", fields["Kerjaya"])
        self.assertIn("Frieren", fields["Watak popular"])
        self.assertEqual(view.children[0].label, "AniList")
        self.assertEqual(view.children[1].emoji, "ℹ️")

    async def test_random_anime_forwards_all_filters_and_builds_detail_view(self):
        embed, view = await self.runtime._random("Fantasy", 75, "FINISHED", 90)

        self.assertEqual(self.anilist.random_calls, [("Fantasy", 75, "FINISHED")])
        self.assertEqual(embed.title, "Frieren")
        self.assertEqual(embed.author, {"name": "Anime Tools · Anime Rawak"})
        self.assertEqual(embed.color, 0xDEA834)
        fields = {field["name"]: field["value"] for field in embed.fields}
        self.assertIn("Adventure", fields["Genre"])
        self.assertEqual(view.children[0].label, "AniList")
        self.assertEqual(view.children[1].emoji, "ℹ️")

    async def test_countdown_uses_relative_timestamp_only_for_future_episode(self):
        with patch("runtime.anime_tools.time.time", return_value=1_800_000_000):
            future, _view = await self.runtime._countdown("Frieren", 55)

        self.assertIn("<t:1800000100:R>", future.description)
        self.assertIn("Episod 29", future.description)
        self.assertEqual(future.author, {"name": "Anime Tools · Countdown"})

        self.anilist.anime["nextAiringEpisode"] = None
        with patch("runtime.anime_tools.time.time", return_value=1_800_000_000):
            past, _view = await self.runtime._countdown("Frieren", 55)
        self.assertIn("Tiada jadual episod seterusnya", past.description)

    async def test_compare_renders_both_sources_and_maps_links(self):
        self.runtime.comparison.compare = AsyncMock(return_value={
            "ani": {
                **self.anilist.anime,
                "averageScore": 91,
                "idMal": 52991,
            },
            "mal": {
                "mal_id": 52991,
                "url": "https://myanimelist.net/anime/52991",
                "score": 8.75,
                "members": 123456,
                "favorites": 7890,
                "rank": 12,
            },
            "malMapped": None,
        })

        embed, view = await self.runtime._compare("Frieren", 55)

        self.runtime.comparison.compare.assert_awaited_once_with("Frieren")
        self.assertEqual(embed.title, "Frieren")
        fields = {field["name"]: field["value"] for field in embed.fields}
        self.assertIn("91", fields["AniList"])
        self.assertIn("8.75", fields["MyAnimeList"])
        self.assertIn("AniList", [getattr(button, "label", None) for button in view.children])
        self.assertIn("MyAnimeList", [getattr(button, "label", None) for button in view.children])

    async def test_compare_falls_back_to_mal_mapping_when_anilist_is_unavailable(self):
        self.runtime.comparison.compare = AsyncMock(return_value={
            "ani": None,
            "mal": {
                "mal_id": 52991,
                "url": "https://myanimelist.net/anime/52991",
                "title": "Frieren",
                "score": 8.75,
                "members": 123456,
                "favorites": 7890,
            },
            "malMapped": {
                "id": 52991,
                "title": {"english": "Frieren"},
                "description": "Mapped from MAL",
            },
        })

        embed, view = await self.runtime._compare("Frieren", 55)

        self.assertEqual(embed.title, "Frieren")
        self.assertEqual(embed.url, "https://myanimelist.net/anime/52991")
        self.assertEqual(view.children[0].label, "MyAnimeList")
        self.assertEqual(view.children[1].emoji, "ℹ️")

    async def test_watchlist_embed_is_private_data_scoped_to_one_user(self):
        self.store.items[55] = {
            21: {"id": 21, "title": "Frieren", "url": "https://anilist.co/anime/21/", "status": "WATCHING"},
        }
        self.store.items[77] = {
            33: {"id": 33, "title": "Other user title", "url": "https://anilist.co/anime/33/", "status": "COMPLETED"},
        }

        first = await self.runtime._watchlist_embed(55)
        second = await self.runtime._watchlist_embed(77)

        self.assertIn("Frieren", first.description)
        self.assertNotIn("Other user title", first.description)
        self.assertIn("Other user title", second.description)
        self.assertIn("1 anime disimpan", first.footer["text"])

    async def test_run_card_defers_and_returns_safe_error_for_failed_lookup(self):
        ctx = FakeContext()
        await self.runtime._run_card(
            ctx,
            lambda: self._raise_lookup_error(),
            ephemeral=True,
        )
        ctx.defer.assert_awaited_once()
        self.assertIn("Carian unavailable", ctx.responses[-1]["content"])
        self.assertTrue(ctx.responses[-1]["ephemeral"])

    async def _raise_lookup_error(self):
        raise RuntimeError("Carian unavailable")


class AnimeToolsCommandTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.store = FakeStore()
        self.anilist = FakeAniList()
        self.bot = FakeBot()
        self.runtime = register_anime_tools_commands(
            self.bot,
            FakeBridge,
            self.store,
            logging.getLogger("test.anime-tools.commands"),
            discord_module=FakeDiscord,
        )
        self.runtime.anilist = self.anilist

    async def test_registers_all_node_compatible_anime_tools_and_watchlist_commands(self):
        self.assertEqual(
            set(self.bot.commands),
            {"character", "seiyuu", "animerandom", "countdown", "animecompare"},
        )
        self.assertEqual(
            set(self.bot.groups["watchlist"].subcommands),
            {"add", "remove", "status"},
        )
        watchlist = next(item for item in self.bot.groups.values() if item.name == "watchlist")
        self.assertEqual(getattr(watchlist.callback, "__kirin_map_to__", None), "list")

        context = FakeContext()
        await watchlist.callback(context)
        self.assertEqual(context.responses[-1]["embed"].title, "Anime Watchlist")
        self.assertTrue(context.responses[-1]["ephemeral"])

    async def test_registers_node_prefix_only_anime_aliases(self):
        self.assertEqual(set(self.bot.prefix_commands), {"char", "randomanime", "compare"})
        self.assertNotIn("char", self.bot.commands)
        self.assertNotIn("randomanime", self.bot.commands)
        self.assertNotIn("compare", self.bot.commands)

    async def test_char_and_randomanime_prefix_aliases_use_existing_anilist_runtime(self):
        character_context = FakeContext(55)
        await self.bot.prefix_commands["char"](character_context, name="Frieren")
        self.assertEqual(self.anilist.character_calls, ["Frieren"])
        self.assertEqual(character_context.responses[-1]["embed"].title, "Frieren")

        random_context = FakeContext(55)
        await self.bot.prefix_commands["randomanime"](random_context, genre="Fantasy")
        self.assertEqual(self.anilist.random_calls, [("Fantasy", 60, None)])
        self.assertEqual(random_context.responses[-1]["embed"].title, "Frieren")

    async def test_watchlist_add_is_user_scoped_and_preserves_anilist_metadata(self):
        context = FakeContext(55)
        await self.bot.groups["watchlist"].subcommands["add"](context, 21, "WATCHING")

        self.assertEqual(self.anilist.anime_calls, [(None, 21)])
        self.assertIn(55, self.store.items)
        self.assertNotIn(77, self.store.items)
        saved = self.store.items[55][21]
        self.assertEqual(saved["title"], "Frieren")
        self.assertEqual(saved["status"], "WATCHING")
        self.assertEqual(saved["mediaStatus"], "FINISHED")
        self.assertTrue(context.defer.await_count == 1)
        self.assertTrue(context.responses[-1]["ephemeral"])

    async def test_watchlist_rejects_invalid_status_without_writing(self):
        context = FakeContext(55)
        await self.bot.groups["watchlist"].subcommands["add"](context, 21, "INVALID")
        self.assertFalse(self.store.calls)
        self.assertIn("Status watchlist tidak sah", context.responses[-1]["content"])

    async def test_watchlist_status_and_remove_only_change_requester_records(self):
        self.store.items[55] = {
            21: {"id": 21, "title": "Frieren", "status": "PLANNING"},
        }
        self.store.items[77] = {
            21: {"id": 21, "title": "Other user", "status": "COMPLETED"},
        }
        context = FakeContext(55)
        await self.bot.groups["watchlist"].subcommands["status"](context, 21, "DROPPED")
        self.assertEqual(self.store.items[55][21]["status"], "DROPPED")
        self.assertEqual(self.store.items[77][21]["status"], "COMPLETED")

        context = FakeContext(55)
        await self.bot.groups["watchlist"].subcommands["remove"](context, 21)
        self.assertNotIn(21, self.store.items[55])
        self.assertIn(21, self.store.items[77])


if __name__ == "__main__":
    unittest.main()
