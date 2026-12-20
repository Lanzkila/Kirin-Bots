from __future__ import annotations
import asyncio
import logging
import unittest
from types import SimpleNamespace
from runtime.health_watch import HealthWatchRuntime,_error_channel_id

class FakeEmbed:
    def __init__(self,**kwargs):self.kwargs=kwargs
    def set_footer(self,**kwargs):self.footer=kwargs
class FakeChannel:
    def __init__(self):self.sent=[]
    async def send(self,**kwargs):self.sent.append(kwargs)
class FakeDiscord:
    Embed=FakeEmbed
    class AllowedMentions:
        @staticmethod
        def none():return "none"
class FakeStore:
    def __init__(self):self.root={"guilds":{"123":{"errorLogChannelId":"456"}}}
    def read(self):return self.root
class HealthWatchTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.store=FakeStore()
        self.channel=FakeChannel()
        guild=SimpleNamespace(get_channel=lambda _id:self.channel)
        self.client=SimpleNamespace(get_guild=lambda _id:guild,get_channel=lambda _id:self.channel)
        self.settings=SimpleNamespace(yt_dlp_path="yt-dlp",ffmpeg_path="ffmpeg")
        self.runtime=HealthWatchRuntime(self.store,self.settings,logging.getLogger("test.health"),
            discord_module=FakeDiscord,anilist_client=object(),mal_client=object())
        self.runtime.client=self.client
    async def test_alert_requires_two_failures_and_recovery_is_emitted_once(self):
        outcomes=[
            {"yt-dlp":{"ok":False,"detail":"missing"},"ffmpeg":{"ok":True,"detail":"ok"},"anilist":{"ok":True,"detail":"ok"},"mal-news":{"ok":True,"detail":"ok"}},
            {"yt-dlp":{"ok":False,"detail":"still missing"},"ffmpeg":{"ok":True,"detail":"ok"},"anilist":{"ok":True,"detail":"ok"},"mal-news":{"ok":True,"detail":"ok"}},
            {"yt-dlp":{"ok":True,"detail":"version"},"ffmpeg":{"ok":True,"detail":"ok"},"anilist":{"ok":True,"detail":"ok"},"mal-news":{"ok":True,"detail":"ok"}},
            {"yt-dlp":{"ok":True,"detail":"version"},"ffmpeg":{"ok":True,"detail":"ok"},"anilist":{"ok":True,"detail":"ok"},"mal-news":{"ok":True,"detail":"ok"}},
        ]
        async def run_checks():return outcomes.pop(0)
        self.runtime.run_checks=run_checks
        await self.runtime.poll_once()
        self.assertEqual(len(self.channel.sent),0)
        await self.runtime.poll_once()
        self.assertEqual(len(self.channel.sent),1)
        await self.runtime.poll_once()
        self.assertEqual(len(self.channel.sent),2)
        await self.runtime.poll_once()
        self.assertEqual(len(self.channel.sent),2)
    async def test_poll_lock_prevents_overlapping_runs(self):
        entered=asyncio.Event();release=asyncio.Event()
        async def run_checks():
            entered.set();await release.wait()
            return {name:{"ok":True,"detail":"ok"} for name in ("yt-dlp","ffmpeg","anilist","mal-news")}
        self.runtime.run_checks=run_checks
        task=asyncio.create_task(self.runtime.poll_once())
        await entered.wait()
        self.assertEqual(await self.runtime.poll_once(),{})
        release.set();await task
    async def test_shutdown_cancels_timer(self):
        await self.runtime.on_ready(self.client)
        task=self.runtime.task
        await self.runtime.shutdown()
        self.assertTrue(task.done())
    def test_error_log_channel_resolves_from_legacy_settings(self):
        self.assertEqual(_error_channel_id({"settings":{"errorLogChannelId":"123"}}),"123")
        self.assertIsNone(_error_channel_id({"errorLogChannelId":"bad"}))
if __name__=="__main__":unittest.main()
