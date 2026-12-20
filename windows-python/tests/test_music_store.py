from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from storage.music_store import MusicStore


class MusicStoreSettingsTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / "music.json"
        self.store = MusicStore(self.path)

    def tearDown(self):
        self.temp.cleanup()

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
                        "equalizer": {"bass": 80, "mid": float("inf"), "treble": -40},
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

    def test_setting_updates_merge_equalizer_bands_without_losing_other_bands(self):
        self.store.update_settings("guild-1", {"equalizer": {"bass": 6, "mid": -2}})
        settings = self.store.update_settings("guild-1", {"equalizer": {"treble": 5}})

        self.assertEqual(settings["equalizer"], {"bass": 6, "mid": -2, "treble": 5})


if __name__ == "__main__":
    unittest.main()
