import unittest

from android_release import resolve_android_release


class ResolveAndroidReleaseTests(unittest.TestCase):
    def setUp(self):
        self.source_version = "0.3.18"
        self.source_version_code = 21
        self.legacy_releases = [
            {"tag_name": "v0.3.18", "prerelease": True, "draft": False},
            {"tag_name": "v0.3.17", "prerelease": True, "draft": False},
            {"tag_name": "v0.3.16", "prerelease": False, "draft": False},
            {"tag_name": "desktop-v0.1.8", "prerelease": True, "draft": False},
        ]

    def test_first_dev_release_uses_expected_tag_channel_and_version_code(self):
        result = resolve_android_release(
            self.source_version, self.source_version_code,
            self.legacy_releases, "Pre-release"
        )
        self.assertEqual("0.3.19-dev-1", result["version"])
        self.assertEqual("v0.3.19-dev-1", result["tag"])
        self.assertEqual("3001901", result["version_code"])
        self.assertEqual("true", result["prerelease"])

    def test_dev_sequence_increments_version_and_version_code(self):
        releases = self.legacy_releases + [
            {"tag_name": "v0.3.19-dev-1", "prerelease": True, "draft": False}
        ]
        result = resolve_android_release(
            self.source_version, self.source_version_code, releases, "Pre-release"
        )
        self.assertEqual("0.3.19-dev-2", result["version"])
        self.assertEqual("3001902", result["version_code"])
        self.assertEqual("true", result["prerelease"])

    def test_next_source_baseline_resolves_first_dev_build_with_higher_code(self):
        result = resolve_android_release(
            "0.3.19",
            22,
            self.legacy_releases,
            "Pre-release",
        )
        self.assertEqual("0.3.19-dev-1", result["version"])
        self.assertEqual("v0.3.19-dev-1", result["tag"])
        self.assertEqual("3001901", result["version_code"])
        self.assertEqual("true", result["prerelease"])

    def test_stable_finalizes_the_active_dev_line_after_dev_builds(self):
        releases = self.legacy_releases + [
            {"tag_name": "v0.3.19-dev-1", "prerelease": True, "draft": False},
            {"tag_name": "v0.3.19-dev-12", "prerelease": True, "draft": False},
        ]
        result = resolve_android_release(
            self.source_version, self.source_version_code, releases, "Stable"
        )
        self.assertEqual("0.3.19", result["version"])
        self.assertEqual("v0.3.19", result["tag"])
        self.assertEqual("3001913", result["version_code"])
        self.assertEqual("false", result["prerelease"])

    def test_thirteenth_dev_build_is_rejected(self):
        releases = self.legacy_releases + [
            {"tag_name": f"v0.3.19-dev-{number}", "prerelease": True, "draft": False}
            for number in range(1, 13)
        ]
        with self.assertRaisesRegex(ValueError, "dev-12"):
            resolve_android_release(
                self.source_version, self.source_version_code, releases, "Pre-release"
            )

    def test_next_dev_cycle_starts_after_a_stable_release(self):
        releases = self.legacy_releases + [
            {"tag_name": "v0.3.19-dev-1", "prerelease": True, "draft": False},
            {"tag_name": "v0.3.19", "prerelease": False, "draft": False},
        ]
        result = resolve_android_release(
            self.source_version, self.source_version_code, releases, "Pre-release"
        )
        self.assertEqual("0.3.20-dev-1", result["version"])
        self.assertEqual("3002001", result["version_code"])

    def test_draft_dev_releases_do_not_advance_the_sequence(self):
        releases = self.legacy_releases + [
            {"tag_name": "v0.3.19-dev-1", "prerelease": True, "draft": True}
        ]
        result = resolve_android_release(
            self.source_version, self.source_version_code, releases, "Pre-release"
        )
        self.assertEqual("0.3.19-dev-1", result["version"])

    def test_rejects_dev_numbers_above_the_release_limit(self):
        releases = self.legacy_releases + [
            {"tag_name": "v0.3.19-dev-13", "prerelease": True, "draft": False}
        ]
        with self.assertRaisesRegex(ValueError, "dev-1 through dev-12"):
            resolve_android_release(
                self.source_version, self.source_version_code, releases, "Pre-release"
            )

    def test_version_code_components_are_range_checked(self):
        with self.assertRaisesRegex(ValueError, "versionCode range"):
            resolve_android_release(
                "21.0.0", 22, self.legacy_releases, "Pre-release"
            )

    def test_invalid_channel_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "Unsupported Android release channel"):
            resolve_android_release(
                self.source_version, self.source_version_code,
                self.legacy_releases, "Nightly"
            )


if __name__ == "__main__":
    unittest.main()
