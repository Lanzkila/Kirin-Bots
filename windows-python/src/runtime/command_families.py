"""Reorganize Pycord application commands into user-facing feature families.

Only the slash-command tree is changed. Bridge prefix commands and their callbacks
remain registered on their original command objects.
"""
from __future__ import annotations

import copy
import logging
from typing import Any


def _application_roots(bot: Any) -> tuple[Any, ...]:
    # Pycord keeps commands registered before sync in pending_application_commands.
    # Once synced, they appear in application_commands instead.
    commands = (
        tuple(getattr(bot, "pending_application_commands", ()) or ())
        + tuple(getattr(bot, "application_commands", ()) or ())
    )
    result = []
    seen = set()
    for command in commands:
        marker = id(command)
        if marker not in seen:
            seen.add(marker)
            result.append(command)
    return tuple(result)


def _root_commands(bot: Any) -> dict[str, Any]:
    commands = _application_roots(bot)
    roots: dict[str, Any] = {}
    for command in commands:
        name = str(getattr(command, "name", "") or "").strip().casefold()
        if not name:
            raise RuntimeError("A registered application command has no name.")
        if name in roots:
            raise RuntimeError(f"Duplicate application command root: /{name}")
        roots[name] = command
    if not roots:
        raise RuntimeError("Pycord application command registry is empty; families cannot be built.")
    return roots


def _take_root(bot: Any, roots: dict[str, Any], name: str) -> Any:
    key = name.casefold()
    command = roots.get(key)
    if command is None:
        raise RuntimeError(f"Cannot move missing slash command /{name}.")
    bot.remove_application_command(command)
    del roots[key]
    return command


def _discard_root(bot: Any, roots: dict[str, Any], name: str) -> None:
    _take_root(bot, roots, name)
    # The Bridge extension command and its prefix variant are deliberately untouched.


def _register_family(
    bot: Any,
    discord_module: Any,
    roots: dict[str, Any],
    name: str,
    description: str,
) -> Any:
    if name in roots:
        raise RuntimeError(f"Slash command family /{name} already exists.")
    group = discord_module.SlashCommandGroup(name, description)
    bot.add_application_command(group)
    roots[name] = group
    return group


def _existing_family(roots: dict[str, Any], name: str, description: str) -> Any:
    group = roots.get(name)
    if group is None:
        raise RuntimeError(f"Existing Bridge command family /{name} was not registered.")
    if not hasattr(group, "subcommands") or not callable(getattr(group, "create_subgroup", None)):
        raise RuntimeError(f"/{name} is not a Pycord slash-command group.")
    group.description = description
    return group


def _append_child(parent: Any, command: Any, alias: str | None = None) -> Any:
    children = getattr(parent, "subcommands", None)
    add_command = getattr(parent, "add_command", None)
    if not isinstance(children, list) or not callable(add_command):
        raise RuntimeError(f"Slash command /{getattr(parent, 'name', '?')} has no Pycord child-registration API.")

    if alias and alias != getattr(command, "name", None):
        # BridgeCommand delegates .name to its slash variant. Clone aliased slash
        # leaves so the Bridge wrapper and legacy prefix name remain unchanged.
        command = copy.copy(command)
        command.name = alias

    name = str(getattr(command, "name", "") or "").strip().casefold()
    if not name:
        raise RuntimeError("Cannot attach an unnamed slash command.")
    if any(str(getattr(child, "name", "")).casefold() == name for child in children):
        parent_name = str(getattr(parent, "qualified_name", getattr(parent, "name", "?")))
        raise RuntimeError(f"Duplicate child /{parent_name} {name}.")

    command.parent = parent
    add_command(command)
    return command


def _move(parent: Any, bot: Any, roots: dict[str, Any], source: str, alias: str | None = None) -> Any:
    return _append_child(parent, _take_root(bot, roots, source), alias)


def _subgroup(parent: Any, name: str, description: str) -> Any:
    subgroup = parent.create_subgroup(name, description)
    if subgroup not in getattr(parent, "subcommands", ()):
        raise RuntimeError(f"Pycord did not attach subgroup {name!r}.")
    return subgroup


def _validate_tree(bot: Any) -> dict[str, Any]:
    roots = _application_roots(bot)
    by_name = {str(getattr(command, "name", "")).casefold(): command for command in roots}
    expected = {
        "music", "video", "anilist", "notify", "moderation", "server",
        "community", "bot", "adult", "l4d2", "utility",
    }
    actual = set(by_name)
    if actual != expected:
        missing = ", ".join("/" + item for item in sorted(expected - actual)) or "none"
        unexpected = ", ".join("/" + item for item in sorted(actual - expected)) or "none"
        raise RuntimeError(
            "Unexpected Python slash-command roots after family migration "
            f"(missing: {missing}; unexpected: {unexpected})."
        )

    for root in roots:
        children = tuple(getattr(root, "subcommands", ()) or ())
        if len(children) > 25:
            raise RuntimeError(f"/{root.name} exceeds Discord's 25-child limit.")
        for child in children:
            nested = tuple(getattr(child, "subcommands", ()) or ())
            if nested and len(nested) > 25:
                raise RuntimeError(f"/{root.name} {child.name} exceeds Discord's 25-child limit.")
            if any(getattr(item, "subcommands", None) for item in nested):
                raise RuntimeError("Discord slash command families cannot contain a third command level.")

    music = by_name["music"]
    anilist = by_name["anilist"]
    if len(getattr(music, "subcommands", ()) or ()) != 25:
        raise RuntimeError("The /music family must contain exactly 25 top-level choices.")
    if len(getattr(anilist, "subcommands", ()) or ()) != 25:
        raise RuntimeError("The /anilist family must contain exactly 25 top-level choices.")
    return by_name


def register_command_families(bot: Any, *, discord_module: Any, logger: logging.Logger) -> None:
    """Move only slash variants into coherent feature families."""
    roots = _root_commands(bot)

    music = _register_family(bot, discord_module, roots, "music", "Music player, playlist, DJ, radio dan tetapan audio")
    existing_video = _take_root(bot, roots, "video")
    video = _register_family(bot, discord_module, roots, "video", "Player video daripada YouTube dan sumber lain")
    _append_child(video, existing_video, "watch")
    server = _register_family(bot, discord_module, roots, "server", "Maklumat, konfigurasi dan tetapan server")
    community = _register_family(bot, discord_module, roots, "community", "Suggestion, ticket dan role komuniti")

    anilist = _existing_family(roots, "anilist", "Carian anime, manga, watak, staff dan AniList")
    notify = _existing_family(roots, "notify", "Feed, MAL News, Social, Telegram dan notifikasi")
    moderation = _existing_family(roots, "moderation", "Moderasi ahli, channel dan rekod kes")
    bot_family = _existing_family(roots, "bot", "Bantuan, status dan pengurusan Kirin Bot")

    # Music: retain the existing playback handlers; expose old settings and aliases as groups.
    for name in (
        "join", "play", "queue", "nowplaying", "pause", "resume", "skip", "stop",
        "history", "favorites", "lyrics", "back", "volume", "loop", "autoplay",
        "shuffle", "clear", "remove", "voteskip",
    ):
        _move(music, bot, roots, name)

    _append_child(music, _take_root(bot, roots, "playlist"))
    _append_child(music, _take_root(bot, roots, "dj"))
    _append_child(music, _take_root(bot, roots, "radio"))

    settings = _subgroup(music, "settings", "Tetapan player, audio dan request channel")
    for source, alias in (
        ("musicconfig", "config"),
        ("music247", "247"),
        ("voteskiptoggle", "voteskiptoggle"),
        ("musicrequestchannel", "requestchannel"),
        ("musicremovechannel", "removechannel"),
        ("musicresume", "resume"),
        ("musicfilter", "filter"),
        ("equalizer", "equalizer"),
        ("karaoke", "karaoke"),
        ("skin", "skin"),
    ):
        _move(settings, bot, roots, source, alias)

    shortcuts = _subgroup(music, "shortcuts", "Alias pendek untuk kawalan music")
    for name in ("j", "p", "u", "r", "k", "s", "q", "l", "n"):
        _move(shortcuts, bot, roots, name)

    stats = _subgroup(music, "stats", "Statistik music per pengguna dan server")
    _move(stats, bot, roots, "mystats")
    _move(stats, bot, roots, "musicstats")

    # These old slash-only shortcuts duplicate playlist and DJ subcommands.
    # Prefix variants remain available because only their application commands are removed.
    for name in (
        "playlistlist", "playlistsave", "playlistload", "playlistdelete",
        "djstatus", "djmode", "djrole", "djremoverole", "djidle",
    ):
        _discard_root(bot, roots, name)

    # Video playback remains backed by the same yt-dlp and YouTube handlers.
    _move(video, bot, roots, "youtube", "youtube")

    # AniList and watchlist share one command family; MAL News belongs to notifications.
    for source, alias in (
        ("animeairing", "airing"),
        ("character", "character"),
        ("seiyuu", "seiyuu"),
        ("animerandom", "random"),
        ("countdown", "countdown"),
        ("animecompare", "compare"),
    ):
        _move(anilist, bot, roots, source, alias)
    _append_child(anilist, _take_root(bot, roots, "watchlist"))

    # Notifications use one entry point with one subgroup per provider or feature.
    for name in ("malnews", "social", "telegram", "quiet", "healthwatch"):
        _append_child(notify, _take_root(bot, roots, name))
    _move(notify, bot, roots, "notiftest")
    _move(notify, bot, roots, "sources")

    # Moderation keeps its existing handler group and adopts the adjacent admin groups.
    _append_child(moderation, _take_root(bot, roots, "caseadmin"))
    _append_child(moderation, _take_root(bot, roots, "automod"))

    # Server information, configuration and server-scoped tools.
    for name in (
        "rank", "leaderboard", "levelrewards", "reminder", "serverstats",
        "setaichannel", "settempvoice", "ai", "setup",
    ):
        _move(server, bot, roots, name)
    for name in ("prefix", "config", "system"):
        _append_child(server, _take_root(bot, roots, name))

    # Community commands share one root while retaining their original subcommand handlers.
    for name in ("suggest", "suggeststatus", "suggestconfig", "ticket", "rolemenu"):
        _append_child(community, _take_root(bot, roots, name))

    # General bot commands and owner console share /bot.
    for name in ("ping", "help", "changelog", "backup", "owner"):
        _move(bot_family, bot, roots, name)
    _append_child(bot_family, _take_root(bot, roots, "presence"))

    families = _validate_tree(bot)
    logger.info(
        "Registered Python slash-command families: %s",
        ", ".join("/" + name for name in sorted(families)),
    )
