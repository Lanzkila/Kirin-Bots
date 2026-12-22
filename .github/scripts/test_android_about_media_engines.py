import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
SCREEN_PATH = ROOT / "android/app/src/main/java/com/lanzkila/kirinbots/ui/BotManagerScreen.kt"


def read_screen():
    return SCREEN_PATH.read_text(encoding="utf-8")


def section_between(source, start_marker, end_marker):
    start = source.find(start_marker)
    if start < 0:
        raise AssertionError(f"Missing source marker: {start_marker}")
    end = source.find(end_marker, start + len(start_marker))
    if end < 0:
        raise AssertionError(f"Missing source marker after {start_marker}: {end_marker}")
    return source[start:end]


class AndroidAboutMediaEnginesTests(unittest.TestCase):
    def test_about_media_engines_page_contains_descriptions_only(self):
        source = read_screen()
        page = section_between(
            source,
            "@Composable\nprivate fun MediaEnginesPage(",
            "@Composable\nprivate fun ThemeSettingsPage(",
        )

        for engine_name in (
            '"yt-dlp"',
            '"yt-dlp Android runtime pack"',
            '"FFmpeg"',
            '"FFmpegKit"',
        ):
            with self.subTest(engine=engine_name):
                self.assertIn(engine_name, page)

        self.assertIn("MediaEngineDescription(", page)
        self.assertIn("Settings > Engine Updates", page)
        for version_source in (
            "readEngineRuntimeSnapshot",
            "EngineRuntimeSnapshot",
            "EngineInfoCard",
            "snapshot.",
            "Version ",
            "BuildConfig.",
        ):
            with self.subTest(version_source=version_source):
                self.assertNotIn(version_source, page)

    def test_engine_versions_and_status_remain_in_engine_updates(self):
        source = read_screen()
        updates = section_between(
            source,
            "private fun EngineUpdatesPage(",
            "private fun ",
        )

        self.assertIn("readEngineRuntimeSnapshot(context)", updates)
        self.assertIn('"yt-dlp audio resolver"', updates)
        self.assertIn('"yt-dlp Android runtime pack"', updates)
        self.assertIn('"FFmpegKit engine"', updates)
        self.assertIn('"FFmpegKit package"', updates)
        self.assertIn("EngineUpdateSnapshot", source)
        self.assertIn("EngineManagerSection.STATUS", source)
        self.assertIn("EngineManagerSection.UPDATES", source)


if __name__ == "__main__":
    unittest.main()
