from __future__ import annotations

import logging
import unittest
from unittest.mock import AsyncMock
from types import SimpleNamespace
from unittest.mock import patch

from runtime.publishers import register_publisher_commands


class FakeEmbed:
    def __init__(self, **kwargs):
        self.__dict__.update(kwargs)
        self.fields = []
        self.author = None
        self.image = None
        self.footer = None

    def set_author(self, **kwargs):
        self.author = kwargs

    def add_field(self, **kwargs):
        self.fields.append(kwargs)

    def set_image(self, **kwargs):
        self.image = kwargs

    def set_footer(self, **kwargs):
        self.footer = kwargs


class FakeView:
    def __init__(self, timeout=180):
        self.timeout = timeout
        self.children = []

    def add_item(self, item):
        self.children.append(item)


class FakeButton:
    def __init__(self, **kwargs):
        self.__dict__.update(kwargs)


class FakeAllowedMentions:
    @staticmethod
    def none():
        return "mentions-disabled"


class FakeDiscord:
    Embed = FakeEmbed
    Attachment = object
    TextChannel = object
    AllowedMentions = FakeAllowedMentions
    ButtonStyle = SimpleNamespace(link="link")
    ui = SimpleNamespace(View=FakeView, Button=FakeButton)


class FakeChannel:
    def __init__(self, *, channel_id=456, nsfw=False, permissions=None):
        self.id = channel_id
        self.nsfw = nsfw
        self.mention = f"<#{channel_id}>"
        self.permissions = permissions or SimpleNamespace(
            view_channel=True,
            send_messages=True,
            embed_links=True,
        )
        self.sent = []

    def is_text_based(self):
        return True

    def permissions_for(self, _member):
        return self.permissions

    async def send(self, **kwargs):
        self.sent.append(kwargs)
        return SimpleNamespace(jump_url=f"https://discord.test/channels/123/{self.id}/message-1")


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
        self.groups = {}

    def bridge_group(self, *, name, description, invoke_without_command=False):
        def decorate(callback):
            group = FakeGroup(name, callback)
            callback.command = group.command
            self.groups[name] = group
            return callback
        return decorate


class FakeBridge:
    @staticmethod
    def bridge_option(*_args, **_kwargs):
        return lambda callback: callback


class FakeAttachment:
    def __init__(self, url="https://cdn.discordapp.com/attachments/123/456/image.jpg", content_type="image/jpeg"):
        self.url = url
        self.content_type = content_type


class PublisherCommandTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.bot = FakeBot()
        self.guild = SimpleNamespace(id=123, me=object())
        self.channel = FakeChannel(channel_id=100)
        self.guild_channel = FakeChannel(channel_id=200)
        register_publisher_commands(
            self.bot,
            FakeBridge,
            logging.getLogger("test.publishers"),
            discord_module=FakeDiscord,
        )

    def context(self, *, channel=None, manage_guild=True):
        return SimpleNamespace(
            guild=self.guild,
            channel=channel or self.channel,
            author=SimpleNamespace(
                id=42,
                guild_permissions=SimpleNamespace(manage_guild=manage_guild),
            ),
            is_app=True,
            respond=AsyncMock(),
            defer=AsyncMock(),
        )

    async def test_registers_node_compatible_l4d2_and_adult_subcommands(self):
        self.assertEqual(
            set(self.bot.groups["l4d2"].subcommands),
            {"map", "addon"},
        )
        self.assertEqual(
            set(self.bot.groups["adult"].subcommands),
            {"cosplay", "manga", "video"},
        )

    async def test_l4d2_map_posts_card_to_selected_channel_with_safe_link_button(self):
        context = self.context()
        image = FakeAttachment()
        await self.bot.groups["l4d2"].subcommands["map"](
            context,
            "Dead Center Hotel",
            "A four-map community campaign.",
            campaign="Dead Center",
            map_code="c1m1_hotel",
            map_count=4,
            creator="Kirin",
            link="https://steamcommunity.com/sharedfiles/filedetails/?id=123456",
            image=image,
            channel=self.guild_channel,
        )

        self.assertEqual(len(self.guild_channel.sent), 1)
        payload = self.guild_channel.sent[0]
        embed = payload["embed"]
        self.assertEqual(embed.title, "Dead Center Hotel")
        self.assertEqual(embed.author, {"name": "KIRIN • LEFT 4 DEAD 2 MAP"})
        self.assertEqual(embed.image, {"url": image.url})
        details = payload["embed"].fields[0]["value"]
        self.assertIn("Dead Center", details)
        self.assertIn("c1m1_hotel", details)
        self.assertIn("4 map(s)", details)
        self.assertEqual(payload["allowed_mentions"], "mentions-disabled")
        button = payload["view"].children[0]
        self.assertEqual(button.style, "link")
        self.assertEqual(button.url, "https://steamcommunity.com/sharedfiles/filedetails/?id=123456")
        context.respond.assert_awaited_once()
        self.assertIn("berjaya dipost", context.respond.await_args.kwargs["content"])

    async def test_l4d2_addon_rejects_non_http_link_and_invalid_image(self):
        context = self.context()
        await self.bot.groups["l4d2"].subcommands["addon"](
            context,
            "Unsafe Addon",
            "Description",
            "javascript:alert(1)",
            image=FakeAttachment(content_type="text/plain"),
        )
        self.assertEqual(self.channel.sent, [])
        self.assertTrue(context.respond.await_count)
        self.assertIn("URL http", context.respond.await_args.kwargs["content"])

    async def test_l4d2_publisher_requires_manage_guild_and_bot_channel_permissions(self):
        no_manage = self.context(manage_guild=False)
        await self.bot.groups["l4d2"].subcommands["map"](
            no_manage, "Map", "Description",
        )
        self.assertEqual(self.channel.sent, [])
        self.assertIn("Manage Server", no_manage.respond.await_args.kwargs["content"])

        denied_channel = FakeChannel(permissions=SimpleNamespace(
            view_channel=True, send_messages=True, embed_links=False,
        ))
        denied = self.context(channel=denied_channel)
        await self.bot.groups["l4d2"].subcommands["map"](
            denied, "Map", "Description",
        )
        self.assertEqual(denied_channel.sent, [])
        self.assertIn("Embed Links", denied.respond.await_args.kwargs["content"])

    async def test_adult_publisher_refuses_non_nsfw_channel_before_fetching_preview(self):
        context = self.context(channel=FakeChannel(nsfw=False))
        with patch("runtime.publishers.fetch_page_info") as fetch:
            await self.bot.groups["adult"].subcommands["cosplay"](
                context,
                "Cosplay",
                "Description",
                "https://cosplaytele.com/gallery/example",
                character="Character A",
            )

        fetch.assert_not_called()
        self.assertEqual(context.channel.sent, [])
        self.assertIn("Age-Restricted", context.respond.await_args.kwargs["content"])
        context.defer.assert_not_awaited()

    async def test_adult_manga_posts_only_after_nsfw_and_manage_guild_checks(self):
        context = self.context(channel=FakeChannel(nsfw=True))
        preview = {
            "title": "Source title",
            "description": "Safe page description",
            "image": "https://cdn.discordapp.com/attachments/123/456/preview.webp",
        }
        with patch("runtime.publishers.fetch_page_info", return_value=preview) as fetch:
            await self.bot.groups["adult"].subcommands["manga"](
                context,
                "Manga Title",
                "Manual description",
                "https://hentainexus.com/manga/123",
                author="Author A",
                artist="Artist B",
                genre="Fantasy",
                chapter="Chapter 12",
            )

        fetch.assert_called_once()
        context.defer.assert_awaited_once_with(ephemeral=True)
        self.assertEqual(len(context.channel.sent), 1)
        payload = context.channel.sent[0]
        embed = payload["embed"]
        self.assertEqual(embed.title, "Manga Title")
        self.assertIn("18+", embed.author["name"])
        self.assertEqual(embed.image, {"url": preview["image"]})
        self.assertIn("Author A", embed.fields[0]["value"])
        self.assertIn("Chapter 12", embed.fields[0]["value"])
        self.assertEqual(payload["allowed_mentions"], "mentions-disabled")
        self.assertEqual(payload["view"].children[0].url, "https://hentainexus.com/manga/123")

    async def test_adult_video_requires_nsfw_and_manage_guild(self):
        denied = self.context(channel=FakeChannel(nsfw=True), manage_guild=False)
        with patch("runtime.publishers.fetch_page_info") as fetch:
            await self.bot.groups["adult"].subcommands["video"](
                denied,
                "Video Title",
                "Description",
                "https://media.example.com/video/1",
                creator="Creator",
            )
        fetch.assert_not_called()
        self.assertEqual(denied.channel.sent, [])
        self.assertIn("Manage Server", denied.respond.await_args.kwargs["content"])


if __name__ == "__main__":
    unittest.main()
