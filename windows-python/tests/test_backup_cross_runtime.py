from __future__ import annotations

import json
import shutil
import subprocess
import unittest
from pathlib import Path

from backup.core import create_kirin_backup, read_kirin_backup
from backup.windows_adapter import STORE_IDS

REPOSITORY_ROOT = Path(__file__).resolve().parents[2]

_NODE_ANDROID_FIXTURE = String.raw"""
const { createKirinBackup } = require('./backup/src');
const guildId = '123456789012345678';
const userId = '234567890123456789';
const stores = [
  {
    storeId: 'bot', schemaVersion: 1, required: true,
    data: { guilds: { [guildId]: { settings: { welcomeChannelId: '345678901234567890' }, warnings: {} } } }
  },
  {
    storeId: 'community', schemaVersion: 1, required: true,
    data: { guilds: { [guildId]: { settings: {}, suggestions: { counter: 0, items: {} }, tickets: { counter: 0, channels: {}, users: {} }, cases: { counter: 0, items: {} }, roleMenus: {} } } }
  },
  {
    storeId: 'leveling', schemaVersion: 1, required: true,
    data: { guilds: { [guildId]: { users: { [userId]: { xp: 125, chatXp: 80, voiceXp: 45, lastChatAt: 1800000000000 } }, rewardRoles: [], stats: { messages: 4, voiceMinutes: 12 }, reminders: [] } } }
  },
  {
    storeId: 'music', schemaVersion: 1, required: false,
    data: { guilds: { [guildId]: { settings: { volume: 65 }, history: [], playlists: {}, stats: {} } }, users: { [userId]: { favorites: [] } } }
  },
  {
    storeId: 'anime_watchlist', schemaVersion: 1, required: false,
    data: { users: { [userId]: [{ id: 21, title: 'Example Anime', status: 'watching' }] } }
  }
];
const archive = createKirinBackup({
  sourcePlatform: 'android',
  appName: 'Kirin Bots',
  appVersion: '0.3.25',
  createdAtUtc: '2026-12-20T10:00:00.000Z',
  scope: { type: 'full', guildId: null },
  stores
});
process.stdout.write(archive.toString('base64'));
"""

_NODE_READ_STDIN = String.raw"""
const { readKirinBackup } = require('./backup/src');
const chunks = [];
process.stdin.on('data', chunk => chunks.push(chunk));
process.stdin.on('end', () => {
  try {
    const archive = Buffer.concat(chunks);
    const result = readKirinBackup(archive, {
      supportedStoreIds: [
        'bot', 'community', 'leveling', 'music', 'anime_watchlist',
        'server_integrations', 'social_subscriptions', 'telegram_bridges',
        'notification_preferences', 'presence_preferences'
      ]
    });
    process.stdout.write(JSON.stringify({
      format: result.manifest.format,
      sourcePlatform: result.manifest.sourcePlatform,
      scope: result.manifest.scope,
      stores: result.stores.map(item => ({
        storeId: item.storeId,
        schemaVersion: item.schemaVersion,
        required: item.required,
        data: item.data
      })),
      skippedStores: result.skippedStores
    }));
  } catch (error) {
    process.stderr.write(String(error && error.stack || error));
    process.exitCode = 1;
  }
});
"""


@unittest.skipUnless(shutil.which("node"), "Node.js is required for cross-runtime backup tests.")
class BackupCrossRuntimeTests(unittest.TestCase):
    def _run_node(self, script: str, *, input_data: bytes | None = None) -> bytes:
        result = subprocess.run(
            [shutil.which("node") or "node", "-e", script],
            cwd=REPOSITORY_ROOT,
            input=input_data,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=30,
            check=False,
        )
        if result.returncode != 0:
            raise AssertionError(
                "Node backup reference implementation failed:\n"
                + result.stderr.decode("utf-8", errors="replace")[-6000:]
            )
        return result.stdout

    def test_node_generated_android_contract_archive_is_readable_by_python(self):
        encoded = self._run_node(_NODE_ANDROID_FIXTURE).decode("ascii").strip()
        archive = __import__("base64").b64decode(encoded, validate=True)
        result = read_kirin_backup(
            archive,
            {"supported_store_ids": STORE_IDS},
        )

        self.assertEqual(result["manifest"]["format"], "kirinbots.kirinbackup")
        self.assertEqual(result["manifest"]["sourcePlatform"], "android")
        self.assertEqual(result["manifest"]["scope"], {"type": "full", "guildId": None})
        self.assertEqual(
            [item["storeId"] for item in result["stores"]],
            ["bot", "community", "leveling", "music", "anime_watchlist"],
        )
        self.assertEqual(result["skippedStores"], [])
        leveling = next(item["data"] for item in result["stores"] if item["storeId"] == "leveling")
        self.assertEqual(
            leveling["guilds"]["123456789012345678"]["users"]["234567890123456789"]["xp"],
            125,
        )

    def test_python_generated_windows_archive_is_readable_by_node(self):
        archive = create_kirin_backup({
            "source_platform": "windows",
            "app_name": "Kirin Bots",
            "app_version": "0.3.25",
            "created_at_utc": "2026-12-20T10:00:00.000Z",
            "scope": {"type": "full", "guildId": None},
            "stores": [
                {
                    "storeId": "bot", "schemaVersion": 1, "required": True,
                    "data": {"guilds": {"123456789012345678": {"settings": {"prefix": "!"}}}},
                },
                {
                    "storeId": "music", "schemaVersion": 1, "required": False,
                    "data": {"guilds": {}, "users": {"234567890123456789": {"favorites": []}}},
                },
                {
                    "storeId": "server_integrations", "schemaVersion": 1, "required": False,
                    "data": {"guilds": {"123456789012345678": {"aiChannelId": "345678901234567890"}}},
                },
            ],
        })

        decoded = json.loads(self._run_node(_NODE_READ_STDIN, input_data=archive))
        self.assertEqual(decoded["format"], "kirinbots.kirinbackup")
        self.assertEqual(decoded["sourcePlatform"], "windows")
        self.assertEqual(decoded["scope"], {"type": "full", "guildId": None})
        self.assertEqual(
            [item["storeId"] for item in decoded["stores"]],
            ["bot", "music", "server_integrations"],
        )
        self.assertEqual(decoded["skippedStores"], [])
        self.assertEqual(
            decoded["stores"][2]["data"]["guilds"]["123456789012345678"]["aiChannelId"],
            "345678901234567890",
        )


if __name__ == "__main__":
    unittest.main()
