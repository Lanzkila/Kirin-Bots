import json
import tempfile
import unittest
from pathlib import Path

from storage.advanced_store import AdvancedStore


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
