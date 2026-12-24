"""Bounded YouTube MP4 downloads and FFmpeg compression."""
from __future__ import annotations

import asyncio
import math
import os
import tempfile
import time
from collections.abc import Mapping
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urljoin
from urllib.request import HTTPRedirectHandler, Request, build_opener

from core.youtube import YouTubeError, validate_media_url
from services.yt_dlp import YtDlpError, YtDlpOutputLimitError, YtDlpTimeoutError


MAX_REDIRECTS = 3
MAX_STDERR_BYTES = 64 * 1024
DEFAULT_DOWNLOAD_TIMEOUT_SECONDS = 45.0
DEFAULT_TRANSCODE_TIMEOUT_SECONDS = 180.0


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, request, response, code, message, headers, new_url):
        return None


def _check_mp4(data: bytes) -> None:
    if len(data) < 12 or data[4:8] != b"ftyp":
        raise YouTubeError("INVALID_MP4", "Data yang diterima bukan fail MP4 yang sah.")


def _download_progressive_sync(
    candidate: Mapping[str, Any],
    max_bytes: int,
    timeout_seconds: float,
) -> dict[str, Any]:
    try:
        current_url = validate_media_url(candidate.get("url"))
    except YouTubeError:
        raise
    opener = build_opener(_NoRedirect())
    redirects = {301, 302, 303, 307, 308}

    for redirect_count in range(MAX_REDIRECTS + 1):
        request = Request(
            current_url,
            headers={"Accept": "video/mp4, application/octet-stream;q=0.9"},
            method="GET",
        )
        try:
            response = opener.open(request, timeout=timeout_seconds)
        except HTTPError as error:
            try:
                if error.code not in redirects:
                    raise YouTubeError(
                        "MEDIA_DOWNLOAD_FAILED",
                        f"CDN media menolak muat turun (HTTP {error.code}). URL sementara mungkin tamat tempoh.",
                    ) from error
                location = error.headers.get("Location") if error.headers else None
                if not location or redirect_count >= MAX_REDIRECTS:
                    raise YouTubeError(
                        "MEDIA_REDIRECT_FAILED",
                        "Redirect media tidak sah atau melebihi had.",
                    ) from error
                try:
                    current_url = validate_media_url(urljoin(current_url, location))
                except YouTubeError as redirect_error:
                    raise YouTubeError(
                        "MEDIA_REDIRECT_BLOCKED",
                        str(redirect_error),
                    ) from redirect_error
            finally:
                error.close()
            continue
        except (URLError, TimeoutError, OSError, ValueError) as error:
            raise YouTubeError(
                "MEDIA_DOWNLOAD_FAILED",
                f"Muat turun media gagal: {str(error)[:220]}",
            ) from error

        with response:
            status = int(getattr(response, "status", response.getcode()) or 0)
            if status in redirects:
                location = response.headers.get("Location")
                if not location or redirect_count >= MAX_REDIRECTS:
                    raise YouTubeError(
                        "MEDIA_REDIRECT_FAILED",
                        "Redirect media tidak sah atau melebihi had.",
                    )
                try:
                    current_url = validate_media_url(urljoin(current_url, location))
                except YouTubeError as error:
                    raise YouTubeError("MEDIA_REDIRECT_BLOCKED", str(error)) from error
                continue
            if status < 200 or status >= 300:
                raise YouTubeError(
                    "MEDIA_DOWNLOAD_FAILED",
                    f"CDN media menolak muat turun (HTTP {status}). URL sementara mungkin tamat tempoh.",
                )

            content_type = str(response.headers.get("Content-Type") or "").lower()
            if content_type and "video/mp4" not in content_type and "application/octet-stream" not in content_type:
                raise YouTubeError("INVALID_MEDIA_TYPE", "CDN tidak memulangkan kandungan MP4.")
            content_length = response.headers.get("Content-Length")
            if content_length:
                try:
                    announced_size = int(content_length)
                except (TypeError, ValueError, OverflowError):
                    announced_size = 0
                if announced_size > max_bytes:
                    raise YouTubeError(
                        "FILE_TOO_LARGE",
                        f"MP4 melebihi had attachment {max_bytes} bait.",
                    )

            chunks: list[bytes] = []
            total_bytes = 0
            while True:
                chunk = response.read(min(64 * 1024, max_bytes - total_bytes + 1))
                if not chunk:
                    break
                total_bytes += len(chunk)
                if total_bytes > max_bytes:
                    raise YouTubeError(
                        "FILE_TOO_LARGE",
                        f"MP4 melebihi had attachment {max_bytes} bait.",
                    )
                chunks.append(chunk)

        buffer = b"".join(chunks)
        _check_mp4(buffer)
        height = candidate.get("height")
        width = candidate.get("width")
        return {
            "buffer": buffer,
            "bytes": total_bytes,
            "compressed": False,
            "height": height if isinstance(height, (int, float)) and height > 0 else None,
            "width": width if isinstance(width, (int, float)) and width > 0 else None,
        }

    raise YouTubeError("MEDIA_REDIRECT_FAILED", "Had redirect media dicapai.")


async def download_progressive_mp4(
    candidate: Mapping[str, Any],
    *,
    max_bytes: int,
    timeout_seconds: float = DEFAULT_DOWNLOAD_TIMEOUT_SECONDS,
) -> dict[str, Any]:
    if not isinstance(candidate, Mapping):
        raise YouTubeError("INVALID_MEDIA_URL", "Calon MP4 tidak sah.")
    if isinstance(max_bytes, bool) or not isinstance(max_bytes, int) or max_bytes <= 0:
        raise YouTubeError("INVALID_UPLOAD_LIMIT", "Had muat turun MP4 tidak sah.")
    if not 1 <= float(timeout_seconds) <= 180:
        raise YouTubeError("INVALID_CONFIGURATION", "Timeout muat turun mesti 1 hingga 180 saat.")
    try:
        return await asyncio.wait_for(
            asyncio.to_thread(_download_progressive_sync, candidate, max_bytes, float(timeout_seconds)),
            timeout=float(timeout_seconds) + 1,
        )
    except asyncio.TimeoutError as error:
        raise YouTubeError("MEDIA_DOWNLOAD_TIMEOUT", "Muat turun MP4 melebihi had masa.") from error


async def download_with_ytdlp(
    ytdlp: Any,
    canonical_url: str,
    candidate: Mapping[str, Any],
    *,
    max_bytes: int,
    timeout_seconds: float = 180.0,
) -> dict[str, Any]:
    download = getattr(ytdlp, "download_youtube_format", None)
    if not callable(download):
        raise YouTubeError(
            "YTDLP_DOWNLOAD_FAILED",
            "Pemasang yt-dlp Python tidak menyediakan pemuat turun MP4.",
        )
    try:
        data = await download(
            canonical_url,
            str(candidate.get("formatId") or ""),
            max_bytes=max_bytes,
            timeout_seconds=timeout_seconds,
        )
    except YtDlpOutputLimitError as error:
        raise YouTubeError(
            "FILE_TOO_LARGE",
            f"MP4 melebihi had muat turun {max_bytes} bait.",
        ) from error
    except YtDlpTimeoutError as error:
        raise YouTubeError(
            "MEDIA_DOWNLOAD_TIMEOUT",
            "Muat turun MP4 melalui yt-dlp melebihi had masa.",
        ) from error
    except YtDlpError as error:
        message = str(error)
        if "max-filesize" in message.lower() or "maximum file size" in message.lower():
            raise YouTubeError("FILE_TOO_LARGE", f"MP4 melebihi had muat turun {max_bytes} bait.") from error
        raise YouTubeError("YTDLP_DOWNLOAD_FAILED", f"yt-dlp gagal memuat turun MP4: {message[:320]}") from error
    except Exception as error:
        message = str(error)
        raise YouTubeError("YTDLP_DOWNLOAD_FAILED", f"yt-dlp gagal memuat turun MP4: {message[:320]}") from error
    _check_mp4(data)
    return {
        "buffer": data,
        "bytes": len(data),
        "compressed": False,
        "height": candidate.get("height"),
        "width": candidate.get("width"),
    }


async def download_youtube_candidate(
    ytdlp: Any,
    canonical_url: str,
    candidate: Mapping[str, Any],
    *,
    max_bytes: int,
    timeout_seconds: float = DEFAULT_DOWNLOAD_TIMEOUT_SECONDS,
    ytdlp_timeout_seconds: float = 180.0,
) -> dict[str, Any]:
    try:
        return await download_progressive_mp4(
            candidate,
            max_bytes=max_bytes,
            timeout_seconds=timeout_seconds,
        )
    except YouTubeError as error:
        if error.code not in {"MEDIA_DOWNLOAD_FAILED", "MEDIA_REDIRECT_FAILED", "MEDIA_DOWNLOAD_TIMEOUT"}:
            raise
    return await download_with_ytdlp(
        ytdlp,
        canonical_url,
        candidate,
        max_bytes=max_bytes,
        timeout_seconds=ytdlp_timeout_seconds,
    )


async def _run_ffmpeg_encode(
    input_buffer: bytes,
    output_path: Path,
    *,
    ffmpeg_path: str,
    video_kbps: int,
    max_width: int,
    audio_kbps: int,
    timeout_seconds: float,
) -> None:
    args = [
        ffmpeg_path,
        "-hide_banner",
        "-loglevel", "error",
        "-y",
        "-i", "pipe:0",
        "-map", "0:v:0",
        "-map", "0:a:0?",
        "-sn",
        "-dn",
        "-vf", f"scale='min({max_width},iw)':-2",
        "-c:v", "libx264",
        "-preset", "ultrafast",
        "-b:v", f"{video_kbps}k",
        "-maxrate", f"{video_kbps}k",
        "-bufsize", f"{max(video_kbps * 2, 128)}k",
        "-pix_fmt", "yuv420p",
        "-c:a", "aac",
        "-b:a", f"{audio_kbps}k",
        "-ar", "44100",
        "-ac", "2",
        "-movflags", "+faststart",
        "-f", "mp4",
        str(output_path),
    ]
    creation_options: dict[str, Any] = {}
    if os.name == "nt":
        creation_options["creationflags"] = (
            getattr(__import__("subprocess"), "CREATE_NEW_PROCESS_GROUP", 0)
            | getattr(__import__("subprocess"), "CREATE_NO_WINDOW", 0)
        )
    try:
        process = await asyncio.create_subprocess_exec(
            *args,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.PIPE,
            **creation_options,
        )
    except FileNotFoundError as error:
        raise YouTubeError(
            "FFMPEG_NOT_AVAILABLE",
            "FFmpeg tidak ditemui. Pasang FFmpeg atau tetapkan FFMPEG_PATH.",
        ) from error
    except (OSError, ValueError) as error:
        raise YouTubeError("TRANSCODE_FAILED", f"FFmpeg tidak dapat dimulakan: {str(error)[:220]}") from error

    stderr_buffer = bytearray()

    async def drain_stderr() -> None:
        assert process.stderr is not None
        while True:
            chunk = await process.stderr.read(8192)
            if not chunk:
                break
            remaining = MAX_STDERR_BYTES - len(stderr_buffer)
            if remaining > 0:
                stderr_buffer.extend(chunk[:remaining])

    stderr_task = asyncio.create_task(drain_stderr(), name="kirin-youtube-ffmpeg-stderr")
    try:
        assert process.stdin is not None
        for offset in range(0, len(input_buffer), 64 * 1024):
            process.stdin.write(input_buffer[offset:offset + 64 * 1024])
            await process.stdin.drain()
        process.stdin.close()
        await asyncio.wait_for(process.wait(), timeout=timeout_seconds)
        await asyncio.wait_for(stderr_task, timeout=5.0)
    except asyncio.TimeoutError as error:
        if process.returncode is None:
            process.kill()
            await process.wait()
        await asyncio.gather(stderr_task, return_exceptions=True)
        raise YouTubeError("TRANSCODE_TIMEOUT", "Pemampatan video melebihi had masa.") from error
    except asyncio.CancelledError:
        if process.returncode is None:
            process.kill()
            await process.wait()
        await asyncio.gather(stderr_task, return_exceptions=True)
        raise
    except (BrokenPipeError, ConnectionResetError) as error:
        if process.returncode is None:
            process.kill()
            await process.wait()
        await asyncio.gather(stderr_task, return_exceptions=True)
        raise YouTubeError(
            "TRANSCODE_FAILED",
            "FFmpeg menutup input terlalu awal. " + stderr_buffer.decode("utf-8", errors="replace")[-220:],
        ) from error
    finally:
        if process.stdin is not None:
            process.stdin.close()
        if not stderr_task.done():
            stderr_task.cancel()
            await asyncio.gather(stderr_task, return_exceptions=True)

    if process.returncode != 0:
        detail = stderr_buffer.decode("utf-8", errors="replace").strip()[-260:]
        raise YouTubeError(
            "TRANSCODE_FAILED",
            f"FFmpeg gagal mengekod MP4 (exit {process.returncode}). {detail}",
        )


async def transcode_mp4_for_discord(
    input_buffer: bytes,
    *,
    max_bytes: int,
    duration: object,
    ffmpeg_path: str = "ffmpeg",
    source_width: object = None,
    source_height: object = None,
    timeout_seconds: float = DEFAULT_TRANSCODE_TIMEOUT_SECONDS,
) -> dict[str, Any]:
    if not isinstance(input_buffer, bytes):
        raise YouTubeError("INVALID_MP4", "Sumber pemampatan bukan MP4 yang sah.")
    _check_mp4(input_buffer)
    if isinstance(max_bytes, bool) or not isinstance(max_bytes, int) or max_bytes <= 0:
        raise YouTubeError("INVALID_UPLOAD_LIMIT", "Had output pemampatan tidak sah.")
    try:
        length = float(duration)
    except (TypeError, ValueError, OverflowError) as error:
        raise YouTubeError(
            "TRANSCODE_METADATA_MISSING",
            "Durasi video tidak tersedia untuk mengira bitrate output.",
        ) from error
    if not math.isfinite(length) or length <= 0:
        raise YouTubeError(
            "TRANSCODE_METADATA_MISSING",
            "Durasi video tidak tersedia untuk mengira bitrate output.",
        )

    audio_kbps = 48
    target_kbps = math.floor((max_bytes * 8 * 0.86) / (length * 1000))
    base_video_kbps = max(48, target_kbps - audio_kbps)
    attempts = (1.0, 0.84, 0.68, 0.54)
    deadline = time.monotonic() + timeout_seconds
    source_width_value = _positive_dimension(source_width)
    source_height_value = _positive_dimension(source_height)

    with tempfile.TemporaryDirectory(prefix="kirin-youtube-") as directory:
        output_path = Path(directory) / "youtube-compressed.mp4"
        for factor in attempts:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise YouTubeError("TRANSCODE_TIMEOUT", "Jumlah masa pemampatan video melebihi had.")
            output_path.unlink(missing_ok=True)
            video_kbps = max(40, math.floor(base_video_kbps * factor))
            max_width = (
                426 if video_kbps < 160
                else 640 if video_kbps < 280
                else 854 if video_kbps < 560
                else 1280
            )
            await _run_ffmpeg_encode(
                input_buffer,
                output_path,
                ffmpeg_path=ffmpeg_path,
                video_kbps=video_kbps,
                max_width=max_width,
                audio_kbps=32 if video_kbps < 100 else audio_kbps,
                timeout_seconds=remaining,
            )
            try:
                stat = await asyncio.to_thread(output_path.stat)
            except OSError as error:
                raise YouTubeError("TRANSCODE_FAILED", "FFmpeg tidak menghasilkan fail MP4.") from error
            if not output_path.is_file() or stat.st_size < 12:
                raise YouTubeError("TRANSCODE_FAILED", "FFmpeg tidak menghasilkan fail output MP4 yang sah.")
            if stat.st_size > max_bytes:
                continue
            output = await asyncio.to_thread(output_path.read_bytes)
            _check_mp4(output)
            if source_width_value:
                output_width = min(source_width_value, max_width)
            else:
                output_width = max_width
            if source_width_value and source_height_value:
                output_height = round((output_width * source_height_value / source_width_value) / 2) * 2
            else:
                output_height = round((output_width * 9 / 16) / 2) * 2
            return {
                "buffer": output,
                "bytes": len(output),
                "compressed": True,
                "height": output_height,
            }

    raise YouTubeError(
        "TRANSCODE_TARGET_NOT_MET",
        f"Video masih melebihi had selepas empat percubaan pemampatan. Had semasa {max_bytes} bait.",
    )


def _positive_dimension(value: object) -> int | None:
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    if not math.isfinite(number) or number <= 0:
        return None
    return int(number)
