from __future__ import annotations

import base64
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from backup.core import create_kirin_backup, read_kirin_backup
from backup.windows_adapter import STORE_IDS, restore_backup

REPOSITORY_ROOT = Path(__file__).resolve().parents[2]

_NODE_ANDROID_FIXTURE = r"""
const { createKirinBackup } = require('./backup/src');
const guildId = '123456789012345678';
const userId = '234567890123456789';
const roleId = '456789012345678901';
const channelId = '345678901234567890';
const stores = [
  {
    storeId: 'bot', schemaVersion: 1, required: true,
    data: { guilds: { [guildId]: {
      settings: { welcomeChannelId: channelId },
      warnings: { [userId]: [{ reason: 'Android fixture warning', moderatorId: roleId, at: 1800000000000 }] }
    } } }
  },
  {
    storeId: 'community', schemaVersion: 1, required: true,
    data: { guilds: { [guildId]: {
      settings: { suggestionChannelId: channelId, ticketCategoryId: roleId, automod: { spam: true, caps: false } },
      suggestions: { counter: 1, items: { '1': { id: '1', status: 'open', text: 'Android fixture', up: [userId], down: [] } } },
      tickets: { counter: 1, channels: { '567890123456789012': { id: '1', userId, channelId: '567890123456789012', status: 'open' } }, users: { [userId]: '567890123456789012' } },
      cases: { counter: 1, items: { '1': { id: 1, type: 'warn', targetId: userId, moderatorId: roleId, reason: 'fixture' } } },
      roleMenus: { '678901234567890123': { roles: [roleId], createdAt: 0 } }
    } } }
  },
  {
    storeId: 'leveling', schemaVersion: 1, required: true,
    data: { guilds: { [guildId]: {
      users: { [userId]: { xp: 125, chatXp: 80, voiceXp: 45, lastChatAt: 1800000000000 } },
      rewardRoles: [{ level: 5, roleId, roleName: 'Level Five' }],
      stats: { messages: 4, voiceMinutes: 12 },
      reminders: [{ userId, channelId, text: 'Android reminder', dueAt: 1800000001000 }]
    } } }
  },
  {
    storeId: 'music', schemaVersion: 1, required: false,
    data: { guilds: { [guildId]: { settings: { volume: 65 }, history: [], playlists: {}, stats: {} } }, users: { [userId]: { favorites: [{ id: 'favorite-1', url: 'https://www.youtube.com/watch?v=favorite-1', title: 'Example Favorite', duration: 120 }] } } }
  },
  {
    storeId: 'anime_watchlist', schemaVersion: 1, required: false,
    data: { users: { [userId]: [{ id: 21, title: 'Example Anime', status: 'watching' }] } }
  }
];
// Payload contract follows the five store groups emitted by Android KirinBackupManager.collectStores().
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

_NODE_READ_STDIN = r"""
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
        archive = base64.b64decode(encoded, validate=True)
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

    def test_android_contract_fixture_restores_all_shared_store_families(self):
        encoded = self._run_node(_NODE_ANDROID_FIXTURE).decode("ascii").strip()
        archive = base64.b64decode(encoded, validate=True)

        with tempfile.TemporaryDirectory() as temporary:
            data_dir = Path(temporary) / "data"
            data_dir.mkdir()
            result = restore_backup(
                archive,
                data_dir,
                runtime_active_checker=lambda _path: False,
            )

            settings = json.loads((data_dir / "settings.json").read_text(encoding="utf-8"))
            warnings = json.loads((data_dir / "warnings.json").read_text(encoding="utf-8"))
            features = json.loads((data_dir / "features.json").read_text(encoding="utf-8"))
            advanced = json.loads((data_dir / "advanced.json").read_text(encoding="utf-8"))
            music = json.loads((data_dir / "music.json").read_text(encoding="utf-8"))

            guild = "123456789012345678"
            user = "234567890123456789"
            self.assertEqual(settings[guild]["welcomeChannelId"], "345678901234567890")
            self.assertEqual(warnings[guild][user][0]["reason"], "Android fixture warning")

            community = features["guilds"][guild]
            self.assertTrue(community["settings"]["automod"]["spam"])
            self.assertEqual(community["suggestions"]["items"]["1"]["up"], [user])
            self.assertEqual(community["tickets"]["channels"]["567890123456789012"]["uid"], user)
            self.assertEqual(community["cases"]["items"]["1"]["type"], "warn")
            self.assertEqual(
                community["roleMenus"]["678901234567890123"]["roles"],
                ["456789012345678901"],
            )
            self.assertEqual(features["users"][user]["watchlist"]["21"]["title"], "Example Anime")

            level_guild = advanced["guilds"][guild]
            self.assertEqual(level_guild["users"][user]["xp"], 125)
            self.assertEqual(level_guild["users"][user]["lastChat"], 1800000000000)
            self.assertEqual(level_guild["levelRewards"]["roles"]["5"], "456789012345678901")
            self.assertEqual(advanced["reminders"][0]["text"], "Android reminder")

            self.assertEqual(music["guilds"][guild]["settings"]["volume"], 65)
            self.assertEqual(music["users"][user]["favorites"][0]["title"], "Example Favorite")
            self.assertEqual(
                set(result["restored"]),
                {"bot", "community", "leveling", "music", "anime_watchlist"},
            )
            self.assertTrue(Path(result["safetySnapshot"]).is_dir())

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
