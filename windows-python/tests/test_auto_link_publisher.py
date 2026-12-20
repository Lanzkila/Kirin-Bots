from __future__ import annotations

import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock

from runtime.auto_link_publisher import AutoLinkPublisher


class FakeEmbed:
    def __init__(self, **kwargs):
        self.kwargs = kwargs
    def set_author(self, **kwargs):
        self.author = kwargs
        return self
    def set_footer(self, **kwargs):
        self.footer = kwargs
        return self
    def set_image(self, **kwargs):
        self.image = kwargs
        return self
    def add_field(self, **kwargs):
        return self


class FakeButton:
    def __init__(self, **kwargs):
        self.kwargs = kwargs


class FakeView:
    def __init__(self, **kwargs):
        self.children = []
    def add_item(self, item):
        self.children.append(item)


class FakeDiscord:
    Embed = FakeEmbed
    class ButtonStyle:
        link = 5
    class ui:
        View = FakeView
        Button = FakeButton
    class AllowedMentions:
        @staticmethod
        def none():
            return "no-mentions"


class AutoLinkPublisherTests(unittest.IsolatedAsyncioTestCase):
    def make_message(self, url, *, nsfw=False, channel_name="general"):
        permissions = SimpleNamespace(view_channel=True, send_messages=True, embed_links=True)
        channel = SimpleNamespace(
            name=channel_name, nsfw=nsfw,
            permissions_for=lambda _member: permissions,
            send=AsyncMock(),
        )
        guild = SimpleNamespace(me=object())
        author = SimpleNamespace(bot=False)
        return SimpleNamespace(guild=guild, author=author, channel=channel, content=url)

    async def test_adult_link_is_only_published_in_nsfw_channel(self):
        publisher = AutoLinkPublisher(__import__("logging").getLogger("test"), discord_module=FakeDiscord)
        publisher._preview = AsyncMock(return_value={"title": "Preview", "description": "Description", "image": ""})
        message = self.make_message("https://hentainexus.com/reader/12", nsfw=True)
        self.assertTrue(await publisher.on_message(message))
        message.channel.send.assert_awaited_once()
        payload = message.channel.send.await_args.kwargs
        self.assertEqual(payload["allowed_mentions"], "no-mentions")
        self.assertEqual(payload["view"].children[0].kwargs["url"], "https://hentainexus.com/reader/12")

    async def test_adult_link_is_ignored_in_non_nsfw_channel(self):
        publisher = AutoLinkPublisher(__import__("logging").getLogger("test"), discord_module=FakeDiscord)
        publisher._preview = AsyncMock(return_value={})
        message = self.make_message("https://hentainexus.com/reader/12", nsfw=False)
        self.assertFalse(await publisher.on_message(message))
        message.channel.send.assert_not_awaited()
        publisher._preview.assert_not_awaited()

    async def test_l4d2_link_requires_l4d2_channel_name(self):
        publisher = AutoLinkPublisher(__import__("logging").getLogger("test"), discord_module=FakeDiscord)
        publisher._preview = AsyncMock(return_value={"title": "Workshop Weapon", "description": "New weapon", "image": ""})
        message = self.make_message(
            "https://steamcommunity.com/sharedfiles/filedetails/?id=123456",
            channel_name="l4d2-addons",
        )
        self.assertTrue(await publisher.on_message(message))
        message.channel.send.assert_awaited_once()

    async def test_unknown_host_is_not_fetched_or_published(self):
        publisher = AutoLinkPublisher(__import__("logging").getLogger("test"), discord_module=FakeDiscord)
        publisher._preview = AsyncMock(return_value={})
        message = self.make_message("https://example.com/item", nsfw=True, channel_name="l4d2")
        self.assertFalse(await publisher.on_message(message))
        publisher._preview.assert_not_awaited()
        message.channel.send.assert_not_awaited()


if __name__ == "__main__":
    unittest.main()
