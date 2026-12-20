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



    async def test_fetch_playlist_retains_node_queue_card_metadata_and_filters_entries(self):
        source = "https://www.youtube.com/playlist?list=PLabc123"
        client = StubYtDlpClient([{
            "title": "Kirin Playlist",
            "webpage_url": source,
            "thumbnail": "https://i.ytimg.com/vi/video01/hqdefault.jpg",
            "entries": [
                {"id": "video_A123", "title": "First Song", "artist": "Artist A"},
                {"id": "video_B456", "title": "Private video", "availability": "private"},
                {"id": "video_C789", "title": "Deleted video"},
                {"title": "Malformed", "webpage_url": "https://example.com/not-youtube"},
                None,
            ],
        }])

        playlist = await client.fetch_playlist(source, "user-1")

        self.assertEqual(playlist["title"], "Kirin Playlist")
        self.assertEqual(playlist["url"], source)
        self.assertEqual(playlist["thumbnail"], "https://i.ytimg.com/vi/video01/hqdefault.jpg")
        self.assertEqual(playlist["count"], 1)
        self.assertEqual([track["title"] for track in playlist["tracks"]], ["First Song"])
        self.assertEqual(playlist["tracks"][0]["requester"], "user-1")
        command = client.commands[0]
        self.assertIn("--dump-single-json", command)
        self.assertIn("--flat-playlist", command)
        self.assertIn("--yes-playlist", command)
        self.assertIn("--ignore-errors", command)
        self.assertNotIn("--no-playlist", command)
        self.assertEqual(command[-1], source)

    async def test_fetch_playlist_rejects_credentials_invalid_hosts_and_unsafe_card_urls(self):
        invalid = StubYtDlpClient([{"entries": []}])
        with self.assertRaises(ValueError):
            await invalid.fetch_playlist("https://user:pass@youtube.com/playlist?list=PLabc", "u")
        with self.assertRaises(ValueError):
            await invalid.fetch_playlist("https://example.com/playlist?list=PLabc", "u")
        self.assertEqual(invalid.commands, [])

        source = "https://youtube.com/playlist?list=PLabc"
        unsafe = StubYtDlpClient([{
            "title": "Unsafe thumbnail",
            "webpage_url": "https://example.com/redirect",
            "thumbnail": "http://insecure.example/image.jpg",
            "entries": [{"id": "video_A123", "title": "Song"}],
        }])
        result = await unsafe.fetch_playlist(source, "u")
        self.assertEqual(result["url"], source)
        self.assertIsNone(result["thumbnail"])

    async def test_fetch_playlist_tracks_remains_a_compatible_tracks_only_wrapper(self):
        source = "https://youtube.com/playlist?list=PLabc"
        client = StubYtDlpClient([{
            "title": "Playlist",
            "entries": [{"id": "video_A123", "title": "Song"}],
        }])
        tracks = await client.fetch_playlist_tracks(source, "user-2")
        self.assertEqual(len(tracks), 1)
        self.assertEqual(tracks[0]["title"], "Song")

    async def test_fetch_video_info_maps_ytdlp_metadata_without_download(self):
        class Client(YtDlpClient):
            async def _run_json(self, args):
                self.args = tuple(args)
                return {
                    "title": "Video title",
                    "webpage_url": "https://www.youtube.com/watch?v=abc12345678",
                    "extractor_key": "Youtube",
                    "uploader": "Kirin",
                    "duration": 120.5,
                    "view_count": 1500,
                    "thumbnail": "https://i.ytimg.com/vi/abc12345678/hqdefault.jpg",
                    "is_live": False,
                    "description": "Full description",
                }

        client = Client("yt-dlp")
        info = await client.fetch_video_info("https://youtu.be/abc12345678")
        self.assertEqual(info["title"], "Video title")
        self.assertEqual(info["source"], "YouTube")
        self.assertEqual(info["duration"], 120.5)
        self.assertEqual(info["views"], 1500)
        self.assertIn("--skip-download", client.args)
        self.assertIn("--no-playlist", client.args)

    async def test_fetch_video_info_rejects_missing_title_and_bad_return_url(self):
        class Client(YtDlpClient):
            def __init__(self, metadata):
                super().__init__("yt-dlp")
                self.metadata = metadata
            async def _run_json(self, args):
                return self.metadata

        with self.assertRaises(YtDlpError):
            await Client({"webpage_url": "https://youtube.com"}).fetch_video_info("https://youtube.com/watch?v=abc")
        with self.assertRaises(YtDlpError):
            await Client({
                "title": "Bad URL",
                "webpage_url": "javascript:alert(1)",
            }).fetch_video_info("https://youtube.com/watch?v=abc")

if __name__ == "__main__":
    unittest.main()
