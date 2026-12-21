from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from storage.json_store import StoreError
from storage.music_store import MusicStore


class MusicStoreSettingsTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / "music.json"
        self.store = MusicStore(self.path)

    def tearDown(self):
        self.temp.cleanup()

    def test_sanitized_real_windows_music_json_fixture_round_trips_without_data_loss(self):
        fixture_path = Path(__file__).parent / "fixtures" / "music-store-windows-legacy.json"
        fixture = json.loads(fixture_path.read_text(encoding="utf-8"))
        self.path.write_text(
            json.dumps(fixture, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

        guild_id, guild = next(iter(fixture["guilds"].items()))
        user_id = next(iter(guild["stats"]["users"]))
        before = self.store.read()
        history_before = self.store.history(guild_id)
        stats_before = before["guilds"][guild_id]["stats"]

        self.assertEqual(len(history_before), 28)
        self.assertTrue(all(isinstance(item.get("playedAt"), (int, float)) for item in history_before))
        self.assertTrue(all(item["url"].startswith("https://media.example.invalid/") for item in history_before))
        self.assertEqual(
            set(history_before[0]),
            {"url", "title", "duration", "thumbnail", "author", "source", "album", "year", "bitrate", "requester", "playedAt"},
        )
        self.assertEqual(self.store.settings(guild_id)["playerColorMode"], "rgb")

        user_stats = self.store.user_stats(guild_id, user_id)
        self.assertGreaterEqual(user_stats["requests"], 0)
        self.assertGreaterEqual(user_stats["played"], 0)
        self.assertGreaterEqual(user_stats["seconds"], 0)
        server_stats = self.store.server_stats(guild_id)
        self.assertIsNotNone(server_stats["topRequester"])
        self.assertEqual(server_stats["topRequester"][0], user_id)

        self.store.update_settings(guild_id, {"filter": "nightcore"})
        after = self.store.read()
        guild_after = after["guilds"][guild_id]

        self.assertEqual(guild_after["settings"]["filter"], "nightcore")
        self.assertEqual(guild_after["history"], history_before)
        self.assertEqual(guild_after["stats"], stats_before)
        self.assertEqual(guild_after["playlists"], guild["playlists"])
        self.assertIsNone(guild_after["session"])
        self.assertIsNone(guild_after["lastSession"])
        self.assertEqual(set(after["users"]), set(fixture["users"]))

        durable_bytes = self.path.read_bytes()
        with patch.object(
            self.store._store,
            "_write_unlocked",
            side_effect=StoreError("simulated MusicStore write failure"),
        ):
            with self.assertRaises(StoreError):
                self.store.update_settings(guild_id, {"filter": "bass"})

        self.assertEqual(self.path.read_bytes(), durable_bytes)
        after_failure = self.store.read()
        self.assertEqual(
            after_failure["guilds"][guild_id]["settings"]["filter"],
            "nightcore",
        )
        self.assertEqual(after_failure["guilds"][guild_id]["history"], history_before)
        self.assertEqual(after_failure["guilds"][guild_id]["stats"], stats_before)

    def test_defaults_preserve_node_settings_contract(self):
        settings = self.store.settings("guild-1")
        self.assertFalse(settings["djMode"])
        self.assertEqual(settings["idleMinutes"], 5)
        self.assertFalse(settings["twentyFourSeven"])
        self.assertFalse(settings["voteSkip"])
        self.assertEqual(settings["filter"], "off")
        self.assertEqual(settings["equalizer"], {"bass": 0, "mid": 0, "treble": 0})
        self.assertTrue(settings["playerColorMode"] in {"rgb", "static"})

    def test_legacy_static_color_is_migrated_and_normalized(self):
        self.store.write({
            "guilds": {
                "guild-1": {
                    "settings": {"playerColor": "#12abef"}
                }
            },
            "users": {},
        })

        settings = self.store.settings("guild-1")

        self.assertEqual(settings["playerColor"], "#12ABEF")
        self.assertEqual(settings["playerColorMode"], "static")

    def test_invalid_legacy_audio_and_timer_values_are_safely_normalized(self):
        self.store.write({
            "guilds": {
                "guild-1": {
                    "settings": {
                        "idleMinutes": 999,
                        "filter": "not-a-filter",
                        "karaokeMode": "true",
                        "voteSkip": 1,
                        "equalizer": {"bass": 80, "mid": "Infinity", "treble": -40},
                        "playerColor": "invalid",
                        "playerColorMode": "unknown",
                        "djRoleId": "not-an-id",
                        "requestChannelId": "not-an-id",
                    }
                }
            },
            "users": {},
        })

        settings = self.store.settings("guild-1")

        self.assertEqual(settings["idleMinutes"], 30)
        self.assertEqual(settings["filter"], "off")
        self.assertFalse(settings["karaokeMode"])
        self.assertFalse(settings["voteSkip"])
        self.assertEqual(settings["equalizer"], {"bass": 12, "mid": 0, "treble": -12})
        self.assertEqual(settings["playerColor"], "#5865F2")
        self.assertEqual(settings["playerColorMode"], "rgb")
        self.assertIsNone(settings["djRoleId"])
        self.assertIsNone(settings["requestChannelId"])

    def test_legacy_equalizer_rounding_matches_javascript_math_round(self):
        self.store.write({
            "guilds": {
                "guild-1": {
                    "settings": {
                        "equalizer": {
                            "bass": 2.5,
                            "mid": -2.5,
                            "treble": True,
                        }
                    }
                }
            },
            "users": {},
        })

        settings = self.store.settings("guild-1")

        self.assertEqual(
            settings["equalizer"],
            {"bass": 3, "mid": -2, "treble": 1},
        )

    def test_setting_updates_merge_equalizer_bands_without_losing_other_bands(self):
        self.store.update_settings("guild-1", {"equalizer": {"bass": 6, "mid": -2}})
        settings = self.store.update_settings("guild-1", {"equalizer": {"treble": 5}})

        self.assertEqual(settings["equalizer"], {"bass": 6, "mid": -2, "treble": 5})


    def test_history_is_cleaned_bounded_and_returned_as_a_copy(self):
        for index in range(55):
            self.store.add_history("guild-1", {
                "url": f"https://example.test/{index}",
                "title": f"Track {index}",
                "requester": f"user-{index}",
                "duration": 120,
            })

        history = self.store.history("guild-1")
        self.assertEqual(len(history), 50)
        self.assertEqual(history[0]["url"], "https://example.test/5")
        self.assertEqual(history[-1]["url"], "https://example.test/54")
        self.assertEqual(history[0]["requester"], "user-5")
        self.assertGreater(history[0]["playedAt"], 0)

        history[0]["title"] = "mutated outside the store"
        self.assertEqual(self.store.history("guild-1")[0]["title"], "Track 5")

        self.store.add_history("guild-1", {"title": "missing URL"})
        self.assertEqual(len(self.store.history("guild-1")), 50)

    def test_favorites_toggle_by_url_and_keep_the_latest_one_hundred(self):
        for index in range(101):
            result = self.store.toggle_favorite("user-1", {
                "url": f"https://example.test/favorite/{index}",
                "title": f"Favorite {index}",
                "author": "Kirin",
            })
            self.assertTrue(result["added"])

        favorites = self.store.favorites("user-1")
        self.assertEqual(len(favorites), 100)
        self.assertEqual(favorites[0]["title"], "Favorite 100")
        self.assertEqual(favorites[-1]["title"], "Favorite 1")

        favorites[0]["title"] = "changed copy"
        self.assertEqual(self.store.favorites("user-1")[0]["title"], "Favorite 100")

        removed = self.store.toggle_favorite("user-1", {
            "url": "https://example.test/favorite/50",
            "title": "Different title for the same URL",
        })
        self.assertFalse(removed["added"])
        self.assertEqual(removed["item"]["title"], "Favorite 50")
        self.assertFalse(any(item["url"].endswith("/50") for item in self.store.favorites("user-1")))

        invalid = self.store.toggle_favorite("user-1", {"title": "no URL"})
        self.assertEqual(invalid, {"added": False, "item": None})

    def test_playlists_normalize_names_limit_tracks_and_sort_by_saved_time(self):
        tracks = [
            {"url": f"https://example.test/track/{index}", "title": f"Track {index}"}
            for index in range(105)
        ]
        with patch("storage.music_store._now_ms", side_effect=[100, 200]):
            saved = self.store.save_playlist("guild-1", "user-1", "  Road Mix  ", tracks)
            newer = self.store.save_playlist(
                "guild-1", "user-1", "Chill", [{"url": "https://example.test/chill", "title": "Chill"}]
            )

        self.assertEqual(saved["name"], "Road Mix")
        self.assertEqual(saved["savedAt"], 100)
        self.assertEqual(len(saved["tracks"]), 100)
        self.assertEqual(saved["tracks"][-1]["title"], "Track 99")
        self.assertEqual(newer["savedAt"], 200)
        self.assertEqual(self.store.get_playlist("guild-1", "user-1", " ROAD MIX ")["name"], "Road Mix")

        listing = self.store.list_playlists("guild-1", "user-1")
        self.assertEqual([item["name"] for item in listing], ["Chill", "Road Mix"])
        listing[0]["name"] = "mutated copy"
        self.assertEqual(self.store.get_playlist("guild-1", "user-1", "chill")["name"], "Chill")

        self.assertTrue(self.store.delete_playlist("guild-1", "user-1", "ROAD MIX"))
        self.assertFalse(self.store.delete_playlist("guild-1", "user-1", "road mix"))
        self.assertIsNone(self.store.get_playlist("guild-1", "user-1", "road mix"))

        with self.assertRaises(ValueError):
            self.store.save_playlist("guild-1", "user-1", "   ", tracks)
        with self.assertRaises(ValueError):
            self.store.save_playlist("guild-1", "user-1", "Empty", [{"title": "missing URL"}])

    def test_music_statistics_track_requests_plays_and_top_entries(self):
        self.store.record_request("guild-1", "user-1", {
            "title": "Song A", "author": "Artist A", "url": "https://example.test/a"
        })
        self.store.record_requests("guild-1", "user-1", [
            {"title": "Song A", "author": "Artist A"},
            {"title": "Song B", "author": "Artist B"},
        ])
        self.store.record_played("guild-1", "user-1", {
            "title": "Song A", "author": "Artist A"
        }, seconds=12.6)
        self.store.record_played("guild-1", "user-2", {
            "title": "Song B", "author": "Artist B"
        }, seconds=-9)

        user = self.store.user_stats("guild-1", "user-1")
        self.assertEqual(user["requests"], 3)
        self.assertEqual(user["played"], 1)
        self.assertEqual(user["seconds"], 13)
        self.assertEqual(user["tracks"], {"Song A": 2, "Song B": 1})
        self.assertEqual(user["artists"], {"Artist A": 2, "Artist B": 1})
        self.assertEqual(user["topTrack"], ["Song A", 2])
        self.assertEqual(user["topArtist"], ["Artist A", 2])

        server = self.store.server_stats("guild-1")
        self.assertEqual(server["topRequester"][0], "user-1")
        # Node.js server-wide song/artist totals are incremented on playback, not request.
        self.assertEqual(server["topTrack"], ["Song A", 1])
        self.assertEqual(server["topArtist"], ["Artist A", 1])

    def test_playlist_rename_preserves_tracks_and_rejects_duplicate_names(self):
        first = self.store.save_playlist(
            "guild-1", "user-1", "Road Mix",
            [{"url": "https://example.test/road", "title": "Road Track"}],
        )
        self.store.save_playlist(
            "guild-1", "user-1", "Chill",
            [{"url": "https://example.test/chill", "title": "Chill Track"}],
        )

        renamed = self.store.rename_playlist("guild-1", "user-1", "road mix", "Night Drive")
        self.assertEqual(renamed["name"], "Night Drive")
        self.assertEqual(renamed["savedAt"], first["savedAt"])
        self.assertEqual(renamed["tracks"][0]["title"], "Road Track")
        self.assertIsNone(self.store.get_playlist("guild-1", "user-1", "Road Mix"))
        self.assertEqual(self.store.get_playlist("guild-1", "user-1", "night drive")["name"], "Night Drive")

        with self.assertRaises(ValueError):
            self.store.rename_playlist("guild-1", "user-1", "Night Drive", "Chill")
        with self.assertRaises(ValueError):
            self.store.rename_playlist("guild-1", "user-1", "missing", "New Name")

    def test_session_snapshots_are_isolated_and_restore_fallback_is_preserved(self):
        session = {
            "voiceChannelId": "voice-1",
            "textChannelId": "text-1",
            "current": {"url": "https://example.test/current", "title": "Current"},
            "queue": [{"url": "https://example.test/queued", "title": "Queued"}],
            "position": 42.5,
        }
        self.store.save_session("guild-1", session)
        session["current"]["title"] = "mutated caller data"

        current = self.store.get_session("guild-1")
        self.assertEqual(current["current"]["title"], "Current")
        current["queue"][0]["title"] = "mutated returned data"
        self.assertEqual(self.store.get_session("guild-1")["queue"][0]["title"], "Queued")
        self.assertEqual(self.store.get_last_session("guild-1")["position"], 42.5)

        self.store.save_last_session("guild-2", {
            "voiceChannelId": "voice-2",
            "current": None,
            "queue": [{"url": "https://example.test/legacy", "title": "Legacy"}],
        })
        self.store.save_session("guild-3", {
            "voiceChannelId": "voice-3", "current": None, "queue": []
        })
        active = dict(self.store.sessions())
        self.assertEqual(set(active), {"guild-1"})

        self.store.clear_session("guild-1")
        self.assertIsNone(self.store.get_session("guild-1"))
        self.assertEqual(self.store.get_last_session("guild-1")["current"]["title"], "Current")
        self.assertEqual(self.store.get_last_session("guild-2")["queue"][0]["title"], "Legacy")
        self.assertEqual(set(dict(self.store.sessions())), set())

    def test_legacy_music_json_fields_survive_normalization_and_updates(self):
        self.store.write({
            "rootExtension": {"migrationMarker": "keep"},
            "guilds": {
                "guild-1": {
                    "legacyGuildField": {"ownerNote": "keep"},
                    "settings": {"customLegacySetting": "preserve"},
                    "stats": {
                        "users": {}, "tracks": {}, "artists": {},
                        "legacyCounters": {"daily": 17},
                    },
                }
            },
            "users": {},
        })

        self.store.record_request("guild-1", "user-1", {"title": "Song", "author": "Artist"})
        raw = __import__("json").loads(self.path.read_text(encoding="utf-8"))
        guild = raw["guilds"]["guild-1"]

        self.assertEqual(raw["rootExtension"], {"migrationMarker": "keep"})
        self.assertEqual(guild["legacyGuildField"], {"ownerNote": "keep"})
        self.assertEqual(guild["settings"]["customLegacySetting"], "preserve")
        self.assertEqual(guild["stats"]["legacyCounters"], {"daily": 17})
        self.assertEqual(guild["stats"]["users"]["user-1"]["requests"], 1)


if __name__ == "__main__":
    unittest.main()
