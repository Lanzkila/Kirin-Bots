from __future__ import annotations

import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

from runtime.music_player import DiscordMusicPlayer
from runtime.radio import (
    RadioRuntime,
    RadioSession,
    is_trusted_artwork_url,
    parse_icy_metadata,
    parse_icy_station_info,
    validate_radio_url,
)


class FakeButton:
    def __init__(self, **kwargs):
        self.__dict__.update(kwargs)
        self.disabled = bool(kwargs.get("disabled", False))
        self.callback = None


class FakeView:
    def __init__(self, *, timeout=180):
        self.timeout = timeout
        self.children = []

    def add_item(self, item):
        self.children.append(item)


class FakeEmbed:
    def __init__(self, *, title=None, description=None, colour=None, color=None):
        self.title = title
        self.description = description
        self.colour = colour if colour is not None else color
        self.fields = []
        self.footer = None
        self.timestamp = None
        self.thumbnail = None

    def add_field(self, *, name, value, inline=False):
        self.fields.append({"name": name, "value": value, "inline": inline})

    def set_footer(self, *, text):
        self.footer = text

    def set_thumbnail(self, *, url):
        self.thumbnail = url


class FakeDiscord:
    Embed = FakeEmbed
    ButtonStyle = SimpleNamespace(primary=1, secondary=2, success=3, danger=4)
    ui = SimpleNamespace(View=FakeView, Button=FakeButton)


class RadioUrlPolicyTests(unittest.IsolatedAsyncioTestCase):
    async def test_accepts_public_http_and_https_stream_urls(self):
        async def lookup(host):
            self.assertEqual(host, "radio.example.com")
            return [{"address": "93.184.216.34"}]

        self.assertEqual(
            await validate_radio_url("https://radio.example.com/live.mp3", lookup_host=lookup),
            "https://radio.example.com/live.mp3",
        )
        self.assertEqual(
            await validate_radio_url("http://radio.example.com:8080/live", lookup_host=lookup),
            "http://radio.example.com:8080/live",
        )

    async def test_rejects_unsupported_protocol_credentials_fragments_and_local_hosts(self):
        async def public_lookup(_host):
            return [{"address": "93.184.216.34"}]

        for url in (
            "ftp://radio.example.com/live",
            "file:///etc/passwd",
            "https://user:pass@radio.example.com/live",
            "https://radio.example.com/live#fragment",
            "http://localhost:8000/stream",
            "http://127.0.0.1:8000/stream",
            "http://192.168.1.10:8000/stream",
        ):
            with self.subTest(url=url):
                with self.assertRaises(ValueError):
                    await validate_radio_url(url, lookup_host=public_lookup)

    async def test_rejects_domain_with_any_private_dns_answer(self):
        async def mixed_lookup(_host):
            return [{"address": "93.184.216.34"}, {"address": "10.20.30.40"}]

        with self.assertRaisesRegex(ValueError, "alamat IP awam"):
            await validate_radio_url("https://radio.example.com/live", lookup_host=mixed_lookup)


class RadioMetadataTests(unittest.TestCase):
    def test_parses_stream_title_and_artist(self):
        self.assertEqual(
            parse_icy_metadata(b"StreamTitle='Queen - Dont Stop Me Now';"),
            {
                "stream_title": "Queen - Dont Stop Me Now",
                "artist": "Queen",
                "title": "Dont Stop Me Now",
            },
        )

    def test_parses_quoted_title_and_station_headers(self):
        metadata = parse_icy_metadata(b"""StreamTitle="Guns N Roses - Dont Stop";""")
        self.assertEqual(metadata["artist"], "Guns N Roses")
        self.assertEqual(metadata["title"], "Dont Stop")
        self.assertEqual(
            parse_icy_station_info({
                "icy-name": "Kirin Radio",
                "icy-genre": "J-Pop",
                "icy-br": "320",
                "icy-description": "Music all day",
            }),
            {
                "name": "Kirin Radio",
                "genre": "J-Pop",
                "description": "Music all day",
                "bitrate": 320,
            },
        )
        self.assertIsNone(parse_icy_station_info({}))


class RadioStoreTests(unittest.IsolatedAsyncioTestCase):
    async def test_station_add_list_remove_and_reload_are_per_guild(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "data" / "radio-stations.json"

            async def public_lookup(_host):
                return [{"address": "93.184.216.34"}]

            runtime = RadioRuntime(path, discord_module=FakeDiscord, lookup_host=public_lookup)
            station = await runtime.add_station("guild-a", "Kirin FM", "https://radio.example.com/live")
            self.assertRegex(station["id"], r"^[a-f0-9]{8}$")
            self.assertEqual(runtime.stations("guild-a"), [station])
            self.assertEqual(runtime.stations("guild-b"), [])
            with self.assertRaisesRegex(ValueError, "sudah berada"):
                await runtime.add_station("guild-a", "Duplicate", "https://radio.example.com/live")

            restored = RadioRuntime(path, discord_module=FakeDiscord)
            self.assertEqual(restored.stations("guild-a"), [station])
            self.assertIsNone(restored.remove_station("guild-a", "notfound"))
            self.assertEqual(restored.remove_station("guild-a", station["id"]), station)
            self.assertEqual(restored.stations("guild-a"), [])

    async def test_direct_stream_is_labelled_and_not_saved(self):
        with tempfile.TemporaryDirectory() as directory:
            async def public_lookup(_host):
                return [{"address": "93.184.216.34"}]

            runtime = RadioRuntime(
                Path(directory) / "radio-stations.json",
                discord_module=FakeDiscord,
                lookup_host=public_lookup,
            )
            station = await runtime._resolve_station("guild-a", "https://radio.example.com/live")
            self.assertEqual(station["name"], "Radio: radio.example.com")
            self.assertTrue(station["temporary"])
            self.assertEqual(runtime.stations("guild-a"), [])


class RadioPanelTests(unittest.TestCase):
    def _runtime_session(self):
        runtime = RadioRuntime(Path(tempfile.gettempdir()) / "radio-panel-unit.json", discord_module=FakeDiscord)
        session = RadioSession(
            guild=SimpleNamespace(id="12345678901234567"),
            voice=None,
            station={
                "id": "a1b2c3d4",
                "name": "Kirin FM",
                "url": "https://radio.example.com/live",
                "temporary": False,
            },
            voice_channel_id="22345678901234567",
            owned_connection=False,
            status="LIVE",
            live_since=1_700_000_000,
        )
        return runtime, session

    def test_five_controls_share_one_action_row(self):
        runtime, session = self._runtime_session()
        embed, view = runtime.panel_payload(session)

        self.assertEqual([button.label for button in view.children], ["Pause", "Vol −", "Vol +", "Mute", "Stop"])
        self.assertEqual([button.row for button in view.children], [0, 0, 0, 0, 0])
        self.assertEqual(
            [button.custom_id for button in view.children],
            [
                "kirin_radio_py:pause:12345678901234567",
                "kirin_radio_py:volume_down:12345678901234567",
                "kirin_radio_py:volume_up:12345678901234567",
                "kirin_radio_py:mute:12345678901234567",
                "kirin_radio_py:stop:12345678901234567",
            ],
        )
        self.assertEqual(embed.title, "KIRIN RADIO • LIVE PLAYER")
        self.assertIsInstance(embed.timestamp, datetime)
        self.assertIsNone(embed.thumbnail)
        self.assertEqual(
            next(field["value"] for field in embed.fields if field["name"] == "STATION"),
            "Saved Station · ID: a1b2c3d4",
        )

    def test_direct_stream_and_stopped_panel_state(self):
        runtime, session = self._runtime_session()
        session.station["temporary"] = True
        embed, view = runtime.panel_payload(session, stopped=True)
        self.assertEqual(
            next(field["value"] for field in embed.fields if field["name"] == "STATION"),
            "Direct Stream",
        )
        self.assertTrue(all(button.disabled for button in view.children))
        self.assertEqual(embed.title, "KIRIN RADIO • SESSION ENDED")
        self.assertIn("Sesi radio tamat", embed.description)
        self.assertIn("Radio dihentikan", embed.description)
        self.assertEqual(
            next(field["value"] for field in embed.fields if field["name"] == "STATUS"),
            "SESI TAMAT",
        )
        self.assertEqual(
            next(field["name"] for field in embed.fields if field["name"] in {"NOW PLAYING", "LAST TRACK"}),
            "LAST TRACK",
        )
        self.assertEqual(
            next(field["value"] for field in embed.fields if field["name"] == "LAST TRACK"),
            "Tiada metadata lagu direkodkan.",
        )


class RadioPanelStopTests(unittest.IsolatedAsyncioTestCase):
    async def test_stop_edits_existing_panel_to_session_ended(self):
        runtime = RadioRuntime(
            Path(tempfile.gettempdir()) / "radio-stop-panel-unit.json",
            discord_module=FakeDiscord,
        )
        session = RadioSession(
            guild=SimpleNamespace(id="52345678901234567"),
            voice=None,
            station={
                "id": "a1b2c3d4",
                "name": "Kirin FM",
                "url": "https://radio.example.com/live",
                "temporary": False,
            },
            voice_channel_id="62345678901234567",
            owned_connection=False,
            status="LIVE",
            live_since=1_700_000_000,
        )

        class FakePanelMessage:
            embed = None
            view = None

            async def edit(self, *, embed, view):
                self.embed = embed
                self.view = view

        message = FakePanelMessage()
        session.panel_message = message
        runtime.sessions[str(session.guild.id)] = session

        self.assertTrue(await runtime.stop(session.guild.id))
        self.assertEqual(message.embed.title, "KIRIN RADIO • SESSION ENDED")
        self.assertIn("Sesi radio tamat", message.embed.description)
        self.assertTrue(all(button.disabled for button in message.view.children))


class RadioArtworkTests(unittest.IsolatedAsyncioTestCase):
    def _session(self):
        return RadioSession(
            guild=SimpleNamespace(id="32345678901234567"),
            voice=None,
            station={
                "id": "a1b2c3d4",
                "name": "Kirin FM",
                "url": "https://radio.example.com/live",
                "temporary": False,
            },
            voice_channel_id="42345678901234567",
            owned_connection=False,
            status="LIVE",
        )

    async def test_icy_metadata_lookup_sets_trusted_embed_thumbnail(self):
        calls = []

        async def artwork_lookup(artist, title):
            calls.append((artist, title))
            return {
                "url": "https://is1-ssl.mzstatic.com/image/600x600bb.jpg",
                "album": "25",
                "artist": artist,
                "title": title,
            }

        runtime = RadioRuntime(
            Path(tempfile.gettempdir()) / "radio-artwork-unit.json",
            discord_module=FakeDiscord,
            artwork_lookup=artwork_lookup,
        )
        session = self._session()
        runtime.sessions[str(session.guild.id)] = session
        runtime._accept_metadata(
            session,
            {"stream_title": "Adele - Hello", "artist": "Adele", "title": "Hello"},
        )
        artwork_task = session.artwork_task
        self.assertIsNotNone(artwork_task)
        await artwork_task

        self.assertEqual(calls, [("Adele", "Hello")])
        self.assertEqual(session.artwork_status, "available")
        embed, _view = runtime.panel_payload(session)
        self.assertEqual(embed.thumbnail, "https://is1-ssl.mzstatic.com/image/600x600bb.jpg")

    async def test_title_only_metadata_can_still_resolve_artwork(self):
        calls = []

        async def artwork_lookup(artist, title):
            calls.append((artist, title))
            return {
                "url": "https://is1-ssl.mzstatic.com/image/600x600bb.jpg",
                "album": "25",
                "artist": "Adele",
                "title": title,
            }

        runtime = RadioRuntime(
            Path(tempfile.gettempdir()) / "radio-artwork-title-only.json",
            discord_module=FakeDiscord,
            artwork_lookup=artwork_lookup,
        )
        session = self._session()
        runtime.sessions[str(session.guild.id)] = session
        runtime._accept_metadata(
            session,
            {"stream_title": "Hello", "artist": "", "title": "Hello"},
        )
        artwork_task = session.artwork_task
        self.assertIsNotNone(artwork_task)
        await artwork_task

        self.assertEqual(calls, [("", "Hello")])
        self.assertEqual(session.artwork_status, "available")
        self.assertTrue(is_trusted_artwork_url(session.artwork["url"]))

    async def test_untrusted_artwork_url_is_never_attached(self):
        async def artwork_lookup(_artist, _title):
            return {
                "url": "https://example.com/fake-cover.jpg",
                "album": "",
                "artist": "Adele",
                "title": "Hello",
            }

        runtime = RadioRuntime(
            Path(tempfile.gettempdir()) / "radio-artwork-untrusted.json",
            discord_module=FakeDiscord,
            artwork_lookup=artwork_lookup,
        )
        session = self._session()
        runtime.sessions[str(session.guild.id)] = session
        runtime._accept_metadata(
            session,
            {"stream_title": "Adele - Hello", "artist": "Adele", "title": "Hello"},
        )
        artwork_task = session.artwork_task
        self.assertIsNotNone(artwork_task)
        await artwork_task

        self.assertIsNone(session.artwork)
        embed, _view = runtime.panel_payload(session)
        self.assertIsNone(embed.thumbnail)


class MusicRadioIsolationTests(unittest.IsolatedAsyncioTestCase):
    async def test_music_audio_controls_are_blocked_while_radio_is_active(self):
        player = DiscordMusicPlayer.__new__(DiscordMusicPlayer)
        player._external_audio_guard = lambda guild_id: guild_id == "guild-a"
        guild = SimpleNamespace(id="guild-a")
        for method, args in (
            (player.pause, (guild,)),
            (player.resume, (guild,)),
            (player.skip, (guild,)),
            (player.previous, (guild,)),
            (player.set_volume, (guild, 80)),
            (player.stop, (guild,)),
        ):
            with self.subTest(method=method.__name__):
                with self.assertRaisesRegex(RuntimeError, "Kirin Radio sedang aktif"):
                    await method(*args)


if __name__ == "__main__":
    unittest.main()
