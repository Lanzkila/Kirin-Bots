import json
import sys
import types
import unittest
from unittest.mock import patch

# The production bridge imports yt-dlp at module load. CI exercises the pure
# resolution logic with a fake extractor, so provide only the import surface.
if "yt_dlp" not in sys.modules:
    yt_dlp_stub = types.ModuleType("yt_dlp")
    yt_dlp_stub.YoutubeDL = object
    sys.modules["yt_dlp"] = yt_dlp_stub

import ytdlp_bridge


class _FakeYoutubeDL:
    def __init__(self, options, info):
        self.options = options
        self.info = info

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, traceback):
        return False

    def extract_info(self, target, download=False):
        self.target = target
        return self.info


class YtDlpLiveAudioTests(unittest.TestCase):
    def test_direct_live_audio_url_is_resolved_for_progressive_streaming(self):
        live_info = {
            "id": "live-123",
            "is_live": True,
            "live_status": "is_live",
            "url": "https://cdn.example.test/live-audio",
            "http_headers": {"User-Agent": "KirinBots test"},
            "protocol": "https",
            "ext": "m4a",
        }
        with patch.object(ytdlp_bridge, "YoutubeDL", side_effect=lambda options: _FakeYoutubeDL(options, live_info)):
            result = json.loads(ytdlp_bridge.resolve_audio_stream("https://example.test/watch?v=live-123"))

        self.assertNotIn("error", result)
        self.assertEqual("https://cdn.example.test/live-audio", result["url"])
        self.assertEqual("https", result["protocol"])
        self.assertEqual({"User-Agent": "KirinBots test"}, result["headers"])

    def test_music_search_still_excludes_live_broadcasts(self):
        live_topic = {
            "id": "live-456",
            "title": "24 Hour Radio",
            "uploader": "Radio Channel - Topic",
            "duration": 0,
            "is_live": True,
            "url": "https://example.test/live-456",
            "webpage_url": "https://example.test/live-456",
        }
        with patch.object(
            ytdlp_bridge,
            "YoutubeDL",
            side_effect=lambda options: _FakeYoutubeDL(options, {"entries": [live_topic]}),
        ):
            result = json.loads(ytdlp_bridge.search_music("24 Hour Radio"))

        self.assertNotIn("error", result)
        self.assertEqual([], result["tracks"])


if __name__ == "__main__":
    unittest.main()
