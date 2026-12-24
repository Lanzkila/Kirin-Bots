from __future__ import annotations

import unittest

from core.youtube import (
    DEFAULT_MAX_SOURCE_BYTES,
    DEFAULT_MAX_UPLOAD_BYTES,
    YouTubeError,
    format_live_duration,
    format_viewer_count,
    highest_video_resolution,
    is_youtube_live_url,
    live_thumbnail,
    parse_source_limit,
    parse_upload_limit,
    parse_youtube_url,
    progressive_formats,
    resolve_live_state,
    safe_youtube_filename,
    safe_youtube_message,
    select_compression_source,
    select_progressive_mp4,
    validate_media_url,
)


VIDEO_ID = "abcdefghijk"
WATCH_URL = f"https://www.youtube.com/watch?v={VIDEO_ID}"
MEDIA_URL = "https://rr4---sn.example.googlevideo.com/videoplayback?sig=temporary"


def candidate(**overrides):
    return {
        "format_id": "18",
        "ext": "mp4",
        "protocol": "https",
        "url": MEDIA_URL,
        "acodec": "mp4a.40.2",
        "vcodec": "avc1.42001E",
        "height": 360,
        "width": 640,
        "fps": 30,
        "filesize": 500,
        **overrides,
    }


class YouTubePolicyTests(unittest.TestCase):
    def test_parses_supported_video_url_shapes(self):
        links = (
            WATCH_URL,
            f"https://youtu.be/{VIDEO_ID}?si=share",
            f"https://www.youtube.com/live/{VIDEO_ID}",
            f"https://www.youtube.com/shorts/{VIDEO_ID}",
            f"https://www.youtube.com/embed/{VIDEO_ID}",
            f"https://www.youtube.com/v/{VIDEO_ID}",
            f"https://music.youtube.com/watch?v={VIDEO_ID}&list=RDAMVM{VIDEO_ID}",
        )
        expected = {"videoId": VIDEO_ID, "canonicalUrl": WATCH_URL}
        for link in links:
            with self.subTest(link=link):
                self.assertEqual(parse_youtube_url(link), expected)

    def test_rejects_non_youtube_hosts_http_playlists_and_invalid_ids(self):
        invalid = (
            "https://example.com/watch?v=" + VIDEO_ID,
            "http://youtube.com/watch?v=" + VIDEO_ID,
            "https://youtube.com.evil.test/watch?v=" + VIDEO_ID,
            "https://youtube.com:443/watch?v=" + VIDEO_ID,
            "https://user:pass@youtube.com/watch?v=" + VIDEO_ID,
            "https://www.youtube.com/playlist?list=PL1234567890",
            "https://www.youtube.com/watch?v=short",
            "not a URL",
        )
        for link in invalid:
            with self.subTest(link=link), self.assertRaises(YouTubeError):
                parse_youtube_url(link)

    def test_live_url_identification_is_narrow(self):
        self.assertTrue(is_youtube_live_url(f"https://www.youtube.com/live/{VIDEO_ID}"))
        self.assertFalse(is_youtube_live_url(WATCH_URL))
        self.assertFalse(is_youtube_live_url(f"https://youtu.be/{VIDEO_ID}"))
        self.assertFalse(is_youtube_live_url(f"https://example.com/live/{VIDEO_ID}"))

    def test_configurable_limits_enforce_node_compatibility_bounds(self):
        self.assertEqual(parse_upload_limit(), DEFAULT_MAX_UPLOAD_BYTES)
        self.assertEqual(parse_source_limit(), DEFAULT_MAX_SOURCE_BYTES)
        self.assertEqual(parse_upload_limit(str(5 * 1024 * 1024)), 5 * 1024 * 1024)
        self.assertEqual(parse_source_limit(str(128 * 1024 * 1024)), 128 * 1024 * 1024)
        with self.assertRaisesRegex(YouTubeError, "1 MiB hingga 24 MiB"):
            parse_upload_limit("500")
        with self.assertRaisesRegex(YouTubeError, "16 MiB hingga 512 MiB"):
            parse_source_limit(str(513 * 1024 * 1024))

    def test_googlevideo_media_validation_rejects_external_and_unsafe_hosts(self):
        self.assertEqual(validate_media_url(MEDIA_URL), MEDIA_URL)
        invalid = (
            "https://googlevideo.com/video.mp4",
            "https://googlevideo.com.evil.test/video.mp4",
            "https://cdn.example/video.mp4",
            "http://rr.googlevideo.com/video.mp4",
            "https://user@rr.googlevideo.com/video.mp4",
            "https://rr.googlevideo.com:443/video.mp4",
        )
        for value in invalid:
            with self.subTest(value=value), self.assertRaises(YouTubeError):
                validate_media_url(value)

    def test_progressive_formats_require_one_safe_mp4_with_audio_and_video(self):
        accepted = candidate()
        rejected = (
            candidate(protocol="m3u8_native"),
            candidate(acodec="none"),
            candidate(vcodec="none"),
            candidate(ext="webm"),
            candidate(url="https://cdn.example/video.mp4"),
            candidate(url="http://rr.googlevideo.com/video.mp4"),
            candidate(has_drm=True),
        )
        self.assertEqual(progressive_formats([accepted, *rejected]), [accepted])

    def test_selects_highest_resolution_under_upload_limit_then_fps(self):
        selected = select_progressive_mp4([
            candidate(format_id="360", height=360, filesize=500),
            candidate(format_id="720", height=720, filesize=900),
            candidate(format_id="1080", height=1080, filesize=2000),
            candidate(format_id="720-60", height=720, fps=60, filesize=950),
        ], 1024)
        self.assertEqual(selected["formatId"], "720-60")
        self.assertEqual(selected["height"], 720)
        self.assertIsNone(select_progressive_mp4([candidate(filesize=2048)], 1024))

    def test_selects_smallest_usable_progressive_source_for_compression(self):
        selected = select_compression_source([
            candidate(format_id="720", height=720, filesize=8 * 1024 * 1024),
            candidate(format_id="360", height=360, filesize=35 * 1024 * 1024),
            candidate(format_id="1080", height=1080, filesize=80 * 1024 * 1024),
        ], 64 * 1024 * 1024)
        self.assertEqual(selected["formatId"], "720")
        self.assertIsNone(select_compression_source([
            candidate(filesize=80 * 1024 * 1024),
        ], 64 * 1024 * 1024))

    def test_live_lifecycle_state_mapping(self):
        self.assertEqual(resolve_live_state({"is_live": True})["key"], "LIVE")
        self.assertEqual(resolve_live_state({"is_upcoming": True})["key"], "UPCOMING")
        self.assertEqual(resolve_live_state({"was_live": True})["key"], "ENDED")
        self.assertEqual(resolve_live_state({"live_status": "not_live"})["key"], "NOT_LIVE")
        self.assertEqual(resolve_live_state({})["key"], "UNKNOWN")

    def test_live_display_helpers_and_safe_attachment_filename(self):
        self.assertEqual(format_viewer_count(12345), "12,345")
        self.assertEqual(format_viewer_count(-1), "Tidak tersedia")
        self.assertEqual(format_live_duration(3661), "1:01:01")
        self.assertEqual(format_live_duration(59), "0:59")
        self.assertEqual(safe_youtube_filename('../A:B?.mp4'), "A B .mp4")
        self.assertEqual(safe_youtube_message("  hi\n @everyone  "), "hi @everyone")

    def test_highest_resolution_scans_formats_and_thumbnail_is_host_restricted(self):
        self.assertEqual(highest_video_resolution({
            "height": 480,
            "formats": [{"height": 720}, {"height": 1080}],
        }), 1080)
        self.assertEqual(
            live_thumbnail(
                {"thumbnails": [
                    {"url": "https://i.ytimg.com/vi/x/mqdefault.jpg", "width": 320, "height": 180},
                    {"url": "https://i.ytimg.com/vi/x/maxresdefault.jpg", "width": 1280, "height": 720},
                ]},
                VIDEO_ID,
            ),
            "https://i.ytimg.com/vi/x/maxresdefault.jpg",
        )
        self.assertEqual(
            live_thumbnail({"thumbnail": "https://evil.test/tracker.jpg"}, VIDEO_ID),
            f"https://i.ytimg.com/vi/{VIDEO_ID}/maxresdefault.jpg",
        )


if __name__ == "__main__":
    unittest.main()
