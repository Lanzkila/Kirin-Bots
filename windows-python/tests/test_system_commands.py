from __future__ import annotations

import logging
import unittest
from datetime import datetime, timezone
from types import SimpleNamespace

from runtime.system import (
    _health_label,
    _relative_timestamp,
    _status_embed,
    _uptime_text,
    register_system_commands,
)


class FakeEmbed:
    def __init__(self, **kwargs):
        self.__dict__.update(kwargs)
        self.fields = []

    def add_field(self, **kwargs):
        self.fields.append(kwargs)

    def set_thumbnail(self, **kwargs):
        self.thumbnail = kwargs

    def set_image(self, **kwargs):
        self.image = kwargs

    def set_footer(self, **kwargs):
        self.footer = kwargs


class FakeAllowedMentions:
    @staticmethod
    def none():
        return "no-mentions"


class FakeDiscord:
    __version__ = "2.8.1"
    Embed = FakeEmbed
    AllowedMentions = FakeAllowedMentions
    User = object


class FakeExtCommand:
    def __init__(self, callback, name):
        self.callback = callback
        self.name = name
        self.parent = None

    def copy(self):
        return FakeExtCommand(self.callback, self.name)


class FakeBridgeCommand:
    def __init__(self, callback, name):
        self.callback = callback
        self.name = name
        self.ext_variant = FakeExtCommand(callback, name)


class FakeGroup:
    def __init__(self, name, callback):
        self.name = name
        self.callback = callback
        self.subcommands = {}

    def command(self, *, name, description):
        def decorate(callback):
            command = FakeBridgeCommand(callback, name)
            self.subcommands[name] = command
            return command
        return decorate


class FakeBridge:
    @staticmethod
    def bridge_option(*_args, **_kwargs):
        return lambda callback: callback

    @staticmethod
    def map_to(name):
        def decorate(callback):
            callback.__kirin_map_to__ = name
            return callback
        return decorate


class FakeBot:
    def __init__(self):
        self.commands = {}
        self.prefix_commands = {}

    def bridge_group(self, *, name, description, invoke_without_command=False):
        def register(callback):
            group = FakeGroup(name, callback)
            self.commands[name] = group
            return group
        return register

    def add_command(self, command):
        self.prefix_commands[command.name] = command


class SystemCommandTests(unittest.TestCase):
    def test_uptime_format_is_bounded_and_readable(self):
        self.assertEqual(_uptime_text(90061), "1h 1j 1m")
        self.assertEqual(_uptime_text(-10), "0m")
        self.assertEqual(_uptime_text("bad"), "0m")

    def test_relative_timestamp_handles_missing_and_valid_dates(self):
        self.assertEqual(_relative_timestamp(None), "Tidak diketahui")
        self.assertIn(str(int(datetime(2026, 1, 1, tzinfo=timezone.utc).timestamp())), _relative_timestamp(
            datetime(2026, 1, 1, tzinfo=timezone.utc)
        ))

    def test_health_label_uses_cached_status_without_triggering_checks(self):
        self.assertEqual(_health_label({}, "yt-dlp"), "⏳ Belum diperiksa")
        self.assertIn("✅", _health_label({"yt-dlp": {"ok": True, "detail": "2026.12"}}, "yt-dlp"))
        self.assertIn("❌", _health_label({"ffmpeg": {"ok": False, "detail": "not found"}}, "ffmpeg"))

    def test_status_embed_contains_runtime_and_dependency_fields(self):
        bot = SimpleNamespace(
            _kirin_started_monotonic=10.0,
            latency=0.125,
            voice_clients=[object(), object()],
            _kirin_music_snapshot=lambda: {"state": "playing", "title": "Test Track"},
            _kirin_healthwatch=SimpleNamespace(state={
                "yt-dlp": {"ok": True, "detail": "2026.12"},
                "ffmpeg": {"ok": False, "detail": "not found"},
                "anilist": {"ok": None, "detail": "not checked"},
                "mal-news": {"ok": True, "detail": "RSS OK"},
            }),
        )
        embed = _status_embed(bot, FakeDiscord, now=70.0)
        self.assertEqual(embed.title, "🩺 Kirin Bot Status")
        fields = {field["name"]: field["value"] for field in embed.fields}
        self.assertEqual(fields["Discord Ping"], "125 ms")
        self.assertEqual(fields["Uptime"], "1m")
        self.assertIn("Test Track", fields["Music"])
        self.assertIn("2 sambungan voice", fields["Music"])
        self.assertIn("✅", fields["yt-dlp"])
        self.assertIn("❌", fields["FFmpeg"])
        self.assertIn("Pycord", fields)

    def test_system_commands_are_grouped_for_slash_and_keep_legacy_prefixes(self):
        bot = FakeBot()
        register_system_commands(bot, FakeBridge, logging.getLogger("test.system"), discord_module=FakeDiscord)

        self.assertEqual(set(bot.commands), {"system"})
        self.assertEqual(
            set(bot.commands["system"].subcommands),
            {"status", "userinfo", "serverinfo", "avatar"},
        )
        self.assertEqual(
            set(bot.prefix_commands),
            {"status", "userinfo", "serverinfo", "avatar"},
        )
        self.assertEqual(
            getattr(bot.commands["system"].callback, "__kirin_map_to__", None),
            "help",
        )


if __name__ == "__main__":
    unittest.main()
