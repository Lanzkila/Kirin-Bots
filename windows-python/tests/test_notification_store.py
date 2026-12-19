from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from storage.notification_store import NotificationStore


class NotificationStoreTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.store = NotificationStore(Path(self.temp.name), default_timezone="Asia/Kuala_Lumpur")

    def test_defaults_and_quiet_configuration_are_persistent(self):
        self.assertFalse(self.store.quiet_config("guild")["enabled"])
        quiet = self.store.set_quiet_hours(
            "guild",
            enabled=True,
            start="23:00",
            end="07:00",
            time_zone="Asia/Tokyo",
        )
        self.assertEqual(quiet, {
            "enabled": True,
            "start": "23:00",
            "end": "07:00",
            "timezone": "Asia/Tokyo",
        })
        self.assertEqual(self.store.quiet_config("guild"), quiet)
        self.assertEqual(json.loads(self.store.path.read_text(encoding="utf-8"))["version"], 1)

    def test_rejects_equal_quiet_boundaries_and_invalid_timezone(self):
        with self.assertRaises(ValueError):
            self.store.set_quiet_hours("guild", enabled=True, start="20:00", end="20:00")
        with self.assertRaises(ValueError):
            self.store.set_quiet_hours(
                "guild", enabled=True, start="20:00", end="21:00", time_zone="Mars/Invalid"
            )

    def test_enqueue_saves_attachment_using_safe_local_filename(self):
        item = self.store.enqueue(
            "guild",
            "channel",
            "AniList",
            {"content": "Episode released"},
            [("../private?.txt", b"sample payload")],
            now=1000,
        )
        self.assertEqual(item["expiresAt"], 1000 + 48 * 60 * 60 * 1000)
        files = item["payload"]["files"]
        self.assertEqual(len(files), 1)
        self.assertNotIn("/", files[0]["name"])
        path = self.store.attachment_path(files[0]["path"])
        self.assertEqual(path.read_bytes(), b"sample payload")
        self.assertEqual(self.store.pending_items()[0]["id"], item["id"])
        self.assertEqual(self.store.stats("guild")["pending"], 1)

    def test_rejects_path_traversal_for_queue_attachment_lookup(self):
        with self.assertRaises(ValueError):
            self.store.attachment_path("../outside.txt")
        with self.assertRaises(ValueError):
            self.store.attachment_path("")

    def test_attempt_and_success_remove_queue_item_and_attachment(self):
        item = self.store.enqueue(
            "g", "c", "social", {"content": "hello"}, [("clip.bin", b"clip")], now=500
        )
        attachment = self.store.attachment_path(item["payload"]["files"][0]["path"])
        self.assertTrue(self.store.update_attempt(item["id"], "temporary failure", now=600))
        pending = self.store.pending_items()[0]
        self.assertEqual(pending["attempts"], 1)
        self.assertEqual(pending["lastError"], "temporary failure")
        self.assertTrue(self.store.complete(item["id"], message_id="sent-123", now=700))
        self.assertFalse(attachment.exists())
        self.assertEqual(self.store.stats("g")["pending"], 0)
        self.assertEqual(self.store.stats("g")["restored"], 1)
        self.assertFalse(self.store.complete(item["id"]))

    def test_expired_items_are_removed_and_logged(self):
        item = self.store.enqueue(
            "g", "c", "feed", {"content": "old"}, [("old.bin", b"old")], now=100
        )
        attachment = self.store.attachment_path(item["payload"]["files"][0]["path"])
        removed = self.store.cleanup_expired(now=item["expiresAt"] + 1)
        self.assertEqual(removed, 1)
        self.assertFalse(attachment.exists())
        self.assertEqual(self.store.stats("g")["expired"], 1)
        self.assertEqual(self.store.pending_items(), [])

    def test_startup_records_previous_heartbeat_and_expired_count(self):
        expired = self.store.enqueue("g", "c", "feed", {"content": "old"}, now=1)
        self.store.heartbeat(now=10_000)
        startup = self.store.mark_startup(now=20_000)
        self.assertEqual(startup, {"offlineMs": 10_000, "expired": 0})
        self.assertEqual(self.store.stats()["lastOfflineMs"], 10_000)
        self.assertEqual(self.store.stats()["lastStartupAt"], 20_000)
        self.assertEqual(self.store.pending_items()[0]["id"], expired["id"])

    def test_first_startup_has_no_offline_duration(self):
        self.assertEqual(
            self.store.mark_startup(now=12_345),
            {"offlineMs": None, "expired": 0},
        )

    def test_orphan_cleanup_only_removes_unreferenced_files(self):
        item = self.store.enqueue("g", "c", "feed", {"content": "keep"}, [("keep.bin", b"keep")])
        referenced = item["payload"]["files"][0]["path"]
        orphan = self.store.files_dir / f"{'b' * 32}-0-orphan.bin"
        orphan.write_bytes(b"orphan")
        active_temp = self.store.files_dir / f".{'c' * 32}-0-active.tmp"
        active_temp.write_bytes(b"being written")
        self.assertEqual(self.store.cleanup_orphan_attachments(), 1)
        self.assertTrue((self.store.files_dir / referenced).exists())
        self.assertFalse(orphan.exists())
        self.assertTrue(active_temp.exists())


if __name__ == "__main__":
    unittest.main()
