import json
import tempfile
import unittest
from pathlib import Path

from storage.advanced_store import AdvancedStore


class AdvancedStoreFeatureTests(unittest.TestCase):
    def test_chat_xp_cooldown_is_atomic_and_preserves_stats(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = AdvancedStore(Path(tmp) / "advanced.json")
            first = store.award_chat_xp("g", "u", 20, now=100_000)
            blocked = store.award_chat_xp("g", "u", 25, now=160_000)
            allowed = store.award_chat_xp("g", "u", 15, now=160_001)
            self.assertTrue(first["awarded"])
            self.assertFalse(blocked["awarded"])
            self.assertTrue(allowed["awarded"])
            user = store.user("g", "u")
            self.assertEqual((user["xp"], user["chatXp"], user["lastChat"]), (35, 35, 160_001))
            self.assertEqual(store.guild("g")["stats"]["messages"], 2)

    def test_reminder_batch_claim_is_atomic_and_drops_expired_catchup(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = AdvancedStore(Path(tmp) / "advanced.json")
            store.add_reminder({"guildId": "g", "channelId": "c", "userId": "u", "text": "fresh", "at": 95_000})
            store.add_reminder({"guildId": "g", "channelId": "c", "userId": "u", "text": "stale", "at": 1_000})
            store.add_reminder({"guildId": "g", "channelId": "c", "userId": "u", "text": "future", "at": 110_000})
            due = store.take_due_reminders(now=100_000, catchup_window_ms=20_000)
            self.assertEqual([item["text"] for item in due], ["fresh"])
            self.assertEqual([item["text"] for item in store.read()["reminders"]], ["future"])
            self.assertEqual(store.take_due_reminders(now=100_000), [])

    def test_voice_session_sync_checkpoints_in_one_batch_and_resets_without_offline_xp(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = AdvancedStore(Path(tmp) / "advanced.json")
            store.start_voice_session("g", "active", "voice-a", at=100_000)
            store.start_voice_session("g", "stale", "voice-b", at=100_000)

            active = [{"guildId": "g", "userId": "active", "channelId": "voice-a"}]
            store.sync_voice_sessions(active, now=220_000)
            self.assertEqual(store.user("g", "active")["voiceXp"], 10)
            self.assertIsNone(store.get_voice_session("g", "stale"))
            self.assertEqual(store.get_voice_session("g", "active")["checkpointAt"], 220_000)

            store.sync_voice_sessions(active, now=500_000, reset=True)
            self.assertEqual(store.user("g", "active")["voiceXp"], 10)
            self.assertEqual(store.get_voice_session("g", "active")["startedAt"], 500_000)


    def test_guild_field_updates_preserve_unrelated_settings(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = AdvancedStore(Path(tmp) / "advanced.json")
            store.update_guild_fields("g", {"aiChannelId": "123", "feeds": [{"type": "rss"}]})
            store.update_guild_fields("g", {"tempCreatorId": "456"})
            guild = store.guild("g")
            self.assertEqual(guild["aiChannelId"], "123")
            self.assertEqual(guild["tempCreatorId"], "456")
            self.assertEqual(guild["feeds"], [{"type": "rss"}])


class AdvancedStorePrefixTests(unittest.TestCase):
    def test_prefix_read_and_write_preserve_existing_guild_data(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "advanced.json"
            store = AdvancedStore(path)
            self.assertEqual(store.get_prefix("g"), "~")
            store.add_xp("g", "u", 50, "chat")
            self.assertEqual(store.set_prefix("g", "!!"), "!!")
            self.assertEqual(store.get_prefix("g"), "!!")
            self.assertEqual(store.user("g", "u")["xp"], 50)

            raw = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(raw["guilds"]["g"]["prefix"], "!!")
            self.assertEqual(raw["guilds"]["g"]["stats"]["messages"], 1)

            store.set_prefix("g", "")
            self.assertEqual(store.get_prefix("g"), "~")


if __name__ == "__main__":
    unittest.main()
