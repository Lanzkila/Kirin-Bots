from __future__ import annotations

import logging
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from runtime.presence import PresenceManager


class PresenceAutoManagerTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.manager = PresenceManager(
            Path(self.temp.name) / "presence.json",
            logger=logging.getLogger("test.presence.manager"),
        )
        self.applied = []

        async def apply(activity):
            self.applied.append(dict(activity))

        await self.manager.start(apply, lambda: {"state": "idle"})

    async def asyncTearDown(self):
        await self.manager.stop()
        self.temp.cleanup()

    async def test_set_auto_persists_mode_and_interval_in_one_store_write(self):
        original_save = self.manager._store.save
        with patch.object(self.manager._store, "save", wraps=original_save) as save:
            interval = await self.manager.set_auto(True, 90)

        save.assert_called_once()
        self.assertEqual(interval, 90)
        self.assertEqual(self.manager.config["mode"], "auto")
        self.assertEqual(self.manager.config["auto"]["intervalSeconds"], 90)
        self.assertIsNotNone(self.manager._rotation_task)
        self.assertEqual(self.applied[-1]["text"], "/play • /help")

    async def test_disable_keeps_last_interval_and_stops_auto_rotation(self):
        await self.manager.set_auto(True, 120)
        interval = await self.manager.set_auto(False)

        self.assertEqual(interval, 120)
        self.assertEqual(self.manager.config["mode"], "manual")
        self.assertEqual(self.manager.config["auto"]["intervalSeconds"], 120)
        self.assertIsNone(self.manager._rotation_task)
        self.assertEqual(self.applied[-1]["text"], "/help")

    async def test_store_failure_rolls_back_mode_and_interval(self):
        previous = self.manager.config
        with patch.object(self.manager._store, "save", side_effect=OSError("disk full")):
            with self.assertRaisesRegex(OSError, "disk full"):
                await self.manager.set_auto(True, 150)

        self.assertEqual(self.manager.config, previous)
        self.assertIsNone(self.manager._rotation_task)

    async def test_invalid_auto_state_is_rejected_before_persistence(self):
        previous = self.manager.config
        for value in ("on", "off", 1, None):
            with self.subTest(value=value), self.assertRaises(ValueError):
                await self.manager.set_auto(value, 60)
        self.assertEqual(self.manager.config, previous)


if __name__ == "__main__":
    unittest.main()
