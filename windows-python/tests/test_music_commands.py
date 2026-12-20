from __future__ import annotations

import asyncio
import logging
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock

from runtime.music_commands import register_music_commands


class FakeBot:
    def __init__(self):
        self.bridge_commands = []

    def bridge_command(self, name=None, description=None):
        def decorate(callback):
            self.bridge_commands.append(SimpleNamespace(name=name or callback.__name__, callback=callback))
            return callback
        return decorate


class FakeBridge:
    @staticmethod
    def bridge_option(_name, input_type=None, **_kwargs):
        return lambda callback: callback


class StubStore:
    def settings(self, _guild_id):
        return {}


class StubPresence:
    def __init__(self):
        self.notify_chat_activity = AsyncMock()
        self.refresh = AsyncMock()


class StubPlayer:
    def __init__(self):
        self.request = AsyncMock(return_value={
            "kind": "played",
            "track": {"title": "Track A"},
            "playlist": None,
        })
        self.connect = AsyncMock()
        self.pause = AsyncMock(return_value=True)
        self.resume = AsyncMock(return_value=True)
        self.skip = AsyncMock(return_value=True)
        self.stop = AsyncMock(return_value=True)
        self.set_volume = AsyncMock(return_value=85)


class StubQueue:
    def __init__(self):
        self.autoplay_calls = []

    async def snapshot(self, _guild_id):
        return {
            "current": {"title": "Track A", "url": "https://example.test/a", "duration": 120},
            "queue": [],
            "volume": 70,
            "loop": False,
            "autoplay": False,
            "queueLimit": 100,
            "state": "playing",
        }

    async def set_loop(self, _guild_id, enabled):
        return enabled

    async def set_autoplay(self, guild_id, enabled):
        self.autoplay_calls.append((guild_id, enabled))
        return enabled

    async def shuffle(self, _guild_id):
        return 0

    async def clear_queue(self, _guild_id):
        return 0


class MusicCommandRegistrationTests(unittest.TestCase):
    def setUp(self):
        self.bot = FakeBot()
        self.player = StubPlayer()
        self.queue = StubQueue()
        self.presence = StubPresence()
        register_music_commands(
            self.bot,
            FakeBridge,
            self.player,
            self.queue,
            StubStore(),
            self.presence,
            logging.getLogger("test.music.commands"),
        )

    def test_registers_major_music_commands(self):
        names = {command.name for command in self.bot.bridge_commands}
        self.assertTrue({
            "join", "play", "queue", "nowplaying", "pause", "resume", "skip",
            "stop", "volume", "loop", "autoplay", "shuffle", "clear", "remove",
            "voteskip", "musicconfig", "djmode", "djrole", "djidle", "music247",
            "musicfilter", "equalizer", "karaoke", "skin", "musicresume",
            "back", "history", "favorites", "playlistlist", "playlistsave",
            "playlistload", "playlistdelete", "mystats", "musicstats", "lyrics",
        }.issubset(names))

    def test_play_uses_player_and_updates_presence(self):
        command = next(item for item in self.bot.bridge_commands if item.name == "play")
        ctx = SimpleNamespace(
            is_app=False,
            guild=SimpleNamespace(id="guild-1", voice_client=None),
            author=SimpleNamespace(
                id="user-1",
                voice=SimpleNamespace(channel=SimpleNamespace(id="voice-1")),
            ),
            channel=SimpleNamespace(id="text-1"),
            respond=AsyncMock(),
        )

        asyncio.run(command.callback(ctx, "Track A"))

        self.player.request.assert_awaited_once_with(ctx, "Track A")
        self.presence.notify_chat_activity.assert_awaited_once_with("music_request", "Track A")
        self.presence.refresh.assert_awaited_once()
        ctx.respond.assert_awaited_once()
        self.assertIn("Track A", ctx.respond.await_args.args[0])

    def test_autoplay_command_toggles_using_the_normal_control_guard(self):
        command = next(item for item in self.bot.bridge_commands if item.name == "autoplay")
        voice_channel = SimpleNamespace(id="voice-1")
        member = SimpleNamespace(
            id="user-1",
            voice=SimpleNamespace(channel=voice_channel),
            roles=[],
        )
        guild = SimpleNamespace(
            id="guild-1",
            voice_client=SimpleNamespace(
                channel=voice_channel,
                is_connected=lambda: True,
            ),
        )
        ctx = SimpleNamespace(
            is_app=False,
            guild=guild,
            author=member,
            channel=SimpleNamespace(id="text-1"),
            respond=AsyncMock(),
        )

        asyncio.run(command.callback(ctx))

        self.assertEqual(self.queue.autoplay_calls, [("guild-1", True)])
        ctx.respond.assert_awaited_once()
        self.assertIn("diaktifkan", ctx.respond.await_args.args[0])

    def test_request_rejects_users_outside_voice(self):
        command = next(item for item in self.bot.bridge_commands if item.name == "play")
        ctx = SimpleNamespace(
            is_app=False,
            guild=SimpleNamespace(id="guild-1", voice_client=None),
            author=SimpleNamespace(id="user-1", voice=None),
            channel=SimpleNamespace(id="text-1"),
            respond=AsyncMock(),
        )

        asyncio.run(command.callback(ctx, "Track A"))

        self.player.request.assert_not_awaited()
        ctx.respond.assert_awaited_once()
        self.assertIn("voice channel", ctx.respond.await_args.args[0].lower())


if __name__ == "__main__":
    unittest.main()
