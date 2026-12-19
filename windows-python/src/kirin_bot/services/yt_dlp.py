"""Bounded asynchronous yt-dlp playlist integration."""
from __future__ import annotations

import asyncio
import json
import logging
import os
import signal
import subprocess
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from kirin_bot.core.youtube_playlist import is_playlist_url, playlist_tracks_from_metadata


class YtDlpError(RuntimeError):
    """yt-dlp could not return valid metadata."""


class YtDlpTimeoutError(YtDlpError):
    """yt-dlp exceeded its configured execution time."""


class YtDlpOutputLimitError(YtDlpError):
    """yt-dlp exceeded the maximum metadata output size."""


async def _read_stdout(reader: asyncio.StreamReader, limit: int) -> bytes:
    parts: list[bytes] = []
    size = 0
    while chunk := await reader.read(64 * 1024):
        size += len(chunk)
        if size > limit:
            raise YtDlpOutputLimitError(f"Data playlist melebihi had {limit} bait yang dibenarkan.")
        parts.append(chunk)
    return b"".join(parts)


async def _read_stderr(reader: asyncio.StreamReader, limit: int) -> str:
    captured = bytearray()
    while chunk := await reader.read(16 * 1024):
        remaining = limit - len(captured)
        if remaining > 0:
            captured.extend(chunk[:remaining])
    return captured.decode("utf-8", errors="replace").strip()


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
        self._executable = str(Path(executable).expanduser()) if isinstance(executable, os.PathLike) else str(executable)
        self._timeout = float(timeout_seconds)
        self._max_stdout = int(max_stdout_bytes)
        self._max_stderr = int(max_stderr_bytes)
        self._logger = logger or logging.getLogger(__name__)
        self._command_prefix = tuple(str(part) for part in command_prefix) if command_prefix else None

    async def _terminate(self, process: asyncio.subprocess.Process) -> None:
        if process.returncode is not None:
            return
        try:
            if os.name == "nt":
                killer = await asyncio.create_subprocess_exec(
                    "taskkill", "/PID", str(process.pid), "/T", "/F",
                    stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL,
                )
                await asyncio.wait_for(killer.wait(), 5.0)
                if killer.returncode == 0:
                    await asyncio.wait_for(process.wait(), 5.0)
                    return
            else:
                os.killpg(process.pid, signal.SIGKILL)
        except (OSError, ProcessLookupError, asyncio.TimeoutError):
            pass
        if process.returncode is None:
            try:
                process.kill()
            except ProcessLookupError:
                pass
        try:
            await asyncio.wait_for(process.wait(), 5.0)
        except asyncio.TimeoutError:
            self._logger.error("yt-dlp process PID %s tidak berhenti selepas arahan kill.", process.pid)

    async def _run_json(self, args: Sequence[str]) -> Mapping[str, Any]:
        command = [*(self._command_prefix or (self._executable,)), *args]
        options: dict[str, Any] = (
            {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP}
            if os.name == "nt" else {"start_new_session": True}
        )
        try:
            process = await asyncio.create_subprocess_exec(
                *command,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                **options,
            )
        except (OSError, ValueError) as error:
            raise YtDlpError(f"yt-dlp tidak dapat dijalankan: {error}") from error

        assert process.stdout is not None and process.stderr is not None
        stdout_task = asyncio.create_task(_read_stdout(process.stdout, self._max_stdout))
        stderr_task = asyncio.create_task(_read_stderr(process.stderr, self._max_stderr))
        wait_task = asyncio.create_task(process.wait())
        try:
            stdout, stderr, return_code = await asyncio.wait_for(
                asyncio.gather(stdout_task, stderr_task, wait_task), timeout=self._timeout
            )
        except asyncio.TimeoutError as error:
            await self._terminate(process)
            await asyncio.gather(stdout_task, stderr_task, wait_task, return_exceptions=True)
            raise YtDlpTimeoutError("Masa membaca playlist tamat. Cuba playlist lebih kecil atau cuba lagi.") from error
        except BaseException:
            await self._terminate(process)
            for task in (stdout_task, stderr_task, wait_task):
                if not task.done():
                    task.cancel()
            await asyncio.gather(stdout_task, stderr_task, wait_task, return_exceptions=True)
            raise

        if return_code != 0:
            raise YtDlpError(stderr or f"yt-dlp gagal dengan kod {return_code}.")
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
