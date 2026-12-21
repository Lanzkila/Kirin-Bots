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


class FakeDesignerView:
    def __init__(self, *, timeout=None):
        self.timeout = timeout
        self.children = []
        self.stopped = False

    def add_item(self, item):
        self.children.append(item)

    def stop(self):
        self.stopped = True


class FakeTextDisplay:
    def __init__(self, content):
        self.content = content


class FakeThumbnail:
    def __init__(self, url, *, description=None):
        self.url = url
        self.description = description


class FakeSection:
    def __init__(self, *items, accessory=None):
        self.items = list(items)
        self.accessory = accessory


class FakeActionRow:
    def __init__(self, *items):
        self.children = list(items)


class FakeContainer:
    def __init__(self, *, colour=None, color=None):
        self.colour = colour if colour is not None else color
        self.items = []

    def add_item(self, item):
        self.items.append(item)

    def add_text(self, content):
        item = FakeTextDisplay(content)
        self.items.append(item)
        return item

    def add_separator(self):
        item = FakeTextDisplay("---")
        self.items.append(item)
        return item


class FakeButton:
    def __init__(self, **kwargs):
        self.__dict__.update(kwargs)
        self.disabled = bool(kwargs.get("disabled", False))
        self.callback = None


class FakeSelect:
    def __init__(self, **kwargs):
        self.__dict__.update(kwargs)
        self.callback = None
        self.values = []


class FakeSelectOption:
    def __init__(self, **kwargs):
        self.__dict__.update(kwargs)


class FakeAllowedMentions:
    @staticmethod
    def none():
        return "no-mentions"


def fake_discord_module():
    return SimpleNamespace(
        Embed=FakeEmbed,
        SelectOption=FakeSelectOption,
        AllowedMentions=FakeAllowedMentions,
        ButtonStyle=SimpleNamespace(primary="primary", secondary="secondary", danger="danger"),
        ui=SimpleNamespace(
            DesignerView=FakeDesignerView,
            Container=FakeContainer,
            TextDisplay=FakeTextDisplay,
            Thumbnail=FakeThumbnail,
            Section=FakeSection,
            ActionRow=FakeActionRow,
            Button=FakeButton,
            Select=FakeSelect,
        ),
    )


def receipt_container(view):
    return view.children[0]


def receipt_text(view):
    container = receipt_container(view)
    parts = []
    for item in container.items:
        if isinstance(item, FakeTextDisplay):
            parts.append(item.content)
        elif isinstance(item, FakeSection):
            parts.extend(
                child.content for child in item.items
                if isinstance(child, FakeTextDisplay)
            )
    return "\n".join(parts)


def receipt_controls(view):
    for item in receipt_container(view).items:
        if isinstance(item, FakeActionRow):
            return item.children
    return []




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
            "track": {
                "title": "Track A",
                "url": "https://example.test/track-a",
                "requestId": "request-1",
                "requester": "12345678901234567",
            },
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
            discord_module=fake_discord_module(),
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
        self.assertIn("view", ctx.respond.await_args.kwargs, f"Unexpected play response: {ctx.respond.await_args!r}")
        view = ctx.respond.await_args.kwargs["view"]
        self.assertIsInstance(view, FakeDesignerView)
        self.assertIn("Track A", receipt_text(view))
        self.assertIn("Added to Queue", receipt_text(view))

    def test_playlist_play_response_uses_node_compatible_components_v2_receipt(self):
        bot = FakeBot()
        self.player.request = AsyncMock(return_value={
            "kind": "played",
            "track": {
                "url": "https://www.youtube.com/watch?v=video_A123",
                "title": "First Song",
                "author": "Artist",
                "duration": 180,
                "requester": "12345678901234567",
                "requestId": "first-request",
            },
            "playlist": {
                "title": "Kirin Favorites",
                "url": "https://www.youtube.com/playlist?list=PLabc123",
                "thumbnail": "https://i.ytimg.com/vi/video_A123/hqdefault.jpg",
                "count": 12,
            },
        })
        register_music_commands(
            bot,
            FakeBridge,
            self.player,
            self.queue,
            StubStore(),
            self.presence,
            logging.getLogger("test.music.playlist-card"),
            discord_module=fake_discord_module(),
        )
        command = next(item for item in bot.bridge_commands if item.name == "play")
        voice_channel = SimpleNamespace(id="voice-1")
        ctx = SimpleNamespace(
            is_app=False,
            guild=SimpleNamespace(id="guild-1", voice_client=None),
            author=SimpleNamespace(
                id="12345678901234567",
                voice=SimpleNamespace(channel=voice_channel),
            ),
            channel=SimpleNamespace(id="text-1"),
            respond=AsyncMock(),
        )

        asyncio.run(command.callback(ctx, "https://www.youtube.com/playlist?list=PLabc123"))

        self.player.request.assert_awaited_once()
        ctx.respond.assert_awaited_once()
        payload = ctx.respond.await_args.kwargs
        self.assertIn("view", payload, f"Unexpected playlist response: {ctx.respond.await_args!r}")
        self.assertNotIn("embed", payload)
        view = payload["view"]
        self.assertIsInstance(view, FakeDesignerView)
        self.assertIn("Playlist Added to Queue", receipt_text(view))
        self.assertIn("Kirin Favorites", receipt_text(view))
        self.assertIn("12 lagu dalam playlist", receipt_text(view))
        self.assertIn("First Song", receipt_text(view))
        section = next(
            item for item in receipt_container(view).items
            if isinstance(item, FakeSection)
        )
        self.assertEqual(
            section.accessory.url,
            "https://i.ytimg.com/vi/video_A123/hqdefault.jpg",
        )
        self.assertEqual(receipt_controls(view), [])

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
        bot = FakeBot()
        self.player.request = AsyncMock(return_value={
            "kind": "played",
            "track": {
                "title": "Track A",
                "url": "https://example.test/track-a",
                "author": "Artist",
                "duration": 180,
                "requestId": "request-1",
                "requester": "12345678901234567",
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
            discord_module=fake_discord_module(),
        )
        command = next(item for item in bot.bridge_commands if item.name == "play")
        ctx = SimpleNamespace(
            is_app=False,
            guild=SimpleNamespace(id="guild-1", voice_client=None),
            author=SimpleNamespace(
                id="12345678901234567",
                voice=SimpleNamespace(channel=SimpleNamespace(id="voice-1")),
            ),
            channel=SimpleNamespace(id="text-1"),
            respond=AsyncMock(),
        )

        asyncio.run(command.callback(ctx, "Track A"))

        view = ctx.respond.await_args.kwargs["view"]
        controls = receipt_controls(view)
        self.assertEqual([item.label for item in controls], ["Batal", "Padam"])
        self.assertEqual(view.timeout, 600)
        self.assertTrue(callable(controls[0].callback))
        self.assertTrue(callable(controls[1].callback))
        self.assertIn("Added to Queue", receipt_text(view))
        self.assertIn("QUEUE POSITION", receipt_text(view))

    def test_now_playing_receipt_uses_dedicated_v2_layout(self):
        bot = FakeBot()
        track = {
            "title": "Now Playing Track",
            "url": "https://example.test/playing",
            "thumbnail": "https://example.test/cover.jpg",
            "author": "Artist",
            "source": "YouTube",
            "duration": 210,
            "requestId": "playing-request",
            "requester": "12345678901234567",
        }
        self.player.request = AsyncMock(return_value={
            "kind": "played",
            "track": track,
            "playlist": None,
        })
        self.queue.snapshot = AsyncMock(return_value={
            "current": dict(track),
            "queue": [],
            "history": [],
            "volume": 70,
        })
        register_music_commands(
            bot,
            FakeBridge,
            self.player,
            self.queue,
            StubStore(),
            self.presence,
            logging.getLogger("test.music.now-playing-receipt"),
            discord_module=fake_discord_module(),
        )
        command = next(item for item in bot.bridge_commands if item.name == "play")
        ctx = SimpleNamespace(
            is_app=False,
            guild=SimpleNamespace(id="guild-1", voice_client=None),
            author=SimpleNamespace(
                id="12345678901234567",
                voice=SimpleNamespace(channel=SimpleNamespace(id="voice-1")),
            ),
            channel=SimpleNamespace(id="text-1"),
            respond=AsyncMock(),
        )

        asyncio.run(command.callback(ctx, "Now Playing Track"))

        view = ctx.respond.await_args.kwargs["view"]
        rendered = receipt_text(view)
        self.assertIn("NOW PLAYING • 🟢 PLAYING", rendered)
        self.assertIn("Now Playing Track", rendered)
        self.assertIn("Buka lagu asal", rendered)
        self.assertIn("REQUESTED BY", rendered)
        self.assertIn("KIRIN MUSIC PLAYER", rendered)
        section = next(
            item for item in receipt_container(view).items
            if isinstance(item, FakeSection)
        )
        self.assertEqual(section.accessory.url, "https://example.test/cover.jpg")
        self.assertEqual([item.label for item in receipt_controls(view)], ["Batal", "Padam"])

    def test_search_selection_is_components_v2_and_replaces_receipt_message(self):
        bot = FakeBot()
        tracks = [{
            "title": "Search Result",
            "url": "https://example.test/search-result",
            "author": "Artist",
            "duration": 150,
        }]
        self.player.request = AsyncMock(return_value={"kind": "select", "tracks": tracks})
        selected_track = {
            **tracks[0],
            "requestId": "search-request",
            "requester": "12345678901234567",
        }
        self.player.enqueue_tracks = AsyncMock(return_value=[selected_track])
        self.queue.snapshot = AsyncMock(return_value={
            "current": None,
            "queue": [selected_track],
            "history": [],
            "volume": 70,
        })
        register_music_commands(
            bot,
            FakeBridge,
            self.player,
            self.queue,
            StubStore(),
            self.presence,
            logging.getLogger("test.music.search-receipt"),
            discord_module=fake_discord_module(),
        )
        command = next(item for item in bot.bridge_commands if item.name == "play")
        member = SimpleNamespace(
            id="12345678901234567",
            voice=SimpleNamespace(channel=SimpleNamespace(id="voice-1")),
        )
        ctx = SimpleNamespace(
            is_app=False,
            guild=SimpleNamespace(id="guild-1", voice_client=None),
            author=member,
            channel=SimpleNamespace(id="text-1"),
            respond=AsyncMock(),
        )

        asyncio.run(command.callback(ctx, "Search Result"))

        search_view = ctx.respond.await_args.kwargs["view"]
        self.assertIn("Music Search • Pilih Lagu", receipt_text(search_view))
        select = next(
            item
            for item in receipt_container(search_view).items
            if isinstance(item, FakeActionRow)
            for item in item.children
            if isinstance(item, FakeSelect)
        )
        select.values = ["0"]
        interaction = SimpleNamespace(
            guild=ctx.guild,
            user=member,
            channel=ctx.channel,
            response=SimpleNamespace(defer=AsyncMock()),
            message=SimpleNamespace(edit=AsyncMock()),
            followup=SimpleNamespace(send=AsyncMock()),
        )

        asyncio.run(select.callback(interaction))

        interaction.response.defer.assert_awaited_once_with()
        interaction.message.edit.assert_awaited_once()
        edit_payload = interaction.message.edit.await_args.kwargs
        self.assertIsNone(edit_payload["content"])
        self.assertNotIn("embed", edit_payload)
        self.assertEqual(edit_payload["embeds"], [])
        self.assertIn("Added to Queue", receipt_text(edit_payload["view"]))
        self.assertTrue(search_view.stopped)

    def test_request_cancel_is_owner_guarded_and_updates_v2_receipt(self):
        bot = FakeBot()
        track = {
            "title": "Track A",
            "url": "https://example.test/track-a",
            "author": "Artist",
            "duration": 180,
            "requestId": "request-1",
            "requester": "12345678901234567",
        }
        self.player.request = AsyncMock(return_value={
            "kind": "played",
            "track": track,
            "playlist": None,
        })
        self.player.cancel_request = AsyncMock(return_value={"current": False, "track": track})
        register_music_commands(
            bot,
            FakeBridge,
            self.player,
            self.queue,
            StubStore(),
            self.presence,
            logging.getLogger("test.music.request-cancel"),
            discord_module=fake_discord_module(),
        )
        command = next(item for item in bot.bridge_commands if item.name == "play")
        owner = SimpleNamespace(
            id="12345678901234567",
            voice=SimpleNamespace(channel=SimpleNamespace(id="voice-1")),
        )
        ctx = SimpleNamespace(
            is_app=False,
            guild=SimpleNamespace(id="guild-1", voice_client=None),
            author=owner,
            channel=SimpleNamespace(id="text-1"),
            respond=AsyncMock(),
        )
        asyncio.run(command.callback(ctx, "Track A"))
        view = ctx.respond.await_args.kwargs["view"]
        controls = receipt_controls(view)

        async def run_intruder():
            interaction = SimpleNamespace(
                guild=ctx.guild,
                user=SimpleNamespace(
                    id="intruder",
                    guild_permissions=SimpleNamespace(manage_messages=False),
                ),
                response=SimpleNamespace(
                    defer=AsyncMock(),
                    send_message=AsyncMock(),
                ),
                message=SimpleNamespace(edit=AsyncMock()),
                followup=SimpleNamespace(send=AsyncMock()),
            )
            await controls[0].callback(interaction)
            return interaction

        intruder = asyncio.run(run_intruder())
        self.player.cancel_request.assert_not_awaited()
        intruder.response.send_message.assert_awaited_once()
        self.assertIn(
            "Hanya pembuat request",
            intruder.response.send_message.await_args.args[0],
        )

        async def run_owner():
            interaction = SimpleNamespace(
                guild=ctx.guild,
                user=owner,
                response=SimpleNamespace(
                    defer=AsyncMock(),
                    send_message=AsyncMock(),
                ),
                message=SimpleNamespace(edit=AsyncMock()),
                followup=SimpleNamespace(send=AsyncMock()),
            )
            await controls[0].callback(interaction)
            return interaction

        authorized = asyncio.run(run_owner())
        self.player.cancel_request.assert_awaited_once_with(ctx.guild, "request-1")
        authorized.response.defer.assert_awaited_once_with(ephemeral=True)
        authorized.message.edit.assert_awaited_once()
        updated_view = authorized.message.edit.await_args.kwargs["view"]
        updated_controls = receipt_controls(updated_view)
        self.assertIn("Request Dibatalkan", receipt_text(updated_view))
        self.assertTrue(updated_controls[0].disabled)
        self.assertFalse(updated_controls[1].disabled)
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
