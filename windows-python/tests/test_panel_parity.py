from __future__ import annotations

import logging
import unittest
from types import SimpleNamespace

from runtime.advanced import AdvancedRuntime, _respond
from runtime.help import _create_help_view
from runtime.level_rewards import LevelRewardRuntime
from runtime.anilist import AnimeIntegrationsRuntime
from runtime.social import SocialIntegrationsRuntime


class FakeButton:
    def __init__(self, **kwargs):
        self.__dict__.update(kwargs)
        self.callback = None
        self.disabled = bool(kwargs.get("disabled", False))


class FakeView:
    def __init__(self, *, timeout=None):
        self.timeout = timeout
        self.children = []

    def add_item(self, item):
        self.children.append(item)

    def clear_items(self):
        self.children.clear()


class FakeSelectOption:
    def __init__(self, **kwargs):
        self.__dict__.update(kwargs)


class FakeSelect:
    def __init__(self, **kwargs):
        self.__dict__.update(kwargs)
        self.values = []
        self.callback = None


class FakeUI:
    View = FakeView
    Button = FakeButton
    Select = FakeSelect


class FakeStyles:
    secondary = "secondary"
    primary = "primary"
    success = "success"
    danger = "danger"


class FakeDiscord:
    ui = FakeUI
    ButtonStyle = FakeStyles
    SelectOption = FakeSelectOption



class FakeTextDisplay:
    def __init__(self, content):
        self.content = content

class FakeContainer:
    def __init__(self, *items, color=None, colour=None):
        self.items = list(items)
        self.color = color if color is not None else colour
    def add_text(self, content): self.items.append(FakeTextDisplay(content))
    def add_item(self, item): self.items.append(item)
    def add_separator(self, **kwargs): self.items.append(("separator", kwargs))

class FakeActionRow:
    def __init__(self, *items): self.children = list(items)

class FakeGallery:
    def __init__(self): self.items = []
    def add_item(self, url, **kwargs): self.items.append((url, kwargs))

class FakeThumbnail:
    def __init__(self, url, **kwargs): self.url, self.kwargs = url, kwargs

class FakeSection:
    def __init__(self, *items, accessory=None): self.items, self.accessory = list(items), accessory

class FakeModal:
    def __init__(self, *children, title, custom_id=None, timeout=None):
        self.children, self.title, self.custom_id, self.timeout = list(children), title, custom_id, timeout

class FakeLabel:
    def __init__(self, *, label, item=None, description=None):
        self.label, self.item, self.description = label, item, description

class FakeV2UI(FakeUI):
    DesignerView = FakeView
    Container = FakeContainer
    TextDisplay = FakeTextDisplay
    ActionRow = FakeActionRow
    MediaGallery = FakeGallery
    Thumbnail = FakeThumbnail
    Section = FakeSection
    DesignerModal = FakeModal
    Label = FakeLabel

class FakeV2Styles(FakeStyles):
    link = "link"

class FakeAllowedMentions:
    @staticmethod
    def none(): return "none"
    def __init__(self, **kwargs): self.kwargs = kwargs

class FakeV2Discord(FakeDiscord):
    ui = FakeV2UI
    ButtonStyle = FakeV2Styles
    AllowedMentions = FakeAllowedMentions

class NonMusicPanelParityTests(unittest.IsolatedAsyncioTestCase):
    async def test_respond_omits_empty_content_for_components_v2(self):
        class Context:
            is_app = True
            def __init__(self): self.calls = []
            async def respond(self, content=None, **kwargs):
                self.calls.append((content, kwargs))
        context = Context()
        v2 = FakeView(timeout=180)
        v2.components_v2 = True
        await _respond(context, "", view=v2, ephemeral=True)
        self.assertIsNone(context.calls[0][0])
        self.assertIs(context.calls[0][1]["view"], v2)
        legacy = FakeView(timeout=180)
        await _respond(context, "fallback", view=legacy, ephemeral=True)
        self.assertEqual(context.calls[1][0], "fallback")
    def test_help_panel_uses_node_compatible_menu_and_more_info_actions(self):
        view = _create_help_view(
            FakeDiscord, owner_id="123456789012345678", guild_id="123456789012345678",
            prefix="!", categories={}, logger=logging.getLogger("test.help.panel"),
        )
        self.assertEqual([item.label for item in view.children], ["Menu", "More Info"])
        self.assertTrue(all(callable(item.callback) for item in view.children))

    def test_rank_panel_has_owner_scoped_menu_and_more_info_controls(self):
        runtime = AdvancedRuntime.__new__(AdvancedRuntime)
        runtime.discord = FakeDiscord
        ctx = SimpleNamespace(author=SimpleNamespace(id=123456789012345678))
        user = SimpleNamespace(id=123456789012345679, name="Kirin")
        member = SimpleNamespace(display_name="Kirin", color=None)
        view = runtime._rank_controls(ctx, user, member, {"xp": 1200, "chatXp": 800, "voiceXp": 400}, 2)
        self.assertEqual([item.label for item in view.children], ["Menu", "More Info"])
        self.assertIn("123456789012345678", view.children[0].custom_id)
        self.assertTrue(all(callable(item.callback) for item in view.children))

    async def test_rank_menu_builds_real_select_options_before_sending(self):
        runtime = AdvancedRuntime.__new__(AdvancedRuntime)
        runtime.discord = FakeDiscord
        ctx = SimpleNamespace(author=SimpleNamespace(id=123456789012345678))
        user = SimpleNamespace(id=123456789012345679, name="Kirin")
        member = SimpleNamespace(display_name="Kirin", color=None)
        view = runtime._rank_controls(ctx, user, member, {"xp": 1200}, 2)

        class FakeResponse:
            def __init__(self):
                self.payload = None
            async def send_message(self, *args, **kwargs):
                self.payload = kwargs

        interaction = SimpleNamespace(
            user=SimpleNamespace(id=123456789012345678),
            response=FakeResponse(),
        )
        await view.children[0].callback(interaction)
        selector = interaction.response.payload["view"].children[0]
        self.assertEqual(
            [option.value for option in selector.options],
            ["leaderboard", "self", "rewards", "refresh"],
        )
        self.assertTrue(callable(selector.callback))

    def test_rank_components_v2_view_contains_media_gallery_and_action_row(self):
        runtime = AdvancedRuntime.__new__(AdvancedRuntime)
        runtime.discord = FakeV2Discord
        ctx = SimpleNamespace(author=SimpleNamespace(id=123456789012345678))
        user = SimpleNamespace(id=123456789012345679, name="Kirin")
        member = SimpleNamespace(display_name="Kirin", color=None)
        view = runtime._rank_controls(ctx, user, member, {"xp": 1200, "chatXp": 800, "voiceXp": 400}, 2, include_image=True)
        self.assertTrue(view.components_v2)
        container = view.children[0]
        self.assertIsInstance(container, FakeContainer)
        self.assertIsInstance(container.items[0], FakeGallery)
        action_row = container.items[-1]
        self.assertIsInstance(action_row, FakeActionRow)
        self.assertEqual([item.label for item in action_row.children], ["Menu", "More Info"])

    def test_social_feed_uses_components_v2_container_and_two_actions(self):
        runtime = SocialIntegrationsRuntime.__new__(SocialIntegrationsRuntime)
        runtime.discord = FakeV2Discord
        runtime.logger = logging.getLogger("test.social.v2")
        view = runtime._social_view(
            {"type": "youtube", "source": "Kirin", "roleId": "123456789012345678"},
            {"title": "Video baharu", "author": "Kirin", "description": "Ringkasan",
             "link": "https://youtube.com/watch?v=abc", "date": 1800000000000,
             "image": "https://example.com/thumb.jpg"},
        )
        self.assertTrue(view.components_v2)
        container = view.children[-1]
        self.assertIsInstance(container, FakeContainer)
        self.assertIsInstance(container.items[-1], FakeActionRow)
        self.assertEqual([item.label for item in container.items[-1].children], ["Tonton Video", "More Info"])
        self.assertTrue(callable(container.items[-1].children[-1].callback))

    def test_anilist_feed_uses_components_v2_container_and_follow_actions(self):
        runtime = AnimeIntegrationsRuntime.__new__(AnimeIntegrationsRuntime)
        runtime.discord = FakeV2Discord
        runtime.logger = logging.getLogger("test.anilist.v2")
        runtime.anilist = SimpleNamespace()
        view = runtime._airing_view({
            "airingAt": 1800000000, "episode": 4,
            "media": {"id": 21, "idMal": 31, "type": "ANIME", "isAdult": False,
                      "countryOfOrigin": "JP", "episodes": 12,
                      "title": {"english": "Kirin Anime", "romaji": "Kirin Anime"},
                      "coverImage": {"large": "https://example.com/cover.jpg"}},
        }, role_id="123456789012345678")
        self.assertTrue(view.components_v2)
        container = view.children[-1]
        self.assertIsInstance(container, FakeContainer)
        self.assertIsInstance(container.items[-1], FakeActionRow)
        self.assertEqual([item.label for item in container.items[-1].children], ["AniList", "MAL", "Ikuti", "More Info"])
        self.assertTrue(callable(container.items[-1].children[-1].callback))
    def test_level_rewards_designer_panel_wraps_actions_in_v2_container(self):
        runtime = LevelRewardRuntime.__new__(LevelRewardRuntime)
        runtime.discord = FakeV2Discord
        runtime.logger = logging.getLogger("test.level-rewards.v2")
        legacy = FakeView(timeout=300)
        legacy.add_item(FakeButton(label="Sebelum"))
        embed = SimpleNamespace(
            title="Ganjaran level", description="### Tier\nLevel 10",
            fields=[], footer=SimpleNamespace(text="20 tier · Halaman 1/4"),
        )
        panel = runtime._designer_panel(embed, legacy)
        self.assertTrue(panel.components_v2)
        container = panel.children[0]
        self.assertIsInstance(container, FakeContainer)
        self.assertIsInstance(container.items[0], FakeTextDisplay)
        self.assertIsInstance(container.items[-1], FakeActionRow)
        self.assertEqual(container.items[-1].children[0].label, "Sebelum")
    def test_level_reward_panels_have_pagination_and_admin_actions(self):
        runtime = LevelRewardRuntime.__new__(LevelRewardRuntime)
        runtime.discord = FakeDiscord
        runtime.logger = logging.getLogger("test.level-rewards.panel")
        user = SimpleNamespace(id=123456789012345679)
        member = SimpleNamespace()
        user_view = runtime.user_view(
            SimpleNamespace(id=1), user, member, 123456789012345678, 1
        )
        self.assertEqual([item.label for item in user_view.children], ["Sebelum", "Seterusnya"])
        self.assertTrue(all(callable(item.callback) for item in user_view.children))
        admin_view = runtime.admin_view(SimpleNamespace(id=1), 123456789012345678)
        self.assertEqual(
            [item.label for item in admin_view.children],
            ["Sediakan & aktifkan", "Notis di sini", "Senyapkan notis", "Jeda ganjaran"],
        )
        self.assertTrue(all(callable(item.callback) for item in admin_view.children))


if __name__ == "__main__":
    unittest.main()