from __future__ import annotations

import logging
import unittest
from types import SimpleNamespace

from runtime.advanced import AdvancedRuntime
from runtime.help import _create_help_view
from runtime.level_rewards import LevelRewardRuntime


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


class FakeUI:
    View = FakeView
    Button = FakeButton


class FakeStyles:
    secondary = "secondary"
    primary = "primary"
    success = "success"
    danger = "danger"


class FakeDiscord:
    ui = FakeUI
    ButtonStyle = FakeStyles


class NonMusicPanelParityTests(unittest.TestCase):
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