from __future__ import annotations

import logging
import subprocess
import unittest
from unittest.mock import patch

from services.yt_dlp import _terminate_process


class FakeProcess:
    def __init__(self, pid: int = 4321) -> None:
        self.pid = pid
        self.alive = True
        self.kill_calls = 0
        self.wait_calls = 0

    def poll(self):
        return None if self.alive else 1

    def kill(self):
        self.kill_calls += 1
        self.alive = False

    def wait(self, timeout=None):
        self.wait_calls += 1
        self.alive = False
        return 1


class WindowsProcessTreeCleanupTests(unittest.TestCase):
    def test_uses_taskkill_tree_without_shell_when_job_object_is_unavailable(self):
        process = FakeProcess()

        def taskkill(*args, **kwargs):
            self.assertEqual(args[0], ["taskkill", "/PID", "4321", "/T", "/F"])
            self.assertFalse(kwargs["shell"])
            self.assertEqual(kwargs["timeout"], 5.0)
            self.assertIs(kwargs["stdin"], subprocess.DEVNULL)
            self.assertIs(kwargs["stdout"], subprocess.DEVNULL)
            self.assertIs(kwargs["stderr"], subprocess.DEVNULL)
            process.alive = False
            return subprocess.CompletedProcess(args[0], 0)

        with (
            patch("services.yt_dlp.os.name", "nt"),
            patch("services.yt_dlp.subprocess.run", side_effect=taskkill) as run,
        ):
            _terminate_process(process, logging.getLogger("test.ytdlp.windows"), None)

        run.assert_called_once()
        self.assertFalse(process.alive)
        self.assertEqual(process.kill_calls, 0)

    def test_falls_back_to_direct_kill_when_taskkill_is_missing(self):
        process = FakeProcess()
        with (
            patch("services.yt_dlp.os.name", "nt"),
            patch(
                "services.yt_dlp.subprocess.run",
                side_effect=FileNotFoundError("taskkill not found"),
            ) as run,
        ):
            _terminate_process(process, logging.getLogger("test.ytdlp.windows"), None)

        run.assert_called_once()
        self.assertEqual(process.kill_calls, 1)
        self.assertFalse(process.alive)

    def test_falls_back_to_direct_kill_when_taskkill_times_out(self):
        process = FakeProcess()
        with (
            patch("services.yt_dlp.os.name", "nt"),
            patch(
                "services.yt_dlp.subprocess.run",
                side_effect=subprocess.TimeoutExpired("taskkill", 5.0),
            ),
        ):
            _terminate_process(process, logging.getLogger("test.ytdlp.windows"), None)

        self.assertEqual(process.kill_calls, 1)
        self.assertFalse(process.alive)

    def test_uses_job_object_before_fallback(self):
        process = FakeProcess()

        class FakeKernel:
            def __init__(self):
                self.calls = []

            def TerminateJobObject(self, handle, exit_code):
                self.calls.append((handle, exit_code))
                process.alive = False
                return True

        kernel = FakeKernel()
        with (
            patch("services.yt_dlp.os.name", "nt"),
            patch("services.yt_dlp.subprocess.run") as run,
        ):
            _terminate_process(process, logging.getLogger("test.ytdlp.windows"), (kernel, "job"))

        self.assertEqual(kernel.calls, [("job", 1)])
        run.assert_not_called()
        self.assertEqual(process.kill_calls, 0)


if __name__ == "__main__":
    unittest.main()
