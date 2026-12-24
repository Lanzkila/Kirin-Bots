from __future__ import annotations

import unittest
from urllib.parse import parse_qs, urlsplit

from core.music_lyrics import parse_lyrics_search_query
from core.music_lyrics_localization import (
    MusicLyricsLocalization,
    clean_lyrics_text,
    decode_translation_html,
    detect_lyrics_source_language,
    split_translation_chunks,
)


class LyricsLocalizationTests(unittest.IsolatedAsyncioTestCase):
    def test_cleans_text_and_decodes_translation_html(self):
        self.assertEqual(clean_lyrics_text(" \x00Line one\r\nLine two\r "), "Line one\nLine two")
        self.assertEqual(
            decode_translation_html("Hello &amp; world<br>Line &#39;two&#39;"),
            "Hello & world\nLine 'two'",
        )

    def test_detects_language_with_script_and_malay_markers(self):
        self.assertEqual(detect_lyrics_source_language("アイドル"), "ja")
        self.assertEqual(detect_lyrics_source_language("안녕하세요"), "ko")
        self.assertEqual(detect_lyrics_source_language("你好"), "zh-CN")
        self.assertEqual(detect_lyrics_source_language("kau tak mahu pergi"), "ms")
        self.assertEqual(detect_lyrics_source_language("hello there"), "en")

    def test_splits_utf8_chunks_without_exceeding_provider_limit(self):
        source = ("ひらがなとカタカナ " * 90).strip()
        chunks = split_translation_chunks(source, 120)
        self.assertGreater(len(chunks), 1)
        self.assertTrue(all(len(chunk.encode("utf-8")) <= 120 for chunk in chunks))
        self.assertEqual("".join(chunks).replace(" ", ""), source.replace(" ", ""))

    def test_romanizes_kana_and_preserves_kanji(self):
        self.assertEqual(MusicLyricsLocalization.romanize("きみのなまえ")["text"], "kiminonamae")
        self.assertEqual(MusicLyricsLocalization.romanize("アイドル")["text"], "aidoru")
        self.assertEqual(MusicLyricsLocalization.romanize("君のなまえ")["text"], "君nonamae")
        self.assertEqual(MusicLyricsLocalization.romanize("がっこう")["text"], "gakkou")
        self.assertEqual(MusicLyricsLocalization.romanize("しんよう")["text"], "shin'you")

    def test_romanizes_korean_syllables_with_revised_romanization(self):
        result = MusicLyricsLocalization.romanize("안녕하세요")
        self.assertEqual(result["text"], "annyeonghaseyo")
        self.assertEqual(result["languages"], ["Korean Revised Romanization"])
        linked = MusicLyricsLocalization.romanize("한국어")
        self.assertEqual(linked["text"], "hangugeo")

    def test_manual_search_query_requires_both_title_and_artist(self):
        self.assertEqual(
            parse_lyrics_search_query("Pulang - Insomniacks"),
            {
                "title": "Pulang",
                "author": "Insomniacks",
                "album": "",
                "duration": 0,
                "url": None,
            },
        )
        self.assertEqual(parse_lyrics_search_query("Song by Artist")["author"], "Artist")
        with self.assertRaisesRegex(ValueError, "Tajuk Lagu - Nama Artis"):
            parse_lyrics_search_query("Pulang sahaja")
        with self.assertRaisesRegex(ValueError, "mesti diisi"):
            parse_lyrics_search_query("Pulang - ")

    async def test_translation_uses_bounded_chunks_and_caches_exact_result(self):
        requests = []

        async def fake_fetch(url):
            parsed = urlsplit(url)
            params = parse_qs(parsed.query)
            requests.append(params["q"][0])
            return {
                "responseStatus": 200,
                "responseData": {"translatedText": "Terjemahan &amp; sah"},
                "quotaFinished": False,
            }

        service = MusicLyricsLocalization(
            fetch_impl=fake_fetch,
            request_gap=0,
        )
        source = "kau tak mahu pergi"
        translated = await service.translate(source, "en", source_language="ms")
        cached = await service.translate(source, "en", source_language="ms")
        self.assertEqual(translated["text"], "Terjemahan & sah")
        self.assertEqual(translated["targetName"], "English")
        self.assertFalse(translated["cached"])
        self.assertTrue(cached["cached"])
        self.assertEqual(requests, [source])

    async def test_translation_rejects_unsupported_target_and_same_language(self):
        service = MusicLyricsLocalization(fetch_impl=lambda _url: None, request_gap=0)
        with self.assertRaisesRegex(ValueError, "tidak disokong"):
            await service.translate("Hello", "fr")
        with self.assertRaisesRegex(ValueError, "sudah dikesan"):
            await service.translate("kau tak mahu", "ms")


if __name__ == "__main__":
    unittest.main()
