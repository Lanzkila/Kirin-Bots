import unittest

from core.anime_data import (
    anime_title,
    anime_url,
    crop,
    entity_url,
    format_label,
    format_number,
    https_url,
    is_final_episode,
    label,
    plain,
    safe,
    season_label,
    status_label,
    valid_id,
)


class AnimeTextTests(unittest.TestCase):
    def test_decodes_supported_entities_and_removes_markup(self):
        self.assertEqual(
            plain("<p>Anime &amp; Manga<br>Line 2</p><script>alert(1)</script>"),
            "Anime & Manga\nLine 2",
        )
        self.assertEqual(plain("A&nbsp;B &ndash; C &mdash; D &hellip;"), "A B – C — D …")
        self.assertEqual(plain("&#x1F600; &#128512; &#0; &#xD800;"), "😀 😀")
        self.assertEqual(plain("&amp;lt;"), "&lt;")
        self.assertEqual(plain("Line 1\r\n\r\n\r\nLine 2"), "Line 1\n\nLine 2")

    def test_safe_escapes_mentions_and_markdown(self):
        self.assertEqual(safe("@everyone *spoiler* [x]"), "@\u200beveryone \\*spoiler\\* \\[x\\]")
        self.assertEqual(safe("<b>Anime</b>"), "Anime")

    def test_crop_uses_utf16_limit_and_removes_partial_surrogate_or_backslash(self):
        self.assertEqual(crop("abcdef", 4), "abc…")
        self.assertEqual(crop("😀x", 2), "…")
        self.assertEqual(crop("ab\\cd", 4), "ab…")
        self.assertEqual(crop("text", 0), "")


class AnimeMetadataTests(unittest.TestCase):
    def test_id_validation_and_https_url_safety(self):
        for value in (1, "12", 2_147_483_647, 12.0):
            self.assertIsNotNone(valid_id(value))
        for value in (None, 0, -1, 1.5, float("inf"), "not-id", 2_147_483_648):
            self.assertIsNone(valid_id(value))
        self.assertEqual(https_url("https://example.com/path"), "https://example.com/path")
        for value in (
            "http://example.com", "javascript:alert(1)", "//example.com",
            "https://user:pass@example.com", "https://example.com:bad",
        ):
            with self.subTest(value=value):
                self.assertIsNone(https_url(value))

    def test_title_label_status_season_and_links(self):
        media = {
            "id": 123,
            "title": {"english": "", "romaji": "Anime Name", "native": "アニメ"},
            "format": "TV_SHORT",
            "status": "RELEASING",
            "season": "WINTER",
            "seasonYear": 2026,
        }
        self.assertEqual(anime_title(media), "Anime Name")
        self.assertEqual(anime_title({"id": 77}), "AniList #77")
        self.assertEqual(anime_title({}), "Anime")
        self.assertEqual(format_label("TV_SHORT"), "TV Short")
        self.assertEqual(label("NOT_YET_RELEASED"), "Not Yet Released")
        self.assertEqual(status_label("RELEASING"), "Sedang ditayangkan")
        self.assertEqual(season_label(media), "Winter 2026")
        self.assertEqual(season_label({}), "Belum diketahui")
        self.assertEqual(anime_url(media), "https://anilist.co/anime/123/")
        self.assertEqual(entity_url("character", 321), "https://anilist.co/character/321/")
        self.assertIsNone(entity_url("../evil", 321))

    def test_numbers_and_final_episode_guard(self):
        self.assertEqual(format_number(1234567), "1,234,567")
        self.assertEqual(format_number(1234.5), "1,234.5")
        self.assertEqual(format_number(float("nan")), "—")
        self.assertEqual(format_number(True), "—")
        self.assertTrue(is_final_episode({"media": {"episodes": 12}, "episode": 12}))
        self.assertTrue(is_final_episode({"media": {"episodes": 12}, "episode": 13}))
        self.assertFalse(is_final_episode({"media": {"episodes": 0}, "episode": 1}))
        self.assertFalse(is_final_episode({"media": {"episodes": 12}, "episode": "bad"}))


if __name__ == "__main__":
    unittest.main()
