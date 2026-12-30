from __future__ import annotations

import logging
import unittest
from types import SimpleNamespace

from runtime.command_families import register_command_families


class FakeSlashCommand:
    def __init__(self, name: str, description: str = "Command", parent=None):
        self.name = name
        self.description = description
        self.parent = parent

    @property
    def qualified_name(self) -> str:
        return f"{self.parent.qualified_name} {self.name}" if self.parent else self.name


class FakeSlashCommandGroup(FakeSlashCommand):
    def __init__(self, name: str, description: str = "Family", parent=None):
        super().__init__(name, description, parent)
        self.subcommands: list[FakeSlashCommand] = []

    def add_command(self, command):
        command.parent = self
        self.subcommands.append(command)

    def create_subgroup(self, name: str, description: str):
        subgroup = FakeSlashCommandGroup(name, description, self)
        self.subcommands.append(subgroup)
        return subgroup

    def walk_commands(self):
        for command in self.subcommands:
            yield command
            if isinstance(command, FakeSlashCommandGroup):
                yield from command.walk_commands()


class FakeBot:
    def __init__(self, commands):
        self.pending_application_commands = list(commands)
        self.application_commands = []
        self.bridge_commands = [
            SimpleNamespace(name="playlistlist", qualified_name="playlistlist"),
            SimpleNamespace(name="djstatus", qualified_name="djstatus"),
        ]

    def remove_application_command(self, command):
        self.pending_application_commands.remove(command)
        return command

    def add_application_command(self, command):
        self.pending_application_commands.append(command)
        return command


class FakeDiscord:
    SlashCommandGroup = FakeSlashCommandGroup


def _group(name: str, children: tuple[str, ...] = ()) -> FakeSlashCommandGroup:
    group = FakeSlashCommandGroup(name)
    for child in children:
        group.subcommands.append(FakeSlashCommand(child, parent=group))
    return group


def _leaf(name: str) -> FakeSlashCommand:
    return FakeSlashCommand(name)


def _paths(root: FakeSlashCommandGroup) -> set[str]:
    return {command.qualified_name for command in root.walk_commands()}


def _registry() -> list[FakeSlashCommand]:
    groups = [
        _group("anilist", (
            "list", "setchannel", "removechannel", "setrole", "removerole", "add",
            "remove", "clear", "test", "follow", "unfollow", "mylist",
            "seasonal", "schedule", "studio", "manga", "staff", "trending",
        )),
        _group("notify", ("list", "add", "remove")),
        _group("moderation", ("help", "case", "cases", "temprole")),
        _group("bot", ("cleanup", "reload", "cache", "diagnostics")),
        _group("playlist", ("list", "save", "load", "delete")),
        _group("dj", ("status", "mode", "role", "removerole", "idle")),
        _group("radio", ("list", "play", "nowplaying", "reconnect", "stop", "add", "remove")),
        _group("watchlist", ("list", "add", "remove", "status")),
        _group("prefix", ("show", "set", "reset")),
        _group("config", ("export", "import")),
        _group("system", ("help", "status", "userinfo", "serverinfo", "avatar")),
        _group("presence", ("set", "auto", "status", "reset")),
        _group("malnews", ("status", "setchannel", "removechannel", "setrole", "removerole", "test")),
        _group("social", ("list", "add", "remove", "test")),
        _group("telegram", ("list", "add", "remove", "discover", "test", "status")),
        _group("healthwatch", ("status", "test")),
        _group("quiet", ("status", "set", "off", "flush")),
        _group("caseadmin", ("delete",)),
        _group("automod", ("status", "spam", "duplicates", "mentions", "invites", "caps")),
        _group("suggestconfig", ("setchannel", "removechannel")),
        _group("ticket", ("panel", "close")),
        _group("rolemenu", ("create",)),
        _group("adult", ("cosplay", "manga", "video")),
        _group("l4d2", ("map", "addon")),
        _group("utility", ("help", "calc", "currency", "unit", "percent", "time", "bmi", "random")),
    ]
    leaves = [
        "join", "play", "queue", "nowplaying", "pause", "resume", "skip", "stop",
        "history", "favorites", "lyrics", "back", "volume", "loop", "autoplay",
        "shuffle", "clear", "remove", "voteskip",
        "musicconfig", "music247", "voteskiptoggle", "musicrequestchannel",
        "musicremovechannel", "musicresume", "musicfilter", "equalizer", "karaoke", "skin",
        "playlistlist", "playlistsave", "playlistload", "playlistdelete",
        "djstatus", "djmode", "djrole", "djremoverole", "djidle",
        "j", "p", "u", "r", "k", "s", "q", "l", "n", "mystats", "musicstats",
        "animeairing", "character", "seiyuu", "animerandom", "countdown", "animecompare",
        "notiftest", "sources",
        "rank", "leaderboard", "levelrewards", "reminder", "serverstats",
        "setaichannel", "settempvoice", "ai", "setup",
        "suggest", "suggeststatus",
        "ping", "help", "changelog", "backup", "owner",
        "video", "yt",
    ]
    return [*groups, *(_leaf(name) for name in leaves)]


class CommandFamilyTests(unittest.TestCase):
    def test_slash_roots_are_consolidated_without_mutating_prefix_commands(self):
        registry = _registry()
        original_slash_commands = {command.name: command for command in registry}
        bot = FakeBot(registry)
        prefix_commands = tuple(bot.bridge_commands)

        register_command_families(
            bot,
            discord_module=FakeDiscord,
            logger=logging.getLogger("test.command_families"),
        )

        roots = {command.name: command for command in bot.pending_application_commands}
        self.assertEqual(
            set(roots),
            {
                "music", "video", "anilist", "notify", "moderation", "server",
                "community", "bot", "adult", "l4d2", "utility",
            },
        )
        self.assertEqual(tuple(bot.bridge_commands), prefix_commands)
        self.assertEqual([item.name for item in bot.bridge_commands], ["playlistlist", "djstatus"])
        # Aliases are slash-only copies; Bridge wrapper and prefix names remain intact.
        for name in ("video", "yt", "animeairing", "musicconfig", "music247"):
            self.assertEqual(original_slash_commands[name].name, name)

    def test_existing_handlers_appear_under_their_feature_family_paths(self):
        bot = FakeBot(_registry())
        register_command_families(
            bot,
            discord_module=FakeDiscord,
            logger=logging.getLogger("test.command_families"),
        )
        roots = {command.name: command for command in bot.pending_application_commands}
        paths = {name: _paths(command) for name, command in roots.items() if isinstance(command, FakeSlashCommandGroup)}

        expected = {
            "music play",
            "music playlist save",
            "music dj status",
            "music radio reconnect",
            "music settings requestchannel",
            "music settings config",
            "music shortcuts p",
            "music stats mystats",
            "video watch",
            "video youtube",
            "anilist list",
            "anilist airing",
            "anilist watchlist list",
            "anilist watchlist add",
            "notify list",
            "notify malnews status",
            "notify malnews test",
            "notify social list",
            "notify social add",
            "notify telegram list",
            "notify telegram discover",
            "notify quiet flush",
            "notify healthwatch status",
            "notify healthwatch test",
            "moderation caseadmin delete",
            "moderation automod status",
            "server prefix show",
            "server config export",
            "server system status",
            "server setup",
            "community suggest",
            "community ticket panel",
            "community rolemenu create",
            "bot presence auto",
            "bot presence status",
            "bot diagnostics",
            "utility help",
            "adult cosplay",
            "l4d2 map",
            "utility currency",
        }
        all_paths = set().union(*paths.values())
        self.assertTrue(expected.issubset(all_paths), sorted(expected - all_paths))

    def test_discord_child_limits_are_respected_and_duplicate_roots_are_removed(self):
        bot = FakeBot(_registry())
        register_command_families(
            bot,
            discord_module=FakeDiscord,
            logger=logging.getLogger("test.command_families"),
        )
        roots = {command.name: command for command in bot.pending_application_commands}
        self.assertEqual(len(roots["music"].subcommands), 25)
        self.assertEqual(len(roots["anilist"].subcommands), 25)
        for root in roots.values():
            children = getattr(root, "subcommands", ())
            self.assertLessEqual(len(children), 25, root.name)
            for child in children:
                self.assertLessEqual(len(getattr(child, "subcommands", ())), 25, child.qualified_name)

        music_paths = _paths(roots["music"])
        self.assertNotIn("music playlistlist", music_paths)
        self.assertNotIn("music djstatus", music_paths)
        self.assertIn("adult cosplay", _paths(roots["adult"]))
        self.assertIn("l4d2 addon", _paths(roots["l4d2"]))
        self.assertIn("utility calc", _paths(roots["utility"]))


if __name__ == "__main__":
    unittest.main()
