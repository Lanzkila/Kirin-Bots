from __future__ import annotations

import logging
import unittest
from types import SimpleNamespace

from core.prefix import DEFAULT_PREFIX
from runtime.help import (
    _available_categories,
    _category_state,
    _create_help_view,
    _registered_commands,
    _safe_text,
    register_help_command,
)


class FakeEmbed:
    def __init__(self, **kwargs):
        self.__dict__.update(kwargs)
        self.fields = []

    def set_author(self, **kwargs):
        self.author = kwargs

    def set_footer(self, **kwargs):
        self.footer = kwargs

    def add_field(self, **kwargs):
        self.fields.append(kwargs)


class FakeView:
    def __init__(self, timeout=None):
        self.timeout = timeout
        self.children = []
        self.stopped = False

    def clear_items(self):
        self.children.clear()

    def add_item(self, item):
        self.children.append(item)

    def stop(self):
        self.stopped = True


class FakeComponent:
    def __init__(self, **kwargs):
        self.__dict__.update(kwargs)
        self.disabled = False
        self.callback = None


class FakeAllowedMentions:
    @staticmethod
    def none():
        return "no-mentions"


class FakeDiscord:
    Embed = FakeEmbed
    AllowedMentions = FakeAllowedMentions
    ButtonStyle = SimpleNamespace(secondary="secondary", primary="primary")
    ui = SimpleNamespace(View=FakeView, Select=FakeComponent, Button=FakeComponent, SelectOption=FakeComponent)


class FakeBot:
    def __init__(self, commands=()):
        self.commands = list(commands)
        self.callback = None

    def walk_bridge_commands(self):
        return iter(self.commands)

    def bridge_command(self, *, name, description):
        def register(callback):
            self.callback = callback
            self.commands.append(SimpleNamespace(name=name, qualified_name=name, description=description))
            return callback
        return register


class FakeResponse:
    def __init__(self):
        self.messages = []
        self.edits = []

    async def send_message(self, content=None, **kwargs):
        self.messages.append((content, kwargs))

    async def edit_message(self, **kwargs):
        self.edits.append(kwargs)


class HelpCoreTests(unittest.TestCase):
    def test_safe_text_neutralizes_mentions_and_control_characters(self):
        value = _safe_text("@everyone\x00 hello\nworld", 80)
        self.assertNotIn("@everyone", value)
        self.assertIn("@\u200beveryone", value)
        self.assertNotIn("\x00", value)

    def test_category_state_clamps_pages_and_falls_back(self):
        key, page, pages = _category_state("music", 999)
        self.assertEqual(key, "music")
        self.assertEqual(page, pages - 1)
        self.assertEqual(_category_state("missing", 3), ("home", 0, 1))
        self.assertEqual(_category_state("music", "invalid")[1], 0)

    def test_registry_includes_qualified_group_commands(self):
        bot = FakeBot([
            SimpleNamespace(name="quiet", qualified_name="quiet", description="Quiet Hours"),
            SimpleNamespace(name="set", qualified_name="quiet set", description="Set quiet hours"),
        ])
        self.assertEqual(_registered_commands(bot), {
            "quiet": "Quiet Hours", "quiet set": "Set quiet hours",
        })

    def test_categories_filter_missing_commands_and_include_new_roots(self):
        categories = _available_categories({
            "play": "Play", "help": "Help", "newcommand": "New command",
        })
        self.assertIn("music", categories)
        self.assertIn("utility", categories)
        self.assertEqual(categories["music"]["items"][0][0], ("play",))
        extra_names = {
            name for names, _ in categories["utility"]["items"] for name in names
        }
        self.assertIn("newcommand", extra_names)

    def test_view_has_category_selector_and_timeout(self):
        categories = _available_categories({"play": "Play", "help": "Help"})
        view = _create_help_view(
            FakeDiscord, owner_id=123, guild_id=456, prefix="!",
            categories=categories, logger=logging.getLogger("test.help"),
        )
        self.assertEqual(view.timeout, 180)
        self.assertTrue(view.children)
        self.assertTrue(any(item.custom_id.startswith("kirin_help:") for item in view.children))


class HelpRegistrationTests(unittest.IsolatedAsyncioTestCase):
    async def test_slash_help_responds_ephemerally_and_uses_guild_prefix(self):
        bot = FakeBot([SimpleNamespace(name="play", qualified_name="play", description="Play")])
        store = SimpleNamespace(get_prefix=lambda _guild, _default: "!!")
        register_help_command(bot, store, logging.getLogger("test.help"), discord_module=FakeDiscord)
        context = SimpleNamespace(guild=SimpleNamespace(id=456), author=SimpleNamespace(id=123), is_app=True)
        response = {}

        async def respond(**kwargs):
            response.update(kwargs)
            return None

        context.respond = respond
        await bot.callback(context)
        self.assertTrue(response["ephemeral"])
        self.assertEqual(response["allowed_mentions"], "no-mentions")
        self.assertEqual(response["embed"].footer["text"].split("Prefix server: ")[-1], "!!")
        self.assertIsInstance(response["view"], FakeView)

    async def test_dm_help_uses_default_prefix_without_store_lookup(self):
        bot = FakeBot([SimpleNamespace(name="help", qualified_name="help", description="Help")])
        store = SimpleNamespace(get_prefix=lambda *_: self.fail("DM must not read guild prefix"))
        register_help_command(bot, store, logging.getLogger("test.help"), discord_module=FakeDiscord)
        context = SimpleNamespace(guild=None, author=SimpleNamespace(id=10), is_app=False)
        response = {}

        async def respond(**kwargs):
            response.update(kwargs)
            return None

        context.respond = respond
        await bot.callback(context)
        self.assertNotIn("ephemeral", response)
        self.assertIn(f"Prefix server: {DEFAULT_PREFIX}", response["embed"].footer["text"])

    async def test_view_blocks_another_user_and_another_guild(self):
        categories = _available_categories({"help": "Help", "play": "Play"})
        view = _create_help_view(
            FakeDiscord, owner_id=123, guild_id=456, prefix="!",
            categories=categories, logger=logging.getLogger("test.help"),
        )
        response = FakeResponse()
        denied = SimpleNamespace(user=SimpleNamespace(id=999), guild_id=456, response=response)
        self.assertFalse(await view.interaction_check(denied))
        self.assertEqual(len(response.messages), 1)

        other_guild = SimpleNamespace(user=SimpleNamespace(id=123), guild_id=789, response=response)
        self.assertFalse(await view.interaction_check(other_guild))
        self.assertEqual(len(response.messages), 2)


if __name__ == "__main__":
    unittest.main()
