from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from storage.feature_store import FeatureStore


class FeatureStoreContractTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / "features.json"
        self.store = FeatureStore(self.path)

    def tearDown(self) -> None:
        self.temp.cleanup()

    def test_defaults_and_nested_settings_updates_preserve_extensions(self) -> None:
        self.store.write({
            "rootExtension": {"marker": "keep"},
            "guilds": {
                "guild-1": {
                    "customGuildField": {"enabled": True},
                    "settings": {
                        "customSetting": "keep",
                        "automod": {"spam": True, "customRule": "keep"},
                    },
                }
            },
            "users": {},
        })

        updated = self.store.update_settings("guild-1", {
            "suggestionChannelId": "channel-1",
            "automod": {"caps": True},
        })

        self.assertEqual(updated["suggestionChannelId"], "channel-1")
        self.assertTrue(updated["automod"]["spam"])
        self.assertTrue(updated["automod"]["caps"])
        self.assertEqual(updated["automod"]["customRule"], "keep")
        self.assertEqual(updated["customSetting"], "keep")

        raw = self.store.read()
        self.assertEqual(raw["rootExtension"], {"marker": "keep"})
        self.assertEqual(raw["guilds"]["guild-1"]["customGuildField"], {"enabled": True})

    def test_watchlist_add_update_sort_remove_and_copy_isolation(self) -> None:
        first = self.store.add_watch("user-1", {
            "id": 21, "title": "First", "status": "watching",
        }, now=100)
        second = self.store.add_watch("user-1", {
            "id": 22, "title": "Second", "status": "planned",
        }, now=200)

        updated = self.store.update_watch("user-1", 21, {"status": "completed"}, now=300)
        self.assertEqual(updated["status"], "completed")
        self.assertEqual(updated["updatedAt"], 300)
        self.assertIsNone(self.store.update_watch("user-1", 999, {"status": "missing"}))

        rows = self.store.watchlist("user-1")
        self.assertEqual([row["id"] for row in rows], [22, 21])
        rows[0]["title"] = "modified copy"
        self.assertEqual(self.store.watchlist("user-1")[0]["title"], "Second")

        self.assertEqual(first["savedAt"], 100)
        self.assertEqual(second["savedAt"], 200)
        self.assertTrue(self.store.remove_watch("user-1", 21))
        self.assertFalse(self.store.remove_watch("user-1", 21))
        self.assertEqual([row["id"] for row in self.store.watchlist("user-1")], [22])

    def test_suggestion_votes_are_mutually_exclusive_and_status_updates_are_persistent(self) -> None:
        item = self.store.create_suggestion("guild-1", {
            "authorId": "user-1",
            "text": "Add a new feature",
            "channelId": "channel-1",
        }, now=100)

        self.assertEqual(item["id"], 1)
        self.assertEqual(item["status"], "pending")
        self.assertEqual(item["createdAt"], 100)

        up = self.store.vote_suggestion("guild-1", 1, "user-2", "up")
        self.assertEqual(up["up"], ["user-2"])
        self.assertEqual(up["down"], [])

        down = self.store.vote_suggestion("guild-1", 1, "user-2", "down")
        self.assertEqual(down["up"], [])
        self.assertEqual(down["down"], ["user-2"])

        removed_vote = self.store.vote_suggestion("guild-1", 1, "user-2", "none")
        self.assertEqual(removed_vote["up"], [])
        self.assertEqual(removed_vote["down"], [])

        linked = self.store.update_suggestion_message("guild-1", 1, "message-1")
        self.assertEqual(linked["messageId"], "message-1")
        self.assertIsNone(self.store.update_suggestion_message("guild-1", 999, "missing"))

        status = self.store.set_suggestion_status("guild-1", 1, "approved", now=200)
        self.assertEqual(status["status"], "approved")
        self.assertEqual(status["updatedAt"], 200)
        self.assertEqual(self.store.suggestion("guild-1", 1)["messageId"], "message-1")
        self.assertIsNone(self.store.vote_suggestion("guild-1", 999, "user-2", "up"))

    def test_ticket_open_lookup_close_and_reopen_mapping(self) -> None:
        opened = self.store.open_ticket("guild-1", "user-1", "channel-1", now=100)
        self.assertEqual(opened, {
            "id": 1,
            "uid": "user-1",
            "channelId": "channel-1",
            "openedAt": 100,
            "status": "open",
        })
        self.assertEqual(self.store.ticket_by_channel("guild-1", "channel-1"), opened)
        self.assertEqual(self.store.ticket_by_user("guild-1", "user-1"), opened)
        self.assertIsNone(self.store.ticket_by_user("guild-2", "user-1"))

        closed = self.store.close_ticket("guild-1", "channel-1", now=250)
        self.assertEqual(closed["status"], "closed")
        self.assertEqual(closed["closedAt"], 250)
        self.assertIsNone(self.store.ticket_by_channel("guild-1", "channel-1"))
        self.assertIsNone(self.store.ticket_by_user("guild-1", "user-1"))
        self.assertIsNone(self.store.close_ticket("guild-1", "channel-1"))

        reopened = self.store.open_ticket("guild-1", "user-1", "channel-2", now=300)
        self.assertEqual(reopened["id"], 2)
        self.assertEqual(self.store.ticket_by_user("guild-1", "user-1")["channelId"], "channel-2")

        with self.assertRaises(ValueError):
            self.store.open_ticket("guild-1", "", "channel-3")

    def test_ticket_close_and_pending_delete_are_committed_in_one_transaction(self) -> None:
        opened = self.store.open_ticket("guild-1", "user-1", "channel-1", now=100)
        pending = {
            "guildId": "guild-1",
            "channelId": "channel-1",
            "at": 3_250,
            "reason": "Ticket closed by moderator",
        }

        closed = self.store.close_ticket_and_schedule_delete(
            "guild-1", "channel-1", pending, now=250
        )

        self.assertEqual(closed["id"], opened["id"])
        self.assertEqual(closed["status"], "closed")
        self.assertEqual(closed["closedAt"], 250)
        self.assertIsNone(self.store.ticket_by_channel("guild-1", "channel-1"))
        self.assertIsNone(self.store.ticket_by_user("guild-1", "user-1"))
        self.assertEqual(self.store.read()["pendingDeletes"], [pending])
        self.assertEqual(self.store.due_pending_deletes(now=3_250), [pending])

        self.assertIsNone(
            self.store.close_ticket_and_schedule_delete(
                "guild-1", "channel-1", pending, now=300
            )
        )
        self.assertEqual(self.store.read()["pendingDeletes"], [pending])

        with self.assertRaises(ValueError):
            self.store.close_ticket_and_schedule_delete(
                "guild-1",
                "channel-1",
                {**pending, "channelId": "different-channel"},
                now=350,
            )
        self.assertEqual(self.store.read()["pendingDeletes"], [pending])

    def test_moderation_cases_are_ordered_scoped_limited_and_deletable(self) -> None:
        first = self.store.record_case("guild-1", {
            "type": "WARN", "targetId": "user-1", "reason": "First warning",
        }, now=100)
        second = self.store.record_case("guild-1", {
            "type": "TIMEOUT", "targetId": "user-1", "reason": "Second action",
        }, now=200)
        self.store.record_case("guild-1", {
            "type": "WARN", "targetId": "user-2", "reason": "Other user",
        }, now=300)

        self.assertEqual(first["id"], 1)
        self.assertEqual(second["id"], 2)
        self.assertEqual(self.store.get_case("guild-1", 2)["reason"], "Second action")
        self.assertEqual([item["id"] for item in self.store.cases_for("guild-1", "user-1")], [2, 1])
        self.assertEqual([item["id"] for item in self.store.cases_for("guild-1", "user-1", 1)], [2])
        self.assertEqual(self.store.cases_for("guild-2", "user-1"), [])

        self.assertTrue(self.store.delete_case("guild-1", 1))
        self.assertFalse(self.store.delete_case("guild-1", 1))
        self.assertIsNone(self.store.get_case("guild-1", 1))

    def test_role_menu_and_temporary_roles_keep_exact_records(self) -> None:
        roles = ["role-1", "role-2"]
        self.store.set_role_menu("guild-1", "message-1", roles, now=100)
        roles.append("role-3")
        menu = self.store.role_menu("guild-1", "message-1")
        self.assertEqual(menu, {"roles": ["role-1", "role-2"], "createdAt": 100})
        menu["roles"].append("outside-mutation")
        self.assertEqual(self.store.role_menu("guild-1", "message-1")["roles"], ["role-1", "role-2"])

        expired = {
            "guildId": "guild-1", "userId": "user-1", "roleId": "role-1",
            "expiresAt": 100, "extra": "preserve",
        }
        future = {
            "guildId": "guild-1", "userId": "user-2", "roleId": "role-2",
            "expiresAt": 500,
        }
        self.store.add_temp_role(expired)
        self.store.add_temp_role(future)

        due = self.store.due_temp_roles(now=200)
        self.assertEqual(due, [expired])
        self.assertTrue(self.store.remove_temp_role(expired))
        self.assertFalse(self.store.remove_temp_role(expired))
        self.assertEqual(self.store.due_temp_roles(now=200), [])
        self.assertEqual(self.store.due_temp_roles(now=600), [future])

    def test_pending_deletes_are_due_and_removed_by_stable_identity(self) -> None:
        old = {"guildId": "guild-1", "channelId": "channel-1", "at": 100, "reason": "closed ticket"}
        future = {"guildId": "guild-1", "channelId": "channel-2", "at": 500, "reason": "future"}
        self.store.add_pending_delete(old)
        self.store.add_pending_delete(future)

        self.assertEqual(self.store.due_pending_deletes(now=200), [old])
        self.assertTrue(self.store.remove_pending_delete(old))
        self.assertFalse(self.store.remove_pending_delete(old))
        self.assertEqual(self.store.due_pending_deletes(now=200), [])
        self.assertEqual(self.store.due_pending_deletes(now=600), [future])

    def test_export_import_merges_settings_and_replaces_role_menus(self) -> None:
        self.store.update_settings("guild-1", {
            "suggestionChannelId": "source-suggestions",
            "ticketCategoryId": "source-category",
            "automod": {"spam": True, "caps": True},
        })
        self.store.set_role_menu("guild-1", "source-message", ["role-1"], now=100)
        exported = self.store.export_guild("guild-1")

        imported = self.store.import_guild("guild-2", {
            "settings": {
                "suggestionChannelId": "target-suggestions",
                "automod": {"invites": True},
            },
            "roleMenus": {"target-message": {"roles": ["role-2"], "createdAt": 200}},
        })

        self.assertEqual(imported["settings"]["suggestionChannelId"], "target-suggestions")
        self.assertIsNone(imported["settings"]["ticketCategoryId"])
        self.assertTrue(imported["settings"]["automod"]["invites"])
        self.assertFalse(imported["settings"]["automod"]["spam"])
        self.assertEqual(imported["roleMenus"], {
            "target-message": {"roles": ["role-2"], "createdAt": 200},
        })
        self.assertEqual(exported["settings"]["suggestionChannelId"], "source-suggestions")
        self.assertEqual(exported["roleMenus"]["source-message"]["roles"], ["role-1"])

    def test_cleanup_removes_only_suggestions_older_than_180_days(self) -> None:
        day = 24 * 60 * 60 * 1000
        now = 200 * day
        self.store.create_suggestion("guild-1", {"text": "old"}, now=1)
        self.store.create_suggestion("guild-1", {"text": "recent"}, now=now - 180 * day + 1)
        self.store.create_suggestion("guild-1", {"text": "boundary"}, now=now - 180 * day)

        removed = self.store.cleanup(now=now)

        self.assertEqual(removed, 1)
        self.assertIsNone(self.store.suggestion("guild-1", 1))
        self.assertIsNotNone(self.store.suggestion("guild-1", 2))
        self.assertIsNotNone(self.store.suggestion("guild-1", 3))


if __name__ == "__main__":
    unittest.main()
