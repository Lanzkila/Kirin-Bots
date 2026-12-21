from __future__ import annotations

import json
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

import backup.windows_adapter as windows_adapter

from backup import (
    BackupError,
    build_backup,
    collect_stores_from_snapshots,
    import_legacy_windows_backup,
    inspect_backup,
    read_kirin_backup,
    restore_backup,
    write_backup,
    write_imported_backup,
)


GUILD = "123456789012345678"
USER = "234567890123456789"
CHANNEL = "345678901234567890"
ROLE = "456789012345678901"


def sample_snapshot():
    return {
        "settings": {
            GUILD: {
                "welcomeChannelId": CHANNEL,
                "leaveChannelId": "567890123456789012",
                "apiToken": "must-not-be-exported",
                "customTheme": "dark",
            }
        },
        "warnings": {GUILD: {USER: [{"reason": "test", "moderatorId": ROLE, "at": 1234, "internal": "skip"}]}},
        "features": {
            "guilds": {
                GUILD: {
                    "settings": {
                        "suggestionChannelId": CHANNEL,
                        "ticketCategoryId": ROLE,
                        "automod": {"spam": True, "caps": False, "unknown": "skip"},
                    },
                    "suggestions": {"counter": 2, "items": {"1": {"id": "1", "text": "Idea", "up": [USER]}}},
                    "tickets": {"counter": 1, "channels": {"567890123456789012": {"channelId": "567890123456789012", "userId": USER}}},
                    "cases": {"counter": 1, "items": {"1": {"id": 1, "type": "warn", "reason": "test"}}},
                    "roleMenus": {"567890123456789012": {"roles": [ROLE], "createdAt": 100}},
                }
            },
            "users": {USER: {"watchlist": [{"id": 21, "title": "Anime", "url": "https://anilist.co/anime/21", "status": "CURRENT"}]}},
            "temporaryRoles": [{"guildId": GUILD, "userId": USER, "roleId": ROLE}],
            "pendingDeletes": [{"channelId": CHANNEL}],
        },
        "advanced": {
            "guilds": {
                GUILD: {
                    "users": {USER: {"xp": 450, "chatXp": 300, "voiceXp": 150, "lastChatAt": 900, "other": "local"}},
                    "stats": {"messages": 12, "voiceMinutes": 9},
                    "rewardRoles": [{"level": 5, "roleId": ROLE, "roleName": "Level Five"}],
                    "voiceSessions": {USER: {"startedAt": 1}},
                    "aiChannelId": CHANNEL,
                    "social": [{"type": "twitch", "source": "Kirin", "channelId": CHANNEL}],
                }
            },
            "reminders": [{"guildId": GUILD, "userId": USER, "channelId": CHANNEL, "text": "hello", "at": 12345}],
        },
        "music": {
            "guilds": {
                GUILD: {
                    "settings": {"volume": 75, "djMode": True, "ignoredRuntime": "skip"},
                    "history": [{"id": "yt1", "url": "https://youtube.com/watch?v=yt1", "title": "Song", "requesterId": USER}],
                    "playlists": {"users": {USER: {"mix": {"name": "Mix", "tracks": [{"url": "https://youtube.com/watch?v=yt1", "title": "Song"}]}}}},
                    "stats": {"tracks": {"yt1": 2}},
                    "session": {"current": "do-not-restore"},
                    "lastSession": {"old": True},
                }
            },
            "users": {USER: {"favorites": [{"url": "https://youtube.com/watch?v=yt1", "title": "Song"}]}},
        },
        "telegram": {"guilds": {GUILD: {"bridges": [{"id": "bridge-abcdefghijkl", "telegramChatId": "-123", "type": "group", "discordChannelId": CHANNEL, "title": "Bridge", "enabled": True}]}}},
        "notifications": {"guilds": {GUILD: {"quiet": {"enabled": True, "start": "22:00", "end": "07:00", "timezone": "Asia/Kuala_Lumpur"}}}},
        "presence": {"version": 1, "mode": "auto", "manual": {"type": "playing", "text": "Kirin"}, "auto": {"intervalSeconds": 60}},
    }


class WindowsBackupAdapterTests(unittest.TestCase):
    def test_collects_ten_allowlisted_store_groups_without_runtime_secrets(self):
        stores = collect_stores_from_snapshots(sample_snapshot())
        self.assertEqual([item["storeId"] for item in stores], [
            "bot", "community", "leveling", "music", "anime_watchlist",
            "server_integrations", "social_subscriptions", "telegram_bridges",
            "notification_preferences", "presence_preferences",
        ])
        data = {item["storeId"]: item["data"] for item in stores}
        self.assertEqual(data["bot"]["guilds"][GUILD]["settings"], {"welcomeChannelId": CHANNEL, "leaveChannelId": "567890123456789012"})
        self.assertNotIn("apiToken", data["bot"]["guilds"][GUILD]["settings"])
        self.assertNotIn("temporaryRoles", data["community"])
        self.assertEqual(data["leveling"]["guilds"][GUILD]["users"][USER]["xp"], 450)
        self.assertNotIn("voiceSessions", data["leveling"]["guilds"][GUILD])
        self.assertNotIn("session", data["music"]["guilds"][GUILD])
        self.assertEqual(data["telegram_bridges"]["guilds"][GUILD]["bridges"][0]["telegramChatId"], "-123")

    def test_builds_and_inspects_windows_backup(self):
        result = build_backup(collect_stores_from_snapshots(sample_snapshot()), app_version="0.1.12")
        info = inspect_backup(result["buffer"])
        self.assertEqual(info["format"], "kirinbots.kirinbackup")
        self.assertEqual(info["sourcePlatform"], "windows")
        self.assertEqual(len(info["stores"]), 10)
        self.assertEqual(result["files"], 10)
        self.assertGreater(result["bytes"], 0)

    def test_full_restore_preserves_local_runtime_state_and_safety_snapshot(self):
        snapshot = sample_snapshot()
        archive = build_backup(collect_stores_from_snapshots(snapshot))["buffer"]
        with tempfile.TemporaryDirectory() as temporary:
            data_dir = Path(temporary) / "data"
            data_dir.mkdir()
            (data_dir / "settings.json").write_text(json.dumps({
                GUILD: {"customTheme": "local", "welcomeChannelId": "111111111111111111"},
            }), encoding="utf-8")
            (data_dir / "warnings.json").write_text("{}", encoding="utf-8")
            (data_dir / "features.json").write_text(json.dumps({
                "guilds": {GUILD: {"temporaryRoles": [{"keep": True}], "pendingDeletes": [{"keep": True}]}},
                "users": {},
            }), encoding="utf-8")
            (data_dir / "advanced.json").write_text(json.dumps({
                "guilds": {GUILD: {"voiceSessions": {"active": True}, "users": {USER: {"other": "preserve"}}}},
                "reminders": [],
            }), encoding="utf-8")
            (data_dir / "music.json").write_text(json.dumps({
                "guilds": {GUILD: {"session": {"keep": True}, "lastSession": {"keep": True}}},
                "users": {},
            }), encoding="utf-8")

            restored = restore_backup(
                archive,
                data_dir,
                require_stopped=True,
                runtime_active_checker=lambda _path: False,
            )
            settings = json.loads((data_dir / "settings.json").read_text(encoding="utf-8"))
            features = json.loads((data_dir / "features.json").read_text(encoding="utf-8"))
            advanced = json.loads((data_dir / "advanced.json").read_text(encoding="utf-8"))
            music = json.loads((data_dir / "music.json").read_text(encoding="utf-8"))

            self.assertEqual(settings[GUILD]["customTheme"], "local")
            self.assertEqual(settings[GUILD]["welcomeChannelId"], CHANNEL)
            self.assertTrue(features["guilds"][GUILD]["temporaryRoles"][0]["keep"])
            self.assertTrue(features["guilds"][GUILD]["pendingDeletes"][0]["keep"])
            self.assertTrue(advanced["guilds"][GUILD]["voiceSessions"]["active"])
            self.assertEqual(advanced["guilds"][GUILD]["users"][USER]["other"], "preserve")
            self.assertTrue(music["guilds"][GUILD]["session"]["keep"])
            self.assertTrue(music["guilds"][GUILD]["lastSession"]["keep"])
            self.assertTrue(Path(restored["safetySnapshot"]).is_dir())
            self.assertIn("music.json", restored["files"])


    def test_restore_rolls_back_already_written_files_after_later_write_fails(self):
        archive = build_backup(collect_stores_from_snapshots(sample_snapshot()))["buffer"]
        with tempfile.TemporaryDirectory() as temporary:
            data_dir = Path(temporary) / "data"
            data_dir.mkdir()
            initial = {
                "settings.json": b'{"local":{"custom":"keep"}}\n',
                "warnings.json": b'{"old":{}}\n',
                "features.json": b'{"guilds":{},"users":{}}\n',
                "advanced.json": b'{"guilds":{},"reminders":[]}\n',
                "music.json": b'{"guilds":{},"users":{}}\n',
            }
            for filename, payload in initial.items():
                (data_dir / filename).write_bytes(payload)

            atomic_write = windows_adapter._atomic_write
            write_calls = [0]

            def fail_second_apply_write(target, payload):
                write_calls[0] += 1
                # Five existing files are snapshotted before restore applies its plan.
                if write_calls[0] == 7:
                    raise OSError("simulated disk write failure")
                return atomic_write(Path(target), payload)

            with patch("backup.windows_adapter._atomic_write", side_effect=fail_second_apply_write):
                with self.assertRaisesRegex(RuntimeError, "Restore gagal"):
                    restore_backup(
                        archive,
                        data_dir,
                        require_stopped=False,
                        runtime_active_checker=lambda _path: False,
                    )

            for filename, payload in initial.items():
                self.assertEqual((data_dir / filename).read_bytes(), payload)

    def test_restore_refuses_when_runtime_is_active(self):
        archive = build_backup(collect_stores_from_snapshots(sample_snapshot()))["buffer"]
        with tempfile.TemporaryDirectory() as temporary:
            with self.assertRaises(RuntimeError):
                restore_backup(archive, temporary, runtime_active_checker=lambda _path: True)

    def test_data_size_matches_node_safe_persistent_file_rules(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / "settings.json").write_bytes(b"a" * 10)
            (root / "notification-center.json").write_bytes(b"b" * 5)
            (root / "sub").mkdir()
            (root / "sub" / "music.json").write_bytes(b"c" * 7)
            (root / "cache.tmp").write_bytes(b"x" * 100)
            (root / ".kirin-runtime.lock").write_bytes(b"123\\n")
            (root / ".env").write_bytes(b"DISCORD_TOKEN=secret")
            (root / ".env.local").write_bytes(b"secret")
            (root / "credentials.json").write_bytes(b"secret")
            (root / "credential.txt").write_bytes(b"secret")
            (root / "secrets.json").write_bytes(b"secret")
            (root / "token.json").write_bytes(b"secret")
            (root / "passwords.txt").write_bytes(b"secret")
            (root / "normal.txt").write_bytes(b"1234")

            self.assertEqual(windows_adapter.data_size(root), 26)

    def test_data_size_returns_zero_for_missing_directory(self):
        with tempfile.TemporaryDirectory() as temporary:
            self.assertEqual(windows_adapter.data_size(Path(temporary) / "missing"), 0)

    def test_write_backup_requires_absolute_external_kbu_path(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            data_dir = root / "data"
            data_dir.mkdir()
            result = write_backup(
                root / "portable.kbu",
                data_dir,
                runtime_active_checker=lambda _path: False,
            )
            self.assertTrue((root / "portable.kbu").is_file())
            self.assertGreater(result["bytes"], 0)

    def test_imported_backup_does_not_overwrite_destination_created_during_write(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            data_dir = root / "data"
            data_dir.mkdir()
            target = root / "raced.kbu"
            original_link = windows_adapter.os.link

            def create_racing_destination(source, destination, *args, **kwargs):
                Path(destination).write_bytes(b"racer-owned")
                return original_link(source, destination, *args, **kwargs)

            with patch(
                "backup.windows_adapter.os.link",
                side_effect=create_racing_destination,
            ):
                with self.assertRaises(FileExistsError):
                    write_imported_backup(
                        target,
                        b"imported-backup",
                        data_dir,
                        runtime_active_checker=lambda _path: False,
                    )

            self.assertEqual(target.read_bytes(), b"racer-owned")
            self.assertEqual(list(root.glob(".raced.kbu.tmp-*")), [])

    def test_imports_legacy_windows_zip_into_portable_kbu(self):
        payload = {
            "guilds": {GUILD: {"xp": 10}}
        }
        data_files = {
            "data/settings.json": json.dumps({GUILD: {"welcomeChannelId": CHANNEL}}).encode("utf-8"),
            "data/advanced.json": json.dumps(payload).encode("utf-8"),
        }
        manifest = {
            "format": "kirin-discord-bot-full-data-backup",
            "version": 1,
            "createdAt": "2026-12-16T09:30:00Z",
            "dataFiles": len(data_files),
        }
        output = __import__("io").BytesIO()
        with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("BACKUP-MANIFEST.json", json.dumps(manifest).encode("utf-8"))
            for name, contents in data_files.items():
                archive.writestr(name, contents)

        converted = import_legacy_windows_backup(output.getvalue())
        self.assertEqual(converted["importedJsonFiles"], 2)
        self.assertEqual(converted["ignoredFiles"], 0)
        restored = read_kirin_backup(converted["buffer"])
        self.assertEqual(restored["manifest"]["sourcePlatform"], "windows")
        self.assertEqual(restored["manifest"]["createdAtUtc"], "2026-12-16T09:30:00.000Z")


if __name__ == "__main__":
    unittest.main()
