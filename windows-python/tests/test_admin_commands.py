from __future__ import annotations

import asyncio
import io
import json
import logging
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

from runtime.feature_commands import (
    apply_config_payload,
    build_config_payload,
    parse_config_payload,
    register_admin_commands,
)
from storage.advanced_store import AdvancedStore
from storage.feature_store import FeatureStore
from storage.music_store import MusicStore
from storage.settings_warning_store import SettingsWarningStore


class FakeEmbed:
    def __init__(self, **kwargs):
        self.kwargs = kwargs
        self.fields = []
        self.footer = None

    def add_field(self, **kwargs):
        self.fields.append(kwargs)

    def set_footer(self, **kwargs):
        self.footer = kwargs


class FakeAllowedMentions:
    @staticmethod
    def none():
        return "no-mentions"


class FakeFile:
    def __init__(self, fp, filename=None):
        self.fp = fp
        self.filename = filename


class FakeAttachment:
    def __init__(self, filename="kirin-config.json", content=b"{}"):
        self.filename = filename
        self.size = len(content)
        self.content = content

    async def read(self):
        return self.content


class FakeDiscord:
    __version__ = "2.8.1"
    Embed = FakeEmbed
    File = FakeFile
    Attachment = FakeAttachment
    AllowedMentions = FakeAllowedMentions


class FakeGroup:
    def __init__(self, name, callback):
        self.name = name
        self.callback = callback
        self.subcommands = {}

    def command(self, *, name, description):
        def register(callback):
            self.subcommands[name] = callback
            return callback
        return register


class FakeBot:
    def __init__(self):
        self.groups = {}
        self.commands = {}
        self.voice_clients = []

    def bridge_group(self, *, name, description, invoke_without_command=False):
        def register(callback):
            group = FakeGroup(name, callback)
            self.groups[name] = group
            callback.command = group.command
            return callback
        return register

    def bridge_command(self, *, name, description):
        def register(callback):
            self.commands[name] = callback
            return callback
        return register


class FakeBridge:
    @staticmethod
    def bridge_option(*_args, **_kwargs):
        return lambda callback: callback


class FakeContext:
    def __init__(self, *, guild_id=123, author_id=7, manage_guild=True, is_app=True):
        self.guild = SimpleNamespace(id=guild_id) if guild_id is not None else None
        self.author = SimpleNamespace(
            id=author_id,
            guild_permissions=SimpleNamespace(manage_guild=manage_guild),
        )
        self.is_app = is_app
        self.responses = []
        self.deferred = False

    async def respond(self, content=None, **kwargs):
        self.responses.append((content, kwargs))
        return None

    async def defer(self, **_kwargs):
        self.deferred = True


class AdminCommandTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temp = tempfile.TemporaryDirectory()
        root = Path(self.temp.name)
        self.settings = SettingsWarningStore(root)
        self.music = MusicStore(root / "music.json")
        self.features = FeatureStore(root / "features.json")
        self.advanced = AdvancedStore(root / "advanced.json")
        self.queue = SimpleNamespace(stats=lambda: {"guilds": 2, "playing": 1, "queued": 3})
        self.health = SimpleNamespace(state={
            "yt-dlp": {"ok": True, "detail": "available"},
            "ffmpeg": {"ok": False, "detail": "missing"},
            "anilist": {"ok": None, "detail": "not checked"},
        })
        self.bot = FakeBot()
        self.allowed_owner = True

        async def owner_check(_user_id):
            return self.allowed_owner

        self.owner_check = owner_check
        register_admin_commands(
            self.bot,
            FakeBridge,
            settings_store=self.settings,
            music_store=self.music,
            feature_store=self.features,
            advanced_store=self.advanced,
            music_queue=self.queue,
            health_watch=self.health,
            owner_check=owner_check,
            logger=logging.getLogger("test.admin"),
            discord_module=FakeDiscord,
        )

    async def asyncTearDown(self):
        self.temp.cleanup()

    def test_registers_config_changelog_and_bot_console(self):
        self.assertIn("config", self.bot.groups)
        self.assertIn("export", self.bot.groups["config"].subcommands)
        self.assertIn("import", self.bot.groups["config"].subcommands)
        self.assertIn("changelog", self.bot.commands)
        self.assertEqual(
            set(self.bot.groups["bot"].subcommands),
            {"cleanup", "reload", "cache", "diagnostics"},
        )

    def test_config_export_matches_node_envelope_and_removes_secrets(self):
        payload = build_config_payload(
            123,
            core={"welcomeChannelId": "10", "apiToken": "do-not-export"},
            music={"djMode": True, "client_secret": "do-not-export"},
            features={"settings": {"suggestionChannelId": "20"}},
            advanced={
                "aiChannelId": "30",
                "tempCreatorId": None,
                "feeds": [{"type": "rss", "source": "https://example.com/rss"}],
                "anime": {"enabled": True},
                "malNews": None,
                "social": [],
                "users": {"private": "not-exported"},
                "token": "not-exported",
            },
            exported_at=datetime(2026, 12, 20, tzinfo=timezone.utc),
        )
        self.assertEqual(payload["format"], "kirin-bot-config")
        self.assertEqual(payload["version"], 1)
        self.assertEqual(payload["guildId"], "123")
        self.assertEqual(payload["core"], {"welcomeChannelId": "10"})
        self.assertEqual(payload["music"], {"djMode": True})
        self.assertEqual(set(payload["advanced"]), {
            "aiChannelId", "tempCreatorId", "feeds", "anime", "malNews", "social",
        })
        self.assertNotIn("token", payload["advanced"])
        self.assertNotIn("users", payload["advanced"])

    def test_config_parser_rejects_invalid_schema_duplicate_keys_and_nonstandard_json(self):
        invalid = [
            b'{"format":"wrong","version":1}',
            b'{"format":"kirin-bot-config","version":2}',
            b'{"format":"kirin-bot-config","version":1,"core":[]}',
            b'{"format":"kirin-bot-config","version":1,"core":{"x":1,"x":2}}',
            b'{"format":"kirin-bot-config","version":1,"music":{"x":NaN}}',
            b'{"format":"kirin-bot-config","version":1,"advanced":{"aiChannelId":"not-id"}}',
            b'{"format":"kirin-bot-config","version":1,"advanced":{"feeds":[1]}}',
        ]
        for value in invalid:
            with self.subTest(payload=value), self.assertRaises(ValueError):
                parse_config_payload(value)

    def test_import_updates_current_guild_and_preserves_unrelated_advanced_data(self):
        self.advanced.update_guild_fields(
            123, {"users": {"99": {"xp": 500}}, "existingSetting": "keep-me"},
        )
        self.settings.update_settings(999, {"welcomeChannelId": "other-guild"})
        self.music.update_settings(123, {"djMode": False})
        payload = parse_config_payload(json.dumps({
            "format": "kirin-bot-config",
            "version": 1,
            "guildId": "555",
            "core": {"welcomeChannelId": "10"},
            "music": {"djMode": True, "idleMinutes": 12},
            "features": {
                "settings": {"suggestionChannelId": "20"},
                "roleMenus": {"message-1": {"roles": ["30"]}},
            },
            "advanced": {
                "aiChannelId": "40",
                "feeds": [{"type": "rss", "source": "https://example.com/feed"}],
            },
        }).encode("utf-8"))
        apply_config_payload(
            123, payload,
            settings_store=self.settings,
            music_store=self.music,
            feature_store=self.features,
            advanced_store=self.advanced,
        )
        self.assertEqual(self.settings.get_settings(123)["welcomeChannelId"], "10")
        self.assertEqual(self.settings.get_settings(999)["welcomeChannelId"], "other-guild")
        self.assertTrue(self.music.settings(123)["djMode"])
        self.assertEqual(self.music.settings(123)["idleMinutes"], 12)
        self.assertEqual(self.features.settings(123)["suggestionChannelId"], "20")
        self.assertIn("message-1", self.features.guild(123)["roleMenus"])
        advanced = self.advanced.guild(123)
        self.assertEqual(advanced["aiChannelId"], "40")
        self.assertEqual(advanced["existingSetting"], "keep-me")
        self.assertEqual(advanced["users"]["99"]["xp"], 500)
        self.assertEqual(advanced["feeds"][0]["source"], "https://example.com/feed")

    async def test_config_export_uploads_versioned_guild_file(self):
        self.settings.update_settings(123, {"welcomeChannelId": "10", "apiToken": "secret"})
        context = FakeContext()
        await self.bot.groups["config"].subcommands["export"](context)
        content, kwargs = context.responses[-1]
        self.assertIn("diexport", content)
        self.assertTrue(kwargs["ephemeral"])
        exported = json.loads(kwargs["file"].fp.getvalue())
        self.assertEqual(exported["format"], "kirin-bot-config")
        self.assertEqual(exported["guildId"], "123")
        self.assertEqual(exported["core"], {"welcomeChannelId": "10"})

    async def test_config_import_rejects_wrong_extension_before_store_write(self):
        context = FakeContext()
        attachment = FakeAttachment("config.txt", b"{}")
        await self.bot.groups["config"].subcommands["import"](context, attachment)
        self.assertFalse(context.deferred)
        self.assertIn("JSON", context.responses[-1][0])
        self.assertEqual(self.settings.get_settings(123), {})

    async def test_config_import_reads_attachment_and_applies_data(self):
        context = FakeContext()
        body = {
            "format": "kirin-bot-config",
            "version": 1,
            "guildId": "456",
            "core": {"errorLogChannelId": "111"},
            "music": {"djMode": True},
            "features": {"settings": {"suggestionChannelId": "222"}},
            "advanced": {"aiChannelId": "333"},
        }
        attachment = FakeAttachment(content=json.dumps(body).encode("utf-8"))
        await self.bot.groups["config"].subcommands["import"](context, attachment)
        self.assertTrue(context.deferred)
        self.assertIn("berjaya diimport", context.responses[-1][0])
        self.assertEqual(self.settings.get_settings(123)["errorLogChannelId"], "111")
        self.assertTrue(self.music.settings(123)["djMode"])
        self.assertEqual(self.features.settings(123)["suggestionChannelId"], "222")
        self.assertEqual(self.advanced.guild(123)["aiChannelId"], "333")

    async def test_config_commands_require_manage_guild_and_guild_context(self):
        no_permission = FakeContext(manage_guild=False)
        await self.bot.groups["config"].subcommands["import"](no_permission, FakeAttachment())
        self.assertFalse(no_permission.deferred)
        self.assertIn("Manage Server", no_permission.responses[-1][0])

        no_guild = FakeContext(guild_id=None)
        await self.bot.groups["config"].subcommands["export"](no_guild)
        self.assertIn("server", no_guild.responses[-1][0])

    async def test_owner_console_denies_non_owner(self):
        self.allowed_owner = False
        context = FakeContext(author_id=999)
        await self.bot.groups["bot"].subcommands["cleanup"](context)
        self.assertIn("pemilik bot", context.responses[-1][0])

    async def test_owner_console_cleanup_reload_cache_and_diagnostics(self):
        context = FakeContext()
        await self.bot.groups["bot"].subcommands["cleanup"](context)
        self.assertIn("Cleanup selesai", context.responses[-1][0])

        context = FakeContext()
        await self.bot.groups["bot"].subcommands["reload"](context)
        self.assertIn("dimuat semula", context.responses[-1][0])

        context = FakeContext()
        await self.bot.groups["bot"].subcommands["cache"](context)
        fields = {field["name"]: field["value"] for field in context.responses[-1][1]["embed"].fields}
        self.assertEqual(fields["Music States"], "2")
        self.assertEqual(fields["Playing"], "1")
        self.assertEqual(fields["Queued"], "3")

        context = FakeContext()
        await self.bot.groups["bot"].subcommands["diagnostics"](context)
        fields = {field["name"]: field["value"] for field in context.responses[-1][1]["embed"].fields}
        self.assertIn("Python", fields)
        self.assertIn("Pycord", fields)


if __name__ == "__main__":
    unittest.main()
