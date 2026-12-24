from __future__ import annotations

import unittest
from email.message import Message
from io import BytesIO
from unittest.mock import AsyncMock, patch
from urllib.error import HTTPError

from core.youtube import YouTubeError
from services.yt_dlp import YtDlpOutputLimitError, YtDlpTimeoutError
from services.youtube_media import (
    download_progressive_mp4,
    download_with_ytdlp,
    download_youtube_candidate,
    transcode_mp4_for_discord,
)


MEDIA_URL = "https://rr4---sn.example.googlevideo.com/videoplayback"
MP4 = b"\x00\x00\x00\x0cftypKirin"


class FakeResponse:
    def __init__(self, body=MP4, *, status=200, headers=None):
        self.body = body
        self.status = status
        self.headers = headers or {"Content-Type": "video/mp4", "Content-Length": str(len(body))}
        self.offset = 0
        self.closed = False

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        self.close()

    def getcode(self):
        return self.status

    def read(self, size=-1):
        if size is None or size < 0:
            size = len(self.body) - self.offset
        value = self.body[self.offset:self.offset + size]
        self.offset += len(value)
        return value

    def close(self):
        self.closed = True


class YouTubeMediaTests(unittest.IsolatedAsyncioTestCase):
    async def test_progressive_downloader_accepts_mp4_and_reports_size(self):
        response = FakeResponse()
        opener = type("Opener", (), {"open": lambda _self, *_args, **_kwargs: response})()
        with patch("services.youtube_media.build_opener", return_value=opener):
            result = await download_progressive_mp4(
                {"url": MEDIA_URL, "height": 360, "width": 640},
                max_bytes=1024,
            )
        self.assertEqual(result["buffer"], MP4)
        self.assertEqual(result["bytes"], len(MP4))
        self.assertEqual(result["height"], 360)
        self.assertFalse(result["compressed"])
        self.assertTrue(response.closed)

    async def test_progressive_downloader_enforces_stream_limit_without_content_length(self):
        response = FakeResponse(
            b"\x00\x00\x00\x0cftyp" + b"extra payload",
            headers={"Content-Type": "video/mp4"},
        )
        opener = type("Opener", (), {"open": lambda _self, *_args, **_kwargs: response})()
        with patch("services.youtube_media.build_opener", return_value=opener):
            with self.assertRaisesRegex(YouTubeError, "melebihi had"):
                await download_progressive_mp4(
                    {"url": MEDIA_URL},
                    max_bytes=12,
                )
        self.assertTrue(response.closed)

    async def test_progressive_downloader_rejects_non_mp4_mime(self):
        response = FakeResponse(headers={"Content-Type": "text/html"})
        opener = type("Opener", (), {"open": lambda _self, *_args, **_kwargs: response})()
        with patch("services.youtube_media.build_opener", return_value=opener):
            with self.assertRaisesRegex(YouTubeError, "kandungan MP4"):
                await download_progressive_mp4(
                    {"url": MEDIA_URL},
                    max_bytes=1024,
                )

    async def test_progressive_downloader_rejects_redirect_to_untrusted_host(self):
        headers = Message()
        headers["Location"] = "https://cdn.evil.example/video.mp4"
        error = HTTPError(MEDIA_URL, 302, "Found", headers, BytesIO())
        opener = type("Opener", (), {
            "open": lambda _self, *_args, **_kwargs: (_ for _ in ()).throw(error)
        })()
        with patch("services.youtube_media.build_opener", return_value=opener):
            with self.assertRaisesRegex(YouTubeError, "googlevideo"):
                await download_progressive_mp4(
                    {"url": MEDIA_URL},
                    max_bytes=1024,
                )

    async def test_ytdlp_fallback_download_checks_format_and_mp4_signature(self):
        ytdlp = type("YtDlp", (), {"download_youtube_format": AsyncMock(return_value=MP4)})()
        result = await download_with_ytdlp(
            ytdlp,
            "https://www.youtube.com/watch?v=abcdefghijk",
            {"formatId": "18", "height": 360},
            max_bytes=1024,
        )
        self.assertEqual(result["buffer"], MP4)
        ytdlp.download_youtube_format.assert_awaited_once()

        ytdlp.download_youtube_format.return_value = b"not an mp4 file"
        with self.assertRaisesRegex(YouTubeError, "MP4"):
            await download_with_ytdlp(
                ytdlp,
                "https://www.youtube.com/watch?v=abcdefghijk",
                {"formatId": "18"},
                max_bytes=1024,
            )

    async def test_progressive_failure_retries_through_ytdlp(self):
        ytdlp = type("YtDlp", (), {"download_youtube_format": AsyncMock(return_value=MP4)})()
        with patch(
            "services.youtube_media.download_progressive_mp4",
            new=AsyncMock(side_effect=YouTubeError("MEDIA_DOWNLOAD_FAILED", "CDN failed")),
        ):
            result = await download_youtube_candidate(
                ytdlp,
                "https://www.youtube.com/watch?v=abcdefghijk",
                {"formatId": "18", "url": MEDIA_URL},
                max_bytes=1024,
            )
        self.assertEqual(result["buffer"], MP4)
        ytdlp.download_youtube_format.assert_awaited_once()

    async def test_ytdlp_size_limit_is_classified_for_ffmpeg_fallback(self):
        ytdlp = type("YtDlp", (), {
            "download_youtube_format": AsyncMock(
                side_effect=YtDlpOutputLimitError("MP4 melebihi had muat turun.")
            )
        })()
        with self.assertRaisesRegex(YouTubeError, "melebihi had") as raised:
            await download_with_ytdlp(
                ytdlp,
                "https://www.youtube.com/watch?v=abcdefghijk",
                {"formatId": "18"},
                max_bytes=1024,
            )
        self.assertEqual(raised.exception.code, "FILE_TOO_LARGE")

    async def test_ytdlp_download_timeout_has_a_retryable_media_code(self):
        ytdlp = type("YtDlp", (), {
            "download_youtube_format": AsyncMock(
                side_effect=YtDlpTimeoutError("Muat turun melebihi had masa.")
            )
        })()
        with self.assertRaisesRegex(YouTubeError, "melebihi had masa") as raised:
            await download_with_ytdlp(
                ytdlp,
                "https://www.youtube.com/watch?v=abcdefghijk",
                {"formatId": "18"},
                max_bytes=1024,
            )
        self.assertEqual(raised.exception.code, "MEDIA_DOWNLOAD_TIMEOUT")

    async def test_transcode_requires_known_positive_duration_before_ffmpeg(self):
        with self.assertRaisesRegex(YouTubeError, "Durasi video tidak tersedia"):
            await transcode_mp4_for_discord(
                MP4,
                max_bytes=1024,
                duration=None,
                ffmpeg_path="ffmpeg",
            )


if __name__ == "__main__":
    unittest.main()
