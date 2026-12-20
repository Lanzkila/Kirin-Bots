from __future__ import annotations

import asyncio
import ctypes
import json
import os
import sys
import tempfile
import textwrap
import time
import unittest
from pathlib import Path

from services.yt_dlp import (
    YtDlpClient,
    YtDlpOutputLimitError,
    YtDlpTimeoutError,
)


def _process_is_running(pid: int) -> bool:
    if os.name == "nt":
        from ctypes import wintypes

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
        kernel32.OpenProcess.restype = wintypes.HANDLE
        kernel32.WaitForSingleObject.argtypes = (wintypes.HANDLE, wintypes.DWORD)
        kernel32.WaitForSingleObject.restype = wintypes.DWORD
        kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)
        kernel32.CloseHandle.restype = wintypes.BOOL
        handle = kernel32.OpenProcess(0x00100000, False, pid)  # SYNCHRONIZE
        if not handle:
            return False
        try:
            return kernel32.WaitForSingleObject(handle, 0) == 0x00000102  # WAIT_TIMEOUT
        finally:
            kernel32.CloseHandle(handle)

    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True

    # Treat a reaped-to-init zombie as stopped: it cannot execute or own resources.
    stat_path = Path(f"/proc/{pid}/stat")
    try:
        state = stat_path.read_text(encoding="ascii").rsplit(")", 1)[1].strip().split()[0]
    except (OSError, IndexError):
        return True
    return state not in {"Z", "X"}


class YtDlpAsyncSubprocessTests(unittest.IsolatedAsyncioTestCase):
    async def _wait_for_pid_file(self, path: Path, task: asyncio.Task | None = None) -> int:
        deadline = asyncio.get_running_loop().time() + 5.0
        while asyncio.get_running_loop().time() < deadline:
            if path.is_file():
                try:
                    value = int(path.read_text(encoding="ascii").strip())
                    if value > 0:
                        return value
                except (OSError, UnicodeError, ValueError):
                    # File creation is visible before the child finishes writing its PID.
                    pass
            if task is not None and task.done():
                await task
                self.fail("yt-dlp worker selesai sebelum PID direkodkan.")
            await asyncio.sleep(0.02)
        self.fail(f"Proses tidak menulis PID file dalam masa 5 saat: {path}")

    async def _assert_processes_stopped(self, *pids: int) -> None:
        deadline = asyncio.get_running_loop().time() + 5.0
        while asyncio.get_running_loop().time() < deadline:
            if not any(_process_is_running(pid) for pid in pids):
                return
            await asyncio.sleep(0.05)
        still_running = [pid for pid in pids if _process_is_running(pid)]
        self.fail(f"Proses yt-dlp masih hidup selepas cleanup: {still_running}")

    async def test_async_client_runs_a_real_shell_free_python_child(self):
        metadata = {
            "title": "Async test video",
            "webpage_url": "https://www.youtube.com/watch?v=abc12345678",
            "extractor_key": "Youtube",
            "uploader": "Kirin",
            "duration": 123,
        }
        encoded = json.dumps(metadata)
        script = f"print({encoded!r})"
        client = YtDlpClient(
            command_prefix=(sys.executable, "-c", script),
            timeout_seconds=5,
        )

        result = await client.fetch_video_info("https://www.youtube.com/watch?v=abc12345678")

        self.assertEqual(result["title"], "Async test video")
        self.assertEqual(result["source"], "YouTube")
        self.assertEqual(result["duration"], 123)

    async def test_timeout_terminates_the_real_child_process(self):
        with tempfile.TemporaryDirectory() as directory:
            pid_file = Path(directory) / "timeout.pid"
            script = (
                "import os,time,pathlib; "
                f"pathlib.Path({str(pid_file)!r}).write_text(str(os.getpid()), encoding='ascii'); "
                "time.sleep(30)"
            )
            client = YtDlpClient(
                command_prefix=(sys.executable, "-c", script),
                timeout_seconds=0.25,
            )

            with self.assertRaises(YtDlpTimeoutError):
                await client.fetch_video_info("https://www.youtube.com/watch?v=abc12345678")

            pid = int(pid_file.read_text(encoding="ascii"))
            await self._assert_processes_stopped(pid)

    async def test_output_limit_terminates_a_chatty_real_child_process(self):
        script = "import sys,time; sys.stdout.write('x' * 65536); sys.stdout.flush(); time.sleep(30)"
        client = YtDlpClient(
            command_prefix=(sys.executable, "-c", script),
            timeout_seconds=5,
            max_stdout_bytes=256,
        )

        with self.assertRaises(YtDlpOutputLimitError):
            await client.fetch_video_info("https://www.youtube.com/watch?v=abc12345678")

    async def test_async_cancellation_waits_for_real_child_process_cleanup(self):
        with tempfile.TemporaryDirectory() as directory:
            pid_file = Path(directory) / "cancel.pid"
            script = (
                "import os,time,pathlib; "
                f"pathlib.Path({str(pid_file)!r}).write_text(str(os.getpid()), encoding='ascii'); "
                "time.sleep(30)"
            )
            client = YtDlpClient(
                command_prefix=(sys.executable, "-c", script),
                timeout_seconds=10,
            )
            task = asyncio.create_task(
                client.fetch_video_info("https://www.youtube.com/watch?v=abc12345678")
            )
            pid = await self._wait_for_pid_file(pid_file, task)

            task.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await task

            await self._assert_processes_stopped(pid)

    async def test_async_cancellation_terminates_the_real_child_process_tree(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            parent_pid_file = root / "parent.pid"
            child_pid_file = root / "child.pid"
            start_file = root / "start-child"
            child_script = "import time; time.sleep(60)"
            parent_script = textwrap.dedent(
                f"""
                import os
                import pathlib
                import subprocess
                import time

                pathlib.Path({str(parent_pid_file)!r}).write_text(str(os.getpid()), encoding="ascii")
                while not pathlib.Path({str(start_file)!r}).exists():
                    time.sleep(0.01)
                child = subprocess.Popen([{sys.executable!r}, "-c", {child_script!r}])
                pathlib.Path({str(child_pid_file)!r}).write_text(str(child.pid), encoding="ascii")
                time.sleep(60)
                """
            )
            client = YtDlpClient(
                command_prefix=(sys.executable, "-c", parent_script),
                timeout_seconds=15,
            )
            task = asyncio.create_task(
                client.fetch_video_info("https://www.youtube.com/watch?v=abc12345678")
            )
            parent_pid = await self._wait_for_pid_file(parent_pid_file, task)

            # Let the worker create/assign the Windows Job Object before the child is spawned.
            await asyncio.sleep(0.2)
            start_file.touch()
            child_pid = await self._wait_for_pid_file(child_pid_file, task)

            task.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await task

            await self._assert_processes_stopped(parent_pid, child_pid)


if __name__ == "__main__":
    unittest.main()
