from __future__ import annotations

import asyncio
import logging
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock

from runtime.video import register_video_commands


class FakeEmbed:
    def __init__(self, **kwargs):
        self.__dict__.update(kwargs)
        self.author = None
        self.footer = None
        self.image = None

    def set_author(self, **kwargs):
        self.author = kwargs

    def set_footer(self, **kwargs):
        self.footer = kwargs

    def set_image(self, **kwargs):
        self.image = kwargs


class FakeAllowedMentions:
    @staticmethod
    def none():
        return "mentions-disabled"


class FakeDiscord:
    Embed = FakeEmbed
    AllowedMentions = FakeAllowedMentions


class FakeBridge:
    @staticmethod
    def bridge_option(*_args, **_kwargs):
        return lambda callback: callback


class FakeBot:
    def __init__(self):
        self.bridge_commands = {}
        self.prefix_commands = {}

    def bridge_command(self, *, name, description):
        def decorate(callback):
            self.bridge_commands[name] = callback
            return callback
        return decorate

    def command(self, *, name):
        def decorate(callback):
            self.prefix_commands[name] = callback
            return callback
        return decorate


class FakeYtDlp:
    def __init__(self):
        self.fetch_video_info = AsyncMock(return_value={
            "url": "https://www.youtube.com/watch?v=example",
            "title": "Example Video",
            "source": "YouTube",
            "uploader": "Kirin",
            "duration": 120,
            "views": 12345,
            "live": False,
            "thumbnail": "https://i.ytimg.com/vi/example/hqdefault.jpg",
        })


class FakeContext:
    def __init__(self):
        self.is_app = False
        self.responses = []

    async def respond(self, content=None, **kwargs):
        self.responses.append((content, kwargs))


class VideoPrefixAliasTests(unittest.TestCase):
    def setUp(self):
        self.bot = FakeBot()
        self.ytdlp = FakeYtDlp()
        register_video_commands(
            self.bot,
            FakeBridge,
            self.ytdlp,
            logging.getLogger("test.video"),
            discord_module=FakeDiscord,
        )

    def test_vid_is_prefix_only_and_video_remains_a_bridge_command(self):
        self.assertIn("video", self.bot.bridge_commands)
        self.assertIn("vid", self.bot.prefix_commands)
        self.assertNotIn("vid", self.bot.bridge_commands)

    def test_vid_uses_same_yt_dlp_handler_and_renders_video_card(self):
        context = FakeContext()
        asyncio.run(
            self.bot.prefix_commands["vid"](
                context,
                link="https://youtu.be/example",
            )
        )
        self.ytdlp.fetch_video_info.assert_awaited_once_with("https://youtu.be/example")
        self.assertEqual(len(context.responses), 1)
        embed = context.responses[0][1]["embed"]
        self.assertEqual(embed.title, "Example Video")
        self.assertEqual(embed.author, {"name": "🎬 Kirin Video"})


if __name__ == "__main__":
    unittest.main()
