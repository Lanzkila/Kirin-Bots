from __future__ import annotations

import json
import unittest

from services.yt_dlp import YtDlpClient, YtDlpError


class StubYtDlpClient(YtDlpClient):
    def __init__(self, outputs: list[object]):
        super().__init__()
        self.outputs = list(outputs)
        self.commands: list[tuple[str, ...]] = []

    async def _run_output(self, args):
        self.commands.append(tuple(args))
        if not self.outputs:
            raise AssertionError("No stub output configured.")
        value = self.outputs.pop(0)
        if isinstance(value, bytes):
            return value, ""
        if isinstance(value, str):
            return value.encode("utf-8"), ""
        return json.dumps(value).encode("utf-8"), ""


class YtDlpMediaTests(unittest.IsolatedAsyncioTestCase):
    async def test_extracts_one_best_audio_url_without_shell(self):
        expected = "https://cdn.example.test/audio?token=a%2Fb"
        client = StubYtDlpClient([expected + "\n"])

        result = await client.fetch_audio_url("https://youtube.com/watch?v=video01")

        self.assertEqual(result, expected)
        command = client.commands[0]
        self.assertIn("--get-url", command)
        self.assertIn("--format", command)
        self.assertIn("bestaudio/best", command)
        self.assertIn("--no-playlist", command)
        self.assertEqual(command[-1], "https://youtube.com/watch?v=video01")

    async def test_audio_extraction_rejects_multiple_and_non_http_media_urls(self):
        multiple = StubYtDlpClient([
            "https://cdn.example.test/one\nhttps://cdn.example.test/two\n"
        ])
        with self.assertRaisesRegex(YtDlpError, "satu URL audio"):
            await multiple.fetch_audio_url("https://youtube.com/watch?v=video01")

        unsafe = StubYtDlpClient(["file:///etc/passwd\n"])
        with self.assertRaisesRegex(YtDlpError, "URL audio"):
            await unsafe.fetch_audio_url("https://youtube.com/watch?v=video01")

        invalid_source = StubYtDlpClient(["https://cdn.example.test/audio"])
        with self.assertRaises(ValueError):
            await invalid_source.fetch_audio_url("file:///etc/passwd")
        self.assertEqual(invalid_source.commands, [])

    async def test_fetch_track_maps_direct_metadata_to_legacy_schema(self):
        client = StubYtDlpClient([{
            "webpage_url": "https://youtube.com/watch?v=video01",
            "title": "Song",
            "artist": "Artist",
            "duration": 99,
            "thumbnail": "https://img.example.test/song.jpg",
            "album": "Album",
        }])

        track = await client.fetch_track("https://youtube.com/watch?v=video01", "user-1")

        self.assertEqual(track["title"], "Song")
        self.assertEqual(track["author"], "Artist")
        self.assertEqual(track["source"], "Direct Link")
        self.assertEqual(track["requester"], "user-1")
        self.assertEqual(track["duration"], 99)
        self.assertIn("--dump-single-json", client.commands[0])

    async def test_search_candidates_uses_audio_only_filters_and_node_query_contract(self):
        client = StubYtDlpClient([{
            "entries": [
                {
                    "title": "Song Live",
                    "url": "https://youtube.com/watch?v=live001",
                    "duration": 210,
                },
                {
                    "title": "Song (Official Audio)",
                    "track": "Song",
                    "artist": "Artist",
                    "url": "https://youtube.com/watch?v=audio01",
                    "duration": 200,
                },
                {
                    "title": "Song",
                    "uploader": "Artist - Topic",
                    "url": "https://youtube.com/watch?v=topic01",
                    "duration": 200,
                },
            ]
        }])

        results = await client.search_candidates("Artist Song", "user-2", 5)

        self.assertEqual(
            [item["url"] for item in results],
            [
                "https://youtube.com/watch?v=topic01",
                "https://youtube.com/watch?v=audio01",
            ],
        )
        self.assertIn("ytsearch15:Artist Song", client.commands[0])
        self.assertEqual([item["requester"] for item in results], ["user-2", "user-2"])

    async def test_search_rejects_control_characters_and_invalid_result_limit(self):
        client = StubYtDlpClient([{"entries": []}])
        with self.assertRaises(ValueError):
            await client.search_candidates("Song\n--exec", "u")
        with self.assertRaises(ValueError):
            await client.search_candidates("Song", "u", 26)
        self.assertEqual(client.commands, [])


if __name__ == "__main__":
    unittest.main()
