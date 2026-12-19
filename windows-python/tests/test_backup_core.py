from __future__ import annotations

import io
import unittest
import zipfile

from backup import (
    BackupError,
    create_kirin_backup,
    create_store_registry,
    read_kirin_backup,
    validate_archive_path,
)
from backup.checksum import create_checksum_file, sha256
from backup.zip_archive import write_zip


def sample_stores():
    return [
        {
            "storeId": "bot",
            "schemaVersion": 1,
            "required": True,
            "data": {"prefix": "!", "locale": "en", "nested": {"enabled": True}},
        },
        {
            "storeId": "music",
            "schemaVersion": 2,
            "required": False,
            "data": {"volume": 65, "favorites": ["track-a", "track-b"]},
        },
    ]


class KirinBackupCoreTests(unittest.TestCase):
    def test_writes_and_reads_universal_full_archive(self):
        archive = create_kirin_backup({
            "sourcePlatform": "windows",
            "appVersion": "0.3.17",
            "createdAtUtc": "2026-12-16T09:30:00Z",
            "stores": sample_stores(),
            "readme": "KirinBots.KirinBackup test fixture",
        })
        restored = read_kirin_backup(archive, {"supportedStoreIds": ["bot", "music"]})
        self.assertEqual(restored["manifest"]["format"], "kirinbots.kirinbackup")
        self.assertEqual(restored["manifest"]["scope"]["type"], "full")
        self.assertEqual(len(restored["stores"]), 2)
        self.assertEqual(restored["stores"][0]["data"], sample_stores()[0]["data"])
        self.assertEqual(restored["metadata"]["readme"], "KirinBots.KirinBackup test fixture")

    def test_writes_and_reads_server_scope(self):
        archive = create_kirin_backup({
            "sourcePlatform": "android",
            "scope": {"type": "server", "guildId": "123456789012345678"},
            "stores": [{"storeId": "community", "schemaVersion": 1, "data": {"cases": []}}],
        })
        restored = read_kirin_backup(archive)
        self.assertEqual(restored["manifest"]["scope"]["guildId"], "123456789012345678")
        self.assertEqual(restored["stores"][0]["path"], "data/guilds/123456789012345678/community.json")

    def test_unknown_required_store_is_rejected_and_optional_store_is_reported(self):
        archive = create_kirin_backup({
            "sourcePlatform": "windows",
            "stores": [
                {"storeId": "bot", "schemaVersion": 1, "required": True, "data": {}},
                {"storeId": "music", "schemaVersion": 1, "required": False, "data": {}},
            ],
        })
        optional = read_kirin_backup(archive, {"supported_store_ids": ["bot"]})
        self.assertEqual(len(optional["skippedStores"]), 1)
        self.assertEqual(optional["skippedStores"][0]["storeId"], "music")
        with self.assertRaises(BackupError) as raised:
            read_kirin_backup(archive, {"supported_store_ids": []})
        self.assertEqual(raised.exception.code, "UNKNOWN_REQUIRED_STORE")

    def test_validates_platform_neutral_store_registry(self):
        registry = create_store_registry([{
            "storeId": "bot",
            "schemaVersion": 1,
            "scope": "mixed",
            "required": True,
            "portableFields": ["prefix", "locale"],
            "excludedFields": ["token"],
            "adapters": {"android": "BotDataStore", "windows": "bot-settings.json"},
        }])
        self.assertTrue(registry.has("bot"))
        self.assertEqual(registry.get("bot").schema_version, 1)
        with self.assertRaises(BackupError) as raised:
            create_store_registry([{
                "storeId": "bot",
                "schemaVersion": 1,
                "scope": "global",
                "portableFields": ["token"],
                "excludedFields": ["token"],
                "adapters": {"android": "x", "windows": "y"},
            }])
        self.assertEqual(raised.exception.code, "INVALID_REGISTRY")

    def test_rejects_traversal_and_non_normalized_paths(self):
        for candidate in (
            "../secret",
            "/absolute/file",
            "C:/secret",
            "data/stores/../x.json",
            "data\\secret.json",
            "data//double.json",
        ):
            with self.subTest(path=candidate), self.assertRaises(BackupError):
                validate_archive_path(candidate)
        with self.assertRaises(BackupError):
            validate_archive_path("data/stores/e\u0301.json")

    def test_rejects_checksum_tampering(self):
        archive = create_kirin_backup({
            "sourcePlatform": "android",
            "stores": [{"storeId": "bot", "schemaVersion": 1, "data": {"prefix": "!"}}],
        })
        with zipfile.ZipFile(io.BytesIO(archive), "r") as source:
            files = {name: source.read(name) for name in source.namelist()}
        files["data/stores/bot.json"] += b" "
        corrupted = write_zip(files)
        with self.assertRaises(BackupError) as raised:
            read_kirin_backup(corrupted)
        self.assertEqual(raised.exception.code, "CHECKSUM_MISMATCH")

    def test_rejects_unlisted_archive_entries(self):
        archive = create_kirin_backup({
            "sourcePlatform": "android",
            "stores": [{"storeId": "bot", "schemaVersion": 1, "data": {}}],
        })
        with zipfile.ZipFile(io.BytesIO(archive), "r") as source:
            files = {name: source.read(name) for name in source.namelist()}
        files["metadata/readme.txt"] = b"valid optional metadata"
        files["data/stores/other.json"] = b"{}"
        files["checksums.sha256"] = create_checksum_file(files)
        with self.assertRaises(BackupError) as raised:
            read_kirin_backup(write_zip(files))
        self.assertEqual(raised.exception.code, "UNDECLARED_ENTRY")

    def test_rejects_invalid_store_arguments_and_non_finite_values(self):
        with self.assertRaises(BackupError) as empty:
            create_kirin_backup({"sourcePlatform": "windows", "stores": []})
        self.assertEqual(empty.exception.code, "INVALID_ARGUMENT")
        with self.assertRaises(BackupError) as duplicate:
            create_kirin_backup({
                "sourcePlatform": "windows",
                "stores": [
                    {"storeId": "bot", "schemaVersion": 1, "data": {}},
                    {"storeId": "bot", "schemaVersion": 1, "data": {}},
                ],
            })
        self.assertEqual(duplicate.exception.code, "DUPLICATE_STORE")
        with self.assertRaises(BackupError) as nan:
            create_kirin_backup({
                "sourcePlatform": "windows",
                "stores": [{"storeId": "bot", "schemaVersion": 1, "data": {"value": float("nan")}}],
            })
        self.assertEqual(nan.exception.code, "INVALID_STORE_DATA")

    def test_rejects_encrypted_or_unsupported_zip_entries(self):
        output = io.BytesIO()
        with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_BZIP2) as archive:
            archive.writestr("manifest.json", "{}")
        from backup.zip_archive import read_zip
        with self.assertRaises(BackupError) as raised:
            read_zip(output.getvalue())
        self.assertEqual(raised.exception.code, "UNSUPPORTED_FEATURE")

    def test_reader_enforces_archive_size_limits(self):
        archive = create_kirin_backup({
            "sourcePlatform": "android",
            "stores": [{"storeId": "bot", "schemaVersion": 1, "data": {}}],
        })
        with self.assertRaises(BackupError) as raised:
            read_kirin_backup(archive, {"limits": {"maxArchiveBytes": 32}})
        self.assertEqual(raised.exception.code, "ZIP_LIMIT")


if __name__ == "__main__":
    unittest.main()
