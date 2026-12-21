from __future__ import annotations

import asyncio
import tempfile
import unittest
from pathlib import Path

from runtime.music_queue import MusicQueueManager
from storage.music_store import MusicStore


def tracks(prefix: str, count: int) -> list[dict[str, object]]:
    return [
        {
            "url": f"https://youtube.com/watch?v={prefix}{index:06d}",
            "title": f"{prefix} track {index}",
            "duration": 180,
            "author": "Kirin Artist",
            "source": "YouTube",
        }
        for index in range(count)
    ]


class MusicQueueTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.store = MusicStore(Path(self.temp.name) / "music.json")
        self.manager = MusicQueueManager(self.store)

    async def asyncTearDown(self):
        self.temp.cleanup()

    async def enqueue(self, rows: list[dict[str, object]], **kwargs):
        return await self.manager.enqueue_tracks(
            "guild-1",
            "user-1",
            rows,
            voice_channel_id="voice-1",
            text_channel_id="text-1",
            **kwargs,
        )

    async def test_batch_enqueue_preserves_order_duplicates_and_session_shape(self):
        source = tracks("song", 3)
        source[2] = dict(source[0])
        source.insert(1, {"url": "file:///invalid", "title": "skip this"})
        queued = await self.enqueue(source)

        snapshot = await self.manager.snapshot("guild-1")
        saved = self.store.get_session("guild-1")

        self.assertEqual([item["title"] for item in queued], ["song track 0", "song track 1", "song track 0"])
        self.assertEqual(snapshot["current"]["title"], "song track 0")
        self.assertEqual([item["title"] for item in snapshot["queue"]], ["song track 1", "song track 0"])
        self.assertEqual(len({item["requestId"] for item in queued}), 3)
        self.assertEqual([item["queueNumber"] for item in queued], [1, 2, 3])
        self.assertEqual(snapshot["state"], "buffering")
        self.assertEqual(saved["version"], 2)
        self.assertEqual(saved["voiceChannelId"], "voice-1")
        self.assertEqual(saved["textChannelId"], "text-1")
        self.assertEqual(saved["current"]["title"], "song track 0")
        self.assertEqual(len(saved["queue"]), 2)
        stats = self.store.user_stats("guild-1", "user-1")
        self.assertEqual(stats["requests"], 3)

    async def test_failed_session_write_rolls_back_entire_batch(self):
        def fail_save(*_args):
            raise OSError("simulated disk failure")

        self.store.save_session = fail_save
        with self.assertRaisesRegex(OSError, "simulated disk failure"):
            await self.enqueue(tracks("rollback", 2))

        snapshot = await self.manager.snapshot("guild-1")
        self.assertIsNone(snapshot["current"])
        self.assertEqual(snapshot["queue"], [])
        self.assertIsNone(self.store.get_session("guild-1"))
        self.assertEqual(self.store.user_stats("guild-1", "user-1")["requests"], 0)

    async def test_concurrent_playlist_batches_are_atomic_at_queue_limit(self):
        first, second = await asyncio.gather(
            self.enqueue(tracks("first", 60)),
            self.enqueue(tracks("second", 60)),
            return_exceptions=True,
        )
        results = [first, second]
        successes = [value for value in results if isinstance(value, list)]
        failures = [value for value in results if isinstance(value, Exception)]

        self.assertEqual(len(successes), 1)
        self.assertEqual(len(failures), 1)
        self.assertRegex(str(failures[0]), "Queue penuh")
        snapshot = await self.manager.snapshot("guild-1")
        self.assertEqual(len(snapshot["queue"]), 59)
        self.assertIsNotNone(snapshot["current"])
        self.assertEqual(self.store.user_stats("guild-1", "user-1")["requests"], 60)

    async def test_rejects_missing_voice_empty_batch_and_unsafe_urls(self):
        with self.assertRaisesRegex(ValueError, "voice channel"):
            await self.manager.enqueue_tracks("guild-1", "user-1", tracks("x", 1), voice_channel_id=None)
        with self.assertRaisesRegex(ValueError, "Tiada lagu"):
            await self.enqueue([
                {"url": "file:///etc/passwd", "title": "unsafe"},
                {"url": "javascript:alert(1)", "title": "unsafe"},
            ])
        with self.assertRaisesRegex(ValueError, "Tiada lagu"):
            await self.enqueue([])

    async def test_finish_records_history_and_promotes_next_track(self):
        queued = await self.enqueue(tracks("song", 2))
        await self.manager.mark_playing("guild-1")
        next_track = await self.manager.finish_current("guild-1", elapsed_seconds=12.6)

        self.assertEqual(next_track["requestId"], queued[1]["requestId"])
        snapshot = await self.manager.snapshot("guild-1")
        self.assertEqual(snapshot["state"], "buffering")
        self.assertEqual(snapshot["current"]["requestId"], queued[1]["requestId"])
        self.assertEqual(snapshot["history"][0]["title"], "song track 0")
        stats = self.store.user_stats("guild-1", "user-1")
        self.assertEqual((stats["played"], stats["seconds"]), (1, 13))
        self.assertEqual(len(self.store.history("guild-1")), 1)

    async def test_skip_does_not_record_history_or_played_statistics(self):
        await self.enqueue(tracks("song", 2))
        await self.manager.finish_current("guild-1", elapsed_seconds=5, skipped=True)
        snapshot = await self.manager.snapshot("guild-1")
        self.assertEqual(snapshot["current"]["title"], "song track 1")
        self.assertEqual(snapshot["history"], [])
        stats = self.store.user_stats("guild-1", "user-1")
        self.assertEqual((stats["played"], stats["seconds"]), (0, 0))

    async def test_loop_requeues_completed_track_without_losing_order(self):
        await self.enqueue(tracks("song", 2))
        await self.manager.set_loop("guild-1", True)
        before = await self.manager.snapshot("guild-1")
        next_track = await self.manager.finish_current("guild-1", elapsed_seconds=180)

        self.assertEqual(next_track["title"], before["current"]["title"])
        snapshot = await self.manager.snapshot("guild-1")
        self.assertEqual([item["title"] for item in snapshot["queue"]], ["song track 1"])
        self.assertEqual(snapshot["history"], [])
        self.assertTrue(snapshot["loop"])
        self.assertEqual(self.store.history("guild-1"), [])
        self.assertEqual(self.store.user_stats("guild-1", "user-1")["played"], 1)

    async def test_autoplay_inserts_only_when_enabled_and_queue_is_empty(self):
        await self.enqueue(tracks("original", 1))
        await self.manager.set_autoplay("guild-1", True)
        await self.manager.mark_playing("guild-1")
        self.assertIsNone(await self.manager.finish_current("guild-1", elapsed_seconds=180))

        candidate = {
            "url": "https://youtube.com/watch?v=autoplay0001",
            "title": "Autoplay Track",
            "author": "Kirin Artist",
            "duration": 200,
        }
        inserted = await self.manager.enqueue_autoplay_track(
            "guild-1", candidate, requester_id="user-1"
        )
        snapshot = await self.manager.snapshot("guild-1")
        self.assertEqual(inserted["title"], "Autoplay Track")
        self.assertEqual(snapshot["current"]["title"], "Autoplay Track")
        self.assertEqual(snapshot["current"]["requester"], "user-1")
        self.assertTrue(snapshot["autoplay"])
        self.assertEqual(self.store.user_stats("guild-1", "user-1")["requests"], 1)
        self.assertIsNone(await self.manager.enqueue_autoplay_track(
            "guild-1", candidate, requester_id="user-1"
        ))

    async def test_autoplay_rejects_disabled_state_and_rolls_back_failed_save(self):
        await self.enqueue(tracks("original", 1))
        await self.manager.mark_playing("guild-1")
        await self.manager.finish_current("guild-1", elapsed_seconds=180)
        candidate = {
            "url": "https://youtube.com/watch?v=autoplay0002",
            "title": "Autoplay Track",
            "author": "Kirin Artist",
        }
        self.assertIsNone(await self.manager.enqueue_autoplay_track("guild-1", candidate))

        await self.manager.set_autoplay("guild-1", True)
        original_save = self.store.save_session

        def fail_save(*_args):
            raise OSError("simulated autoplay disk failure")

        self.store.save_session = fail_save
        with self.assertRaisesRegex(OSError, "simulated autoplay disk failure"):
            await self.manager.enqueue_autoplay_track("guild-1", candidate, requester_id="user-1")
        self.store.save_session = original_save

        snapshot = await self.manager.snapshot("guild-1")
        self.assertIsNone(snapshot["current"])
        self.assertEqual(snapshot["queue"], [])
        self.assertTrue(snapshot["autoplay"])

    async def test_stop_reset_clears_runtime_state_without_deleting_persistent_history(self):
        await self.enqueue(tracks("stop", 2))
        await self.manager.finish_current("guild-1", elapsed_seconds=30)
        await self.manager.set_loop("guild-1", True)
        await self.manager.set_autoplay("guild-1", True)

        # Mirror player.stop(): waiting queue is cleared, then current playback is finished as skipped.
        await self.manager.clear_queue("guild-1")
        await self.manager.finish_current("guild-1", elapsed_seconds=15, skipped=True)
        await self.manager.reset_after_stop("guild-1")

        snapshot = await self.manager.snapshot("guild-1")
        self.assertIsNone(snapshot["current"])
        self.assertEqual(snapshot["queue"], [])
        self.assertEqual(snapshot["history"], [])
        self.assertFalse(snapshot["loop"])
        self.assertFalse(snapshot["autoplay"])
        self.assertEqual(len(self.store.history("guild-1")), 1)
        self.assertEqual(self.store.history("guild-1")[0]["title"], "stop track 0")
        last_session = self.store.get_last_session("guild-1")
        self.assertEqual(last_session["current"]["title"], "stop track 1")
        self.assertTrue(last_session["loop"])
        self.assertTrue(last_session["autoplay"])

    async def test_stop_reset_clears_stale_pause_and_position_state(self):
        await self.enqueue(tracks("stop-reset", 1))
        await self.manager.mark_playing("guild-1")
        await self.manager.pause("guild-1")
        await self.manager.finish_current("guild-1", elapsed_seconds=35, skipped=True)

        state = self.manager._state("guild-1")[1]
        state.position_seconds = 35.0
        state.paused = True
        state.playback_state = "paused"

        await self.manager.reset_after_stop("guild-1")
        snapshot = await self.manager.snapshot("guild-1")

        self.assertEqual(snapshot["state"], "idle")
        self.assertEqual(snapshot["position"], 0.0)
        self.assertFalse(snapshot["paused"])
        self.assertFalse(snapshot["loop"])
        self.assertFalse(snapshot["autoplay"])

    async def test_pause_resume_and_volume_checkpoint(self):
        await self.enqueue(tracks("song", 1))
        await self.manager.mark_playing("guild-1")
        await asyncio.sleep(0.03)
        self.assertTrue(await self.manager.pause("guild-1"))
        paused = await self.manager.snapshot("guild-1")
        self.assertEqual(paused["state"], "paused")
        self.assertTrue(paused["paused"])
        first_position = paused["position"]

        await asyncio.sleep(0.03)
        still_paused = await self.manager.snapshot("guild-1")
        self.assertAlmostEqual(still_paused["position"], first_position, delta=0.02)

        self.assertTrue(await self.manager.resume("guild-1"))
        self.assertEqual(await self.manager.set_volume("guild-1", 72.5), 73)
        self.assertEqual(await self.manager.set_volume("guild-1", 500), 150)
        self.assertEqual((await self.manager.snapshot("guild-1"))["volume"], 150)
        with self.assertRaises(ValueError):
            await self.manager.set_volume("guild-1", float("nan"))

    async def test_remove_and_clear_only_affect_waiting_queue(self):
        queued = await self.enqueue(tracks("song", 3))
        removed = await self.manager.remove_queued("guild-1", queued[1]["requestId"])
        self.assertEqual(removed["title"], "song track 1")
        self.assertIsNone(await self.manager.remove_queued("guild-1", "missing"))
        count = await self.manager.clear_queue("guild-1")
        snapshot = await self.manager.snapshot("guild-1")
        self.assertEqual(count, 1)
        self.assertEqual(snapshot["queue"], [])
        self.assertEqual(snapshot["current"]["title"], "song track 0")

    async def test_last_session_can_be_restored_with_position_and_paused_state(self):
        self.store.save_last_session("guild-1", {
            "voiceChannelId": "voice-9",
            "textChannelId": "text-9",
            "current": tracks("resume", 1)[0],
            "queue": tracks("next", 2),
            "position": 42.5,
            "paused": True,
            "volume": 85,
            "loop": True,
            "autoplay": False,
        })
        restored = await self.manager.restore_last_session("guild-1")

        self.assertEqual(restored["current"]["title"], "resume track 0")
        self.assertEqual([item["title"] for item in restored["queue"]], ["next track 0", "next track 1"])
        self.assertEqual(restored["voiceChannelId"], "voice-9")
        self.assertEqual(restored["textChannelId"], "text-9")
        self.assertEqual(restored["position"], 42.5)
        self.assertEqual(restored["state"], "paused")
        self.assertEqual(restored["volume"], 85)
        self.assertTrue(restored["loop"])

    async def test_restore_rejects_active_queue_and_invalid_sessions(self):
        await self.enqueue(tracks("active", 1))
        with self.assertRaisesRegex(RuntimeError, "sedang aktif"):
            await self.manager.restore_last_session("guild-1")

        other = MusicQueueManager(MusicStore(Path(self.temp.name) / "other.json"))
        with self.assertRaisesRegex(ValueError, "Tiada sesi"):
            await other.restore_last_session("guild-2")

    async def test_cached_presence_snapshot_tracks_music_lifecycle_without_async_io(self):
        await self.enqueue(tracks("presence", 1))
        self.assertEqual(self.manager.presence_snapshot_cached(), {
            "state": "buffering", "title": "presence track 0"
        })
        await self.manager.mark_playing("guild-1")
        self.assertEqual(self.manager.presence_snapshot_cached(), {
            "state": "playing", "title": "presence track 0"
        })
        await self.manager.pause("guild-1")
        self.assertEqual(self.manager.presence_snapshot_cached(), {
            "state": "paused", "title": "presence track 0"
        })
        await self.manager.mark_reconnecting("guild-1", True)
        self.assertEqual(self.manager.presence_snapshot_cached(), {
            "state": "reconnecting"
        })

    async def test_presence_snapshot_prioritizes_reconnecting_over_active_playback(self):
        await self.enqueue(tracks("song", 1))
        await self.manager.mark_playing("guild-1")
        self.assertEqual((await self.manager.presence_snapshot())["state"], "playing")
        await self.manager.mark_reconnecting("guild-1", True)
        snapshot = await self.manager.presence_snapshot()
        self.assertEqual(snapshot, {"state": "reconnecting"})
        await self.manager.mark_reconnecting("guild-1", False)
        self.assertEqual((await self.manager.presence_snapshot())["state"], "buffering")


    async def test_rewind_history_promotes_previous_and_keeps_current_as_next(self):
        await self.enqueue(tracks("rewind", 3))
        await self.manager.finish_current("guild-1", elapsed_seconds=180)
        before = await self.manager.snapshot("guild-1")
        self.assertEqual(before["current"]["title"], "rewind track 1")

        previous = await self.manager.rewind_history("guild-1")
        after = await self.manager.snapshot("guild-1")

        self.assertEqual(previous["title"], "rewind track 0")
        self.assertEqual(after["current"]["title"], "rewind track 0")
        self.assertEqual(after["queue"][0]["title"], "rewind track 1")
        self.assertEqual(after["queue"][1]["title"], "rewind track 2")
        self.assertEqual(after["current"]["requester"], "user-1")
        self.assertEqual(self.store.get_session("guild-1")["current"]["title"], "rewind track 0")



    async def test_stats_reports_guild_playback_and_queue_counts(self):
        await self.enqueue(tracks("stats-a", 2))
        await self.manager.mark_playing("guild-1")
        await self.manager.enqueue_tracks(
            "guild-2",
            "user-2",
            tracks("stats-b", 3),
            voice_channel_id="voice-2",
            text_channel_id="text-2",
        )
        self.assertEqual(self.manager.stats(), {
            "guilds": 2,
            "playing": 1,
            "queued": 3,
        })

    async def test_checkpoint_persists_position_and_reconnecting_preserves_pause_intent(self):
        await self.enqueue(tracks("checkpoint", 1))
        await self.manager.mark_playing("guild-1")
        await asyncio.sleep(0.02)
        self.assertTrue(await self.manager.checkpoint("guild-1"))
        saved = self.store.get_session("guild-1")
        self.assertGreater(saved["position"], 0)

        self.assertTrue(await self.manager.pause("guild-1"))
        paused_before = await self.manager.snapshot("guild-1")
        self.assertTrue(await self.manager.mark_reconnecting("guild-1", True))
        reconnecting = await self.manager.snapshot("guild-1")

        self.assertTrue(reconnecting["paused"])
        self.assertEqual(reconnecting["state"], "reconnecting")
        self.assertAlmostEqual(reconnecting["position"], paused_before["position"], places=1)
        self.assertTrue(self.store.get_session("guild-1")["paused"])



if __name__ == "__main__":
    unittest.main()
