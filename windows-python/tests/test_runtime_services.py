from __future__ import annotations

import json
import errno

import asyncio
import multiprocessing
import os
import sys
import threading
import time
import tempfile
import textwrap
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from config import ConfigurationError, Settings
from runtime.presence import PresenceManager
from core.presence_policy import default_config
from runtime_lock import (
    LOCK_FILENAME,
    acquire_runtime_lock,
    is_runtime_active,
    pid_is_running,
    read_lock_pid,
)
from services.yt_dlp import (
    YtDlpClient,
    YtDlpError,
    YtDlpOutputLimitError,
    YtDlpTimeoutError,
)
from storage import JsonStore, MusicStore, StoreCorruptionError


def _increment(path: str, count: int) -> None:
    store = JsonStore(path, lambda: {"value": 0})
    for _ in range(count):
        store.update(lambda data: data.update(value=data["value"] + 1))


class RuntimeServicesTests(unittest.TestCase):
    def test_settings_env_precedence_validation_and_secret_redaction(self):
        with tempfile.TemporaryDirectory() as tmp:
            env_file = Path(tmp) / ".env"
            env_file.write_text(
                'DISCORD_TOKEN="file-token"\nLOG_LEVEL=debug\nBOT_OWNER_ID="123 456,789"\nGEMINI_API_KEY="private-ai-key"\n',
                encoding="utf-8",
            )
            settings = Settings.from_environment(
                {
                    "DISCORD_TOKEN": "process-token",
                    "BOT_OWNER_ID": "999;888",
                    "KIRIN_YOUTUBE_MAX_UPLOAD_BYTES": str(5 * 1024 * 1024),
                    "KIRIN_YOUTUBE_MAX_SOURCE_BYTES": str(128 * 1024 * 1024),
                },
                env_file=env_file,
            )
            self.assertEqual(settings.discord_token, "process-token")
            self.assertEqual(settings.log_level, "DEBUG")
            self.assertEqual(settings.bot_owner_id, "999;888")
            self.assertEqual(settings.youtube_max_upload_bytes, 5 * 1024 * 1024)
            self.assertEqual(settings.youtube_max_source_bytes, 128 * 1024 * 1024)
            file_owner_settings = Settings.from_environment(
                {"DISCORD_TOKEN": "process-token"}, env_file=env_file
            )
            self.assertEqual(file_owner_settings.bot_owner_id, "123 456,789")
            self.assertNotIn("process-token", repr(settings))
            self.assertEqual(settings.data_dir.name, "data")
            self.assertEqual(settings.data_dir, Path(__file__).resolve().parents[1] / "data")
            self.assertEqual(file_owner_settings.youtube_max_upload_bytes, 19_000_000)
            self.assertEqual(file_owner_settings.youtube_max_source_bytes, 256 * 1024 * 1024)

            no_token_env = Path(tmp) / "empty.env"
            no_token_env.write_text("", encoding="utf-8")
            with self.assertRaises(ConfigurationError):
                Settings.from_environment({}, env_file=no_token_env, require_token=True)
            with self.assertRaises(ConfigurationError):
                Settings.from_environment(
                    {"DISCORD_TOKEN": "x", "LOG_LEVEL": "VERBOSE"},
                    env_file=no_token_env,
                )
            with self.assertRaises(ConfigurationError):
                Settings.from_environment(
                    {"DISCORD_TOKEN": "x", "BOT_TIMEZONE": "Mars/NotAZone"},
                    env_file=no_token_env,
                )
            with self.assertRaises(ConfigurationError):
                Settings.from_environment(
                    {"DISCORD_TOKEN": "x", "KIRIN_YOUTUBE_MAX_UPLOAD_BYTES": "512"},
                    env_file=no_token_env,
                )

    def test_json_store_atomic_corruption_and_process_lock(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = str(Path(tmp) / "counter.json")
            store = JsonStore(path, lambda: {"value": 0})
            original = store.load()
            original["value"] = 99
            self.assertEqual(store.load()["value"], 0)

            context = multiprocessing.get_context("spawn")
            workers = [
                context.Process(target=_increment, args=(path, 8)) for _ in range(3)
            ]
            for worker in workers:
                worker.start()
            try:
                for worker in workers:
                    worker.join(15)
                for worker in workers:
                    self.assertFalse(worker.is_alive(), "JSON store worker mesti tamat dalam 15 saat.")
                    self.assertEqual(worker.exitcode, 0)
            finally:
                for worker in workers:
                    if worker.is_alive():
                        worker.terminate()
                        worker.join(5)
                    worker.close()

            self.assertEqual(store.load()["value"], 24)
            Path(path).write_text("{bad", encoding="utf-8")
            with self.assertRaises(StoreCorruptionError):
                store.load()

    def test_music_store_preserves_legacy_shape_and_data_behaviour(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = MusicStore(Path(tmp) / "music.json")
            self.assertEqual(store.settings("guild")["playerColorMode"], "rgb")
            store.write(
                {
                    "guilds": {"old": {"settings": {"playerColor": "#FF00AA"}}},
                    "users": {},
                }
            )
            self.assertEqual(store.settings("old")["playerColorMode"], "static")

            track = {
                "url": "https://video.test/1",
                "title": "Track",
                "author": "Artist",
            }
            saved = store.save_playlist("g", "u", "Road Trip", [track] * 103)
            self.assertEqual(len(saved["tracks"]), 100)
            self.assertEqual(
                store.get_playlist("g", "u", "ROAD TRIP")["tracks"][0]["title"],
                "Track",
            )
            self.assertTrue(store.delete_playlist("g", "u", "road trip"))
            self.assertTrue(store.toggle_favorite("u", track)["added"])
            self.assertFalse(store.toggle_favorite("u", track)["added"])

            for _ in range(52):
                store.add_history("g", track)
            self.assertEqual(len(store.history("g")), 50)

            store.record_requests("g", "u", [track, track])
            store.record_played("g", "u", track, 10.6)
            stats = store.user_stats("g", "u")
            self.assertEqual(
                (stats["requests"], stats["played"], stats["seconds"]),
                (2, 1, 11),
            )

            session = {"voiceChannelId": "voice", "current": track, "queue": []}
            store.save_session("g", session)
            self.assertEqual(store.sessions(), [("g", session)])
            store.clear_session("g")
            self.assertEqual(store.get_last_session("g"), session)

    def test_runtime_lock_rejects_second_instance_and_releases_idempotently(self):
        with tempfile.TemporaryDirectory() as tmp:
            release = acquire_runtime_lock(tmp)
            self.assertTrue(is_runtime_active(tmp))
            self.assertTrue((Path(tmp) / LOCK_FILENAME).exists())
            with self.assertRaises(RuntimeError):
                acquire_runtime_lock(tmp)
            release()
            release()
            self.assertFalse(is_runtime_active(tmp))

    def test_runtime_lock_reads_valid_pid_and_rejects_malformed_lock_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / LOCK_FILENAME
            for raw in ("", "not-a-pid", "0", "-12", "1.5", "999999999999999999999999"):
                path.write_text(raw, encoding="utf-8")
                self.assertIsNone(read_lock_pid(path), raw)
            path.write_text("12345", encoding="utf-8")
            self.assertEqual(read_lock_pid(path), 12345)

    def test_runtime_lock_stale_cleanup_and_active_pid_behavior(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / LOCK_FILENAME
            path.write_text("12345", encoding="utf-8")
            with patch("runtime_lock.pid_is_running", return_value=True):
                self.assertTrue(is_runtime_active(tmp))
            self.assertTrue(path.exists())

            with patch("runtime_lock.pid_is_running", return_value=False):
                self.assertFalse(is_runtime_active(tmp))
            self.assertFalse(path.exists())

    def test_runtime_lock_pid_probe_handles_process_and_permission_errors(self):
        self.assertFalse(pid_is_running(True))
        self.assertFalse(pid_is_running(0))
        self.assertFalse(pid_is_running(-1))
        self.assertFalse(pid_is_running(2**53))
        self.assertFalse(pid_is_running("123"))
        with patch("runtime_lock.os.kill", side_effect=ProcessLookupError):
            self.assertFalse(pid_is_running(123))
        with patch("runtime_lock.os.kill", side_effect=PermissionError):
            self.assertTrue(pid_is_running(123))
        with patch("runtime_lock.os.kill", side_effect=OSError(errno.EPERM, "denied")):
            self.assertTrue(pid_is_running(123))
        with patch("runtime_lock.os.kill", side_effect=OSError(errno.EINVAL, "invalid")):
            self.assertFalse(pid_is_running(123))

    def test_runtime_lock_replaces_stale_pid_but_release_never_removes_another_owner(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / LOCK_FILENAME
            path.write_text("987654321", encoding="utf-8")
            with patch("runtime_lock.pid_is_running", return_value=False):
                release = acquire_runtime_lock(tmp)
            self.assertEqual(read_lock_pid(path), os.getpid())

            other_pid = os.getpid() + 1
            path.write_text(str(other_pid), encoding="utf-8")
            release()
            self.assertEqual(read_lock_pid(path), other_pid)
            path.unlink()

    def test_runtime_lock_waits_for_newly_created_empty_node_lockfile(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / LOCK_FILENAME
            path.touch()

            def write_owner_pid():
                time.sleep(0.04)
                path.write_text(str(os.getpid()), encoding="utf-8")

            writer = threading.Thread(target=write_owner_pid)
            writer.start()
            try:
                with self.assertRaisesRegex(RuntimeError, "sudah berjalan"):
                    acquire_runtime_lock(tmp)
            finally:
                writer.join(timeout=2)

            self.assertFalse(writer.is_alive())
            self.assertEqual(read_lock_pid(path), os.getpid())
            path.unlink()

    def test_runtime_lock_concurrent_acquisition_has_exactly_one_owner(self):
        with tempfile.TemporaryDirectory() as tmp:
            barrier = threading.Barrier(2)

            def acquire():
                barrier.wait(timeout=5)
                try:
                    release = acquire_runtime_lock(tmp)
                    return ("owner", release)
                except RuntimeError as error:
                    return ("rejected", str(error))

            with ThreadPoolExecutor(max_workers=2) as executor:
                results = list(executor.map(lambda _index: acquire(), range(2)))

            owners = [value for kind, value in results if kind == "owner"]
            rejected = [value for kind, value in results if kind == "rejected"]
            self.assertEqual(len(owners), 1)
            self.assertEqual(len(rejected), 1)
            self.assertIn("sudah berjalan", rejected[0])
            owners[0]()
            self.assertFalse(is_runtime_active(tmp))

    def test_presence_manager_reset_restores_default_manual_and_idle_interval(self):
        async def scenario():
            with tempfile.TemporaryDirectory() as tmp:
                manager = PresenceManager(Path(tmp) / "presence.json")
                applied = []

                async def apply(activity):
                    applied.append(activity)

                await manager.start(apply)
                await manager.set_mode("auto")
                await manager.set_interval(90)
                await manager.notify_chat_activity("message")
                await manager.reset()
                self.assertEqual(manager.config, default_config())
                self.assertEqual(manager.current_activity()["text"], "/help")
                self.assertEqual(applied[-1]["text"], "/help")
                self.assertTrue(manager.running)
                await manager.stop()

        asyncio.run(scenario())

    def test_set_manual_switches_from_auto_and_clears_temporary_chat_activity(self):
        async def scenario():
            with tempfile.TemporaryDirectory() as tmp:
                manager = PresenceManager(Path(tmp) / "presence.json")
                applied = []

                async def apply(activity):
                    applied.append(activity)

                await manager.start(apply)
                await manager.set_mode("auto")
                await manager.notify_chat_activity("message", duration_ms=5_000)
                self.assertEqual(manager.current_activity()["source"], "chat")

                await manager.set_manual("watching", "Kirin Support")

                self.assertEqual(manager.config["mode"], "manual")
                self.assertEqual(manager.current_activity()["source"], "manual")
                self.assertEqual(manager.current_activity()["text"], "Kirin Support")
                self.assertEqual(applied[-1]["type"], "watching")
                self.assertFalse(await manager.notify_chat_activity("typing"))
                self.assertEqual(json.loads((Path(tmp) / "presence.json").read_text())["mode"], "manual")
                await manager.stop()

        asyncio.run(scenario())

    def test_presence_manager_chat_expiry_priority_manual_and_cleanup(self):
        async def scenario():
            with tempfile.TemporaryDirectory() as tmp:
                manager = PresenceManager(Path(tmp) / "presence.json")
                applied = []

                async def apply(activity):
                    applied.append(activity)

                await manager.start(apply, lambda: {"state": "idle"})
                await manager.set_mode("auto")
                await manager.notify_chat_activity("message", duration_ms=70)
                self.assertEqual(applied[-1]["text"], "Discord Chat")
                await asyncio.sleep(0.12)
                self.assertNotEqual(applied[-1]["text"], "Discord Chat")

                await manager.notify_chat_activity(
                    "music_request",
                    "https://music.youtube.com/playlist?list=PLabc",
                )
                self.assertEqual(applied[-1]["text"], "YouTube Playlist")
                await manager.set_manual("playing", "/help")
                await manager.set_mode("manual")
                self.assertEqual(applied[-1]["text"], "/help")
                await manager.stop()
                self.assertFalse(manager.running)

                async def fail(_activity):
                    raise RuntimeError("adapter unavailable")

                failed = PresenceManager(Path(tmp) / "failed.json")
                with self.assertRaises(RuntimeError):
                    await failed.start(fail)
                self.assertFalse(failed.running)

        asyncio.run(scenario())

    @unittest.skipIf(
        os.name == "nt",
        "Windows async child-process integration is isolated in the direct worker test until runner SIGINT behavior is resolved.",
    )
    def test_ytdlp_success_and_failure_guards(self):
        async def scenario():
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)

                def client(code: str, **options):
                    script = root / "fake.py"
                    script.write_text(textwrap.dedent(code), encoding="utf-8")
                    return YtDlpClient(
                        command_prefix=(sys.executable, str(script)), **options
                    )

                good = client(
                    'import json\nprint(json.dumps({"entries":[{"id":"video_001","title":"Track","artist":"Artist"}]}))'
                )
                rows = await good.fetch_playlist_tracks(
                    "https://music.youtube.com/playlist?list=PLabc",
                    "requester",
                )
                self.assertEqual(
                    (rows[0]["title"], rows[0]["requester"]),
                    ("Track", "requester"),
                )

                with self.assertRaises(ValueError):
                    await good.fetch_playlist_tracks(
                        "https://youtube.com/watch?v=single", "u"
                    )
                with self.assertRaises(YtDlpError):
                    await client(
                        'import sys\nprint("extract failed", file=sys.stderr)\nsys.exit(3)'
                    ).fetch_playlist_tracks(
                        "https://youtube.com/playlist?list=PLabc", "u"
                    )
                with self.assertRaises(YtDlpTimeoutError):
                    await client(
                        "import time\ntime.sleep(2)", timeout_seconds=0.1
                    ).fetch_playlist_tracks(
                        "https://youtube.com/playlist?list=PLabc", "u"
                    )
                with self.assertRaises(YtDlpOutputLimitError):
                    await client(
                        'print("x" * 4096)', max_stdout_bytes=128
                    ).fetch_playlist_tracks(
                        "https://youtube.com/playlist?list=PLabc", "u"
                    )

                cancelled_client = client("import time\ntime.sleep(30)")
                pending = asyncio.create_task(
                    cancelled_client.fetch_playlist_tracks(
                        "https://youtube.com/playlist?list=PLabc", "u"
                    )
                )
                await asyncio.sleep(0.15)
                pending.cancel()
                with self.assertRaises(asyncio.CancelledError):
                    await pending

        asyncio.run(scenario())

    def test_ytdlp_async_json_wrapper_without_child_process(self):
        async def immediate_to_thread(function, *args, **kwargs):
            return function(*args, **kwargs)

        async def scenario():
            client = YtDlpClient(command_prefix=(sys.executable,))
            with patch("asyncio.to_thread", side_effect=immediate_to_thread):
                with patch.object(client, "_run_process", return_value=(b'{"entries": []}', "", 0)):
                    result = await client._run_json(["--mock"])
                self.assertEqual(result, {"entries": []})

                with patch.object(client, "_run_process", return_value=(b"{invalid", "", 0)):
                    with self.assertRaises(YtDlpError):
                        await client._run_json(["--mock"])

        asyncio.run(scenario())

    @unittest.skipIf(
        os.name == "nt",
        "Windows console runner injects Ctrl-C during this asyncio cancellation test; native worker cancellation is tested separately.",
    )
    def test_ytdlp_async_wrapper_waits_for_worker_cleanup_on_cancellation(self):
        async def scenario():
            client = YtDlpClient(command_prefix=(sys.executable,))
            worker_finished = threading.Event()

            def blocking_worker(_function, _command, cancel_event):
                cancel_event.wait(3)
                worker_finished.set()
                return b'{"entries": []}', "", 0

            async def controlled_to_thread(function, *args, **kwargs):
                loop = asyncio.get_running_loop()
                return await loop.run_in_executor(
                    None, blocking_worker, function, *args
                )

            with patch("asyncio.to_thread", side_effect=controlled_to_thread):
                task = asyncio.create_task(client._run_json(["--mock"]))
                await asyncio.sleep(0.05)
                task.cancel()
                with self.assertRaises(asyncio.CancelledError):
                    await task
            self.assertTrue(worker_finished.wait(1))

        asyncio.run(scenario())

    @unittest.skipIf(
        os.name == "nt",
        "Hosted Windows runner interrupts the native Popen/reader-thread test with Ctrl-C; full process worker is exercised on Linux.",
    )
    def test_ytdlp_process_worker_native_guards(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)

            def command(code: str):
                script = root / "worker.py"
                script.write_text(textwrap.dedent(code), encoding="utf-8")
                return [sys.executable, str(script)]

            output, stderr, return_code = YtDlpClient()._run_process(
                command('import json\nprint(json.dumps({"entries": []}))'),
                threading.Event(),
            )
            self.assertEqual(json.loads(output), {"entries": []})
            self.assertEqual(stderr, "")
            self.assertEqual(return_code, 0)

            with self.assertRaises(YtDlpTimeoutError):
                YtDlpClient(timeout_seconds=0.1)._run_process(
                    command("import time\ntime.sleep(2)"), threading.Event()
                )

            with self.assertRaises(YtDlpOutputLimitError):
                YtDlpClient(max_stdout_bytes=128)._run_process(
                    command('print("x" * 4096)'), threading.Event()
                )

            cancel_event = threading.Event()
            failures = []

            def run_until_cancelled():
                try:
                    YtDlpClient(timeout_seconds=10)._run_process(
                        command("import time\ntime.sleep(30)"), cancel_event
                    )
                except Exception as error:
                    failures.append(error)

            worker = threading.Thread(target=run_until_cancelled, daemon=True)
            worker.start()
            time.sleep(0.15)
            cancel_event.set()
            worker.join(timeout=10)
            self.assertFalse(worker.is_alive(), "yt-dlp worker mesti berhenti selepas cancellation.")
            self.assertEqual(len(failures), 1)
            self.assertIsInstance(failures[0], YtDlpError)


if __name__ == "__main__":
    unittest.main()
