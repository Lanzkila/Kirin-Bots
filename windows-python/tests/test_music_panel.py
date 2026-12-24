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


class FakeDesignerView(FakeView):
    pass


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


class FakeSeparator:
    def __init__(self, *, divider=True, spacing=1):
        self.divider = divider
        self.spacing = spacing


class FakeActionRow:
    def __init__(self, *items):
        self.children = list(items)

    def add_item(self, item):
        self.children.append(item)


class FakeContainer:
    def __init__(self, *, colour=None, color=None, spoiler=False, id=None):
        self.colour = colour if colour is not None else color
        self.color = self.colour
        self.spoiler = spoiler
        self.id = id
        self.items = []

    def add_item(self, item):
        self.items.append(item)
        return self

    def add_text(self, content, id=None):
        item = FakeTextDisplay(content)
        self.items.append(item)
        return item

    def add_separator(self, *, divider=True, spacing=1, id=None):
        item = FakeSeparator(divider=divider, spacing=spacing)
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


class FakeAllowedMentions:
    @staticmethod
    def none():
        return "no-mentions"


class FakeDiscord:
    Embed = FakeEmbed
    SelectOption = FakeSelectOption
    AllowedMentions = FakeAllowedMentions
    ButtonStyle = SimpleNamespace(primary=1, secondary=2, danger=3, success=4)
    ui = SimpleNamespace(
        View=FakeView,
        DesignerView=FakeDesignerView,
        Container=FakeContainer,
        TextDisplay=FakeTextDisplay,
        Thumbnail=FakeThumbnail,
        Section=FakeSection,
        Separator=FakeSeparator,
        ActionRow=FakeActionRow,
        Button=FakeButton,
        Select=FakeSelect,
        Modal=FakeModal,
        InputText=FakeInputText,
    )


def panel_container(view):
    return view.children[0]


def panel_rows(container):
    return [item for item in container.items if isinstance(item, FakeActionRow)]


def panel_select(row):
    return next(item for item in row.children if isinstance(item, FakeSelect))


def panel_text(container):
    parts = []
    for item in container.items:
        if isinstance(item, FakeTextDisplay):
            parts.append(item.content)
        elif isinstance(item, FakeSection):
            parts.extend(child.content for child in item.items if isinstance(child, FakeTextDisplay))
    return "\n".join(parts)


def panel_sections(container):
    return [item for item in container.items if isinstance(item, FakeSection)]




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

    async def test_publish_safely_sends_and_attaches_a_real_components_v2_panel(self):
        channel = FakeTextChannel(self.guild)

        message = await self.manager.publish_safely(self.guild, channel)

        self.assertIs(message, channel.message)
        self.assertIs(self.manager._panels["guild-1"], message)
        self.assertNotIn("embed", channel.message.payload)
        self.assertEqual(channel.message.payload["allowed_mentions"], "no-mentions")
        view = channel.message.payload["view"]
        self.assertIsInstance(view, FakeDesignerView)
        self.assertIsInstance(panel_container(view), FakeContainer)
        self.assertEqual(
            self.manager._last_render["guild-1"],
            self.manager._render_key(self.snapshot, None, {}),
        )

    def test_active_player_matches_node_components_v2_structure(self):
        view = self.manager._build_panel(self.guild, self.snapshot, None)
        container = panel_container(view)

        self.assertIsInstance(view, FakeDesignerView)
        self.assertIn("-# 🎵 Kirin Music • Sedang dimainkan", container.items[0].content)
        section = next(item for item in container.items if isinstance(item, FakeSection))
        section_text = section.items[0].content
        self.assertIn("[Track A](https://youtube.com/watch?v=abcdefghijk)", section_text)
        self.assertIn("Artist A", section_text)
        self.assertIn("<@12345678901234567>", section_text)
        self.assertEqual(section.accessory.url, "https://img.example.test/cover.jpg")

        metadata = next(
            item.content
            for item in container.items
            if isinstance(item, FakeTextDisplay) and "Tempoh lagu" in item.content
        )
        self.assertIn("[🕒](https://discord.com/assets/741452e67010d534.svg)", metadata)
        self.assertRegex(metadata, r"\*\*[^*]+\*\* • \[🔊\]")
        self.assertIn(" • [📜]", metadata)
        self.assertIn(" • ", metadata)

        voice_line = next(
            item.content
            for item in container.items
            if isinstance(item, FakeTextDisplay) and item.content.startswith("[🔈]")
        )
        self.assertIn("[🔈](https://discord.com/assets/3da910354aae5c93.svg)", voice_line)
        self.assertIn(" • Bersambung", voice_line)

        rows = panel_rows(container)
        self.assertEqual(len(rows), 2)
        buttons = rows[0].children
        self.assertEqual(
            [item.custom_id for item in buttons],
            [
                "kirin_music:previous",
                "kirin_music:toggle",
                "kirin_music:skip",
                "kirin_music:queue",
                "kirin_music:favorite",
            ],
        )
        self.assertEqual(buttons[1].label, "Pause")
        self.assertEqual(buttons[2].emoji, "⏭️")
        menu_options = panel_select(rows[1]).options
        values = [item.value for item in menu_options]
        self.assertIn("lyrics", values)
        self.assertIn("autoplay", values)
        self.assertIn("details", values)
        self.assertNotIn("save_playlist", values)

    async def test_panel_applies_skin_vote_skip_and_audio_details(self):
        settings = {
            "filter": "nightcore",
            "karaokeMode": True,
            "equalizer": {"bass": 6, "mid": -2, "treble": 5},
            "playerColor": "#123ABC",
            "playerColorMode": "static",
            "voteSkip": True,
            "twentyFourSeven": True,
        }
        self.store.settings = lambda _guild_id: settings
        view = self.manager._build_panel(self.guild, self.snapshot, None, settings)
        container = panel_container(view)
        self.assertEqual(container.colour, 0x123ABC)
        buttons = panel_rows(container)[0].children
        self.assertEqual(buttons[2].emoji, "🗳️")

        interaction = self.make_interaction()
        await self.manager._show_details(interaction, self.snapshot["current"], snapshot=self.snapshot)
        embed = interaction.response.send_message.await_args.kwargs["embed"]
        audio = next(field for field in embed.fields if field["name"] == "Audio")
        self.assertIn("NIGHTCORE", audio["value"])
        self.assertIn("Karaoke **ON**", audio["value"])
        self.assertIn("Bass **6 dB**", audio["value"])
        voice_mode = next(field for field in embed.fields if field["name"] == "Voice Mode")
        self.assertEqual(voice_mode["value"], "24/7")

    def test_idle_panel_has_menu_and_more_info_separate_from_idle_menu(self):
        snapshot = {**self.snapshot, "state": "idle", "current": None, "queue": []}
        saved = {"current": {"title": "Saved Track", "duration": 190}, "queue": []}

        view = self.manager._build_panel(self.guild, snapshot, saved)
        container = panel_container(view)
        row = panel_rows(container)[0]
        self.assertEqual(
            [item.custom_id for item in row.children],
            ["kirin_music:idle_menu", "kirin_music:idle_info"],
        )

        menu_view = self.manager._build_idle_menu_view(
            snapshot, saved, {}, owner_id=self.user, panel_id="panel-1"
        )
        menu_select = panel_select(panel_rows(panel_container(menu_view))[0])
        menu_values = [item.value for item in menu_select.options]
        self.assertIn("resume", menu_values)
        self.assertIn("replay", menu_values)

        empty_view = self.manager._build_idle_menu_view(
            snapshot, None, {}, owner_id=self.user, panel_id="panel-1"
        )
        empty_values = [
            item.value for item in panel_select(panel_rows(panel_container(empty_view))[0]).options
        ]
        self.assertNotIn("resume", empty_values)
        self.assertNotIn("replay", empty_values)

    async def test_main_panel_select_uses_component_values(self):
        self.manager._dispatch_panel_action = AsyncMock()
        view = self.manager._build_panel(self.guild, self.snapshot, None)
        container = panel_container(view)
        selector = panel_select(panel_rows(container)[1])
        selector.values = ["lyrics"]
        interaction = self.make_interaction()

        await selector.callback(interaction)

        self.manager._dispatch_panel_action.assert_awaited_once_with(interaction, "lyrics")

    async def test_idle_panel_select_is_owner_bound_to_original_player(self):
        self.manager._dispatch_panel_action = AsyncMock()
        snapshot = {**self.snapshot, "state": "idle", "current": None, "queue": []}
        saved = {"current": {"title": "Saved Track", "duration": 190}, "queue": []}
        view = self.manager._build_idle_menu_view(
            snapshot, saved, {}, owner_id=self.user, panel_id="panel-1"
        )
        selector = panel_select(panel_rows(panel_container(view))[0])
        selector.values = ["resume"]
        interaction = self.make_interaction()

        await selector.callback(interaction)

        self.manager._dispatch_panel_action.assert_awaited_once_with(
            interaction,
            "resume",
            origin_panel_id="panel-1",
            owner_id="user-1",
        )

    async def test_idle_menu_button_opens_separate_ephemeral_view(self):
        self.manager._panels["guild-1"] = FakeMessage(self.guild)
        snapshot = {**self.snapshot, "state": "idle", "current": None, "queue": []}
        view = self.manager._build_panel(self.guild, snapshot, None)
        menu_button = panel_rows(panel_container(view))[0].children[0]
        interaction = self.make_interaction()
        interaction.message = self.manager._panels["guild-1"]

        await menu_button.callback(interaction)

        interaction.response.send_message.assert_awaited_once()
        kwargs = interaction.response.send_message.await_args.kwargs
        self.assertTrue(kwargs["ephemeral"])
        self.assertIsInstance(kwargs["view"], FakeDesignerView)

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

    async def test_queue_components_v2_matches_node_layout_and_uses_real_line_breaks(self):
        interaction = self.make_interaction()
        await self.manager._show_queue(interaction, self.snapshot, 0)

        view = interaction.response.send_message.await_args.kwargs["view"]
        container = panel_container(view)
        content = panel_text(container)
        self.assertIn("KIRIN MUSIC • PLAYBACK QUEUE", content)
        self.assertIn("Anggaran masa:", content)
        self.assertIn("SEDANG DIMAINKAN", content)
        self.assertIn("Track B", content)
        self.assertIn("\n-#", content)
        self.assertNotIn("\\n", content)
        self.assertEqual(len(panel_rows(container)), 1)

    async def test_long_queue_title_is_clamped_and_revealed_privately(self):
        full_title = "A" * 180
        self.snapshot["queue"] = [{
            "requestId": "long-title-1",
            "url": "https://example.test/long-title",
            "title": full_title,
            "duration": 240,
        }]
        opener = self.make_interaction()

        await self.manager._show_queue(opener, self.snapshot, 0)

        view = opener.response.send_message.await_args.kwargs["view"]
        container = panel_container(view)
        content = panel_text(container)
        self.assertIn("A" * 55 + "…", content)
        self.assertNotIn(full_title, content)
        section = next(
            item for item in panel_sections(container)
            if isinstance(item.accessory, FakeButton)
            and str(getattr(item.accessory, "custom_id", "")).startswith("kirin_music:queue_title:")
        )
        reveal_button = section.accessory
        self.assertEqual(reveal_button.label, "…")

        reveal_interaction = self.make_interaction()
        await reveal_button.callback(reveal_interaction)

        reveal_interaction.response.send_message.assert_awaited_once()
        reveal_payload = reveal_interaction.response.send_message.await_args.kwargs
        self.assertTrue(reveal_payload["ephemeral"])
        self.assertEqual(reveal_payload["embed"].title, "Tajuk penuh")
        self.assertEqual(reveal_payload["embed"].description, full_title)

    async def test_stale_queue_title_button_does_not_show_a_different_track(self):
        self.snapshot["queue"] = [{
            "requestId": "old-track",
            "url": "https://example.test/old",
            "title": "A" * 100,
            "duration": 240,
        }]
        opener = self.make_interaction()
        await self.manager._show_queue(opener, self.snapshot, 0)
        container = panel_container(opener.response.send_message.await_args.kwargs["view"])
        reveal_button = next(
            item.accessory for item in panel_sections(container)
            if isinstance(item.accessory, FakeButton)
            and str(getattr(item.accessory, "custom_id", "")).startswith("kirin_music:queue_title:")
        )

        self.queue.value["queue"] = [{
            "requestId": "different-track",
            "url": "https://example.test/new",
            "title": "Different song",
            "duration": 120,
        }]
        clicked = self.make_interaction()
        await reveal_button.callback(clicked)

        clicked.response.send_message.assert_awaited_once()
        self.assertIn("sudah berubah", clicked.response.send_message.await_args.args[0])
        self.assertNotIn("embed", clicked.response.send_message.await_args.kwargs)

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

    async def test_send_queue_uses_components_v2_for_application_and_prefix_contexts(self):
        context = SimpleNamespace(
            guild=self.guild,
            author=self.user,
            is_app=True,
            respond=AsyncMock(),
        )
        await self.manager.send_queue(context)

        payload = context.respond.await_args.kwargs
        self.assertTrue(payload["ephemeral"])
        self.assertNotIn("embed", payload)
        self.assertIn("KIRIN MUSIC • PLAYBACK QUEUE", panel_text(panel_container(payload["view"])))

        prefix_context = SimpleNamespace(
            guild=self.guild,
            author=self.user,
            send=AsyncMock(),
        )
        await self.manager.send_queue(prefix_context)
        prefix_payload = prefix_context.send.await_args.kwargs
        self.assertNotIn("embed", prefix_payload)
        self.assertIn("Music Queue", panel_text(panel_container(prefix_payload["view"])))

    async def test_queue_pagination_refreshes_the_original_components_v2_message(self):
        self.snapshot["queue"] = [
            {"requestId": str(index), "title": f"Track {index}", "duration": 180}
            for index in range(12)
        ]
        owner = SimpleNamespace(user=self.user, guild=self.guild)
        view = self.manager._queue_view(owner, self.snapshot, 0)
        container = panel_container(view)
        row = panel_rows(container)[-1]

        interaction = self.make_interaction()
        await row.children[2].callback(interaction)

        interaction.response.edit_message.assert_awaited_once()
        updated = interaction.response.edit_message.await_args.kwargs["view"]
        content = panel_text(panel_container(updated))
        self.assertIn("Track 10", content)
        self.assertIn("Track 11", content)
        self.assertIn("Halaman 2/2", content)
        updated_row = panel_rows(panel_container(updated))[-1]
        self.assertTrue(updated_row.children[2].disabled)
        self.assertFalse(updated_row.children[1].disabled)

    def test_playlist_library_renders_paginated_artwork_cards_and_actions(self):
        self.manager._store.list_playlists = lambda _guild, _user: [
            {
                "name": f"Playlist {index}",
                "tracks": [{
                    "url": f"https://example.test/{index}",
                    "title": f"Track {index}",
                    "author": "Artist",
                    "duration": 180,
                    "thumbnail": "https://img.example.test/cover.jpg",
                }],
            }
            for index in range(5)
        ]
        playlists = self.manager._store.list_playlists("guild-1", "user-1")
        view = self.manager._playlist_library_view(
            playlists,
            owner_id="user-1",
            page=0,
            total_tracks=5,
        )

        container = panel_container(view)
        text = "\n".join(
            item.content for item in container.items
            if isinstance(item, FakeTextDisplay)
        )
        sections = [item for item in container.items if isinstance(item, FakeSection)]
        rows = panel_rows(container)
        buttons = [button for row in rows for button in row.children]

        self.assertIn("Playlist Library", text)
        self.assertIn("5 Playlists", text)
        self.assertIn("Page 1/2", text)
        self.assertEqual(len(sections), 4)
        self.assertEqual(len(rows), 5)
        self.assertTrue(any(button.label == "Create Playlist" for button in buttons))
        self.assertTrue(any(button.label == "Load Queue" for button in buttons))
        self.assertTrue(all(button.callback is not None for button in buttons))

        next_button = next(button for button in buttons if button.label == "Next")
        self.assertFalse(next_button.disabled)

    def test_playlist_details_includes_track_pages_and_management_actions(self):
        playlist = {
            "name": "Road Mix",
            "tracks": [
                {
                    "url": f"https://example.test/{index}",
                    "title": f"Track {index}",
                    "author": "Artist",
                    "duration": 180,
                }
                for index in range(12)
            ],
        }
        view = self.manager._playlist_details_view(
            playlist,
            owner_id="user-1",
            page=1,
            library_page=0,
        )
        container = panel_container(view)
        text_parts = [
            item.content for item in container.items
            if isinstance(item, FakeTextDisplay)
        ]
        text_parts.extend(
            child.content
            for item in container.items if isinstance(item, FakeSection)
            for child in item.items if isinstance(child, FakeTextDisplay)
        )
        text = "\n".join(text_parts)
        rows = panel_rows(container)
        buttons = [button for row in rows for button in row.children]

        self.assertIn("Playlist Details", text)
        self.assertIn("Road Mix", text)
        self.assertIn("Track 5", text)
        self.assertIn("Track 9", text)
        self.assertIn("Showing 6–10 of 12 tracks", text)
        for label in ("Play All", "Add to Queue", "Rename", "Delete Playlist", "Library"):
            self.assertTrue(any(button.label == label for button in buttons), label)
        self.assertEqual(len(rows), 3)

    def test_playlist_delete_confirmation_has_explicit_confirm_and_cancel(self):
        view = self.manager._playlist_delete_view("Road Mix", owner_id="user-1")
        container = panel_container(view)
        text = "\n".join(
            item.content for item in container.items
            if isinstance(item, FakeTextDisplay)
        )
        buttons = [button for row in panel_rows(container) for button in row.children]

        self.assertIn("Delete Playlist?", text)
        self.assertIn("Road Mix", text)
        self.assertEqual({button.label for button in buttons}, {"Confirm Delete", "Keep Playlist"})



class FakeLyricsMessage:
    def __init__(self, message_id="lyrics-1"):
        self.id = message_id
        self.edits = []
        self.deleted = False

    async def edit(self, **kwargs):
        self.edits.append(kwargs)
        return self

    async def delete(self):
        self.deleted = True


class FakeLyricsChannel:
    def __init__(self, messages=None, *, fail=False):
        self.id = "text-1"
        self.messages = list(messages or [])
        self.sent = []
        self.fail = fail

    async def send(self, **kwargs):
        if self.fail:
            raise RuntimeError("Discord send failed")
        message = self.messages.pop(0) if self.messages else FakeLyricsMessage(
            f"lyrics-new-{len(self.sent) + 1}"
        )
        message.payload = kwargs
        self.sent.append(message)
        return message


class StubLyricsService:
    def __init__(self):
        self.calls = []

    async def lookup(self, track, *, use_cache=True):
        self.calls.append((dict(track), use_cache))
        return {
            "record": {
                "title": str(track.get("title") or "Song"),
                "artist": str(track.get("author") or "Artist"),
                "album": "Album",
                "providerName": "LRCLIB",
                "sourceUrl": "https://lyrics.example.test/",
                "plainLyrics": "First line\nSecond line",
                "syncedLyrics": "",
                "instrumental": False,
            },
            "reason": None,
        }

    @staticmethod
    def pages(record):
        return [line for line in str(record.get("plainLyrics") or "").split("\n") if line]


class LyricsPanelFeatureTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.user = SimpleNamespace(id="user-lyrics")
        self.guild = SimpleNamespace(
            id="guild-lyrics",
            voice_client=SimpleNamespace(is_connected=lambda: True),
        )
        self.snapshot = {
            "state": "playing",
            "current": {
                "requestId": "request-current",
                "url": "https://youtube.com/watch?v=abcdefghijk",
                "title": "Current Song",
                "author": "Current Artist",
                "duration": 180,
            },
            "queue": [],
            "history": [],
            "volume": 70,
            "loop": False,
            "autoplay": False,
            "paused": False,
            "voiceChannelId": "voice-lyrics",
            "position": 10,
        }
        self.queue = FakeQueue(self.snapshot)
        self.store = SimpleNamespace(settings=lambda _guild_id: {}, sessions=lambda: [])
        self.lyrics = StubLyricsService()
        self.manager = MusicPanelManager(
            FakeBot(self.guild),
            SimpleNamespace(),
            self.queue,
            self.store,
            self.lyrics,
            discord_module=FakeDiscord,
        )

    def make_interaction(self, *, user=None, events=None, message=None):
        events = events if events is not None else []

        async def defer(**_kwargs):
            events.append("defer")

        async def followup_send(**kwargs):
            events.append("send")
            return FakeLyricsMessage("lyrics-ephemeral")

        return SimpleNamespace(
            user=user or self.user,
            guild=self.guild,
            guild_id=self.guild.id,
            channel=SimpleNamespace(id="text-1"),
            message=message,
            data={},
            response=SimpleNamespace(
                is_done=lambda: False,
                defer=AsyncMock(side_effect=defer),
                edit_message=AsyncMock(),
                send_message=AsyncMock(),
            ),
            followup=SimpleNamespace(send=AsyncMock(side_effect=followup_send)),
            _events=events,
        )

    async def test_slash_lyrics_defers_before_lookup_and_keeps_ephemeral_message_handle(self):
        interaction = self.make_interaction()
        original_lookup = self.lyrics.lookup

        async def verify_deferred(track, *, use_cache=True):
            self.assertEqual(interaction._events, ["defer"])
            return await original_lookup(track, use_cache=use_cache)

        self.lyrics.lookup = verify_deferred
        message = await self.manager.show_lyrics(
            interaction,
            self.snapshot["current"],
            public=False,
        )

        self.assertEqual(interaction._events, ["defer", "send"])
        self.assertIsInstance(message, FakeLyricsMessage)
        self.assertIs(self.manager._lyrics_sessions[next(iter(self.manager._lyrics_sessions))]["message"], message)
        sent = interaction.followup.send.await_args.kwargs
        self.assertTrue(sent["ephemeral"])
        self.assertTrue(sent["wait"])
        self.assertIn("First line", sent["embed"].description)

    async def test_lyrics_page_controls_are_user_bound_and_change_display_page(self):
        interaction = self.make_interaction()
        await self.manager.show_lyrics(interaction, self.snapshot["current"], public=False)
        session = next(iter(self.manager._lyrics_sessions.values()))

        await self.manager._handle_lyrics_action(interaction, session["token"], "next")
        self.assertEqual(session["page"], 1)
        edited_embed = interaction.response.edit_message.await_args.kwargs["embed"]
        self.assertEqual(edited_embed.description, "Second line")

        other_user = self.make_interaction(user=SimpleNamespace(id="different-user"))
        await self.manager._handle_lyrics_action(other_user, session["token"], "prev")
        self.assertEqual(session["page"], 1)
        other_user.response.send_message.assert_awaited_once()

    async def test_auto_follow_loads_new_track_and_refreshes_existing_lyrics_message(self):
        interaction = self.make_interaction()
        await self.manager.show_lyrics(interaction, self.snapshot["current"], public=False)
        session = next(iter(self.manager._lyrics_sessions.values()))
        old_message = session["message"]

        next_track = {
            "requestId": "request-next",
            "url": "https://youtube.com/watch?v=zyxwvutsrqp",
            "title": "Next Song",
            "author": "Next Artist",
            "duration": 200,
        }
        self.manager._update_following_lyrics(self.guild.id, next_track)
        tasks = list(self.manager._background_tasks)
        self.assertTrue(tasks)
        await asyncio.gather(*tasks)

        self.assertEqual(session["track"]["title"], "Next Song")
        self.assertEqual(session["record"]["title"], "Next Song")
        self.assertEqual(session["plain_pages"], ["First line", "Second line"])
        self.assertIs(session["message"], old_message)
        self.assertTrue(old_message.edits)

    async def test_relocates_public_lyrics_below_new_player_but_keeps_private_lyrics_private(self):
        channel = FakeLyricsChannel()
        anchor = SimpleNamespace(id="player-new", channel=channel)
        self.manager._panels[self.guild.id] = anchor

        public_session = self.manager._new_lyrics_session(
            self.guild.id,
            self.user,
            self.snapshot["current"],
            {"title": "Public Song", "artist": "Artist", "providerName": "LRCLIB"},
            ["Public line"],
            follow_enabled=True,
            public=True,
        )
        public_old = FakeLyricsMessage("lyrics-public-old")
        public_session["message"] = public_old

        private_session = self.manager._new_lyrics_session(
            self.guild.id,
            self.user,
            self.snapshot["current"],
            {"title": "Private Song", "artist": "Artist", "providerName": "LRCLIB"},
            ["Private line"],
            follow_enabled=True,
            public=False,
        )
        private_old = FakeLyricsMessage("lyrics-private-old")
        private_session["message"] = private_old

        await self.manager._relocate_active_lyrics_panels(self.guild.id, anchor)

        self.assertEqual(len(channel.sent), 1)
        self.assertIs(public_session["message"], channel.sent[0])
        self.assertTrue(public_old.deleted)
        self.assertIs(private_session["message"], private_old)
        self.assertFalse(private_old.deleted)

    async def test_failed_lyrics_relocation_keeps_original_message(self):
        channel = FakeLyricsChannel(fail=True)
        anchor = SimpleNamespace(id="player-new", channel=channel)
        self.manager._panels[self.guild.id] = anchor
        session = self.manager._new_lyrics_session(
            self.guild.id,
            self.user,
            self.snapshot["current"],
            {"title": "Public Song", "artist": "Artist", "providerName": "LRCLIB"},
            ["Public line"],
            follow_enabled=True,
            public=True,
        )
        old_message = FakeLyricsMessage("lyrics-old")
        session["message"] = old_message

        await self.manager._relocate_active_lyrics_panels(self.guild.id, anchor)

        self.assertIs(session["message"], old_message)
        self.assertFalse(old_message.deleted)


    async def test_attach_relocates_public_lyrics_when_player_reference_is_missing(self):
        channel = FakeLyricsChannel()
        anchor = SimpleNamespace(id="player-first", channel=channel)
        session = self.manager._new_lyrics_session(
            self.guild.id,
            self.user,
            self.snapshot["current"],
            {"title": "Public Song", "artist": "Artist", "providerName": "LRCLIB"},
            ["Public line"],
            follow_enabled=True,
            public=True,
        )
        old_message = FakeLyricsMessage("lyrics-before-first-player")
        session["message"] = old_message

        self.manager.attach(self.guild.id, anchor)
        tasks = list(self.manager._background_tasks)
        self.assertTrue(tasks)
        await asyncio.gather(*tasks)

        self.assertIs(self.manager._panels[self.guild.id], anchor)
        self.assertIs(session["message"], channel.sent[0])
        self.assertTrue(old_message.deleted)




if __name__ == "__main__":
    unittest.main()
