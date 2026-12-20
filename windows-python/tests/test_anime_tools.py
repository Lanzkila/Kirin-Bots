from __future__ import annotations

import unittest

from runtime.anime_tools import _anime_title, _media_description, _number, _positive, _safe


class AnimeToolFormattingTests(unittest.TestCase):
    def test_title_and_description_use_available_metadata_safely(self):
        self.assertEqual(_anime_title({"title": {"english": "English", "romaji": "Romaji"}}), "English")
        self.assertEqual(_anime_title({"title": None}), "Anime tanpa tajuk")
        self.assertIn("12 episod", _media_description({"episodes": 12, "format": "TV", "status": "FINISHED"}))

    def test_input_formatters_handle_untrusted_and_invalid_values(self):
        self.assertEqual(_positive("123"), 123)
        self.assertIsNone(_positive(True))
        self.assertEqual(_number("1,234"), "0")
        self.assertEqual(_safe("@everyone"), "@\u200beveryone")


if __name__ == "__main__":
    unittest.main()
