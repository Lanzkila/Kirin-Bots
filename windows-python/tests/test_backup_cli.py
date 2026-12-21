from __future__ import annotations

import io
import json
import tempfile
import unittest
import zipfile
from pathlib import Path

from backup.cli import main
from backup import inspect_backup, read_kirin_backup


GUILD = "123456789012345678"
CHANNEL = "234567890123456789"


def make_legacy_zip() -> bytes:
    files = {
        "data/settings.json": json.dumps({
            GUILD: {"welcomeChannelId": CHANNEL, "customTheme": "dark"},
        }).encode("utf-8"),
        "data/advanced.json": json.dumps({
            "guilds": {GUILD: {"users": {"345678901234567890": {"xp": 25}}}},
        }).encode("utf-8"),
    }
    manifest = {
        "format": "kirin-discord-bot-full-data-backup",
        "version": 1,
        "createdAt": "2026-12-20T10:00:00Z",
        "dataFiles": len(files),
    }
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("BACKUP-MANIFEST.json", json.dumps(manifest))
        for name, payload in files.items():
            archive.writestr(name, payload)
    return output.getvalue()


class KirinBackupCliTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.data_dir = self.root / "data"
        self.data_dir.mkdir()
        (self.data_dir / "settings.json").write_text(
            json.dumps({GUILD: {"welcomeChannelId": CHANNEL, "customTheme": "dark"}}),
            encoding="utf-8",
        )
        (self.data_dir / "warnings.json").write_text("{}", encoding="utf-8")
        (self.data_dir / "features.json").write_text(
            json.dumps({"guilds": {}, "users": {}}),
            encoding="utf-8",
        )
        (self.data_dir / "advanced.json").write_text(
            json.dumps({"guilds": {}, "reminders": []}),
            encoding="utf-8",
        )
        (self.data_dir / "music.json").write_text(
            json.dumps({"guilds": {}, "users": {}}),
            encoding="utf-8",
        )
        self.output = io.StringIO()
        self.errors = io.StringIO()
        self.runtime_stopped = lambda _path: False

    def tearDown(self):
        self.temporary.cleanup()

    def run_cli(self, *args, runtime_checker=None):
        self.output.seek(0)
        self.output.truncate(0)
        self.errors.seek(0)
        self.errors.truncate(0)
        return main(
            list(args),
            data_dir=self.data_dir,
            app_version="0.1.0-test",
            stdout=self.output,
            stderr=self.errors,
            runtime_active_checker=runtime_checker or self.runtime_stopped,
        )

    def test_create_then_inspect_outputs_valid_portable_backup(self):
        target = self.root / "created.kbu"
        self.assertEqual(self.run_cli("create", str(target)), 0)
        created = json.loads(self.output.getvalue())
        self.assertEqual(created["name"], target.name)
        self.assertTrue(target.is_file())

        self.assertEqual(self.run_cli("inspect", str(target)), 0)
        inspected = json.loads(self.output.getvalue())
        self.assertEqual(inspected["format"], "kirinbots.kirinbackup")
        self.assertEqual(inspected["sourcePlatform"], "windows")
        self.assertTrue(inspected["stores"])
        self.assertEqual(inspected["path"], str(target.resolve()))

    def test_restore_requires_explicit_confirmation_and_creates_safety_snapshot(self):
        target = self.root / "restore.kbu"
        self.assertEqual(self.run_cli("create", str(target)), 0)

        (self.data_dir / "settings.json").write_text(
            json.dumps({GUILD: {"welcomeChannelId": "999999999999999999", "customTheme": "local"}}),
            encoding="utf-8",
        )
        self.assertEqual(self.run_cli("restore", str(target)), 2)
        current = json.loads((self.data_dir / "settings.json").read_text(encoding="utf-8"))
        self.assertEqual(current[GUILD]["welcomeChannelId"], "999999999999999999")

        self.assertEqual(self.run_cli("restore", str(target), "--yes"), 0)
        restored = json.loads((self.data_dir / "settings.json").read_text(encoding="utf-8"))
        self.assertEqual(restored[GUILD]["welcomeChannelId"], CHANNEL)
        self.assertEqual(restored[GUILD]["customTheme"], "local")
        result = json.loads(self.output.getvalue())
        self.assertTrue(Path(result["safetySnapshot"]).is_dir())
        self.assertEqual(result["backup"], str(target.resolve()))

    def test_legacy_import_converts_zip_to_new_kbu_without_overwriting(self):
        legacy = self.root / "legacy.zip"
        legacy.write_bytes(make_legacy_zip())
        target = self.root / "converted.kbu"
        self.assertEqual(self.run_cli("import", str(legacy), str(target)), 0)
        result = json.loads(self.output.getvalue())
        self.assertEqual(result["source"], str(legacy.resolve()))
        self.assertEqual(result["importedJsonFiles"], 2)
        self.assertEqual(result["ignoredFiles"], 0)
        restored = read_kirin_backup(target.read_bytes())
        self.assertEqual(restored["manifest"]["sourcePlatform"], "windows")

        self.assertEqual(self.run_cli("import", str(legacy), str(target)), 1)
        self.assertIn("sudah wujud", self.errors.getvalue())

    def test_operations_refuse_when_runtime_is_active(self):
        active = lambda _path: True
        target = self.root / "active.kbu"
        self.assertEqual(self.run_cli("create", str(target), runtime_checker=active), 1)
        self.assertFalse(target.exists())
        self.assertIn("Hentikan Python bot", self.errors.getvalue())

        archive = self.root / "existing.kbu"
        self.assertEqual(self.run_cli("create", str(archive)), 0)
        self.assertEqual(self.run_cli("restore", str(archive), "--yes", runtime_checker=active), 1)
        self.assertIn("Hentikan Python bot", self.errors.getvalue())

    def test_rejects_wrong_extensions_and_symbolic_link_inputs(self):
        wrong = self.root / "backup.txt"
        wrong.write_text("not backup", encoding="utf-8")
        self.assertEqual(self.run_cli("inspect", str(wrong)), 1)
        self.assertIn(".kbu", self.errors.getvalue())

        link = self.root / "linked.kbu"
        try:
            link.symlink_to(wrong)
        except (OSError, NotImplementedError):
            self.skipTest("Symlink creation is unavailable on this platform.")
        self.assertEqual(self.run_cli("inspect", str(link)), 1)
        self.assertIn("pautan simbolik", self.errors.getvalue())

    def test_legacy_import_requires_zip_and_kbu_destination(self):
        legacy = self.root / "legacy.zip"
        legacy.write_bytes(make_legacy_zip())
        wrong_destination = self.root / "converted.zip"
        self.assertEqual(self.run_cli("import", str(legacy), str(wrong_destination)), 1)
        self.assertIn(".kbu", self.errors.getvalue())


if __name__ == "__main__":
    unittest.main()
