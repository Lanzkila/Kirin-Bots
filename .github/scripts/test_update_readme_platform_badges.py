from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import update_readme_platform_badges as badges


class PlatformBadgeTests(unittest.TestCase):
    def test_semantic_version_order_handles_two_digit_patch(self):
        self.assertGreater(
            badges._version_key("0.3.10"),
            badges._version_key("0.3.9"),
        )

    def test_stable_note_sorts_after_prerelease(self):
        self.assertGreater(
            badges._version_key("1.2.0"),
            badges._version_key("1.2.0-dev.3"),
        )

    def test_latest_version_comes_from_top_level_release_notes(self):
        with tempfile.TemporaryDirectory() as temporary:
            folder = Path(temporary)
            (folder / "0.3.9.md").write_text("# Version 0.3.9\n", encoding="utf-8")
            (folder / "0.3.10.md").write_text("# Version 0.3.10\n", encoding="utf-8")
            nested = folder / "BotsApp"
            nested.mkdir()
            (nested / "9.9.9.md").write_text("# Legacy version\n", encoding="utf-8")
            self.assertEqual(badges.latest_notes_version(folder), "0.3.10")

    def test_python_uses_project_metadata_until_release_notes_exist(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            notes = root / "windows-python" / "release notes"
            metadata = root / "windows-python" / "pyproject.toml"
            metadata.parent.mkdir(parents=True)
            metadata.write_text(
                '[project]\nname = "kirin-bots-windows-python"\nversion = "0.1.7"\n',
                encoding="utf-8",
            )
            self.assertEqual(
                badges.latest_notes_version(notes),
                None,
            )
            self.assertEqual(
                badges.project_metadata_version(metadata),
                "0.1.7",
            )
            notes.mkdir()
            (notes / "0.1.8.md").write_text("# Kirin Bots Python 0.1.8\n", encoding="utf-8")
            self.assertEqual(badges.latest_notes_version(notes), "0.1.8")

    def test_rendered_block_contains_four_versioned_badges(self):
        versions = {
            "android": "0.3.26",
            "desktop": "0.1.13",
            "nodejs": "2.2.2",
            "python": "0.1.0",
        }
        rendered = badges.render_badges(versions)
        self.assertEqual(rendered.count("<img "), 4)
        for version in versions.values():
            self.assertIn(f"message={version}", rendered)
        self.assertIn('href="android/README.md"', rendered)
        self.assertIn('href="desktop/README.md"', rendered)
        self.assertIn('href="window-nodejs/README.md"', rendered)
        self.assertIn('href="windows-python/README.md"', rendered)

    def test_readme_update_preserves_content_outside_badge_markers(self):
        versions = {
            "android": "0.3.26",
            "desktop": "0.1.13",
            "nodejs": "2.2.2",
            "python": "0.1.0",
        }
        readme = (
            "BEFORE\n"
            + badges.START_MARKER
            + "\n  <p>old badges</p>\n"
            + badges.END_MARKER
            + "\nAFTER\n"
        )
        updated = badges.update_readme_text(readme, versions)
        self.assertTrue(updated.startswith("BEFORE\n"))
        self.assertTrue(updated.endswith("\nAFTER\n"))
        self.assertEqual(updated.count("PLATFORM_VERSION_BADGES_START"), 1)
        self.assertEqual(updated.count("<img "), 4)

    def test_missing_markers_fail_safely(self):
        with self.assertRaises(ValueError):
            badges.update_readme_text("# Missing markers\n", {})


if __name__ == "__main__":
    unittest.main()
