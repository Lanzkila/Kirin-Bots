from __future__ import annotations

import asyncio
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock
from types import SimpleNamespace

from runtime.music_player import DiscordMusicPlayer
from runtime.music_queue import MusicQueueManager
from storage.music_store import MusicStore


class FakeAudioSource:
    def __init__(self, url, **kwargs):
        self.url = url
        self.options = kwargs
        self.cleaned = False

    def cleanup(self):
        self.cleaned = True


class FakeVoiceClient:
    def __init__(self, channel):
        self.channel = channel
        self.connected = True
        self.playing = False
        self.paused = False
        self.source = None
        self.after = None
        self.play_calls = []

    def is_connected(self):
        return self.connected

    def is_playing(self):
        return self.playing

    def is_paused(self):
        return self.paused

    def play(self, source, *, after, signal_type="audio"):
        if self.playing or self.paused:
            raise RuntimeError("Already playing")
        self.source = source
        self.after = after
        self.playing = True
        self.play_calls.append({"source": source, "signal_type": signal_type})

    def pause(self):
        if self.playing:
            self.playing = False
            self.paused = True

    def resume(self):
        if self.paused:
            self.paused = False
            self.playing = True

    def stop(self):
        callback = self.after
        self.after = None
        self.playing = False
        self.paused = False
        self.source = None
        if callback:
            callback(None)

    async def move_to(self, channel):
        self.channel = channel

    async def disconnect(self, *, force=False):
        self.connected = False
        self.stop()


class FakeVoiceChannel:
    def __init__(self, guild, channel_id):
        self.guild = guild
        self.id = channel_id
        self.permissions = SimpleNamespace(connect=True, speak=True)
        self.members = []

    def permissions_for(self, _member):
        return self.permissions

    async def connect(self, *, timeout, reconnect):
        self.guild.voice_client = FakeVoiceClient(self)
        return self.guild.voice_client


class FakeGuild:
    def __init__(self, guild_id="guild-1"):
        self.id = guild_id
        self.me = object()
        self.voice_client = None
        self.voice_state_updates = []

    async def change_voice_state(self, *, channel, self_deaf=False, self_mute=False):
        self.voice_state_updates.append({
            "channel": channel,
            "self_deaf": self_deaf,
            "self_mute": self_mute,
        })


class FakeYtDlp:
    def __init__(self, failures=None):
        self.failures = set(failures or ())
        self.calls = []
        self.search_results = []
        self.search_calls = []
        self.search_started = None
        self.search_release = None
        self.playlist_calls = []
        self.playlist_info = {
            "title": "Test Playlist",
            "url": "https://www.youtube.com/playlist?list=PLtest123",
            "thumbnail": "https://i.ytimg.com/vi/test123/hqdefault.jpg",
            "tracks": [],
        }

    async def fetch_playlist(self, source, requester_id):
        self.playlist_calls.append((source, requester_id))
        return dict(self.playlist_info)

    async def fetch_audio_url(self, source):
        self.calls.append(source)
        if source in self.failures:
            raise RuntimeError("simulated extraction failure")
        return f"https://cdn.example.test/{source.rsplit('=', 1)[-1]}.opus"

    async def search_candidates(self, query, requester_id, limit=5):
        self.search_calls.append((query, requester_id, limit))
        if self.search_started is not None:
            self.search_started.set()
        if self.search_release is not None:
            await self.search_release.wait()
        return list(self.search_results[:limit])


def make_tracks(count=2):
    return [
        {
            "url": f"https://youtube.com/watch?v=track{index:02d}",
            "title": f"Track {index}",
            "duration": 180,
            "author": "Artist",
        }
        for index in range(count)
    ]


class DiscordMusicPlayerTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.store = MusicStore(Path(self.temp.name) / "music.json")
        self.queue = MusicQueueManager(self.store)
        self.ytdlp = FakeYtDlp()
        self.sources = []
        self.settings = {}

        def source_factory(url, **kwargs):
            source = FakeAudioSource(url, **kwargs)
            self.sources.append(source)
            return source

        self.source_factory = source_factory
        self.player = DiscordMusicPlayer(
            self.queue, self.ytdlp, source_factory=self.source_factory,
            settings_provider=lambda _guild_id: self.settings,
        )
        self.guild = FakeGuild()
        self.voice_channel = FakeVoiceChannel(self.guild, "voice-1")
        self.guild.channels = [self.voice_channel]
        self.author = SimpleNamespace(
            id="user-1",
            voice=SimpleNamespace(channel=self.voice_channel),
        )
        self.context = SimpleNamespace(
            guild=self.guild,
            author=self.author,
            channel=SimpleNamespace(id="text-1"),
        )

    async def asyncTearDown(self):
        await self.player.shutdown()
        self.temp.cleanup()

    async def _finish_current(self):
        voice = self.guild.voice_client
        callback = voice.after
        self.assertIsNotNone(callback)
        voice.after = None
        voice.playing = False
        voice.source = None
        callback(None)
        await self._wait_until_playing("Track 1")

    async def _wait_until_playing(self, title: str, *, source_count: int | None = None):
        async def condition():
            deadline = asyncio.get_running_loop().time() + 3.0
            while asyncio.get_running_loop().time() < deadline:
                snapshot = await self.queue.snapshot(self.guild.id)
                voice = self.guild.voice_client
                enough_sources = source_count is None or len(self.sources) >= source_count
                if (
                    snapshot["current"] is not None
                    and snapshot["current"]["title"] == title
                    and snapshot["state"] == "playing"
                    and voice is not None
                    and voice.is_playing()
                    and enough_sources
                ):
                    return
                await asyncio.sleep(0.01)
            raise AssertionError(f"{title} mesti mula dimainkan dalam 3 saat.")

        await asyncio.wait_for(condition(), timeout=3.2)

    async def test_playlist_request_preserves_metadata_and_enqueues_tracks_in_order(self):
        source = "https://www.youtube.com/playlist?list=PLtest123"
        self.ytdlp.playlist_info = {
            "title": "Kirin Favorites",
            "url": source,
            "thumbnail": "https://i.ytimg.com/vi/test123/hqdefault.jpg",
            "tracks": make_tracks(2),
        }

        result = await self.player.request(self.context, source)
        snapshot = await self.queue.snapshot(self.guild.id)

        self.assertEqual(self.ytdlp.playlist_calls, [(source, "user-1")])
        self.assertEqual(result["kind"], "played")
        self.assertEqual(result["track"]["title"], "Track 0")
        self.assertEqual(result["playlist"], {
            "title": "Kirin Favorites",
            "url": source,
            "thumbnail": "https://i.ytimg.com/vi/test123/hqdefault.jpg",
            "count": 2,
        })
        self.assertEqual(snapshot["current"]["title"], "Track 0")
        self.assertEqual([item["title"] for item in snapshot["queue"]], ["Track 1"])
        self.assertTrue(self.guild.voice_client.is_playing())

    async def test_enqueue_connects_and_advances_tracks_from_voice_callback(self):
        queued = await self.player.enqueue_tracks(self.context, make_tracks(2))
        voice = self.guild.voice_client
        self.assertEqual(len(queued), 2)
        self.assertTrue(voice.is_playing())
        self.assertEqual(voice.source.url, "https://cdn.example.test/track00.opus")
        self.assertEqual(voice.play_calls[0]["signal_type"], "music")
        self.assertEqual(self.guild.voice_state_updates[-1]["self_deaf"], True)

        await self._finish_current()
        snapshot = await self.queue.snapshot(self.guild.id)
        self.assertEqual(snapshot["current"]["title"], "Track 1")
        self.assertTrue(self.guild.voice_client.is_playing())
        self.assertEqual(len(self.sources), 2)

    async def test_connect_moves_existing_voice_client_and_retains_self_deaf(self):
        await self.player.connect(self.guild, self.voice_channel)
        next_channel = FakeVoiceChannel(self.guild, "voice-2")
        moved = await self.player.connect(self.guild, next_channel)

        self.assertIs(moved, self.guild.voice_client)
        self.assertEqual(moved.channel.id, "voice-2")
        self.assertEqual(len(self.guild.voice_state_updates), 2)
        self.assertTrue(all(item["self_deaf"] for item in self.guild.voice_state_updates))
        self.assertEqual(
            (await self.queue.snapshot(self.guild.id))["voiceChannelId"],
            "voice-2",
        )

    async def test_pause_resume_and_skip_move_to_next_track(self):
        await self.player.enqueue_tracks(self.context, make_tracks(2))
        self.assertTrue(await self.player.pause(self.guild))
        self.assertTrue(self.guild.voice_client.is_paused())
        self.assertTrue(await self.player.resume(self.guild))
        self.assertTrue(self.guild.voice_client.is_playing())

        self.assertTrue(await self.player.skip(self.guild))
        await self._wait_until_playing("Track 1")
        snapshot = await self.queue.snapshot(self.guild.id)
        self.assertEqual(snapshot["current"]["title"], "Track 1")
        self.assertTrue(self.guild.voice_client.is_playing())

    async def test_unavailable_track_is_skipped_without_blocking_the_remaining_queue(self):
        rows = make_tracks(2)
        self.ytdlp.failures.add(rows[0]["url"])
        await self.player.enqueue_tracks(self.context, rows)

        snapshot = await self.queue.snapshot(self.guild.id)
        self.assertEqual(snapshot["current"]["title"], "Track 1")
        self.assertTrue(self.guild.voice_client.is_playing())
        self.assertEqual(len(self.sources), 1)

    async def test_volume_change_restarts_at_saved_position_with_new_volume(self):
        await self.player.enqueue_tracks(self.context, make_tracks(1))
        await asyncio.sleep(0.03)
        volume = await self.player.set_volume(self.guild, 90)
        await self._wait_until_playing("Track 0", source_count=2)

        self.assertEqual(volume, 90)
        self.assertEqual(len(self.sources), 2)
        self.assertEqual(self.sources[-1].options["volume"], 90)
        self.assertGreaterEqual(self.sources[-1].options["seek_seconds"], 0)
        self.assertTrue(self.guild.voice_client.is_playing())

    async def test_volume_change_while_paused_keeps_pause_and_saved_position(self):
        await self.player.enqueue_tracks(self.context, make_tracks(1))
        await asyncio.sleep(0.05)
        self.assertTrue(await self.player.pause(self.guild))
        before = await self.queue.snapshot(self.guild.id)
        self.assertTrue(before["paused"])
        self.assertTrue(self.guild.voice_client.is_paused())

        volume = await self.player.set_volume(self.guild, 90)

        async def wait_for_paused_rebuild():
            deadline = asyncio.get_running_loop().time() + 3.0
            while asyncio.get_running_loop().time() < deadline:
                snapshot = await self.queue.snapshot(self.guild.id)
                voice = self.guild.voice_client
                if (
                    len(self.sources) >= 2
                    and voice is not None
                    and voice.is_paused()
                    and snapshot["paused"]
                ):
                    return snapshot
                await asyncio.sleep(0.01)
            raise AssertionError("Volume rebuild mesti mengekalkan keadaan pause.")

        after = await asyncio.wait_for(wait_for_paused_rebuild(), timeout=3.2)
        expected_offset = float(int(before["position"]))

        self.assertEqual(volume, 90)
        self.assertEqual(self.sources[-1].options["volume"], 90)
        self.assertEqual(self.sources[-1].options["seek_seconds"], expected_offset)
        self.assertEqual(after["current"]["title"], "Track 0")
        self.assertTrue(after["paused"])
        self.assertTrue(self.guild.voice_client.is_paused())
        self.assertGreaterEqual(after["position"], expected_offset)

    async def test_automatic_track_advance_refreshes_presence_without_panel_manager(self):
        presence_refresh = AsyncMock()
        self.player.set_presence_listener(presence_refresh)

        await self.player.enqueue_tracks(self.context, make_tracks(2))
        await self._wait_until_playing("Track 0")
        # Drain the initial join/start notifications before measuring automatic advance.
        await asyncio.sleep(0.05)
        presence_refresh.reset_mock()

        await self._finish_current()

        async def wait_for_presence_and_playing_state():
            deadline = asyncio.get_running_loop().time() + 3.0
            while asyncio.get_running_loop().time() < deadline:
                snapshot = self.queue.presence_snapshot_cached()
                if (
                    presence_refresh.await_count >= 1
                    and snapshot["state"] == "playing"
                    and snapshot["title"] == "Track 1"
                ):
                    return snapshot
                await asyncio.sleep(0.01)
            raise AssertionError(
                "Presence mesti refresh selepas Track 1 benar-benar berstatus playing."
            )

        snapshot = await asyncio.wait_for(
            wait_for_presence_and_playing_state(),
            timeout=3.2,
        )
        self.assertGreaterEqual(presence_refresh.await_count, 1)
        self.assertEqual(snapshot["state"], "playing")
        self.assertEqual(snapshot["title"], "Track 1")

    async def test_voice_callback_error_skips_failed_track_and_advances(self):
        await self.player.enqueue_tracks(self.context, make_tracks(2))
        voice = self.guild.voice_client
        callback = voice.after
        self.assertIsNotNone(callback)
        voice.after = None
        voice.playing = False
        voice.source = None
        callback(RuntimeError("simulated FFmpeg failure"))
        await self._wait_until_playing("Track 1")

        snapshot = await self.queue.snapshot(self.guild.id)
        self.assertEqual(snapshot["current"]["title"], "Track 1")
        self.assertTrue(voice.is_playing())
        self.assertEqual(snapshot["history"], [])

    async def test_skip_during_extraction_ignores_the_stale_audio_source(self):
        class BlockingYtDlp(FakeYtDlp):
            def __init__(self):
                super().__init__()
                self.started = asyncio.Event()
                self.release = asyncio.Event()
                self.calls = 0

            async def fetch_audio_url(self, source):
                self.calls += 1
                if self.calls == 1:
                    self.started.set()
                    await self.release.wait()
                return f"https://cdn.example.test/{source.rsplit('=', 1)[-1]}.opus"

        delayed = BlockingYtDlp()
        player = DiscordMusicPlayer(
            self.queue, delayed, source_factory=self.source_factory
        )
        pending = asyncio.create_task(player.enqueue_tracks(self.context, make_tracks(2)))
        await asyncio.wait_for(delayed.started.wait(), timeout=2)

        self.assertTrue(await player.skip(self.guild))
        snapshot = await self.queue.snapshot(self.guild.id)
        self.assertEqual(snapshot["current"]["title"], "Track 1")
        self.assertTrue(self.guild.voice_client.is_playing())

        delayed.release.set()
        await pending
        snapshot = await self.queue.snapshot(self.guild.id)
        self.assertEqual(snapshot["current"]["title"], "Track 1")
        self.assertTrue(self.guild.voice_client.is_playing())
        self.assertEqual(len(self.sources), 2)
        self.assertFalse(self.sources[0].cleaned)
        self.assertTrue(self.sources[-1].cleaned)
        await player.shutdown()

    async def test_autoplay_finds_and_starts_a_fresh_track_when_queue_ends(self):
        self.ytdlp.search_results = [{
            "url": "https://youtube.com/watch?v=autoplay001",
            "title": "Autoplay Result",
            "author": "Another Artist",
            "duration": 210,
        }]
        await self.queue.set_autoplay(self.guild.id, True)
        await self.player.enqueue_tracks(self.context, make_tracks(1))

        voice = self.guild.voice_client
        callback = voice.after
        voice.after = None
        voice.playing = False
        voice.source = None
        callback(None)

        await self._wait_until_playing("Autoplay Result", source_count=2)
        snapshot = await self.queue.snapshot(self.guild.id)
        self.assertEqual(snapshot["current"]["title"], "Autoplay Result")
        self.assertEqual(snapshot["current"]["requester"], "user-1")
        self.assertEqual(self.ytdlp.search_calls, [("Track 0 Artist audio", "user-1", 5)])

    async def test_autoplay_does_not_repeat_current_or_recent_history(self):
        self.ytdlp.search_results = [make_tracks(1)[0]]
        await self.queue.set_autoplay(self.guild.id, True)
        await self.player.enqueue_tracks(self.context, make_tracks(1))

        voice = self.guild.voice_client
        callback = voice.after
        voice.after = None
        voice.playing = False
        voice.source = None
        callback(None)

        await asyncio.sleep(0.05)
        pending = tuple(self.player._background_tasks)
        if pending:
            await asyncio.gather(*pending)
        snapshot = await self.queue.snapshot(self.guild.id)
        self.assertIsNone(snapshot["current"])
        self.assertEqual(snapshot["queue"], [])
        self.assertEqual(len(self.ytdlp.search_calls), 1)

    async def test_autoplay_yields_to_manual_request_added_during_search(self):
        started = asyncio.Event()
        release = asyncio.Event()
        self.ytdlp.search_started = started
        self.ytdlp.search_release = release
        self.ytdlp.search_results = [{
            "url": "https://youtube.com/watch?v=autoplay002",
            "title": "Autoplay Result",
            "author": "Another Artist",
            "duration": 210,
        }]
        await self.queue.set_autoplay(self.guild.id, True)
        await self.player.enqueue_tracks(self.context, make_tracks(1))

        voice = self.guild.voice_client
        callback = voice.after
        voice.after = None
        voice.playing = False
        voice.source = None
        callback(None)
        await asyncio.wait_for(started.wait(), timeout=2.0)

        manual_track = {
            "url": "https://youtube.com/watch?v=manual003",
            "title": "Manual Priority",
            "author": "User Choice",
            "duration": 190,
        }
        await self.player.enqueue_tracks(self.context, [manual_track])
        release.set()

        await self._wait_until_playing("Manual Priority", source_count=2)
        snapshot = await self.queue.snapshot(self.guild.id)
        self.assertEqual(snapshot["current"]["title"], "Manual Priority")
        self.assertEqual(snapshot["queue"], [])

    async def test_permission_check_and_stop_disconnect(self):
        self.voice_channel.permissions.speak = False
        with self.assertRaisesRegex(PermissionError, "Speak"):
            await self.player.enqueue_tracks(self.context, make_tracks(1))

        self.voice_channel.permissions.speak = True
        await self.player.enqueue_tracks(self.context, make_tracks(1))
        self.assertTrue(await self.player.stop(self.guild, disconnect=True))
        self.assertFalse(self.guild.voice_client.is_connected())
        snapshot = await self.queue.snapshot(self.guild.id)
        self.assertIsNone(snapshot["current"])
        self.assertEqual(snapshot["queue"], [])


    async def test_cancel_request_removes_a_queued_track_without_interrupting_current(self):
        queued = await self.player.enqueue_tracks(self.context, make_tracks(2))
        before = await self.queue.snapshot(self.guild.id)
        self.assertEqual(before["current"]["requestId"], queued[0]["requestId"])
        self.assertEqual(before["queue"][0]["requestId"], queued[1]["requestId"])

        result = await self.player.cancel_request(self.guild, queued[1]["requestId"])
        after = await self.queue.snapshot(self.guild.id)

        self.assertFalse(result["current"])
        self.assertEqual(result["track"]["requestId"], queued[1]["requestId"])
        self.assertEqual(after["current"]["requestId"], queued[0]["requestId"])
        self.assertEqual(after["queue"], [])
        self.assertTrue(self.guild.voice_client.is_playing())

    async def test_cancel_request_stops_only_the_target_current_track_without_history(self):
        queued = await self.player.enqueue_tracks(self.context, make_tracks(2))

        result = await self.player.cancel_request(self.guild, queued[0]["requestId"])
        await self._wait_until_playing("Track 1")
        after = await self.queue.snapshot(self.guild.id)

        self.assertTrue(result["current"])
        self.assertEqual(after["current"]["title"], "Track 1")
        self.assertFalse(any(item.get("title") == "Track 0" for item in after["history"]))

    async def test_cancel_request_returns_none_when_request_is_no_longer_present(self):
        await self.player.enqueue_tracks(self.context, make_tracks(1))

        result = await self.player.cancel_request(self.guild, "missing-request")

        self.assertIsNone(result)
        self.assertTrue(self.guild.voice_client.is_playing())

    async def test_previous_replays_last_track_and_keeps_active_track_queued(self):
        await self.player.enqueue_tracks(self.context, make_tracks(2))
        await self._finish_current()

        self.assertTrue(await self.player.previous(self.guild))
        await self._wait_until_playing("Track 0", source_count=3)
        snapshot = await self.queue.snapshot(self.guild.id)

        self.assertEqual(snapshot["current"]["title"], "Track 0")
        self.assertEqual(snapshot["queue"][0]["title"], "Track 1")

    async def test_shutdown_checkpoints_session_without_clearing_queue(self):
        await self.player.enqueue_tracks(self.context, make_tracks(2))
        voice = self.guild.voice_client

        await self.player.shutdown()

        saved = self.store.get_session(self.guild.id)
        self.assertIsNotNone(saved)
        self.assertEqual(saved["current"]["title"], "Track 0")
        self.assertEqual(saved["queue"][0]["title"], "Track 1")
        self.assertFalse(voice.is_connected())
        snapshot = await self.queue.snapshot(self.guild.id)
        self.assertEqual(snapshot["current"]["title"], "Track 0")
        self.assertEqual(snapshot["queue"][0]["title"], "Track 1")

    async def test_manage_channels_alone_is_not_a_privileged_music_member(self):
        member = SimpleNamespace(
            roles=[],
            guild_permissions=SimpleNamespace(
                manage_guild=False,
                manage_channels=True,
                manage_messages=False,
            ),
        )
        self.assertFalse(
            self.player._privileged_member(member, {"djRoleId": "dj-role"})
        )

        member.guild_permissions.manage_messages = True
        self.assertTrue(
            self.player._privileged_member(member, {"djRoleId": "dj-role"})
        )

    async def test_restore_last_session_restores_position_and_paused_state(self):
        self.store.save_last_session(self.guild.id, {
            "voiceChannelId": "voice-1",
            "textChannelId": "text-1",
            "current": make_tracks(1)[0],
            "queue": make_tracks(2)[1:],
            "position": 42.0,
            "paused": True,
            "volume": 85,
            "loop": True,
            "autoplay": False,
        })

        restored = await self.player.restore_last_session(
            self.guild, member=self.author, text_channel_id="text-1"
        )
        snapshot = await self.queue.snapshot(self.guild.id)

        self.assertEqual(restored["current"]["title"], "Track 0")
        self.assertEqual(snapshot["state"], "paused")
        self.assertTrue(snapshot["paused"])
        self.assertEqual(
            self.guild.voice_client.play_calls[-1]["source"].options["seek_seconds"],
            42.0,
        )
        self.assertAlmostEqual(snapshot["position"], 42.0, delta=0.5)
        self.assertEqual(snapshot["volume"], 85)
        self.assertTrue(snapshot["loop"])
        self.assertTrue(self.guild.voice_client.is_paused())


    async def test_manual_session_restore_obeys_request_channel_policy(self):
        self.settings["requestChannelId"] = "music-room"
        self.store.save_last_session(self.guild.id, {
            "voiceChannelId": "voice-1",
            "textChannelId": "music-room",
            "current": make_tracks(1)[0],
            "queue": [],
            "position": 0,
            "paused": False,
            "volume": 70,
        })

        with self.assertRaisesRegex(PermissionError, "music-room"):
            await self.player.restore_last_session(
                self.guild,
                member=self.author,
                text_channel_id="general",
            )

        self.assertIsNone(self.guild.voice_client)
        restored = await self.player.restore_last_session(
            self.guild,
            member=self.author,
            text_channel_id="music-room",
        )
        self.assertEqual(restored["current"]["title"], "Track 0")
        self.assertTrue(self.guild.voice_client.is_playing())

    async def test_automatic_247_restore_bypasses_manual_request_channel_guard(self):
        self.settings.update({
            "requestChannelId": "music-room",
            "twentyFourSeven": True,
        })
        self.store.save_last_session(self.guild.id, {
            "voiceChannelId": "voice-1",
            "textChannelId": "music-room",
            "current": make_tracks(1)[0],
            "queue": [],
            "position": 0,
            "paused": False,
            "volume": 70,
        })

        restored = await self.player.restore_last_session(
            self.guild,
            member=None,
            text_channel_id="startup",
            automatic=True,
        )

        self.assertEqual(restored["current"]["title"], "Track 0")
        self.assertTrue(self.guild.voice_client.is_playing())

    async def test_live_session_restore_restarts_at_zero_without_stale_seek_offset(self):
        self.store.save_last_session(self.guild.id, {
            "voiceChannelId": "voice-1",
            "textChannelId": "text-1",
            "current": {
                "url": "https://youtube.com/watch?v=live0000001",
                "title": "Live Stream",
                "duration": 0,
            },
            "queue": [],
            "position": 47.5,
            "paused": False,
            "volume": 70,
        })

        await self.player.restore_last_session(
            self.guild, member=self.author, text_channel_id="text-1"
        )

        snapshot = await self.queue.snapshot(self.guild.id)
        self.assertEqual(snapshot["current"]["title"], "Live Stream")
        self.assertEqual(self.sources[-1].options["seek_seconds"], 0.0)
        self.assertLess(snapshot["position"], 1.0)
        self.assertTrue(self.guild.voice_client.is_playing())

    async def test_completed_vod_session_restores_from_zero_not_the_end_offset(self):
        self.store.save_last_session(self.guild.id, {
            "voiceChannelId": "voice-1",
            "textChannelId": "text-1",
            "current": {
                "url": "https://youtube.com/watch?v=completed0001",
                "title": "Completed Video",
                "duration": 180,
            },
            "queue": [],
            "position": 179.5,
            "paused": False,
            "volume": 70,
        })

        await self.player.restore_last_session(
            self.guild, member=self.author, text_channel_id="text-1"
        )

        snapshot = await self.queue.snapshot(self.guild.id)
        self.assertEqual(self.sources[-1].options["seek_seconds"], 0.0)
        self.assertLess(snapshot["position"], 1.0)
        self.assertTrue(self.guild.voice_client.is_playing())

    async def test_vote_skip_requires_distinct_human_votes_and_skips_at_half_threshold(self):
        self.settings["voteSkip"] = True
        second = SimpleNamespace(
            id="user-2",
            user=SimpleNamespace(bot=False),
            voice=SimpleNamespace(channel=self.voice_channel),
        )
        self.voice_channel.members = [
            self.author, second,
            SimpleNamespace(id="user-3", user=SimpleNamespace(bot=False)),
            SimpleNamespace(id="user-4", user=SimpleNamespace(bot=False)),
        ]
        await self.player.enqueue_tracks(self.context, make_tracks(2))

        first_vote = await self.player.vote_skip(self.guild, self.author)
        duplicate_vote = await self.player.vote_skip(self.guild, self.author)
        self.assertEqual(first_vote["votes"], 1)
        self.assertEqual(first_vote["needed"], 2)
        self.assertEqual(duplicate_vote["votes"], 1)
        self.assertFalse(duplicate_vote["skipped"])

        final_vote = await self.player.vote_skip(self.guild, second)
        self.assertTrue(final_vote["skipped"])
        self.assertEqual(final_vote["votes"], 2)
        await self._wait_until_playing("Track 1")

    async def test_vote_skip_rejects_members_outside_the_bot_voice_channel(self):
        self.settings["voteSkip"] = True
        await self.player.enqueue_tracks(self.context, make_tracks(1))
        outsider = SimpleNamespace(
            id="user-outside",
            voice=SimpleNamespace(channel=SimpleNamespace(id="voice-elsewhere")),
        )
        with self.assertRaisesRegex(ValueError, "voice channel yang sama"):
            await self.player.vote_skip(self.guild, outsider)

    async def test_idle_disconnect_disconnects_empty_queue_when_not_in_247(self):
        self.settings.update({"idleMinutes": 5, "twentyFourSeven": False})
        await self.player.connect(self.guild, self.voice_channel)
        original_sleep = asyncio.sleep

        async def immediate_sleep(_delay):
            await original_sleep(0)

        from unittest.mock import patch
        with patch("runtime.music_player.asyncio.sleep", new=immediate_sleep):
            self.player._schedule_idle_disconnect(self.guild, reason="queue")
            task = self.player._idle_tasks["guild-1"]
            await task

        self.assertFalse(self.guild.voice_client.is_connected())
        self.assertNotIn("guild-1", self.player._idle_tasks)

    async def test_connect_stores_voice_and_text_context_without_an_active_queue(self):
        await self.player.connect(self.guild, self.voice_channel, text_channel_id="text-1")

        snapshot = await self.queue.snapshot(self.guild.id)
        self.assertEqual(snapshot["voiceChannelId"], "voice-1")
        self.assertEqual(snapshot["textChannelId"], "text-1")
        self.assertIsNone(snapshot["current"])
        self.assertEqual(snapshot["queue"], [])

    async def test_voice_empty_event_disconnects_idle_join_after_timeout(self):
        self.settings.update({"idleMinutes": 5, "twentyFourSeven": False})
        self.author.guild = self.guild
        await self.player.connect(self.guild, self.voice_channel, text_channel_id="text-1")
        self.voice_channel.members = []

        original_sleep = asyncio.sleep

        async def immediate_sleep(_delay):
            await original_sleep(0)

        from unittest.mock import patch
        with patch("runtime.music_player.asyncio.sleep", new=immediate_sleep):
            await self.player.on_voice_state_update(
                self.author,
                SimpleNamespace(channel=self.voice_channel),
                SimpleNamespace(channel=None),
            )
            task = self.player._idle_tasks["guild-1"]
            await task

        self.assertFalse(self.guild.voice_client.is_connected())
        self.assertIsNone((await self.queue.snapshot(self.guild.id))["voiceChannelId"])
        self.assertNotIn("guild-1", self.player._idle_tasks)

    async def test_returning_human_restarts_queue_idle_timer_when_queue_is_empty(self):
        self.settings.update({"idleMinutes": 5, "twentyFourSeven": False})
        self.author.guild = self.guild
        await self.player.connect(self.guild, self.voice_channel, text_channel_id="text-1")
        release = asyncio.Event()

        async def held_sleep(_delay):
            await release.wait()

        from unittest.mock import patch
        with patch("runtime.music_player.asyncio.sleep", new=held_sleep):
            self.voice_channel.members = []
            await self.player.on_voice_state_update(
                self.author,
                SimpleNamespace(channel=self.voice_channel),
                SimpleNamespace(channel=None),
            )
            voice_task = self.player._idle_tasks["guild-1"]
            self.assertEqual(self.player._idle_reasons["guild-1"], "voice")

            self.voice_channel.members = [self.author]
            await self.player.on_voice_state_update(
                self.author,
                SimpleNamespace(channel=None),
                SimpleNamespace(channel=self.voice_channel),
            )
            queue_task = self.player._idle_tasks["guild-1"]

            self.assertIsNot(queue_task, voice_task)
            self.assertGreater(voice_task.cancelling(), 0)
            self.assertEqual(self.player._idle_reasons["guild-1"], "queue")

            self.player._cancel_idle("guild-1")
            release.set()
            await asyncio.gather(voice_task, queue_task, return_exceptions=True)

    async def test_stop_preserves_full_pre_stop_session_for_manual_resume(self):
        self.settings.update({"twentyFourSeven": False})
        queued = await self.player.enqueue_tracks(self.context, make_tracks(2))
        await self.queue.set_loop(self.guild.id, True)
        await self.queue.set_autoplay(self.guild.id, True)
        before = await self.queue.snapshot(self.guild.id)

        self.assertEqual(before["current"]["requestId"], queued[0]["requestId"])
        self.assertEqual(before["queue"][0]["requestId"], queued[1]["requestId"])
        self.assertTrue(await self.player.stop(self.guild, disconnect=True))

        active = await self.queue.snapshot(self.guild.id)
        saved = self.store.get_last_session(self.guild.id)

        self.assertIsNone(active["current"])
        self.assertEqual(active["queue"], [])
        self.assertFalse(active["loop"])
        self.assertFalse(active["autoplay"])
        self.assertIsNotNone(saved)
        self.assertEqual(saved["current"]["title"], before["current"]["title"])
        self.assertEqual(saved["current"]["url"], before["current"]["url"])
        self.assertEqual(
            [item["title"] for item in saved["queue"]],
            [item["title"] for item in before["queue"]],
        )
        self.assertEqual(
            [item["url"] for item in saved["queue"]],
            [item["url"] for item in before["queue"]],
        )
        self.assertTrue(saved["loop"])
        self.assertTrue(saved["autoplay"])
        self.assertEqual(saved["voiceChannelId"], "voice-1")

    async def test_stop_on_empty_247_player_resets_modes_without_disconnect(self):
        self.settings.update({"idleMinutes": 5, "twentyFourSeven": True})
        await self.player.connect(self.guild, self.voice_channel)
        await self.queue.set_loop(self.guild.id, True)
        await self.queue.set_autoplay(self.guild.id, True)

        stopped = await self.player.stop(self.guild, disconnect=False)

        snapshot = await self.queue.snapshot(self.guild.id)
        self.assertTrue(stopped)
        self.assertTrue(self.guild.voice_client.is_connected())
        self.assertEqual(snapshot["voiceChannelId"], "voice-1")
        self.assertFalse(snapshot["loop"])
        self.assertFalse(snapshot["autoplay"])
        self.assertFalse(snapshot["paused"])
        self.assertEqual(snapshot["position"], 0.0)
        self.assertEqual(snapshot["state"], "idle")

    async def test_idle_disconnect_is_disabled_by_247_voice(self):
        self.settings.update({"idleMinutes": 5, "twentyFourSeven": True})
        await self.player.connect(self.guild, self.voice_channel)
        self.player._schedule_idle_disconnect(self.guild, reason="queue")
        self.assertNotIn("guild-1", self.player._idle_tasks)
        self.assertTrue(self.guild.voice_client.is_connected())

    async def test_recover_voice_reconnects_and_resumes_from_saved_position(self):
        await self.player.enqueue_tracks(self.context, make_tracks(1))
        await self.queue.mark_playing(self.guild.id)
        await asyncio.sleep(0.03)
        before = await self.queue.snapshot(self.guild.id)
        old_voice = self.guild.voice_client
        old_voice.connected = False

        recovered = await self.player.recover_voice(self.guild, attempts=1)

        self.assertTrue(recovered)
        self.assertIsNot(self.guild.voice_client, old_voice)
        self.assertTrue(self.guild.voice_client.is_playing())
        after = await self.queue.snapshot(self.guild.id)
        # Node.js resumePosition floors valid VOD offsets to whole seconds.
        expected_offset = float(int(before["position"]))
        self.assertEqual(self.sources[-1].options["seek_seconds"], expected_offset)
        self.assertGreaterEqual(after["position"], expected_offset)
        self.assertEqual(after["state"], "playing")



class MusicRadioGuardTests(unittest.IsolatedAsyncioTestCase):
    async def test_music_player_audio_controls_are_blocked_when_radio_is_active(self):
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
