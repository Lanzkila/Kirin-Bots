import json
import tempfile
import unittest
from pathlib import Path

from storage.advanced_store import AdvancedStore
from storage.feature_store import FeatureStore
from storage.json_store import StoreCorruptionError
from storage.settings_warning_store import SettingsWarningStore


class AdvancedStoreTests(unittest.TestCase):
    def test_xp_and_stats_preserve_legacy_shape(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "advanced.json"
            store = AdvancedStore(path)
            result = store.add_xp("guild-a", "user-a", 25, "chat")
            self.assertEqual((result["xp"], result["chatXp"], result["voiceXp"]), (25, 25, 0))
            result = store.add_xp("guild-a", "user-a", 10, "voice")
            self.assertEqual((result["xp"], result["voiceXp"]), (35, 10))
            result = store.add_voice_minutes("guild-a", "user-a", 3.9)
            self.assertEqual((result["xp"], result["voiceXp"]), (50, 25))
            data = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(data["guilds"]["guild-a"]["stats"], {"messages": 1, "voiceMinutes": 5})
            self.assertEqual(data["voiceSessions"], {})
            self.assertEqual(store.level(2499), 4)
            self.assertEqual(store.level(-20), 0)

    def test_voice_session_checkpoint_update_and_end_awards_only_full_minutes(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = AdvancedStore(Path(tmp) / "advanced.json")
            session = store.start_voice_session("g", "u", "voice-1", at=1_000_000)
            self.assertEqual(session["checkpointAt"], 1_000_000)
            same = store.start_voice_session("g", "u", "voice-2", at=1_030_000)
            self.assertEqual(same["channelId"], "voice-2")
            self.assertEqual(same["startedAt"], 1_000_000)
            checkpoint = store.checkpoint_voice_session("g", "u", now=1_151_000)
            self.assertEqual(checkpoint["minutes"], 2)
            self.assertEqual(checkpoint["session"]["checkpointAt"], 1_120_000)
            self.assertEqual(store.user("g", "u")["voiceXp"], 10)
            moved = store.update_voice_session("g", "u", "voice-3", now=1_180_000)
            self.assertEqual(moved["channelId"], "voice-3")
            self.assertEqual(store.user("g", "u")["voiceXp"], 15)
            ended = store.end_voice_session("g", "u", now=1_300_000)
            self.assertEqual(ended["minutes"], 2)
            self.assertIsNone(store.get_voice_session("g", "u"))
            self.assertEqual(store.user("g", "u")["voiceXp"], 25)
            self.assertEqual(len(store.voice_sessions()), 0)

    def test_stale_invalid_root_fails_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "advanced.json"
            path.write_text('{"guilds": []}', encoding="utf-8")
            store = AdvancedStore(path)
            with self.assertRaises(StoreCorruptionError):
                store.read()


class FeatureStoreTests(unittest.TestCase):
    def test_automod_settings_merge_without_losing_unknown_settings(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = FeatureStore(Path(tmp) / "features.json")
            defaults = store.settings("g")
            self.assertEqual(defaults["automod"], {
                "spam": False, "duplicates": False, "mentions": False, "invites": False, "caps": False
            })
            result = store.update_settings("g", {"prefix": "!", "automod": {"spam": True}})
            self.assertEqual(result["prefix"], "!")
            self.assertTrue(result["automod"]["spam"])
            self.assertFalse(result["automod"]["caps"])

            unchanged = store.update_settings("g", {"automod": None})
            self.assertTrue(unchanged["automod"]["spam"])
            unchanged = store.update_settings("g", {"automod": False})
            self.assertTrue(unchanged["automod"]["spam"])

    def test_watchlist_create_update_sort_and_remove(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = FeatureStore(Path(tmp) / "features.json")
            store.add_watch("u", {"id": 10, "title": "Old"}, now=100)
            store.add_watch("u", {"id": 11, "title": "New"}, now=200)
            updated = store.update_watch("u", 10, {"status": "COMPLETED"}, now=300)
            self.assertEqual(updated["updatedAt"], 300)
            self.assertEqual(store.watchlist("u")[0]["id"], 11)
            self.assertEqual(store.watchlist("u")[1]["status"], "COMPLETED")
            self.assertTrue(store.remove_watch("u", 11))
            self.assertFalse(store.remove_watch("u", 11))
            self.assertIsNone(store.update_watch("u", 404, {"status": "DROPPED"}))

    def test_suggestion_voting_status_and_cleanup(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = FeatureStore(Path(tmp) / "features.json")
            old_time = 1_000
            new_time = 20_000_000_000
            old = store.create_suggestion("g", {"text": "Old idea"}, now=old_time)
            fresh = store.create_suggestion("g", {"text": "Fresh idea"}, now=new_time)
            self.assertEqual(old["id"], 1)
            store.vote_suggestion("g", fresh["id"], "u1", "up")
            store.vote_suggestion("g", fresh["id"], "u1", "down")
            voted = store.suggestion("g", fresh["id"])
            self.assertEqual(voted["up"], [])
            self.assertEqual(voted["down"], ["u1"])
            status = store.set_suggestion_status("g", fresh["id"], "accepted", now=new_time + 1)
            self.assertEqual(status["updatedAt"], new_time + 1)
            updated_message = store.update_suggestion_message("g", fresh["id"], "message-123")
            self.assertEqual(updated_message["messageId"], "message-123")
            removed = store.cleanup(now=new_time)
            self.assertEqual(removed, 1)
            self.assertIsNone(store.suggestion("g", old["id"]))
            self.assertIsNotNone(store.suggestion("g", fresh["id"]))

    def test_ticket_and_case_lifecycles(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = FeatureStore(Path(tmp) / "features.json")
            ticket = store.open_ticket("g", "u", "channel-1", now=100)
            self.assertEqual(ticket["id"], 1)
            self.assertEqual(store.ticket_by_user("g", "u")["channelId"], "channel-1")
            closed = store.close_ticket("g", "channel-1", now=200)
            self.assertEqual((closed["status"], closed["closedAt"]), ("closed", 200))
            self.assertIsNone(store.ticket_by_channel("g", "channel-1"))
            self.assertIsNone(store.ticket_by_user("g", "u"))
            case1 = store.record_case("g", {"targetId": "u", "type": "warn"}, now=300)
            case2 = store.record_case("g", {"targetId": "u", "type": "timeout"}, now=400)
            self.assertEqual(store.cases_for("g", "u"), [case2, case1])
            self.assertEqual(store.get_case("g", case1["id"])["type"], "warn")
            self.assertTrue(store.delete_case("g", case1["id"]))
            self.assertFalse(store.delete_case("g", case1["id"]))

    def test_role_menus_temp_roles_pending_deletes_and_guild_transfer(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = FeatureStore(Path(tmp) / "features.json")
            store.set_role_menu("g", "message-1", ["r1", "r2"], now=500)
            self.assertEqual(store.role_menu("g", "message-1"), {"roles": ["r1", "r2"], "createdAt": 500})
            role = store.add_temp_role({"guildId": "g", "userId": "u", "roleId": "r1", "expiresAt": 1000})
            self.assertEqual(store.due_temp_roles(now=1000), [role])
            self.assertTrue(store.remove_temp_role(role))
            delete = store.add_pending_delete({"guildId": "g", "channelId": "c1", "at": 800})
            self.assertEqual(store.due_pending_deletes(now=800), [delete])
            self.assertTrue(store.remove_pending_delete(delete))
            exported = store.export_guild("g")
            store.import_guild("g2", exported)
            self.assertEqual(store.settings("g2")["automod"], store.settings("g")["automod"])
            self.assertEqual(store.role_menu("g2", "message-1"), store.role_menu("g", "message-1"))

    def test_invalid_top_level_schema_is_not_overwritten(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "features.json"
            path.write_text('{"tempRoles": {"unexpected": true}}', encoding="utf-8")
            store = FeatureStore(path)
            with self.assertRaises(StoreCorruptionError):
                store.read()


class SettingsWarningStoreTests(unittest.TestCase):
    def test_settings_merge_and_warnings_lifecycle_preserve_json_shape(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = SettingsWarningStore(tmp)
            self.assertEqual(store.get_settings("g"), {})
            self.assertEqual(store.get_warnings("g", "u"), [])

            first = store.update_settings("g", {"prefix": "!", "language": "ms"})
            second = store.update_settings("g", {"prefix": "?", "musicChannel": "c1"})
            self.assertEqual(first, {"prefix": "!", "language": "ms"})
            self.assertEqual(second, {
                "prefix": "?", "language": "ms", "musicChannel": "c1"
            })
            self.assertEqual(store.get_settings("g"), second)

            warnings = store.add_warning("g", "u", {"reason": "spam", "at": 100})
            warnings = store.add_warning("g", "u", {"reason": "caps", "at": 200})
            self.assertEqual(len(warnings), 2)
            self.assertEqual(store.get_warnings("g", "u")[1]["reason"], "caps")

            data_dir = Path(tmp)
            settings_data = json.loads((data_dir / "settings.json").read_text(encoding="utf-8"))
            warnings_data = json.loads((data_dir / "warnings.json").read_text(encoding="utf-8"))
            self.assertEqual(settings_data, {"g": second})
            self.assertEqual(len(warnings_data["g"]["u"]), 2)

            store.clear_warnings("g", "u")
            self.assertEqual(store.get_warnings("g", "u"), [])
            self.assertEqual(store.get_warnings("g", "other"), [])

    def test_settings_and_warning_schema_fail_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            data_dir = Path(tmp)
            (data_dir / "settings.json").write_text('{"g": []}', encoding="utf-8")
            (data_dir / "warnings.json").write_text('{"g": {"u": {}}}', encoding="utf-8")
            store = SettingsWarningStore(data_dir)
            with self.assertRaises(StoreCorruptionError):
                store.get_settings("g")
            with self.assertRaises(StoreCorruptionError):
                store.get_warnings("g", "u")


if __name__ == "__main__":
    unittest.main()
