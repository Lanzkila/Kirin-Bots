from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from config import ConfigurationError, Settings, resolve_media_executable


class MediaExecutableResolutionTests(unittest.TestCase):
    def test_explicit_path_override_has_priority(self):
        self.assertEqual(
            resolve_media_executable("ffmpeg", r"D:\Custom\ffmpeg.exe", windows=True),
            r"D:\Custom\ffmpeg.exe",
        )
        self.assertEqual(
            resolve_media_executable("yt-dlp", "yt-dlp-custom", windows=True),
            "yt-dlp-custom",
        )

    def test_windows_auto_detects_flat_mpchc_directory(self):
        def is_file(path):
            return str(path) == r"D:\MPCHC\ffmpeg.exe"

        with patch("config.Path.is_file", autospec=True, side_effect=is_file):
            with patch("config.shutil.which", return_value=None) as which:
                resolved = resolve_media_executable("ffmpeg", windows=True)
        self.assertEqual(resolved, r"D:\MPCHC\ffmpeg.exe")
        which.assert_not_called()

    def test_windows_auto_detects_common_bin_subdirectories(self):
        expected = r"D:\MPCHC\bin\yt-dlp.exe"

        def is_file(path):
            return str(path) == expected

        with patch("config.Path.is_file", autospec=True, side_effect=is_file):
            resolved = resolve_media_executable("yt-dlp", windows=True)
        self.assertEqual(resolved, expected)

    def test_path_lookup_is_used_when_mpchc_binary_is_absent(self):
        with patch("config.Path.is_file", autospec=True, return_value=False):
            with patch("config.shutil.which", return_value=r"C:\Tools\ffmpeg.exe") as which:
                resolved = resolve_media_executable("ffmpeg", windows=True)
        self.assertEqual(resolved, r"C:\Tools\ffmpeg.exe")
        which.assert_called_once_with("ffmpeg")

    def test_command_name_is_kept_when_not_found(self):
        with patch("config.Path.is_file", autospec=True, return_value=False):
            with patch("config.shutil.which", return_value=None):
                self.assertEqual(
                    resolve_media_executable("yt-dlp", windows=True),
                    "yt-dlp",
                )

    def test_settings_loads_mpchc_defaults_and_env_overrides(self):
        with tempfile.TemporaryDirectory() as directory:
            env_file = Path(directory) / ".env"
            env_file.write_text("DISCORD_TOKEN=test-token\n", encoding="utf-8")
            def is_file(path):
                return str(path) in {
                    r"D:\MPCHC\ffmpeg.exe",
                    r"D:\MPCHC\yt-dlp.exe",
                }
            with patch("config.Path.is_file", autospec=True, side_effect=is_file):
                settings = Settings.from_environment(
                    environ={},
                    env_file=env_file,
                    windows=True,
                )
            self.assertEqual(settings.ffmpeg_path, r"D:\MPCHC\ffmpeg.exe")
            self.assertEqual(settings.yt_dlp_path, r"D:\MPCHC\yt-dlp.exe")

            custom = Settings.from_environment(
                environ={
                    "DISCORD_TOKEN": "test-token",
                    "FFMPEG_PATH": r"E:\Media\ffmpeg.exe",
                    "YTDLP_PATH": r"E:\Media\yt-dlp.exe",
                },
                env_file=env_file,
            )
            self.assertEqual(custom.ffmpeg_path, r"E:\Media\ffmpeg.exe")
            self.assertEqual(custom.yt_dlp_path, r"E:\Media\yt-dlp.exe")

    def test_twitch_credentials_are_loaded_and_redacted(self):
        settings = Settings.from_environment(
            environ={
                "DISCORD_TOKEN": "token",
                "TWITCH_CLIENT_ID": "client-id",
                "TWITCH_CLIENT_SECRET": "client-secret",
            },
        )
        self.assertEqual(settings.twitch_client_id, "client-id")
        self.assertEqual(settings.twitch_client_secret, "client-secret")
        self.assertNotIn("client-secret", repr(settings))

    def test_telegram_token_is_loaded_and_hidden_from_repr(self):
        settings = Settings.from_environment(environ={"DISCORD_TOKEN": "token", "TELEGRAM_BOT_TOKEN": "secret-token"})
        self.assertEqual(settings.telegram_bot_token, "secret-token")
        self.assertNotIn("secret-token", repr(settings))

    def test_invalid_timezone_is_rejected(self):
        with self.assertRaises(ConfigurationError):
            Settings.from_environment(
                environ={"DISCORD_TOKEN": "test-token", "BOT_TIMEZONE": "Not/A_Timezone"},
                require_token=True,
            )


if __name__ == "__main__":
    unittest.main()
