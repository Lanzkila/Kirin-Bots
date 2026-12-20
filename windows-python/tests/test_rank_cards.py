from __future__ import annotations

import importlib.util
import io
import unittest

from runtime.rank_cards import rank_variant_for, render_leaderboard_card, render_rank_card


@unittest.skipIf(importlib.util.find_spec("PIL") is None, "Install Pillow to test image rendering.")
class RankCardRenderingTests(unittest.TestCase):
    def test_rank_profile_renders_a_valid_png_with_fixed_dimensions(self):
        from PIL import Image

        payload = render_rank_card({
            "guild_name": "Kirin Test Server",
            "display_name": "Kirin",
            "username": "kirin",
            "xp": 25_000,
            "chat_xp": 12_000,
            "voice_xp": 13_000,
            "level": 15,
            "rank": 2,
            "current": 2_500,
            "needed": 1_600,
            "percent": 100,
            "next_level_xp": 25_600,
            "reward_name": "Rank C",
            "avatar_bytes": None,
        })
        with Image.open(io.BytesIO(payload)) as image:
            self.assertEqual(image.format, "PNG")
            self.assertEqual(image.size, (880, 636))

    def test_leaderboard_renders_a_valid_png(self):
        from PIL import Image

        entries = [
            ("100000000000000001", {"xp": 25000, "chatXp": 12000, "voiceXp": 13000}),
            ("100000000000000002", {"xp": 15000, "chatXp": 9000, "voiceXp": 6000}),
        ]
        payload = render_leaderboard_card("Kirin Server", entries, requester_id="100000000000000001")
        with Image.open(io.BytesIO(payload)) as image:
            self.assertEqual(image.format, "PNG")
            self.assertGreater(image.width, 600)
            self.assertGreater(image.height, 300)

    def test_variant_selection_is_deterministic(self):
        self.assertEqual(rank_variant_for("123"), rank_variant_for("123"))
        self.assertIn(rank_variant_for("123"), ("CLASSIC", "AURORA", "SPLIT", "GLASS", "EDGE"))


if __name__ == "__main__":
    unittest.main()
