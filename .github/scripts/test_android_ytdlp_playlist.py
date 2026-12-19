import importlib.util
import json
import sys
import types
import unittest
from pathlib import Path
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[2]
BRIDGE_PATH = ROOT / "android" / "app" / "src" / "main" / "python" / "ytdlp_bridge.py"


class UnusedDownloader:
    def __init__(self, options):
        self.options = options

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, traceback):
        return False

    def extract_info(self, url, download=False):
        raise AssertionError("The test must provide a mocked yt-dlp response.")


yt_dlp_stub = types.ModuleType("yt_dlp")
yt_dlp_stub.YoutubeDL = UnusedDownloader
music_search_stub = types.ModuleType("music_search")
music_search_stub.is_topic_upload = lambda item: False
music_search_stub.rank_music_entries = lambda entries, query, limit: []

sys.modules["yt_dlp"] = yt_dlp_stub
sys.modules["music_search"] = music_search_stub

spec = importlib.util.spec_from_file_location("kirin_android_ytdlp_bridge", BRIDGE_PATH)
bridge = importlib.util.module_from_spec(spec)
assert spec.loader is not None
spec.loader.exec_module(bridge)


class FakeDownloader(UnusedDownloader):
    def __init__(self, options, result):
        super().__init__(options)
        self.result = result

    def extract_info(self, url, download=False):
        self.url = url
        self.download = download
        return self.result


class AndroidYtDlpPlaylistBridgeTests(unittest.TestCase):
    def test_playlist_metadata_is_flat_bounded_and_download_free(self):
        result = {
            "_type": "playlist",
            "title": "Kirin Queue",
            "webpage_url": "https://www.youtube.com/playlist?list=PL123456789",
            "entries": [
                {
                    "id": "abc12345678",
                    "title": "Track A",
                    "url": "abc12345678",
                    "duration": 120,
                    "uploader": "Artist A",
                    "thumbnails": [{"url": "https://i.ytimg.com/vi/abc12345678/hqdefault.jpg"}],
                },
                None,
                {"id": "def12345678", "title": "Track B", "url": "def12345678"},
            ],
        }
        captured = {}

        def downloader_factory(options):
            captured.update(options)
            return FakeDownloader(options, result)

        with patch.object(bridge, "YoutubeDL", side_effect=downloader_factory):
            payload = json.loads(bridge.inspect_playlist(
                "https://www.youtube.com/playlist?list=PL123456789",
                max_entries=101,
            ))

        self.assertEqual("Kirin Queue", payload["title"])
        self.assertEqual(3, len(payload["entries"]))
        self.assertEqual("Track A", payload["entries"][0]["title"])
        self.assertIsNone(payload["entries"][1])
        self.assertFalse(captured["noplaylist"])
        self.assertEqual("in_playlist", captured["extract_flat"])
        self.assertTrue(captured["ignoreerrors"])
        self.assertEqual(101, captured["playlistend"])
        self.assertTrue(captured["skip_download"])

    def test_playlist_entry_limit_is_clamped(self):
        result = {"_type": "playlist", "entries": []}
        captured = {}

        def downloader_factory(options):
            captured.update(options)
            return FakeDownloader(options, result)

        with patch.object(bridge, "YoutubeDL", side_effect=downloader_factory):
            payload = json.loads(bridge.inspect_playlist(
                "https://www.youtube.com/playlist?list=PL123456789",
                max_entries=10_000,
            ))

        self.assertEqual([], payload["entries"])
        self.assertEqual(101, captured["playlistend"])

    def test_invalid_url_returns_a_safe_error_payload(self):
        with patch.object(bridge, "YoutubeDL") as downloader:
            payload = json.loads(bridge.inspect_playlist("file:///invalid"))
        self.assertIn("error", payload)
        downloader.assert_not_called()

    def test_extractor_failures_are_returned_as_json_errors(self):
        def downloader_factory(options):
            raise RuntimeError("playlist unavailable")

        with patch.object(bridge, "YoutubeDL", side_effect=downloader_factory):
            payload = json.loads(bridge.inspect_playlist(
                "https://www.youtube.com/playlist?list=PL123456789"
            ))
        self.assertEqual("playlist unavailable", payload["error"])


if __name__ == "__main__":
    unittest.main()
