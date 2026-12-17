import hashlib
import json
import sys
import tempfile
import types
import unittest
import zipfile
from pathlib import Path

# Keep this test runnable on CI without installing yt-dlp into the host Python.
if "yt_dlp" not in sys.modules:
    yt_dlp_stub = types.ModuleType("yt_dlp")
    yt_dlp_stub.YoutubeDL = object
    sys.modules["yt_dlp"] = yt_dlp_stub

import ytdlp_bridge


class YtDlpWheelOverlayTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory(prefix="kirin-ytdlp-wheel-")
        self.directory = Path(self.temp_dir.name)

    def tearDown(self):
        ytdlp_bridge.deactivate_external_wheel()
        self.temp_dir.cleanup()

    def make_wheel(self, version="4.5.6", extra_entries=None):
        filename = "yt_dlp-" + version + "-py3-none-any.whl"
        wheel = self.directory / filename
        entries = {
            "yt_dlp/__init__.py": (
                "from .version import __version__\n"
                "class YoutubeDL:\n"
                "    pass\n"
            ),
            "yt_dlp/version.py": "__version__ = " + repr(version) + "\n",
            "yt_dlp-" + version + ".dist-info/METADATA": (
                "Metadata-Version: 2.1\nName: yt-dlp\nVersion: " + version + "\n"
            ),
            "yt_dlp-" + version + ".dist-info/WHEEL": (
                "Wheel-Version: 1.0\nGenerator: test\nRoot-Is-Purelib: true\n"
                "Tag: py3-none-any\n"
            ),
        }
        if extra_entries:
            entries.update(extra_entries)
        with zipfile.ZipFile(wheel, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            for name, value in entries.items():
                archive.writestr(name, value)
        digest = hashlib.sha256(wheel.read_bytes()).hexdigest()
        return wheel, digest

    def test_activates_verified_wheel_and_reports_its_version(self):
        wheel, digest = self.make_wheel()

        result = json.loads(ytdlp_bridge.activate_wheel(str(wheel), "4.5.6", digest))

        self.assertEqual("4.5.6", result["version"])
        self.assertEqual("4.5.6", ytdlp_bridge.get_version())
        self.assertTrue(ytdlp_bridge.YoutubeDL is not object)

    def test_rejects_invalid_checksum_without_changing_package(self):
        before_package = sys.modules.get("yt_dlp")
        before_downloader = ytdlp_bridge.YoutubeDL
        wheel, _ = self.make_wheel("4.5.7")

        with self.assertRaisesRegex(ValueError, "SHA-256"):
            ytdlp_bridge.activate_wheel(str(wheel), "4.5.7", "0" * 64)

        self.assertIs(before_package, sys.modules.get("yt_dlp"))
        self.assertIs(before_downloader, ytdlp_bridge.YoutubeDL)

    def test_rejects_path_traversal_and_native_payloads(self):
        traversal, traversal_hash = self.make_wheel(
            "4.5.8", {"../outside.py": "unsafe = True\n"}
        )
        with self.assertRaisesRegex(ValueError, "unsafe path|path traversal"):
            ytdlp_bridge.activate_wheel(str(traversal), "4.5.8", traversal_hash)

        native, native_hash = self.make_wheel(
            "4.5.9", {"yt_dlp/native.so": "not a real shared library"}
        )
        with self.assertRaisesRegex(ValueError, "native"):
            ytdlp_bridge.activate_wheel(str(native), "4.5.9", native_hash)

    def test_rejects_package_metadata_mismatch(self):
        wheel, digest = self.make_wheel(
            "4.5.10",
            {
                "yt_dlp-4.5.10.dist-info/METADATA":
                    "Metadata-Version: 2.1\nName: another-package\nVersion: 4.5.10\n"
            },
        )
        with self.assertRaisesRegex(ValueError, "does not identify"):
            ytdlp_bridge.activate_wheel(str(wheel), "4.5.10", digest)


if __name__ == "__main__":
    unittest.main()
