"""Bounded asynchronous yt-dlp playlist integration."""
from __future__ import annotations

import asyncio
import json
import math
import logging
import re
import tempfile
import os
import signal
import subprocess
import threading
import time
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from core.music_search import search_candidates_from_metadata, single_track_from_metadata
from core.youtube_playlist import is_playlist_url, playlist_tracks_from_metadata


class YtDlpError(RuntimeError):
    """yt-dlp could not return valid metadata."""


class YtDlpTimeoutError(YtDlpError):
    """yt-dlp exceeded its configured execution time."""


class YtDlpOutputLimitError(YtDlpError):
    """yt-dlp exceeded the maximum metadata output size."""


def _http_source(value: object) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError("Pautan sumber mesti berupa URL HTTP atau HTTPS.")
    source = value.strip()
    if any(ord(character) < 32 for character in source):
        raise ValueError("Pautan sumber mengandungi aksara kawalan.")
    try:
        parsed = urlsplit(source)
        if parsed.scheme.lower() not in {"http", "https"} or not parsed.hostname:
            raise ValueError
        _ = parsed.port
    except ValueError as error:
        raise ValueError("Pautan sumber mesti berupa URL HTTP atau HTTPS yang sah.") from error
    return source


def _drain_pipe(
    stream: Any,
    capture: bytearray,
    limit: int,
    overflow: threading.Event | None = None,
) -> None:
    """Drain a child pipe continuously while retaining only a bounded prefix."""
    try:
        read_chunk = getattr(stream, "read1", stream.read)
        while chunk := read_chunk(64 * 1024):
            remaining = limit - len(capture)
            if len(chunk) > remaining and overflow is not None:
                overflow.set()
            if remaining > 0:
                capture.extend(chunk[:remaining])
    except (OSError, ValueError):
        # Closing a pipe after process termination is expected on Windows.
        return


def _create_windows_job(
    process: subprocess.Popen[bytes], logger: logging.Logger
) -> tuple[Any, Any] | None:
    """Attach the child to a kill-on-close Job Object to own its process tree."""
    if os.name != "nt":
        return None

    try:
        import ctypes
        from ctypes import wintypes

        class BasicLimitInformation(ctypes.Structure):
            _fields_ = [
                ("PerProcessUserTimeLimit", ctypes.c_longlong),
                ("PerJobUserTimeLimit", ctypes.c_longlong),
                ("LimitFlags", wintypes.DWORD),
                ("MinimumWorkingSetSize", ctypes.c_size_t),
                ("MaximumWorkingSetSize", ctypes.c_size_t),
                ("ActiveProcessLimit", wintypes.DWORD),
                ("Affinity", ctypes.c_size_t),
                ("PriorityClass", wintypes.DWORD),
                ("SchedulingClass", wintypes.DWORD),
            ]

        class IoCounters(ctypes.Structure):
            _fields_ = [
                ("ReadOperationCount", ctypes.c_ulonglong),
                ("WriteOperationCount", ctypes.c_ulonglong),
                ("OtherOperationCount", ctypes.c_ulonglong),
                ("ReadTransferCount", ctypes.c_ulonglong),
                ("WriteTransferCount", ctypes.c_ulonglong),
                ("OtherTransferCount", ctypes.c_ulonglong),
            ]

        class ExtendedLimitInformation(ctypes.Structure):
            _fields_ = [
                ("BasicLimitInformation", BasicLimitInformation),
                ("IoInfo", IoCounters),
                ("ProcessMemoryLimit", ctypes.c_size_t),
                ("JobMemoryLimit", ctypes.c_size_t),
                ("PeakProcessMemoryUsed", ctypes.c_size_t),
                ("PeakJobMemoryUsed", ctypes.c_size_t),
            ]

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
        kernel32.CreateJobObjectW.restype = wintypes.HANDLE
        kernel32.SetInformationJobObject.argtypes = [
            wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD
        ]
        kernel32.SetInformationJobObject.restype = wintypes.BOOL
        kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        kernel32.OpenProcess.restype = wintypes.HANDLE
        kernel32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
        kernel32.AssignProcessToJobObject.restype = wintypes.BOOL
        kernel32.TerminateJobObject.argtypes = [wintypes.HANDLE, wintypes.UINT]
        kernel32.TerminateJobObject.restype = wintypes.BOOL
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        kernel32.CloseHandle.restype = wintypes.BOOL

        job_handle = kernel32.CreateJobObjectW(None, None)
        if not job_handle:
            raise OSError(ctypes.get_last_error(), "CreateJobObjectW gagal.")

        information = ExtendedLimitInformation()
        information.BasicLimitInformation.LimitFlags = 0x00002000
        if not kernel32.SetInformationJobObject(
            job_handle, 9, ctypes.byref(information), ctypes.sizeof(information)
        ):
            error_code = ctypes.get_last_error()
            kernel32.CloseHandle(job_handle)
            raise OSError(error_code, "SetInformationJobObject gagal.")

        process_handle = kernel32.OpenProcess(
            0x0001 | 0x0100,
            False,
            process.pid,
        )
        if not process_handle:
            error_code = ctypes.get_last_error()
            kernel32.CloseHandle(job_handle)
            raise OSError(error_code, "OpenProcess gagal untuk yt-dlp.")

        try:
            if not kernel32.AssignProcessToJobObject(job_handle, process_handle):
                error_code = ctypes.get_last_error()
                kernel32.CloseHandle(job_handle)
                raise OSError(error_code, "AssignProcessToJobObject gagal.")
        finally:
            kernel32.CloseHandle(process_handle)

        return kernel32, job_handle
    except (AttributeError, OSError, TypeError, ValueError) as error:
        logger.warning(
            "Windows Job Object tidak tersedia untuk yt-dlp; direct-process cleanup digunakan: %s",
            error,
        )
        return None


def _close_windows_job(job: tuple[Any, Any] | None) -> None:
    if job is None:
        return
    kernel32, handle = job
    try:
        kernel32.CloseHandle(handle)
    except (OSError, ValueError):
        pass


def _terminate_process(
    process: subprocess.Popen[bytes],
    logger: logging.Logger,
    windows_job: tuple[Any, Any] | None = None,
) -> None:
    """Terminate yt-dlp and owned child processes without an external shell."""
    if windows_job is not None:
        kernel32, job_handle = windows_job
        try:
            if not kernel32.TerminateJobObject(job_handle, 1) and process.poll() is None:
                logger.warning("TerminateJobObject gagal; menamatkan proses yt-dlp secara terus.")
                process.kill()
        except (OSError, ValueError):
            if process.poll() is None:
                process.kill()
    elif process.poll() is None:
        if os.name == "nt":
            # Job Objects can be unavailable inside a restricted/nested job.
            # taskkill /T is the bounded Windows fallback that also terminates
            # yt-dlp's FFmpeg/fragment child processes.
            try:
                completed = subprocess.run(
                    ["taskkill", "/PID", str(process.pid), "/T", "/F"],
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    shell=False,
                    check=False,
                    timeout=5.0,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
            except (OSError, subprocess.SubprocessError) as error:
                logger.warning(
                    "taskkill /T gagal untuk yt-dlp PID %s; guna direct-process cleanup: %s",
                    process.pid,
                    error,
                )
                completed = None
            if (completed is None or completed.returncode != 0) and process.poll() is None:
                try:
                    process.kill()
                except OSError:
                    logger.exception("Direct kill yt-dlp PID %s juga gagal.", process.pid)
        else:
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except (OSError, ProcessLookupError):
                if process.poll() is None:
                    try:
                        process.kill()
                    except OSError:
                        pass

    if process.poll() is None:
        try:
            process.wait(timeout=5.0)
        except subprocess.TimeoutExpired:
            logger.error("yt-dlp process PID %s tidak berhenti selepas arahan kill.", process.pid)
            try:
                process.kill()
                process.wait(timeout=5.0)
            except (OSError, subprocess.TimeoutExpired):
                logger.error("yt-dlp process PID %s masih aktif selepas cubaan kedua.", process.pid)


class YtDlpClient:
    """Run yt-dlp directly (no shell), with timeout, output caps and cleanup."""

    def __init__(
        self,
        executable: str | os.PathLike[str] = "yt-dlp",
        *,
        timeout_seconds: float = 90.0,
        max_stdout_bytes: int = 32 * 1024 * 1024,
        max_stderr_bytes: int = 8 * 1024,
        logger: logging.Logger | None = None,
        command_prefix: Sequence[str] | None = None,
    ) -> None:
        if timeout_seconds <= 0 or max_stdout_bytes <= 0 or max_stderr_bytes <= 0:
            raise ValueError("Had masa dan output mesti lebih besar daripada sifar.")
        if command_prefix is not None and not command_prefix:
            raise ValueError("command_prefix tidak boleh kosong.")
        self._executable = (
            str(Path(executable).expanduser())
            if isinstance(executable, os.PathLike)
            else str(executable)
        )
        self._timeout = float(timeout_seconds)
        self._max_stdout = int(max_stdout_bytes)
        self._max_stderr = int(max_stderr_bytes)
        self._logger = logger or logging.getLogger(__name__)
        self._command_prefix = tuple(str(part) for part in command_prefix) if command_prefix else None

    def _run_process(
        self,
        command: Sequence[str],
        cancel_event: threading.Event,
    ) -> tuple[bytes, str, int]:
        stdout_buffer = bytearray()
        stderr_buffer = bytearray()
        output_overflow = threading.Event()
        if os.name == "nt":
            # Keep console control events from crossing into the bot process.
            creation_flags = (
                getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
                | getattr(subprocess, "CREATE_NO_WINDOW", 0)
            )
            options: dict[str, Any] = {"creationflags": creation_flags}
        else:
            options = {"start_new_session": True}
        try:
            process = subprocess.Popen(
                list(command),
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                shell=False,
                **options,
            )
        except (OSError, ValueError) as error:
            raise YtDlpError(f"yt-dlp tidak dapat dijalankan: {error}") from error

        windows_job = _create_windows_job(process, self._logger) if os.name == "nt" else None

        assert process.stdout is not None and process.stderr is not None
        stdout_reader = threading.Thread(
            target=_drain_pipe,
            args=(process.stdout, stdout_buffer, self._max_stdout, output_overflow),
            name="kirin-ytdlp-stdout",
            daemon=True,
        )
        stderr_reader = threading.Thread(
            target=_drain_pipe,
            args=(process.stderr, stderr_buffer, self._max_stderr),
            name="kirin-ytdlp-stderr",
            daemon=True,
        )
        stdout_reader.start()
        stderr_reader.start()

        deadline = time.monotonic() + self._timeout
        timed_out = False
        cancelled = False
        try:
            while process.poll() is None:
                if cancel_event.is_set():
                    cancelled = True
                    _terminate_process(process, self._logger, windows_job)
                    break
                if output_overflow.is_set():
                    _terminate_process(process, self._logger, windows_job)
                    break
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    timed_out = True
                    _terminate_process(process, self._logger, windows_job)
                    break
                try:
                    process.wait(timeout=min(0.05, remaining))
                except subprocess.TimeoutExpired:
                    continue

            for reader in (stdout_reader, stderr_reader):
                reader.join(timeout=5.0)

            if stdout_reader.is_alive() or stderr_reader.is_alive():
                _terminate_process(process, self._logger, windows_job)
                for stream in (process.stdout, process.stderr):
                    try:
                        stream.close()
                    except OSError:
                        pass
                stdout_reader.join(timeout=1.0)
                stderr_reader.join(timeout=1.0)

            if cancelled or cancel_event.is_set():
                raise YtDlpError("Operasi yt-dlp dibatalkan dan process telah dihentikan.")
            if timed_out:
                raise YtDlpTimeoutError(
                    "Masa membaca playlist tamat. Cuba playlist lebih kecil atau cuba lagi."
                )
            if output_overflow.is_set():
                raise YtDlpOutputLimitError(
                    f"Data playlist melebihi had {self._max_stdout} bait yang dibenarkan."
                )

            return_code = process.wait(timeout=5.0)
            stderr = stderr_buffer.decode("utf-8", errors="replace").strip()
            if return_code != 0:
                raise YtDlpError(stderr or f"yt-dlp gagal dengan kod {return_code}.")
            return bytes(stdout_buffer), stderr, return_code
        finally:
            if process.poll() is None:
                _terminate_process(process, self._logger, windows_job)
            for stream in (process.stdout, process.stderr):
                try:
                    stream.close()
                except OSError:
                    pass
            stdout_reader.join(timeout=1.0)
            stderr_reader.join(timeout=1.0)
            _close_windows_job(windows_job)

    async def _run_output(self, args: Sequence[str]) -> tuple[bytes, str]:
        command = [*(self._command_prefix or (self._executable,)), *args]
        cancel_event = threading.Event()
        worker = asyncio.create_task(
            asyncio.to_thread(self._run_process, command, cancel_event),
            name="kirin-ytdlp-process",
        )
        try:
            stdout, stderr, _return_code = await asyncio.shield(worker)
        except asyncio.CancelledError:
            cancel_event.set()
            try:
                await asyncio.shield(worker)
            except Exception:
                pass
            raise
        return stdout, stderr

    async def _run_json(self, args: Sequence[str]) -> Mapping[str, Any]:
        stdout, _stderr = await self._run_output(args)
        try:
            metadata = json.loads(stdout)
        except (UnicodeDecodeError, json.JSONDecodeError) as error:
            raise YtDlpError("yt-dlp memulangkan metadata JSON yang tidak sah.") from error
        if not isinstance(metadata, Mapping):
            raise YtDlpError("Format metadata yt-dlp tidak sah.")
        return metadata

    async def _run_text(self, args: Sequence[str]) -> str:
        stdout, _stderr = await self._run_output(args)
        try:
            return stdout.decode("utf-8-sig").strip()
        except UnicodeDecodeError as error:
            raise YtDlpError("yt-dlp memulangkan teks URL yang tidak sah.") from error


    async def fetch_youtube_metadata(self, source: str) -> dict[str, Any]:
        """Fetch bounded raw metadata for the dedicated YouTube player pipeline."""
        source = _http_source(source)
        metadata = await self._run_json((
            "--js-runtimes", "node",
            "--ignore-config",
            "--no-warnings",
            "--no-progress",
            "--no-call-home",
            "--no-playlist",
            "--skip-download",
            "--dump-single-json",
            "--socket-timeout", "15",
            source,
        ))
        if isinstance(metadata.get("entries"), list):
            raise YtDlpError("Pautan mesti menuju kepada satu video, bukan playlist.")
        title = str(metadata.get("title") or "").strip()
        if not title:
            raise YtDlpError("Metadata YouTube tidak mengandungi tajuk video.")
        return dict(metadata)

    def _download_video_format_worker(
        self,
        source: str,
        format_id: str,
        max_bytes: int,
        timeout_seconds: float,
        cancel_event: threading.Event,
    ) -> bytes:
        """Download one selected format into a private temp file with process cleanup."""
        with tempfile.TemporaryDirectory(prefix="kirin-youtube-download-") as directory:
            output_path = Path(directory) / "video.mp4"
            args = (
                "--js-runtimes", "node",
                "--ignore-config",
                "--no-warnings",
                "--no-progress",
                "--no-call-home",
                "--no-playlist",
                "--abort-on-error",
                "--format", format_id,
                "--max-filesize", str(max_bytes),
                "--no-part",
                "--no-continue",
                "--output", str(output_path),
                source,
            )
            command = [*(self._command_prefix or (self._executable,)), *args]
            if os.name == "nt":
                options: dict[str, Any] = {
                    "creationflags": (
                        getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
                        | getattr(subprocess, "CREATE_NO_WINDOW", 0)
                    )
                }
            else:
                options = {"start_new_session": True}

            try:
                process = subprocess.Popen(
                    command,
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.PIPE,
                    shell=False,
                    **options,
                )
            except (OSError, ValueError) as error:
                raise YtDlpError(f"yt-dlp tidak dapat memulakan muat turun: {error}") from error

            windows_job = _create_windows_job(process, self._logger) if os.name == "nt" else None
            stderr_buffer = bytearray()
            assert process.stderr is not None
            stderr_reader = threading.Thread(
                target=_drain_pipe,
                args=(process.stderr, stderr_buffer, self._max_stderr),
                name="kirin-ytdlp-download-stderr",
                daemon=True,
            )
            stderr_reader.start()
            deadline = time.monotonic() + timeout_seconds
            try:
                while process.poll() is None:
                    if cancel_event.is_set():
                        _terminate_process(process, self._logger, windows_job)
                        raise YtDlpError("Muat turun yt-dlp dibatalkan dan process telah dihentikan.")
                    try:
                        current_size = output_path.stat().st_size
                    except FileNotFoundError:
                        current_size = 0
                    except OSError:
                        current_size = 0
                    if current_size > max_bytes:
                        _terminate_process(process, self._logger, windows_job)
                        raise YtDlpOutputLimitError(
                            f"MP4 melebihi had muat turun {max_bytes} bait."
                        )
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        _terminate_process(process, self._logger, windows_job)
                        raise YtDlpTimeoutError("Muat turun terus melalui yt-dlp melebihi had masa.")
                    try:
                        process.wait(timeout=min(0.05, remaining))
                    except subprocess.TimeoutExpired:
                        continue

                stderr_reader.join(timeout=5.0)
                if stderr_reader.is_alive():
                    _terminate_process(process, self._logger, windows_job)
                    try:
                        process.stderr.close()
                    except OSError:
                        pass
                    stderr_reader.join(timeout=1.0)
                if cancel_event.is_set():
                    raise YtDlpError("Muat turun yt-dlp dibatalkan dan process telah dihentikan.")

                return_code = process.wait(timeout=5.0)
                stderr = stderr_buffer.decode("utf-8", errors="replace").strip()
                if return_code != 0:
                    detail = stderr[:420] or f"yt-dlp keluar dengan kod {return_code}."
                    if "larger than max-filesize" in detail.lower() or "maximum file size" in detail.lower():
                        raise YtDlpOutputLimitError(
                            f"MP4 melebihi had muat turun {max_bytes} bait."
                        )
                    raise YtDlpError("yt-dlp gagal memuat turun MP4: " + detail)

                try:
                    stat = output_path.stat()
                except OSError as error:
                    raise YtDlpError("yt-dlp tidak menghasilkan satu fail MP4.") from error
                if not output_path.is_file() or stat.st_size < 12:
                    raise YtDlpError("yt-dlp menghasilkan fail MP4 kosong atau tidak lengkap.")
                if stat.st_size > max_bytes:
                    raise YtDlpOutputLimitError(
                        f"MP4 melebihi had muat turun {max_bytes} bait."
                    )
                try:
                    data = output_path.read_bytes()
                except OSError as error:
                    raise YtDlpError("Fail MP4 hasil yt-dlp tidak dapat dibaca.") from error
                if len(data) < 12 or data[4:8] != b"ftyp":
                    raise YtDlpError("yt-dlp tidak menghasilkan kandungan MP4 yang sah.")
                return data
            finally:
                if process.poll() is None:
                    _terminate_process(process, self._logger, windows_job)
                try:
                    process.stderr.close()
                except OSError:
                    pass
                stderr_reader.join(timeout=1.0)
                _close_windows_job(windows_job)

    async def download_youtube_format(
        self,
        source: str,
        format_id: str,
        *,
        max_bytes: int,
        timeout_seconds: float = 180.0,
    ) -> bytes:
        """Download one prevalidated progressive MP4 format without invoking a shell."""
        source = _http_source(source)
        selected_format = str(format_id or "").strip()
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._+-]{0,63}", selected_format):
            raise ValueError("ID format MP4 yt-dlp tidak sah.")
        if isinstance(max_bytes, bool) or not isinstance(max_bytes, int) or max_bytes <= 0:
            raise ValueError("Had muat turun MP4 tidak sah.")
        try:
            timeout = float(timeout_seconds)
        except (TypeError, ValueError, OverflowError) as error:
            raise ValueError("Timeout muat turun yt-dlp tidak sah.") from error
        if not 1.0 <= timeout <= 600.0:
            raise ValueError("Timeout muat turun yt-dlp mesti antara 1 hingga 600 saat.")

        cancel_event = threading.Event()
        worker = asyncio.create_task(
            asyncio.to_thread(
                self._download_video_format_worker,
                source,
                selected_format,
                max_bytes,
                timeout,
                cancel_event,
            ),
            name="kirin-ytdlp-mp4-download",
        )
        try:
            return await asyncio.shield(worker)
        except asyncio.CancelledError:
            cancel_event.set()
            try:
                await asyncio.shield(worker)
            except Exception:
                pass
            raise

    async def fetch_video_info(self, source: str) -> dict[str, Any]:
        """Inspect one video URL without downloading media or accepting a playlist."""
        source = _http_source(source)
        metadata = await self._run_json((
            "--js-runtimes", "node", "--dump-single-json", "--skip-download",
            "--no-playlist", "--no-warnings", source,
        ))
        item: Mapping[str, Any] = metadata
        entries = metadata.get("entries")
        if isinstance(entries, list):
            item = next((entry for entry in entries if isinstance(entry, Mapping)), {})
        title = str(item.get("title") or "").strip()
        if not title:
            raise YtDlpError("Maklumat video tidak mengandungi tajuk.")
        page_url = item.get("webpage_url") or item.get("original_url") or source
        try:
            parsed_page = urlsplit(str(page_url))
            if parsed_page.scheme.lower() not in {"http", "https"} or not parsed_page.hostname:
                raise ValueError
            if parsed_page.username or parsed_page.password:
                raise ValueError
            _ = parsed_page.port
        except ValueError as error:
            raise YtDlpError("Pautan video yang dipulangkan yt-dlp tidak sah.") from error
        try:
            duration_value = float(item.get("duration") or 0)
            duration = duration_value if math.isfinite(duration_value) and duration_value > 0 else None
        except (TypeError, ValueError, OverflowError):
            duration = None
        try:
            views_value = int(item.get("view_count"))
            views = views_value if views_value >= 0 else None
        except (TypeError, ValueError, OverflowError):
            views = None
        thumbnail = item.get("thumbnail")
        if not isinstance(thumbnail, str) or len(thumbnail) > 2048:
            thumbnails = item.get("thumbnails")
            thumbnail = next(
                (
                    value.get("url") for value in reversed(thumbnails)
                    if isinstance(value, Mapping) and isinstance(value.get("url"), str)
                ),
                None,
            ) if isinstance(thumbnails, list) else None
        if isinstance(thumbnail, str):
            try:
                parsed_thumbnail = urlsplit(thumbnail)
                if parsed_thumbnail.scheme.lower() not in {"http", "https"} or not parsed_thumbnail.hostname:
                    thumbnail = None
                elif parsed_thumbnail.username or parsed_thumbnail.password:
                    thumbnail = None
            except ValueError:
                thumbnail = None
        extractor = str(item.get("extractor_key") or item.get("extractor") or "").strip()
        extractor = extractor.removesuffix("Tab").removesuffix("IE").replace("_", " ").strip()
        if not extractor:
            extractor = urlsplit(str(page_url)).hostname or "Video"
        if extractor.casefold() == "youtube":
            extractor = "YouTube"
        live_status = str(item.get("live_status") or "").lower()
        return {
            "title": title[:1000],
            "url": str(page_url)[:2048],
            "source": extractor[:100],
            "uploader": str(
                item.get("uploader") or item.get("channel") or item.get("creator")
                or item.get("artist") or "Tidak diketahui"
            )[:200],
            "duration": duration,
            "thumbnail": thumbnail,
            "views": views,
            "live": bool(item.get("is_live") or live_status == "is_live"),
            "description": str(item.get("description") or "")[:12_000],
        }

    async def fetch_audio_url(self, source: str) -> str:
        """Resolve a single best-audio media URL for the Pycord FFmpeg source."""
        source = _http_source(source)
        output = await self._run_text((
            "--js-runtimes", "node", "--format", "bestaudio/best",
            "--get-url", "--no-playlist", "--no-warnings", source.strip(),
        ))
        urls = [line.strip() for line in output.splitlines() if line.strip()]
        if len(urls) != 1:
            raise YtDlpError("yt-dlp tidak memulangkan satu URL audio yang sah.")
        try:
            parsed = urlsplit(urls[0])
            if parsed.scheme.lower() not in {"http", "https"} or not parsed.hostname:
                raise ValueError
            _ = parsed.port
        except ValueError as error:
            raise YtDlpError("URL audio yang dipulangkan yt-dlp tidak sah.") from error
        return urls[0]

    async def fetch_track(self, source: str, requester: object) -> dict[str, Any]:
        """Fetch a direct single-track URL and map it to the legacy music schema."""
        source = _http_source(source)
        metadata = await self._run_json((
            "--js-runtimes", "node", "--dump-single-json", "--no-playlist",
            "--no-warnings", source.strip(),
        ))
        track = single_track_from_metadata(metadata, requester)
        if track is None:
            raise YtDlpError("Metadata lagu tidak mengandungi URL yang boleh dimainkan.")
        return track

    async def search_candidates(
        self, query: str, requester: object, limit: int = 5
    ) -> list[dict[str, Any]]:
        """Search audio-only candidates using the same scoring as the Node runtime."""
        text = str(query or "").strip()
        if not text or len(text) > 512 or any(ord(character) < 32 for character in text):
            raise ValueError("Carian lagu mesti antara 1 hingga 512 aksara tanpa aksara kawalan.")
        if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 25:
            raise ValueError("Had carian mesti antara 1 hingga 25.")
        metadata = await self._run_json((
            "--js-runtimes", "node", "--dump-single-json", "--no-playlist",
            "--no-warnings", f"ytsearch15:{text}",
        ))
        tracks = search_candidates_from_metadata(metadata, text, requester, limit)
        if not tracks:
            raise YtDlpError(
                "Lagu music-only tidak dijumpai. Cuba nama artis + tajuk yang lebih tepat, atau gunakan link lagu terus."
            )
        return tracks

    async def fetch_playlist(self, source: str, requester: object) -> dict[str, Any]:
        """Fetch a finite playlist and retain the metadata used by the Node.js queue card."""
        if not is_playlist_url(source):
            raise ValueError("Pautan mesti berupa playlist YouTube atau YouTube Music yang sah.")
        parsed_source = urlsplit(source.strip())
        if parsed_source.username or parsed_source.password:
            raise ValueError("Pautan playlist tidak boleh mengandungi credential.")
        metadata = await self._run_json((
            "--js-runtimes", "node", "--dump-single-json", "--flat-playlist",
            "--yes-playlist", "--ignore-errors", "--no-warnings", source.strip(),
        ))
        tracks = playlist_tracks_from_metadata(metadata, requester)
        if not tracks:
            self._logger.info("Playlist YouTube tidak mengandungi trek yang boleh dimasukkan.")

        title = str(
            metadata.get("title") or metadata.get("playlist_title") or "YouTube Music Playlist"
        ).strip()[:256] or "YouTube Music Playlist"
        candidate_url = metadata.get("webpage_url") or source.strip()
        playlist_url = str(candidate_url) if is_playlist_url(candidate_url) else source.strip()

        thumbnail = metadata.get("thumbnail")
        if isinstance(thumbnail, str) and len(thumbnail) <= 2048:
            try:
                parsed_thumbnail = urlsplit(thumbnail)
                if (
                    parsed_thumbnail.scheme.lower() != "https"
                    or not parsed_thumbnail.hostname
                    or parsed_thumbnail.username
                    or parsed_thumbnail.password
                ):
                    thumbnail = None
            except ValueError:
                thumbnail = None
        else:
            thumbnail = None

        return {
            "title": title,
            "url": playlist_url,
            "thumbnail": thumbnail,
            "tracks": tracks,
            "count": len(tracks),
        }

    async def fetch_playlist_tracks(self, source: str, requester: object) -> list[dict[str, Any]]:
        """Compatibility wrapper returning queue-ready playlist tracks only."""
        playlist = await self.fetch_playlist(source, requester)
        return playlist["tracks"]
