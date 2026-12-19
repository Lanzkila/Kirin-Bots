from __future__ import annotations

import unittest

from services.music_lyrics import MusicLyricsService


class FakeLyricsService(MusicLyricsService):
    def __init__(self, responses):
        super().__init__(timeout=3)
        self.responses = list(responses)
        self.requests = []

    async def _request(self, url):
        self.requests.append(url)
        if not self.responses:
            raise AssertionError("Unexpected lyrics request: " + url)
        response = self.responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return response


class MusicLyricsServiceTests(unittest.IsolatedAsyncioTestCase):
    async def test_uses_liriqo_result_and_caches_it(self):
        service = FakeLyricsService([{
            "metadata": {"title": "Idol", "artist": "YOASOBI", "duration": 210},
            "primary": {"provider": "ytm_line", "plain": "Line one\nLine two"},
        }])
        track = {
            "title": "Idol",
            "author": "YOASOBI",
            "duration": 210,
            "url": "https://www.youtube.com/watch?v=abcdefghijk",
        }

        first = await service.lookup(track)
        second = await service.lookup(track)

        self.assertEqual(first["record"]["providerId"], "ytm_line")
        self.assertEqual(first["record"]["plainLyrics"], "Line one\nLine two")
        self.assertEqual(second, first)
        self.assertEqual(len(service.requests), 1)
        self.assertEqual(service.pages(first["record"]), ["Line one\nLine two"])

    async def test_falls_back_to_lrclib_search_after_liriqo_miss(self):
        service = FakeLyricsService([
            None,
            [{"trackName": "Pulang (Official Audio)", "artistName": "Insomniacks",
              "duration": 220, "plainLyrics": "Pulang verse"}],
        ])
        track = {"title": "Pulang", "author": "Insomniacks", "duration": 220}

        result = await service.lookup(track)

        self.assertEqual(result["record"]["providerId"], "lrclib")
        self.assertEqual(result["record"]["plainLyrics"], "Pulang verse")
        self.assertIn("/lyrics?", service.requests[0])
        self.assertIn("/api/search?", service.requests[1])

    async def test_rejects_missing_metadata_without_network(self):
        service = FakeLyricsService([])
        result = await service.lookup({"title": "Song", "author": "Unknown"})
        self.assertIsNone(result["record"])
        self.assertEqual(service.requests, [])


if __name__ == "__main__":
    unittest.main()
