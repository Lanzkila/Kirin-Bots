from __future__ import annotations

import asyncio
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock

from runtime.music_panel import MusicPanelManager


class FakeEmbed:
    def __init__(self, *, title=None, description=None, colour=None, url=None):
        self.title = title
        self.description = description
        self.colour = colour
        self.url = url
        self.fields = []
        self.thumbnail = None
        self.footer = None

    def add_field(self, *, name, value, inline=False):
        self.fields.append({"name": name, "value": value, "inline": inline})

    def set_thumbnail(self, *, url):
        self.thumbnail = url

    def set_footer(self, *, text):
        self.footer = text


class FakeView:
    def __init__(self, *, timeout=180):
        self.timeout = timeout
        self.children = []
        self.stopped = False

    def add_item(self, item):
        self.children.append(item)

    def stop(self):
        self.stopped = True


class FakeButton:
    def __init__(self, **kwargs):
        self.__dict__.update(kwargs)
        self.callback = None


class FakeSelect:
    def __init__(self, **kwargs):
        self.__dict__.update(kwargs)
        self.callback = None
        self.values = []


class FakeSelectOption:
    def __init__(self, **kwargs):
        self.__dict__.update(kwargs)


class FakeInputText:
    def __init__(self, **kwargs):
        self.__dict__.update(kwargs)
        self.value = ""


class FakeModal:
    def __init__(self, *, title, timeout=180):
        self.title = title
        self.timeout = timeout
        self.children = []

    def add_item(self, item):
        self.children.append(item)


class FakeDiscord:
    Embed = FakeEmbed
    SelectOption = FakeSelectOption
    ButtonStyle = SimpleNamespace(primary=1, secondary=2, danger=3)
    ui = SimpleNamespace(View=FakeView, Button=FakeButton, Select=FakeSelect, Modal=FakeModal, InputText=FakeInputText)


class FakeMessage:
    def __init__(self, guild):
        self.id = "panel-1"
        self.guild = guild
        self.edits = []

    async def edit(self, **kwargs):
        self.edits.append(kwargs)

    async def delete(self):
        return None


class FakeTextChannel:
    def __init__(self, guild):
        self.guild = guild
        self.id = "text-1"
        self.message = FakeMessage(guild)

    async def send(self, **kwargs):
        self.message.payload = kwargs
        return self.message


class FakeQueue:
    def __init__(self, snapshot):
        self.value = snapshot

    async def snapshot(self, _guild_id):
        return self.value

    async def last_session(self, _guild_id):
        return None


class FakeBot:
    def __init__(self, guild):
        self.guild = guild

    def get_guild(self, _guild_id):
        return self.guild


class MusicPanelTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.user = SimpleNamespace(id="user-1")
        self.guild = SimpleNamespace(
            id="guild-1",
            voice_client=SimpleNamespace(is_connected=lambda: True),
        )
        self.snapshot = {
            "state": "playing",
            "current": {
                "requestId": "request-1",
                "url": "https://youtube.com/watch?v=abcdefghijk",
                "title": "Track A",
                "author": "Artist A",
                "duration": 180,
                "thumbnail": "https://img.example.test/cover.jpg",
                "requester": "12345678901234567",
            },
            "queue": [
                {"requestId": "next-1", "url": "https://youtube.com/watch?v=nexttrack0001",
                 "title": "Track B", "duration": 200},
            ],
            "history": [],
            "volume": 70,
            "loop": False,
            "autoplay": True,
            "paused": False,
            "voiceChannelId": "voice-1",
            "position": 15.0,
        }
        self.queue = FakeQueue(self.snapshot)
        self.store = SimpleNamespace(
            settings=lambda _gid: {},
            sessions=lambda: [],
        )
        self.player = SimpleNamespace()
        self.lyrics = SimpleNamespace()
        self.manager = MusicPanelManager(
            FakeBot(self.guild),
            self.player,
            self.queue,
            self.store,
            self.lyrics,
            discord_module=FakeDiscord,
        )

    def make_interaction(self, user=None):
        return SimpleNamespace(
            user=user or self.user,
            guild=self.guild,
            response=SimpleNamespace(
                is_done=lambda: False,
                send_message=AsyncMock(),
                send_modal=AsyncMock(),
                edit_message=AsyncMock(),
                defer=AsyncMock(),
            ),
            followup=SimpleNamespace(send=AsyncMock()),
            data={},
            channel=SimpleNamespace(id="text-1"),
        )

    async def test_publish_safely_sends_and_attaches_a_real_panel_message(self):
        channel = FakeTextChannel(self.guild)

        message = await self.manager.publish_safely(self.guild, channel)

        self.assertIs(message, channel.message)
        self.assertIs(self.manager._panels["guild-1"], message)
        self.assertIsNotNone(channel.message.payload["embed"])
        self.assertIsNotNone(channel.message.payload["view"])
        self.assertEqual(
            self.manager._last_render["guild-1"],
            self.manager._render_key(self.snapshot, None, {}),
        )

    def test_active_player_contains_real_controls_and_metadata(self):
        embed, view = self.manager._build_panel(self.guild, self.snapshot, None)

        self.assertEqual(embed.title, "Track A")
        self.assertEqual(embed.url, self.snapshot["current"]["url"])
        self.assertEqual(embed.thumbnail, self.snapshot["current"]["thumbnail"])
        self.assertEqual(len(embed.fields), 7)
        self.assertEqual(len(view.children), 6)
        self.assertEqual(
            [item.custom_id for item in view.children[:5]],
            [
                "kirin_music:previous",
                "kirin_music:toggle",
                "kirin_music:skip",
                "kirin_music:queue",
                "kirin_music:favorite",
            ],
        )
        menu_options = view.children[5].options
        self.assertIn("lyrics", [item.value for item in menu_options])
        self.assertIn("autoplay", [item.value for item in menu_options])
        self.assertIn("save_playlist", [item.value for item in menu_options])

    def test_panel_applies_audio_settings_skin_and_vote_skip_label(self):
        settings = {
            "filter": "nightcore",
            "karaokeMode": True,
            "equalizer": {"bass": 6, "mid": -2, "treble": 5},
            "playerColor": "#123ABC",
            "playerColorMode": "static",
            "voteSkip": True,
            "twentyFourSeven": True,
        }
        embed, view = self.manager._build_panel(self.guild, self.snapshot, None, settings)

        self.assertEqual(embed.colour, 0x123ABC)
        audio = next(field for field in embed.fields if field["name"] == "Audio")
        self.assertIn("NIGHTCORE", audio["value"])
        self.assertIn("Karaoke **ON**", audio["value"])
        self.assertIn("Bass **6 dB**", audio["value"])
        voice_mode = next(field for field in embed.fields if field["name"] == "Voice Mode")
        self.assertEqual(voice_mode["value"], "24/7 Voice")
        self.assertEqual(view.children[2].label, "Vote Skip")
        self.assertEqual(view.children[2].emoji, "🗳️")

    def test_idle_panel_exposes_resume_only_when_a_saved_session_exists(self):
        snapshot = {**self.snapshot, "state": "idle", "current": None, "queue": []}
        saved = {"current": {"title": "Saved Track", "duration": 190}, "queue": []}

        embed, view = self.manager._build_panel(self.guild, snapshot, saved)

        self.assertIn("Sesi terakhir tersedia", [field["name"] for field in embed.fields])
        self.assertIn("resume", [item.value for item in view.children[-1].options])
        self.assertIn("replay", [item.value for item in view.children[-1].options])

        _, empty_view = self.manager._build_panel(self.guild, snapshot, None)
        self.assertNotIn("resume", [item.value for item in empty_view.children[-1].options])

    async def test_main_panel_select_uses_component_values(self):
        from unittest.mock import AsyncMock

        self.manager._dispatch_panel_action = AsyncMock()
        _embed, view = self.manager._build_panel(self.guild, self.snapshot, None)
        selector = view.children[-1]
        selector.values = ["lyrics"]
        interaction = self.make_interaction()

        await selector.callback(interaction)

        self.manager._dispatch_panel_action.assert_awaited_once_with(interaction, "lyrics")

    async def test_idle_panel_select_routes_resume_action(self):
        from unittest.mock import AsyncMock

        self.manager._dispatch_panel_action = AsyncMock()
        snapshot = {**self.snapshot, "state": "idle", "current": None, "queue": []}
        saved = {"current": {"title": "Saved Track", "duration": 190}, "queue": []}
        _embed, view = self.manager._build_panel(self.guild, snapshot, saved)
        selector = view.children[-1]
        selector.values = ["resume"]
        interaction = self.make_interaction()

        await selector.callback(interaction)

        self.manager._dispatch_panel_action.assert_awaited_once_with(interaction, "resume")

    async def test_add_track_modal_validates_and_routes_single_track_request(self):
        from unittest.mock import AsyncMock

        self.manager._request_guard = AsyncMock()
        self.manager._defer = AsyncMock()
        self.manager.publish = AsyncMock()
        self.manager._player.request = AsyncMock(return_value={
            "kind": "played",
            "track": {"title": "First Song"},
        })
        opener = self.make_interaction()
        await self.manager._show_add_modal(opener)
        modal = opener.response.send_modal.await_args.args[0]
        self.assertEqual(modal.title, "Tambah lagu")
        self.assertEqual(modal.timeout, 120)
        modal.query_input.value = "Artist - First Song"

        submitted = self.make_interaction()
        await modal.callback(submitted)

        self.manager._request_guard.assert_awaited_once_with(submitted)
        self.manager._defer.assert_awaited_once_with(submitted)
        self.manager._player.request.assert_awaited_once_with(submitted, "Artist - First Song")
        self.manager.publish.assert_awaited_once_with(self.guild, submitted.channel)
        submitted.followup.send.assert_awaited_once()
        self.assertIn("First Song", submitted.followup.send.await_args.args[0])
        self.assertTrue(submitted.followup.send.await_args.kwargs["ephemeral"])

    async def test_add_track_modal_routes_multiple_search_results_to_track_picker(self):
        from unittest.mock import AsyncMock

        tracks = [{"title": "Result A"}, {"title": "Result B"}]
        self.manager._request_guard = AsyncMock()
        self.manager._defer = AsyncMock()
        self.manager._show_track_picker = AsyncMock()
        self.manager._player.request = AsyncMock(return_value={"kind": "select", "tracks": tracks})
        opener = self.make_interaction()
        await self.manager._show_add_modal(opener)
        modal = opener.response.send_modal.await_args.args[0]
        modal.query_input.value = "Artist"

        submitted = self.make_interaction()
        await modal.callback(submitted)

        self.manager._show_track_picker.assert_awaited_once_with(
            submitted, tracks, "Pilih hasil carian", "search",
        )
        self.manager.publish = AsyncMock()
        self.manager.publish.assert_not_awaited()

    async def test_save_playlist_modal_persists_current_track_and_waiting_queue(self):
        saved_calls = []

        def save_playlist(guild_id, user_id, name, tracks):
            saved_calls.append((guild_id, user_id, name, tracks))
            return {"name": name, "tracks": tracks}

        self.manager._store.save_playlist = save_playlist
        snapshot = {
            "current": {"title": "Now Playing", "url": "https://youtube.com/watch?v=now12345678"},
            "queue": [
                {"title": "Next A", "url": "https://youtube.com/watch?v=nextA123456"},
                {"title": "Next B", "url": "https://youtube.com/watch?v=nextB123456"},
            ],
        }
        opener = self.make_interaction()
        await self.manager._show_save_playlist_modal(opener, snapshot)
        modal = opener.response.send_modal.await_args.args[0]
        self.assertEqual(modal.title, "Simpan playlist")
        modal.name_input.value = "Kirin Favorites"

        submitted = self.make_interaction()
        await modal.callback(submitted)

        self.assertEqual(len(saved_calls), 1)
        guild_id, user_id, name, tracks = saved_calls[0]
        self.assertEqual(guild_id, self.guild.id)
        self.assertEqual(user_id, self.user.id)
        self.assertEqual(name, "Kirin Favorites")
        self.assertEqual([track["title"] for track in tracks], ["Now Playing", "Next A", "Next B"])
        submitted.response.send_message.assert_awaited_once()
        self.assertIn("3 lagu", submitted.response.send_message.await_args.args[0])
        self.assertTrue(submitted.response.send_message.await_args.kwargs["ephemeral"])

    async def test_track_picker_paginates_and_blocks_other_users(self):
        tracks = [
            {"url": f"https://example.test/{index}", "title": f"Track {index}", "author": "Artist"}
            for index in range(26)
        ]
        embed, view = self.manager._track_picker_payload(
            SimpleNamespace(user=self.user),
            tracks,
            "History",
            "history",
            0,
        )
        self.assertIn("Halaman 1/2", embed.footer)
        self.assertEqual(len(view.children[0].options), 25)

        intruder = self.make_interaction(SimpleNamespace(id="other-user"))
        await view.children[1].callback(intruder)
        intruder.response.send_message.assert_awaited_once()
        self.assertTrue(intruder.response.send_message.await_args.kwargs["ephemeral"])

        owner = self.make_interaction()
        await view.children[2].callback(owner)
        owner.response.edit_message.assert_awaited_once()
        next_embed = owner.response.edit_message.await_args.kwargs["embed"]
        self.assertIn("Halaman 2/2", next_embed.footer)

    async def test_queue_embed_uses_real_line_breaks(self):
        interaction = self.make_interaction()
        await self.manager._show_queue(interaction, self.snapshot, 0)

        embed = interaction.response.send_message.await_args.kwargs["embed"]
        self.assertIn("\n**1.**", embed.description)
        self.assertNotIn("\\n", embed.description)

    async def test_on_ready_publishes_manual_resume_panel_without_autoplay(self):
        voice_id = "345678901234567890"
        text_id = "234567890123456789"
        channel = FakeTextChannel(self.guild)
        channel.id = text_id
        self.guild.id = "123456789012345678"
        self.guild.get_channel = lambda _channel_id: channel
        saved = {
            "voiceChannelId": voice_id,
            "textChannelId": text_id,
            "current": {"url": "https://youtube.com/watch?v=resume000001", "title": "Saved"},
            "queue": [],
        }
        self.store.sessions = lambda: [(str(self.guild.id), saved)]
        self.store.settings = lambda _guild_id: {"twentyFourSeven": False}
        self.player.restore_last_session = AsyncMock()
        self.manager.publish = AsyncMock(return_value=channel.message)

        await self.manager.on_ready()

        self.player.restore_last_session.assert_not_awaited()
        self.manager.publish.assert_awaited_once_with(self.guild, channel)

    async def test_on_ready_auto_restores_only_when_247_is_enabled(self):
        voice_id = "345678901234567890"
        text_id = "234567890123456789"
        channel = FakeTextChannel(self.guild)
        channel.id = text_id
        self.guild.id = "123456789012345678"
        self.guild.get_channel = lambda _channel_id: channel
        saved = {
            "voiceChannelId": voice_id,
            "textChannelId": text_id,
            "current": {"url": "https://youtube.com/watch?v=resume000001", "title": "Saved"},
            "queue": [],
        }
        self.store.sessions = lambda: [(str(self.guild.id), saved)]
        self.store.settings = lambda _guild_id: {"twentyFourSeven": True}
        self.player.restore_last_session = AsyncMock(return_value={"current": saved["current"]})
        self.manager.publish = AsyncMock(return_value=channel.message)

        await self.manager.on_ready()

        self.player.restore_last_session.assert_awaited_once_with(
            self.guild,
            text_channel_id=text_id,
            automatic=True,
        )
        self.manager.publish.assert_awaited_once_with(self.guild, channel)

    async def test_send_queue_uses_real_line_breaks(self):
        context = SimpleNamespace(
            guild=self.guild,
            author=self.user,
            is_app=True,
            respond=AsyncMock(),
        )
        await self.manager.send_queue(context)

        embed = context.respond.await_args.kwargs["embed"]
        self.assertIn("\n**1.**", embed.description)
        self.assertNotIn("\\n", embed.description)

    async def test_queue_pagination_updates_the_original_ephemeral_message(self):
        self.snapshot["queue"] = [
            {"requestId": str(index), "title": f"Track {index}", "duration": 180}
            for index in range(12)
        ]
        owner = SimpleNamespace(user=self.user, guild=self.guild)
        view = self.manager._queue_view(owner, self.snapshot, 0)

        interaction = self.make_interaction()
        await view.children[1].callback(interaction)

        interaction.response.edit_message.assert_awaited_once()
        description = interaction.response.edit_message.await_args.kwargs["embed"].description
        self.assertIn("Track 11", description)
        self.assertIn("\n", description)
        self.assertNotIn("\\n", description)


if __name__ == "__main__":
    unittest.main()
