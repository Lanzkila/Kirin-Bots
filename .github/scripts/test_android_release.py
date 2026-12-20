import unittest

from android_release import resolve_android_release


class ResolveAndroidReleaseTests(unittest.TestCase):
    def setUp(self):
        self.source_version = "0.3.19"
        self.source_version_code = 22
        self.legacy_releases = [
            {"tag_name": "v0.3.18", "prerelease": True, "draft": False},
            {"tag_name": "v0.3.17", "prerelease": True, "draft": False},
            {"tag_name": "v0.3.16", "prerelease": False, "draft": False},
            {"tag_name": "desktop-v0.1.8", "prerelease": True, "draft": False},
        ]

    def test_first_pre_release_uses_plain_version_and_source_version_code(self):
        result = resolve_android_release(
            self.source_version,
            self.source_version_code,
            self.legacy_releases,
            "Pre-release",
        )
        self.assertEqual("0.3.19", result["version"])
        self.assertEqual("v0.3.19", result["tag"])
        self.assertEqual("22", result["version_code"])
        self.assertEqual("true", result["prerelease"])

    def test_repeated_pre_release_reuses_plain_version_without_suffix(self):
        releases = self.legacy_releases + [
            {"tag_name": "v0.3.19", "prerelease": True, "draft": False}
        ]
        result = resolve_android_release(
            self.source_version,
            self.source_version_code,
            releases,
            "Pre-release",
        )
        self.assertEqual("0.3.19", result["version"])
        self.assertEqual("v0.3.19", result["tag"])
        self.assertEqual("22", result["version_code"])
        self.assertEqual("true", result["prerelease"])

    def test_stable_promotion_reuses_the_existing_pre_release_version(self):
        releases = self.legacy_releases + [
            {"tag_name": "v0.3.19", "prerelease": True, "draft": False}
        ]
        result = resolve_android_release(
            self.source_version,
            self.source_version_code,
            releases,
            "Stable",
        )
        self.assertEqual("0.3.19", result["version"])
        self.assertEqual("v0.3.19", result["tag"])
        self.assertEqual("22", result["version_code"])
        self.assertEqual("false", result["prerelease"])

    def test_next_patch_starts_after_stable_release(self):
        releases = self.legacy_releases + [
            {"tag_name": "v0.3.19", "prerelease": False, "draft": False}
        ]
        result = resolve_android_release(
            self.source_version,
            self.source_version_code,
            releases,
            "Pre-release",
        )
        self.assertEqual("0.3.20", result["version"])
        self.assertEqual("v0.3.20", result["tag"])
        self.assertEqual("35", result["version_code"])
        self.assertEqual("true", result["prerelease"])

    def test_legacy_dev_tags_keep_stable_version_code_monotonic(self):
        releases = self.legacy_releases + [
            {"tag_name": "v0.3.20-dev-1", "prerelease": True, "draft": False},
            {"tag_name": "v0.3.20-dev-12", "prerelease": True, "draft": False},
        ]
        result = resolve_android_release(
            "0.3.19",
            22,
            releases,
            "Stable",
        )
        self.assertEqual("0.3.20", result["version"])
        self.assertEqual("v0.3.20", result["tag"])
        self.assertEqual("48", result["version_code"])
        self.assertEqual("false", result["prerelease"])

    def test_rejects_legacy_dev_numbers_above_the_limit(self):
        releases = self.legacy_releases + [
            {"tag_name": "v0.3.20-dev-13", "prerelease": True, "draft": False}
        ]
        with self.assertRaisesRegex(ValueError, "dev-1 through dev-12"):
            resolve_android_release(
                self.source_version,
                self.source_version_code,
                releases,
                "Pre-release",
            )

    def test_draft_releases_do_not_advance_the_version(self):
        releases = self.legacy_releases + [
            {"tag_name": "v0.3.20", "prerelease": True, "draft": True}
        ]
        result = resolve_android_release(
            self.source_version,
            self.source_version_code,
            releases,
            "Pre-release",
        )
        self.assertEqual("0.3.19", result["version"])

    def test_next_pre_release_after_published_v0_3_22_uses_version_0_3_23(self):
        releases = [
            {"tag_name": "v0.3.22", "prerelease": True, "draft": False},
            {"tag_name": "v0.3.21", "prerelease": True, "draft": False},
            {"tag_name": "v0.3.16", "prerelease": False, "draft": False},
        ]
        result = resolve_android_release("0.3.23", 38, releases, "Pre-release")
        self.assertEqual("0.3.23", result["version"])
        self.assertEqual("38", result["version_code"])
        self.assertEqual("v0.3.23", result["tag"])
        self.assertEqual("android/release notes/0.3.23.md", result["release_notes_path"])
        self.assertEqual("true", result["prerelease"])

    def test_next_pre_release_after_stable_v0_3_23_uses_v0_3_24_and_reserved_code(self):
        releases = [
            {"tag_name": "v0.3.23", "prerelease": False, "draft": False},
        ]
        result = resolve_android_release("0.3.24", 51, releases, "Pre-release")
        self.assertEqual("0.3.24", result["version"])
        self.assertEqual("v0.3.24", result["tag"])
        self.assertEqual("51", result["version_code"])
        self.assertEqual("android/release notes/0.3.24.md", result["release_notes_path"])
        self.assertEqual("true", result["prerelease"])

    def test_version_code_limit_is_enforced(self):
        with self.assertRaisesRegex(ValueError, "versionCode"):
            resolve_android_release(
                "0.3.19",
                2_100_000_001,
                self.legacy_releases,
                "Stable",
            )

    def test_invalid_channel_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "Unsupported Android release channel"):
            resolve_android_release(
                self.source_version,
                self.source_version_code,
                self.legacy_releases,
                "Nightly",
            )


if __name__ == "__main__":
    unittest.main()
