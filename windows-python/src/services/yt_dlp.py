"""Bounded asynchronous yt-dlp playlist integration."""
from __future__ import annotations

import asyncio
import json
import logging
import os
import signal
import subprocess
import threading
import time
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from core.youtube_playlist import is_playlist_url, playlist_tracks_from_metadata


class YtDlpError(RuntimeError):
    """yt-dlp could not return valid metadata."""


class YtDlpTimeoutError(YtDlpError):
    """yt-dlp exceeded its configured execution time."""


class YtDlpOutputLimitError(YtDlpError):
    """yt-dlp exceeded the maximum metadata output size."""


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


def _terminate_process(process: subprocess.Popen[bytes], logger: logging.Logger) -> None:
    """Terminate yt-dlp and any child processes without invoking a shell."""
    if process.poll() is not None:
        return

    if os.name == "nt":
        try:
            subprocess.run(
                ["taskkill", "/PID", str(process.pid), "/T", "/F"],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                check=False,
                timeout=5.0,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        except (OSError, subprocess.TimeoutExpired):
            pass
    else:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except (OSError, ProcessLookupError):
            pass

    if process.poll() is None:
        try:
            process.kill()
        except OSError:
            pass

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
            # taskkill /T is used for process-tree cleanup on this platform.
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
                    _terminate_process(process, self._logger)
                    break
                if output_overflow.is_set():
                    _terminate_process(process, self._logger)
                    break
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    timed_out = True
                    _terminate_process(process, self._logger)
                    break
                try:
                    process.wait(timeout=min(0.05, remaining))
                except subprocess.TimeoutExpired:
                    continue

            for reader in (stdout_reader, stderr_reader):
                reader.join(timeout=5.0)

            if stdout_reader.is_alive() or stderr_reader.is_alive():
                _terminate_process(process, self._logger)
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
                _terminate_process(process, self._logger)
            for stream in (process.stdout, process.stderr):
                try:
                    stream.close()
                except OSError:
                    pass
            stdout_reader.join(timeout=1.0)
            stderr_reader.join(timeout=1.0)

    async def _run_json(self, args: Sequence[str]) -> Mapping[str, Any]:
        command = [*(self._command_prefix or (self._executable,)), *args]
        cancel_event = threading.Event()
        worker = asyncio.create_task(
            asyncio.to_thread(self._run_process, command, cancel_event),
            name="kirin-ytdlp-process",
        )
        try:
            stdout, stderr, return_code = await asyncio.shield(worker)
        except asyncio.CancelledError:
            cancel_event.set()
            try:
                await asyncio.shield(worker)
            except Exception:
                pass
            raise

        try:
            metadata = json.loads(stdout)
        except (UnicodeDecodeError, json.JSONDecodeError) as error:
            raise YtDlpError("yt-dlp memulangkan metadata JSON yang tidak sah.") from error
        if not isinstance(metadata, Mapping):
            raise YtDlpError("Format metadata playlist yt-dlp tidak sah.")
        return metadata

    async def fetch_playlist_tracks(self, source: str, requester: object) -> list[dict[str, Any]]:
        """Fetch a finite YouTube playlist, then normalize queue-ready tracks."""
        if not is_playlist_url(source):
            raise ValueError("Pautan mesti berupa playlist YouTube atau YouTube Music yang sah.")
        metadata = await self._run_json((
            "--js-runtimes", "node", "--dump-single-json", "--flat-playlist",
            "--yes-playlist", "--ignore-errors", "--no-warnings", source,
        ))
        tracks = playlist_tracks_from_metadata(metadata, requester)
        if not tracks:
            self._logger.info("Playlist YouTube tidak mengandungi trek yang boleh dimasukkan.")
        return tracks
