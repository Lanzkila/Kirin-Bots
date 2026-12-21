from __future__ import annotations

import asyncio
import logging
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock

from runtime.music_commands import _control_context, _settings_control, register_music_commands

class FakeEmbed:
    def __init__(self, **kwargs):
        self.kwargs = kwargs
        self.author = None
        self.thumbnail = None
        self.footer = None

    def set_author(self, **kwargs):
        self.author = kwargs

    def set_thumbnail(self, **kwargs):
        self.thumbnail = kwargs

    def set_footer(self, **kwargs):
        self.footer = kwargs




class FakeGroup:
    def __init__(self, name, callback):
        self.name = name
        self.callback = callback
        self.subcommands = {}

    def command(self, *, name, description):
        def decorate(callback):
            self.subcommands[name] = callback
            return callback
        return decorate


class FakeBot:
    def __init__(self):
        self.bridge_commands = []
        self.bridge_groups = []
        self.prefix_commands = {}

    def command(self, *, name):
        def decorate(callback):
            self.prefix_commands[name] = callback
            return callback
        return decorate

    def bridge_command(self, name=None, description=None):
        def decorate(callback):
            self.bridge_commands.append(SimpleNamespace(name=name or callback.__name__, callback=callback))
            return callback
        return decorate

    def bridge_group(self, *, name, description, invoke_without_command=False):
        def decorate(callback):
            group = FakeGroup(name, callback)
            callback.command = group.command
            self.bridge_groups.append(group)
            return callback
        return decorate


class FakeBridge:
    @staticmethod
    def bridge_option(_name, input_type=None, **_kwargs):
        return lambda callback: callback


class StubStore:
    def __init__(self, settings=None):
        self._settings = dict(settings or {})

    def settings(self, _guild_id):
        return dict(self._settings)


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
        self.cancel_request = AsyncMock(return_value={
            "current": False,
            "track": {"title": "Track A", "requestId": "request-1"},
        })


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

    def test_registers_node_compatible_playlist_dj_groups_and_short_aliases(self):
        names = {command.name for command in self.bot.bridge_commands}
        self.assertTrue({"j", "p", "u", "r", "k", "s", "q", "l", "n"}.issubset(names))
        groups = {group.name: group for group in self.bot.bridge_groups}
        self.assertIn("playlist", groups)
        self.assertIn("dj", groups)
        self.assertEqual(set(groups["playlist"].subcommands), {"list", "save", "load", "delete"})
        self.assertEqual(set(groups["dj"].subcommands), {"status", "mode", "role", "removerole", "idle"})

    def test_registers_node_prefix_only_music_aliases_without_slash_duplicates(self):
        self.assertEqual(
            set(self.bot.prefix_commands),
            {"ps", "hist", "fav", "favorite", "mstats", "b", "v", "pl", "eq", "playercolor", "color", "lyric", "lirik"},
        )
        bridge_names = {command.name for command in self.bot.bridge_commands}
        self.assertNotIn("hist", bridge_names)
        self.assertNotIn("fav", bridge_names)
        self.assertNotIn("ps", bridge_names)

    def test_short_p_alias_rejects_ambiguous_prefix_search(self):
        command = next(item for item in self.bot.bridge_commands if item.name == "p")
        context = SimpleNamespace(
            is_app=False,
            guild=SimpleNamespace(id="guild-1", voice_client=None),
            author=SimpleNamespace(
                id="user-1",
                voice=SimpleNamespace(channel=SimpleNamespace(id="voice-1")),
            ),
            channel=SimpleNamespace(id="text-1"),
            respond=AsyncMock(),
        )
        self.player.request = AsyncMock(return_value={
            "kind": "select",
            "tracks": [{"title": "Track A"}, {"title": "Track B"}],
        })

        asyncio.run(command.callback(context, "ambiguous song"))

        self.assertEqual(self.player.request.await_count, 1)
        context.respond.assert_awaited_once()
        self.assertIn("beberapa pilihan", context.respond.await_args.args[0].lower())
        self.assertNotIn("Pilih satu hasil carian", context.respond.await_args.args[0])

    def test_join_is_allowed_outside_the_configured_request_channel(self):
        bot = FakeBot()
        player = StubPlayer()
        presence = StubPresence()
        voice_channel = SimpleNamespace(id="voice-1", mention="#voice")
        guild = SimpleNamespace(id="guild-1", voice_client=None)
        member = SimpleNamespace(id="user-1", voice=SimpleNamespace(channel=voice_channel))
        channel = SimpleNamespace(id="general", mention="#general")
        ctx = SimpleNamespace(
            is_app=False,
            guild=guild,
            author=member,
            channel=channel,
            respond=AsyncMock(),
        )
        store = StubStore({"requestChannelId": "music-room"})
        register_music_commands(
            bot, FakeBridge, player, StubQueue(), store, presence,
            logging.getLogger("test.music.join-policy"),
        )
        command = next(item for item in bot.bridge_commands if item.name == "join")

        asyncio.run(command.callback(ctx))

        player.connect.assert_awaited_once_with(
            guild, voice_channel, text_channel_id="general"
        )
        presence.refresh.assert_awaited_once()
        ctx.respond.assert_awaited_once()
        self.assertIn("masuk", ctx.respond.await_args.args[0].lower())

    def test_join_defers_application_interaction_before_voice_connect(self):
        bot = FakeBot()
        player = StubPlayer()
        presence = StubPresence()
        voice_channel = SimpleNamespace(id="voice-1", mention="#voice")
        guild = SimpleNamespace(id="guild-1", voice_client=None)
        member = SimpleNamespace(id="user-1", voice=SimpleNamespace(channel=voice_channel))
        channel = SimpleNamespace(id="general", mention="#general")
        ctx = SimpleNamespace(
            is_app=True,
            guild=guild,
            author=member,
            channel=channel,
            defer=AsyncMock(),
            respond=AsyncMock(),
        )

        async def connect_after_acknowledgement(*_args, **_kwargs):
            self.assertEqual(
                ctx.defer.await_count,
                1,
                "Slash interaction must be deferred before the voice handshake starts.",
            )

        player.connect = AsyncMock(side_effect=connect_after_acknowledgement)
        register_music_commands(
            bot, FakeBridge, player, StubQueue(), StubStore(), presence,
            logging.getLogger("test.music.join-defer"),
        )
        command = next(item for item in bot.bridge_commands if item.name == "join")

        asyncio.run(command.callback(ctx))

        ctx.defer.assert_awaited_once_with(ephemeral=False)
        player.connect.assert_awaited_once_with(
            guild, voice_channel, text_channel_id="general"
        )
        ctx.respond.assert_awaited_once()
        self.assertIn("masuk", ctx.respond.await_args.args[0].lower())

    def test_play_can_move_existing_bot_connection_to_requester_voice_channel(self):
        command = next(item for item in self.bot.bridge_commands if item.name == "play")
        requester_channel = SimpleNamespace(id="voice-requester")
        existing_voice = SimpleNamespace(
            channel=SimpleNamespace(id="voice-old"),
            is_connected=lambda: True,
        )
        ctx = SimpleNamespace(
            is_app=False,
            guild=SimpleNamespace(id="guild-1", voice_client=existing_voice),
            author=SimpleNamespace(
                id="user-1",
                voice=SimpleNamespace(channel=requester_channel),
            ),
            channel=SimpleNamespace(id="music-room"),
            respond=AsyncMock(),
        )
        store = StubStore({"requestChannelId": "music-room"})
        bot = FakeBot()
        player = StubPlayer()
        presence = StubPresence()
        register_music_commands(
            bot, FakeBridge, player, StubQueue(), store, presence,
            logging.getLogger("test.music.voice-move"),
        )
        command = next(item for item in bot.bridge_commands if item.name == "play")

        asyncio.run(command.callback(ctx, "Track A"))

        player.request.assert_awaited_once_with(ctx, "Track A")
        ctx.respond.assert_awaited_once()

    def test_manage_channels_alone_does_not_bypass_dj_mode(self):
        guild = SimpleNamespace(
            id="guild-1",
            voice_client=SimpleNamespace(
                channel=SimpleNamespace(id="voice-1"),
                is_connected=lambda: True,
            ),
        )
        member = SimpleNamespace(
            id="user-1",
            voice=SimpleNamespace(channel=SimpleNamespace(id="voice-1")),
            roles=[],
            guild_permissions=SimpleNamespace(
                manage_guild=False,
                manage_channels=True,
                manage_messages=False,
            ),
        )
        context = SimpleNamespace(guild=guild, author=member)
        store = StubStore({"djMode": True, "djRoleId": "dj-role"})

        with self.assertRaises(PermissionError):
            asyncio.run(_control_context(context, store))

    def test_manage_messages_still_bypasses_dj_mode(self):
        guild = SimpleNamespace(
            id="guild-1",
            voice_client=SimpleNamespace(
                channel=SimpleNamespace(id="voice-1"),
                is_connected=lambda: True,
            ),
        )
        member = SimpleNamespace(
            id="user-1",
            voice=SimpleNamespace(channel=SimpleNamespace(id="voice-1")),
            roles=[],
            guild_permissions=SimpleNamespace(
                manage_guild=False,
                manage_channels=False,
                manage_messages=True,
            ),
        )
        context = SimpleNamespace(guild=guild, author=member)
        store = StubStore({"djMode": True, "djRoleId": "dj-role"})

        _guild, resolved_member, settings = asyncio.run(_control_context(context, store))
        self.assertIs(resolved_member, member)
        self.assertTrue(settings["djMode"])

    def test_manage_channels_alone_does_not_bypass_music_settings_dj_guard(self):
        context = SimpleNamespace(
            guild=SimpleNamespace(id="guild-1"),
            author=SimpleNamespace(
                id="user-1",
                roles=[],
                guild_permissions=SimpleNamespace(
                    manage_guild=False,
                    manage_channels=True,
                    manage_messages=False,
                ),
            ),
        )
        store = StubStore({"djMode": True, "djRoleId": "dj-role"})

        with self.assertRaises(PermissionError):
            asyncio.run(_settings_control(context, store))

    def test_manage_messages_can_still_change_music_settings_under_dj_mode(self):
        member = SimpleNamespace(
            id="user-1",
            roles=[],
            guild_permissions=SimpleNamespace(
                manage_guild=False,
                manage_channels=False,
                manage_messages=True,
            ),
        )
        context = SimpleNamespace(guild=SimpleNamespace(id="guild-1"), author=member)
        store = StubStore({"djMode": True, "djRoleId": "dj-role"})

        guild, resolved_member, settings = asyncio.run(_settings_control(context, store))
        self.assertEqual(guild.id, "guild-1")
        self.assertIs(resolved_member, member)
        self.assertTrue(settings["djMode"])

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

    def test_playlist_play_response_uses_node_compatible_queue_embed(self):
        bot = FakeBot()
        self.player.request = AsyncMock(return_value={
            "kind": "played",
            "track": {
                "url": "https://www.youtube.com/watch?v=video_A123",
                "title": "First Song",
                "author": "Artist",
                "duration": 180,
            },
            "playlist": {
                "title": "Kirin Favorites",
                "url": "https://www.youtube.com/playlist?list=PLabc123",
                "thumbnail": "https://i.ytimg.com/vi/video_A123/hqdefault.jpg",
                "count": 12,
            },
        })
        discord = SimpleNamespace(Embed=FakeEmbed, Role=str)
        register_music_commands(
            bot,
            FakeBridge,
            self.player,
            self.queue,
            StubStore(),
            self.presence,
            logging.getLogger("test.music.playlist-card"),
            discord_module=discord,
        )
        command = next(item for item in bot.bridge_commands if item.name == "play")
        voice_channel = SimpleNamespace(id="voice-1")
        ctx = SimpleNamespace(
            is_app=False,
            guild=SimpleNamespace(id="guild-1", voice_client=None),
            author=SimpleNamespace(
                id="user-1",
                voice=SimpleNamespace(channel=voice_channel),
            ),
            channel=SimpleNamespace(id="text-1"),
            respond=AsyncMock(),
        )

        asyncio.run(command.callback(ctx, "https://www.youtube.com/playlist?list=PLabc123"))

        self.player.request.assert_awaited_once()
        ctx.respond.assert_awaited_once()
        self.assertFalse(ctx.respond.await_args.args)
        embed = ctx.respond.await_args.kwargs["embed"]
        self.assertEqual(embed.author, {"name": "📃 Playlist Added to Queue"})
        self.assertEqual(embed.kwargs["title"], "Kirin Favorites")
        self.assertEqual(embed.kwargs["url"], "https://www.youtube.com/playlist?list=PLabc123")
        self.assertIn("12 lagu", embed.kwargs["description"])
        self.assertIn("[First Song](https://www.youtube.com/watch?v=video_A123)", embed.kwargs["description"])
        self.assertEqual(
            embed.thumbnail,
            {"url": "https://i.ytimg.com/vi/video_A123/hqdefault.jpg"},
        )
        self.assertEqual(embed.footer, {"text": "Semua lagu ditambah dalam susunan playlist asal."})
        self.assertNotIn("view", ctx.respond.await_args.kwargs)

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

    def test_play_request_receipt_has_cancel_and_delete_controls(self):
        class FakeButton:
            def __init__(self, **kwargs):
                self.__dict__.update(kwargs)
                self.callback = None

        class FakeView:
            def __init__(self, *, timeout=None):
                self.timeout = timeout
                self.children = []
                self.stopped = False

            def add_item(self, item):
                self.children.append(item)

            def stop(self):
                self.stopped = True

        fake_discord = SimpleNamespace(
            ui=SimpleNamespace(Button=FakeButton, View=FakeView),
            ButtonStyle=SimpleNamespace(secondary="secondary", danger="danger"),
        )
        bot = FakeBot()
        self.player.request = AsyncMock(return_value={
            "kind": "played",
            "track": {
                "title": "Track A",
                "requestId": "request-1",
                "requester": "user-1",
            },
            "playlist": None,
        })
        register_music_commands(
            bot,
            FakeBridge,
            self.player,
            self.queue,
            StubStore(),
            self.presence,
            logging.getLogger("test.music.request-controls"),
            discord_module=fake_discord,
        )
        command = next(item for item in bot.bridge_commands if item.name == "play")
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

        view = ctx.respond.await_args.kwargs["view"]
        self.assertEqual([item.label for item in view.children], ["Batal", "Padam"])
        self.assertEqual(view.timeout, 600)
        self.assertTrue(callable(view.children[0].callback))
        self.assertTrue(callable(view.children[1].callback))

    def test_request_cancel_button_is_limited_to_requester_or_message_moderator(self):
        class FakeButton:
            def __init__(self, **kwargs):
                self.__dict__.update(kwargs)
                self.callback = None

        class FakeView:
            def __init__(self, *, timeout=None):
                self.timeout = timeout
                self.children = []
                self.stopped = False

            def add_item(self, item):
                self.children.append(item)

            def stop(self):
                self.stopped = True

        fake_discord = SimpleNamespace(
            ui=SimpleNamespace(Button=FakeButton, View=FakeView),
            ButtonStyle=SimpleNamespace(secondary="secondary", danger="danger"),
        )
        bot = FakeBot()
        self.player.request = AsyncMock(return_value={
            "kind": "played",
            "track": {
                "title": "Track A",
                "requestId": "request-1",
                "requester": "user-1",
            },
            "playlist": None,
        })
        register_music_commands(
            bot,
            FakeBridge,
            self.player,
            self.queue,
            StubStore(),
            self.presence,
            logging.getLogger("test.music.request-cancel"),
            discord_module=fake_discord,
        )
        command = next(item for item in bot.bridge_commands if item.name == "play")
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
        view = ctx.respond.await_args.kwargs["view"]

        async def invoke_cancel():
            response = SimpleNamespace(
                defer=AsyncMock(),
                send_message=AsyncMock(),
            )
            interaction = SimpleNamespace(
                guild=ctx.guild,
                user=SimpleNamespace(
                    id="intruder",
                    guild_permissions=SimpleNamespace(manage_messages=False),
                ),
                response=response,
                message=SimpleNamespace(edit=AsyncMock()),
                followup=SimpleNamespace(send=AsyncMock()),
            )
            await view.children[0].callback(interaction)
            return interaction

        interaction = asyncio.run(invoke_cancel())

        self.player.cancel_request.assert_not_awaited()
        interaction.response.send_message.assert_awaited_once()
        self.assertIn("Hanya pembuat request", interaction.response.send_message.await_args.args[0])

        async def invoke_requester_cancel():
            response = SimpleNamespace(
                defer=AsyncMock(),
                send_message=AsyncMock(),
            )
            message = SimpleNamespace(edit=AsyncMock())
            authorized = SimpleNamespace(
                guild=ctx.guild,
                user=SimpleNamespace(
                    id="user-1",
                    guild_permissions=SimpleNamespace(manage_messages=False),
                ),
                response=response,
                message=message,
                followup=SimpleNamespace(send=AsyncMock()),
            )
            await view.children[0].callback(authorized)
            return authorized

        authorized = asyncio.run(invoke_requester_cancel())

        self.player.cancel_request.assert_awaited_once_with(ctx.guild, "request-1")
        authorized.response.defer.assert_awaited_once_with(ephemeral=True)
        authorized.message.edit.assert_awaited_once()
        self.assertIn("Request dibatalkan", authorized.message.edit.await_args.kwargs["content"])
        self.assertTrue(view.stopped)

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
