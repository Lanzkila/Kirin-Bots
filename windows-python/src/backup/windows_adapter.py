"""Windows data-store adapter for the portable KirinBackup v1 archive."""

from __future__ import annotations

import copy
import json
import math
import os
import re
import secrets
from collections.abc import Mapping, Sequence
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl, urlsplit, urlunsplit
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from core.presence_policy import normalize_config
from runtime_lock import is_runtime_active
from .core import create_kirin_backup, read_kirin_backup

from .registry import create_store_registry
from .zip_archive import read_zip

STORE_IDS = (
    "bot", "community", "leveling", "music", "anime_watchlist",
    "server_integrations", "social_subscriptions", "telegram_bridges",
    "notification_preferences", "presence_preferences",
)
WINDOWS_OPTIONAL_STORE_IDS = frozenset({
    "server_integrations", "social_subscriptions", "telegram_bridges",
    "notification_preferences", "presence_preferences",
})
LEGACY_JSON_FILES = (
    "settings.json", "warnings.json", "features.json", "advanced.json",
    "music.json", "telegram.json", "notification-center.json", "presence.json",
)
BOT_SETTING_FIELDS = (
    "welcomeChannelId", "leaveChannelId", "logChannelId",
    "errorLogChannelId", "autoRoleId",
)
MUSIC_SETTING_FIELDS = (
    "djMode", "djRoleId", "idleMinutes", "requestChannelId",
    "twentyFourSeven", "voteSkip", "filter", "playerColor",
    "playerColorMode", "karaokeMode", "bass", "mid", "treble",
    "volume", "prefix", "equalizer",
)
TRACK_FIELDS = (
    "id", "url", "title", "duration", "thumbnail", "author", "source",
    "album", "year", "bitrate", "requesterId", "requestId", "playedAt", "savedAt",
)
WATCH_FIELDS = ("id", "title", "url", "status", "averageScore", "savedAt", "updatedAt")
COMMUNITY_SETTING_FIELDS = ("suggestionChannelId", "ticketCategoryId")
WINDOWS_INTEGRATION_FIELDS = (
    "aiChannelId", "tempCreatorId", "feeds", "social", "anime", "malNews", "levelRewards",
)
_MAX_SAFE_INTEGER = 9_007_199_254_740_991
_SNOWFLAKE = re.compile(r"^\d{17,20}$")
_STORE_REGISTRY = create_store_registry([
    {
        "storeId": "bot", "schemaVersion": 1, "scope": "guild", "required": True,
        "portableFields": ["guilds.settings", "guilds.warnings"],
        "excludedFields": ["tokens", "credentials", "runtime", "cache"],
        "adapters": {"android": "BotDataStore", "windows": "settings.json + warnings.json"},
    },
    {
        "storeId": "community", "schemaVersion": 1, "scope": "guild", "required": True,
        "portableFields": ["guilds.settings", "guilds.suggestions", "guilds.tickets", "guilds.cases", "guilds.roleMenus"],
        "excludedFields": ["temporaryRoles", "pendingDeletes", "activeChannels", "runtime"],
        "adapters": {"android": "CommunityDataStore + BotDataStore", "windows": "features.json"},
    },
    {
        "storeId": "leveling", "schemaVersion": 1, "scope": "guild", "required": True,
        "portableFields": ["guilds.users.xp", "guilds.users.chatXp", "guilds.users.voiceXp", "guilds.users.lastChatAt", "guilds.rewardRoles", "guilds.stats", "guilds.reminders"],
        "excludedFields": ["voiceSessions", "activeVoice", "runtime"],
        "adapters": {"android": "LevelingDataStore", "windows": "advanced.json"},
    },
    {
        "storeId": "music", "schemaVersion": 1, "scope": "mixed", "required": False,
        "portableFields": ["guilds.settings", "guilds.history", "guilds.playlists", "guilds.stats", "users.favorites"],
        "excludedFields": ["session", "lastSession", "voiceConnection", "queueRuntime", "credentials"],
        "adapters": {"android": "MusicDataStore", "windows": "music.json"},
    },
    {
        "storeId": "anime_watchlist", "schemaVersion": 1, "scope": "global", "required": False,
        "portableFields": ["users.watchlist"],
        "excludedFields": ["tokens", "credentials", "cache"],
        "adapters": {"android": "AnimeWatchlistDataStore", "windows": "features.json users.watchlist"},
    },
    {
        "storeId": "server_integrations", "schemaVersion": 1, "scope": "guild", "required": False,
        "portableFields": ["guilds.aiChannelId", "guilds.tempCreatorId", "guilds.feeds", "guilds.anime", "guilds.malNews", "guilds.levelRewards"],
        "excludedFields": ["guilds.seen", "guilds.voiceSessions", "guilds.anime.sent", "guilds.anime.userSent", "guilds.levelRewardRuntime", "guilds.malNews.lastGuid", "guilds.malNews.lastSeenAt", "feeds.lastKey", "feeds.lastSeenAt", "feeds.lastCheckedAt"],
        "adapters": {"android": "Optional Windows-only settings; skipped by current Android reader", "windows": "advanced.json"},
    },
    {
        "storeId": "social_subscriptions", "schemaVersion": 1, "scope": "guild", "required": False,
        "portableFields": ["guilds.social.type", "guilds.social.source", "guilds.social.channelId", "guilds.social.roleId"],
        "excludedFields": ["lastKey", "lastSeenAt", "lastCheckedAt", "lastError", "runtime", "cache"],
        "adapters": {"android": "Optional Windows-only subscriptions; skipped by current Android reader", "windows": "advanced.json guilds.social"},
    },
    {
        "storeId": "telegram_bridges", "schemaVersion": 1, "scope": "guild", "required": False,
        "portableFields": ["guilds.bridges.id", "guilds.bridges.telegramChatId", "guilds.bridges.title", "guilds.bridges.username", "guilds.bridges.type", "guilds.bridges.discordChannelId", "guilds.bridges.roleId", "guilds.bridges.enabled", "guilds.bridges.createdAt"],
        "excludedFields": ["lastUpdateId", "seenChats", "pending", "lastDeliveredUpdateId", "lastDeliveredMessageId", "lastError", "credentials", "attachments"],
        "adapters": {"android": "Optional Windows-only settings; skipped by current Android reader", "windows": "telegram.json"},
    },
    {
        "storeId": "notification_preferences", "schemaVersion": 1, "scope": "guild", "required": False,
        "portableFields": ["guilds.quiet.enabled", "guilds.quiet.start", "guilds.quiet.end", "guilds.quiet.timezone"],
        "excludedFields": ["pending", "deliveryLog", "runtime", "notification-pending attachments"],
        "adapters": {"android": "Optional Windows-only settings; skipped by current Android reader", "windows": "notification-center.json"},
    },
    {
        "storeId": "presence_preferences", "schemaVersion": 1, "scope": "global", "required": False,
        "portableFields": ["config.mode", "config.manual", "config.auto.intervalSeconds"],
        "excludedFields": ["Discord token", "Gateway session", "runtime"],
        "adapters": {"android": "Optional Windows-only settings; skipped by current Android reader", "windows": "presence.json"},
    },
])


def _object(value: object) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _pick(value: object, keys: Sequence[str]) -> dict[str, Any]:
    source = _object(value)
    return {key: copy.deepcopy(source[key]) for key in keys if key in source}


def _number(value: object, default: float = 0.0) -> float:
    if value is None or value == "":
        return 0.0
    if isinstance(value, bool):
        return 1.0 if value else 0.0
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return default
    return number


def _non_negative(value: object, *, integer: bool = False) -> int | float:
    number = _number(value)
    if not math.isfinite(number) or number < 0:
        return 0
    number = min(number, _MAX_SAFE_INTEGER)
    return math.floor(number) if integer else number


def _valid_snowflake(value: object) -> bool:
    return isinstance(value, str) and bool(_SNOWFLAKE.fullmatch(value))


def _pick_array(value: object, mapper: Any, maximum: int = 5000) -> list[Any]:
    if not isinstance(value, list):
        return []
    output = []
    for item in value[:maximum]:
        cleaned = mapper(item)
        if cleaned is not None:
            output.append(cleaned)
    return output


def _clean_warnings(value: object) -> dict[str, list[dict[str, Any]]]:
    result: dict[str, list[dict[str, Any]]] = {}
    for user_id, warnings in _object(value).items():
        if not _valid_snowflake(user_id):
            continue
        result[user_id] = _pick_array(warnings, lambda item: None if not isinstance(item, dict) else {
            "reason": str(item.get("reason") or "")[:500],
            "moderatorId": str(item.get("moderatorId") or "")[:32],
            "at": _non_negative(item.get("at"), integer=False),
        }, 1000)
    return result


def _clean_track(track: object) -> dict[str, Any] | None:
    if not isinstance(track, dict):
        return None
    url = track.get("url") if isinstance(track.get("url"), str) else ""
    title = str(track.get("title") or "")
    if not re.match(r"^https?://", url, re.IGNORECASE) or not title.strip():
        return None
    result = _pick(track, TRACK_FIELDS)
    result["url"] = url[:2048]
    result["title"] = title[:300]
    result["duration"] = _number(track.get("duration", track.get("durationSeconds", 0)))
    if not math.isfinite(result["duration"]) or result["duration"] < 0:
        result["duration"] = 0
    result["author"] = str(track.get("author") or "Unknown")[:200]
    result["source"] = str(track.get("source") or "Unknown")[:80]
    result["requesterId"] = str(track.get("requesterId") or track.get("requester") or "")[:32]
    for key in ("thumbnail", "album", "year"):
        if result.get(key) is not None:
            result[key] = str(result[key])[:2048]
    if "bitrate" in result:
        bitrate = _number(result["bitrate"], default=float("nan"))
        result["bitrate"] = min(1_000_000, bitrate) if math.isfinite(bitrate) and bitrate > 0 else None
    return result


def _clean_track_array(value: object, maximum: int = 100) -> list[dict[str, Any]]:
    return _pick_array(value, _clean_track, maximum)


def _to_windows_track(value: object) -> dict[str, Any] | None:
    item = _clean_track(value)
    if item is None:
        return None
    requester = item.pop("requesterId", "")
    item.pop("id", None)
    item["requester"] = requester or None
    return item


def _to_windows_tracks(value: object, maximum: int = 100) -> list[dict[str, Any]]:
    return _pick_array(value, _to_windows_track, maximum)


def _clean_stats(value: object) -> dict[str, Any]:
    source = _object(value)
    result: dict[str, Any] = {}
    for key in ("tracks", "artists"):
        clean = {}
        for raw_id, raw_count in _object(source.get(key)).items():
            count = _number(raw_count, default=float("nan"))
            if math.isfinite(count) and count >= 0:
                clean[str(raw_id)[:300]] = min(_MAX_SAFE_INTEGER, count)
        if clean:
            result[key] = clean

    users: dict[str, Any] = {}
    for user_id, raw_user in _object(source.get("users")).items():
        if not _valid_snowflake(user_id):
            continue
        user = _object(raw_user)

        def counts(bucket: object) -> dict[str, float]:
            output = {}
            for key, value in _object(bucket).items():
                count = _number(value, default=float("nan"))
                if math.isfinite(count) and count >= 0:
                    output[str(key)[:300]] = count
            return output

        users[user_id] = {
            "requests": _non_negative(user.get("requests")),
            "played": _non_negative(user.get("played")),
            "seconds": _non_negative(user.get("seconds")),
            "tracks": counts(user.get("tracks")),
            "artists": counts(user.get("artists")),
        }
    if users:
        result["users"] = users
    return result


def _clean_music_settings(value: object) -> dict[str, Any]:
    result = _pick(value, MUSIC_SETTING_FIELDS)
    if isinstance(result.get("equalizer"), dict):
        result["equalizer"] = _pick(result["equalizer"], ("bass", "mid", "treble"))
    return result


def _clean_music_store(native: object) -> dict[str, Any]:
    source = _object(native)
    guilds: dict[str, Any] = {}
    for guild_id, raw in _object(source.get("guilds")).items():
        if not _valid_snowflake(guild_id):
            continue
        item = _object(raw)
        data: dict[str, Any] = {}
        if isinstance(item.get("settings"), dict):
            data["settings"] = _clean_music_settings(item["settings"])
        data["history"] = _clean_track_array(item.get("history"), 500)
        raw_playlists = _object(item.get("playlists"))
        users_bucket = raw_playlists.get("users")
        playlist_users = _object(users_bucket if users_bucket is not None else raw_playlists)
        data["playlists"] = {}
        for user_id, raw_bucket in playlist_users.items():
            if not _valid_snowflake(user_id):
                continue
            bucket = {}
            for key, raw_playlist in _object(raw_bucket).items():
                playlist = _object(raw_playlist)
                tracks = _clean_track_array(playlist.get("tracks"), 100)
                if not tracks:
                    continue
                playlist_key = str(key)[:80]
                bucket[playlist_key] = {
                    "name": str(playlist.get("name") or key)[:80],
                    "savedAt": _number(playlist.get("savedAt")),
                    "tracks": tracks,
                }
            if bucket:
                data["playlists"][user_id] = bucket
        data["stats"] = _clean_stats(item.get("stats"))
        guilds[guild_id] = data

    users: dict[str, Any] = {}
    for user_id, raw in _object(source.get("users")).items():
        if not _valid_snowflake(user_id):
            continue
        users[user_id] = {"favorites": _clean_track_array(_object(raw).get("favorites"), 100)}
    return {"guilds": guilds, "users": users}


def _clean_community_store(native: object, bot_native: object | None = None) -> dict[str, Any]:
    source = _object(native)
    bot_guilds = _object(_object(bot_native).get("guilds"))
    guilds: dict[str, Any] = {}
    for guild_id in set(_object(source.get("guilds"))) | set(bot_guilds):
        if not _valid_snowflake(guild_id):
            continue
        raw = _object(_object(source.get("guilds")).get(guild_id))
        bot = _object(bot_guilds.get(guild_id))
        feature_settings = _object(raw.get("settings", raw.get("communitySettings")))
        settings: dict[str, Any] = {}
        for key in COMMUNITY_SETTING_FIELDS:
            value = feature_settings.get(key, raw.get(key))
            if value is not None:
                settings[key] = value
        settings["automod"] = _pick(feature_settings.get("automod", raw.get("automod")), ("spam", "duplicates", "mentions", "invites", "caps"))

        raw_suggestions = _object(raw.get("suggestions"))
        suggestions = {
            "counter": max(0, int(_number(raw_suggestions.get("counter")))),
            "items": {},
        }
        for item_id, raw_item in _object(raw_suggestions.get("items")).items():
            item = _object(raw_item)
            suggestions["items"][item_id] = {
                **_pick(item, (
                    "id", "status", "createdAt", "updatedAt", "authorId",
                    "authorTag", "text", "channelId", "messageId",
                )),
                "up": [value for value in item.get("up", item.get("upVotes", [])) if isinstance(value, str)]
                if isinstance(item.get("up", item.get("upVotes", [])), list) else [],
                "down": [value for value in item.get("down", item.get("downVotes", [])) if isinstance(value, str)]
                if isinstance(item.get("down", item.get("downVotes", [])), list) else [],
            }

        raw_tickets = _object(raw.get("tickets"))
        tickets = {"counter": max(0, int(_number(raw_tickets.get("counter")))), "channels": {}, "users": {}}
        for channel_id, raw_ticket in _object(raw_tickets.get("channels")).items():
            ticket = _object(raw_ticket)
            tickets["channels"][channel_id] = {
                **_pick(ticket, ("id", "channelId", "openedAt", "status")),
                "userId": str(ticket.get("userId") or ticket.get("uid") or "")[:32],
            }
        for user_id, channel_id in _object(raw_tickets.get("users")).items():
            if isinstance(channel_id, str):
                tickets["users"][user_id] = channel_id

        raw_cases = _object(raw.get("cases"))
        cases = {"counter": max(0, int(_number(raw_cases.get("counter")))), "items": {}}
        for case_id, raw_item in _object(raw_cases.get("items")).items():
            cases["items"][case_id] = _pick(raw_item, (
                "id", "type", "targetId", "moderatorId", "reason", "at", "minutes",
            ))

        role_menus: dict[str, Any] = {}
        for message_id, raw_menu in _object(raw.get("roleMenus")).items():
            menu = _object(raw_menu)
            raw_roles = menu.get("roles", raw_menu if isinstance(raw_menu, list) else [])
            roles = [value for value in raw_roles if isinstance(value, str) and _valid_snowflake(value)][:5] if isinstance(raw_roles, list) else []
            role_menus[message_id] = {"roles": roles, "createdAt": _non_negative(menu.get("createdAt"))}
        for message_id, raw_roles in _object(bot.get("roleMenus")).items():
            if message_id in role_menus:
                continue
            roles = [value for value in raw_roles if isinstance(value, str) and _valid_snowflake(value)][:5] if isinstance(raw_roles, list) else []
            role_menus[message_id] = {"roles": roles, "createdAt": 0}

        guilds[guild_id] = {
            "settings": settings,
            "suggestions": suggestions,
            "tickets": tickets,
            "cases": cases,
            "roleMenus": role_menus,
        }
    return {"guilds": guilds}


def _clean_leveling_store(native: object, reminders: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    source = _object(native)
    selected_reminders = reminders or []
    guild_ids = set(_object(source.get("guilds"))) | {item["guildId"] for item in selected_reminders}
    guilds: dict[str, Any] = {}
    for guild_id in guild_ids:
        if not _valid_snowflake(guild_id):
            continue
        item = _object(_object(source.get("guilds")).get(guild_id))
        users: dict[str, Any] = {}
        for user_id, raw_user in _object(item.get("users")).items():
            if not _valid_snowflake(user_id):
                continue
            user = _object(raw_user)
            users[user_id] = {
                "xp": _non_negative(user.get("xp")),
                "chatXp": _non_negative(user.get("chatXp")),
                "voiceXp": _non_negative(user.get("voiceXp")),
                "lastChatAt": _non_negative(user.get("lastChatAt", user.get("lastChat"))),
            }
        stats = _pick(item.get("stats"), ("messages", "voiceMinutes"))
        reward_config = _object(item.get("levelRewards"))
        has_reward_roles = isinstance(item.get("rewardRoles"), list) or "roles" in reward_config
        raw_roles = item.get("rewardRoles") if isinstance(item.get("rewardRoles"), list) else [
            {"level": _number(level), "roleId": role_id}
            for level, role_id in _object(reward_config.get("roles")).items()
        ]
        reward_roles = _pick_array(raw_roles, lambda raw_role: _clean_reward_role(raw_role), 500)
        guild_reminders = [{
            "userId": reminder["userId"],
            "channelId": reminder["channelId"],
            "text": reminder["text"],
            "dueAt": reminder["dueAt"],
        } for reminder in selected_reminders if reminder["guildId"] == guild_id]
        store = {
            "users": users,
            "stats": {
                "messages": _non_negative(stats.get("messages")),
                "voiceMinutes": _non_negative(stats.get("voiceMinutes")),
            },
            "reminders": guild_reminders,
        }
        if has_reward_roles:
            store["rewardRoles"] = reward_roles
        guilds[guild_id] = store
    return {"guilds": guilds}


def _clean_reward_role(raw_role: object) -> dict[str, Any] | None:
    role = _object(raw_role)
    level = _number(role.get("level"), default=float("nan"))
    role_id = str(role.get("roleId") or "")
    if not math.isfinite(level) or not level.is_integer() or not 1 <= level <= 10000 or not _valid_snowflake(role_id):
        return None
    result = {"level": int(level), "roleId": role_id}
    if isinstance(role.get("roleName"), str):
        result["roleName"] = role["roleName"][:80]
    return result


def _clean_watchlist_store(native: object) -> dict[str, Any]:
    users: dict[str, Any] = {}
    for user_id, raw_user in _object(_object(native).get("users")).items():
        if not _valid_snowflake(user_id):
            continue
        raw_list = raw_user if isinstance(raw_user, list) else _object(raw_user).get("watchlist")
        items = raw_list if isinstance(raw_list, list) else list(_object(raw_list).values())
        users[user_id] = _pick_array(items, _clean_watch_item, 500)
    return {"users": users}


def _clean_watch_item(raw: object) -> dict[str, Any] | None:
    item = _pick(raw, WATCH_FIELDS)
    item_id = _number(item.get("id"), default=float("nan"))
    if not math.isfinite(item_id) or not item_id.is_integer() or item_id <= 0 or item_id > _MAX_SAFE_INTEGER:
        return None
    item["id"] = int(item_id)
    item["title"] = str(item.get("title") or "")[:200]
    item["url"] = str(item.get("url") or "")[:2048]
    item["status"] = str(item.get("status") or "PLANNING")[:20]
    item["averageScore"] = max(0, min(100, _number(item.get("averageScore"))))
    item["savedAt"] = _non_negative(item.get("savedAt"))
    item["updatedAt"] = _non_negative(item.get("updatedAt"))
    return item


def _clean_timestamp(value: object) -> int | None:
    number = _number(value, default=float("nan"))
    if not math.isfinite(number) or number <= 0:
        return None
    return min(_MAX_SAFE_INTEGER, math.floor(number))


def _clean_feed_source(feed_type: str, raw_source: object) -> str | None:
    source = str(raw_source or "").strip()
    if not source or len(source) > 2048:
        return None
    if feed_type == "youtube":
        return source if re.fullmatch(r"UC[A-Za-z0-9_-]{20,30}", source) else None
    if feed_type == "twitch":
        return source.lower() if re.fullmatch(r"[A-Za-z0-9_]{1,25}", source) else None
    if feed_type == "github":
        return source if re.fullmatch(r"[A-Za-z0-9_.-]{1,39}/[A-Za-z0-9_.-]{1,100}", source) else None
    if feed_type != "rss":
        return None
    try:
        parsed = urlsplit(source)
        if parsed.scheme.lower() not in {"http", "https"} or not parsed.hostname or parsed.username or parsed.password:
            return None
        if any(re.search(r"(token|secret|password|passwd|api[_-]?key|access[_-]?key|signature|auth)", key, re.IGNORECASE)
               for key, _value in parse_qsl(parsed.query, keep_blank_values=True)):
            return None
        return urlunsplit((parsed.scheme.lower(), parsed.netloc, parsed.path or "/", parsed.query, ""))[:2048]
    except ValueError:
        return None


def _clean_anime_subscriptions(value: object, include_channel: bool = False) -> list[dict[str, Any]]:
    def clean(raw: object) -> dict[str, Any] | None:
        if not isinstance(raw, dict):
            return None
        anime_id = _number(raw.get("id"), default=float("nan"))
        if not math.isfinite(anime_id) or not anime_id.is_integer() or anime_id <= 0 or anime_id > _MAX_SAFE_INTEGER:
            return None
        item = {"id": int(anime_id), "title": str(raw.get("title") or f"AniList #{int(anime_id)}")[:200]}
        if include_channel and _valid_snowflake(str(raw.get("channelId") or "")):
            item["channelId"] = str(raw["channelId"])
        added = _clean_timestamp(raw.get("addedAt"))
        if added is not None:
            item["addedAt"] = added
        return item
    return _pick_array(value, clean, 500)


def _clean_server_integrations_store(native: object) -> dict[str, Any]:
    guilds: dict[str, Any] = {}
    for guild_id, raw in _object(_object(native).get("guilds")).items():
        if not _valid_snowflake(guild_id):
            continue
        item = _object(raw)
        anime = _object(item.get("anime"))
        mal = _object(item.get("malNews"))
        rewards = _object(item.get("levelRewards"))
        data: dict[str, Any] = {
            "aiChannelId": str(item["aiChannelId"]) if _valid_snowflake(str(item.get("aiChannelId") or "")) else None,
            "tempCreatorId": str(item["tempCreatorId"]) if _valid_snowflake(str(item.get("tempCreatorId") or "")) else None,
            "feeds": [],
            "anime": {
                "channelId": str(anime["channelId"]) if _valid_snowflake(str(anime.get("channelId") or "")) else None,
                "roleId": str(anime["roleId"]) if _valid_snowflake(str(anime.get("roleId") or "")) else None,
                "subscriptions": _clean_anime_subscriptions(anime.get("subscriptions")),
            },
            "malNews": {
                "channelId": str(mal["channelId"]) if _valid_snowflake(str(mal.get("channelId") or "")) else None,
                "roleId": str(mal["roleId"]) if _valid_snowflake(str(mal.get("roleId") or "")) else None,
            },
            "levelRewards": {
                "enabled": bool(rewards.get("enabled")),
                "channelId": str(rewards["channelId"]) if _valid_snowflake(str(rewards.get("channelId") or "")) else None,
                "roles": {},
            },
        }
        def clean_feed(raw_feed: object) -> dict[str, Any] | None:
            if not isinstance(raw_feed, dict):
                return None
            feed_type = str(raw_feed.get("type") or "").lower()
            source = _clean_feed_source(feed_type, raw_feed.get("source"))
            channel_id = str(raw_feed.get("channelId") or "")
            if not source or not _valid_snowflake(channel_id):
                return None
            feed = {"type": feed_type, "source": source, "channelId": channel_id}
            created = _clean_timestamp(raw_feed.get("createdAt"))
            if created is not None:
                feed["createdAt"] = created
            return feed
        data["feeds"] = _pick_array(item.get("feeds"), clean_feed, 100)
        data["anime"]["userSubscriptions"] = {}
        for user_id, subscriptions in _object(anime.get("userSubscriptions")).items():
            if not _valid_snowflake(user_id):
                continue
            cleaned = _clean_anime_subscriptions(subscriptions, include_channel=True)
            if cleaned:
                data["anime"]["userSubscriptions"][user_id] = cleaned
        for level, role_id in _object(rewards.get("roles")).items():
            if not re.fullmatch(r"(?:[1-9]\d{0,4})", level) or int(level) > 10000:
                continue
            if _valid_snowflake(str(role_id or "")):
                data["levelRewards"]["roles"][level] = str(role_id)
        guilds[guild_id] = data
    return {"guilds": guilds}


def _clean_social_subscription_store(native: object) -> dict[str, Any]:
    guilds: dict[str, Any] = {}
    for guild_id, raw in _object(_object(native).get("guilds")).items():
        if not _valid_snowflake(guild_id):
            continue
        def clean_social(item: object) -> dict[str, Any] | None:
            if not isinstance(item, dict):
                return None
            feed_type = str(item.get("type") or "").lower()
            source = _clean_feed_source(feed_type, item.get("source"))
            channel_id = str(item.get("channelId") or "")
            if not source or not _valid_snowflake(channel_id):
                return None
            url = (
                f"https://www.youtube.com/channel/{source}" if feed_type == "youtube"
                else f"https://www.twitch.tv/{source}" if feed_type == "twitch"
                else f"https://github.com/{source}"
            )
            result = {"type": feed_type, "source": source, "url": url, "channelId": channel_id}
            role_id = str(item.get("roleId") or "")
            if _valid_snowflake(role_id):
                result["roleId"] = role_id
            return result
        guilds[guild_id] = {"social": _pick_array(_object(raw).get("social"), clean_social, 100)}
    return {"guilds": guilds}


def _clean_telegram_bridge_store(native: object) -> dict[str, Any]:
    guilds: dict[str, Any] = {}
    for guild_id, raw in _object(_object(native).get("guilds")).items():
        if not _valid_snowflake(guild_id):
            continue
        def clean_bridge(item: object) -> dict[str, Any] | None:
            if not isinstance(item, dict):
                return None
            chat_id = str(item.get("telegramChatId") or "")
            bridge_type = str(item.get("type") or "").lower()
            discord_channel = str(item.get("discordChannelId") or "")
            bridge_id = str(item.get("id") or "")
            if not re.fullmatch(r"-?\d{1,20}", chat_id) or bridge_type not in {"channel", "group", "supergroup"}:
                return None
            if not _valid_snowflake(discord_channel) or not re.fullmatch(r"[A-Za-z0-9-]{16,80}", bridge_id):
                return None
            result = {
                "id": bridge_id,
                "telegramChatId": chat_id,
                "title": str(item.get("title") or "Telegram")[:180],
                "type": bridge_type,
                "discordChannelId": discord_channel,
                "enabled": item.get("enabled") is not False,
                "createdAt": _clean_timestamp(item.get("createdAt")) or 0,
            }
            username = str(item.get("username") or "").removeprefix("@")
            if re.fullmatch(r"[A-Za-z0-9_]{5,32}", username):
                result["username"] = username
            role_id = str(item.get("roleId") or "")
            if _valid_snowflake(role_id):
                result["roleId"] = role_id
            return result
        guilds[guild_id] = {"bridges": _pick_array(_object(raw).get("bridges"), clean_bridge, 100)}
    return {"guilds": guilds}


def _clean_notification_preferences_store(native: object) -> dict[str, Any]:
    guilds: dict[str, Any] = {}
    for guild_id, raw in _object(_object(native).get("guilds")).items():
        if not _valid_snowflake(guild_id):
            continue
        quiet = _object(raw).get("quiet")
        if not isinstance(quiet, dict):
            continue
        start_raw = str(quiet.get("start") or "")
        end_raw = str(quiet.get("end") or "")
        start = start_raw if re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", start_raw) else "23:00"
        end = end_raw if re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", end_raw) else "07:00"
        timezone = str(quiet.get("timezone") or "Asia/Kuala_Lumpur")[:80]
        try:
            ZoneInfo(timezone)
        except (ZoneInfoNotFoundError, ValueError):
            timezone = "Asia/Kuala_Lumpur"
        guilds[guild_id] = {"quiet": {
            "enabled": bool(quiet.get("enabled")),
            "start": start,
            "end": end,
            "timezone": timezone,
        }}
    return {"guilds": guilds}


def _clean_presence_preferences_store(native: object) -> dict[str, Any]:
    return {"config": normalize_config(native)}


def _clean_reminders(advanced: Mapping[str, Any]) -> list[dict[str, Any]]:
    def clean(item: object) -> dict[str, Any] | None:
        if not isinstance(item, dict):
            return None
        guild_id = str(item.get("guildId") or "")
        user_id = str(item.get("userId") or "")
        channel_id = str(item.get("channelId") or "")
        if not all(_valid_snowflake(value) for value in (guild_id, user_id, channel_id)):
            return None
        return {
            "guildId": guild_id,
            "userId": user_id,
            "channelId": channel_id,
            "text": str(item.get("text") or "")[:1000],
            "dueAt": _non_negative(item.get("at", item.get("dueAt"))),
        }
    return _pick_array(advanced.get("reminders"), clean, 10_000)


def collect_stores_from_snapshots(
    snapshot: Mapping[str, Any],
    *,
    optional_store_ids: set[str] | frozenset[str] | None = None,
) -> list[dict[str, Any]]:
    settings = _object(snapshot.get("settings"))
    warnings = _object(snapshot.get("warnings"))
    features = _object(snapshot.get("features"))
    advanced = _object(snapshot.get("advanced"))
    music = _object(snapshot.get("music"))
    reminders = _clean_reminders(advanced)

    bot_guilds: dict[str, Any] = {}
    for guild_id in set(settings) | set(warnings):
        if not _valid_snowflake(guild_id):
            continue
        bot_guilds[guild_id] = {
            "settings": _pick(settings.get(guild_id), BOT_SETTING_FIELDS),
            "warnings": _clean_warnings(warnings.get(guild_id)),
        }

    stores = [
        {"storeId": "bot", "schemaVersion": 1, "required": True, "data": {"guilds": bot_guilds}},
        {"storeId": "community", "schemaVersion": 1, "required": True, "data": _clean_community_store(features, {})},
        {"storeId": "leveling", "schemaVersion": 1, "required": True, "data": _clean_leveling_store(advanced, reminders)},
        {"storeId": "music", "schemaVersion": 1, "required": False, "data": _clean_music_store(music)},
        {"storeId": "anime_watchlist", "schemaVersion": 1, "required": False, "data": _clean_watchlist_store(features)},
        {"storeId": "server_integrations", "schemaVersion": 1, "required": False, "data": _clean_server_integrations_store(advanced)},
        {"storeId": "social_subscriptions", "schemaVersion": 1, "required": False, "data": _clean_social_subscription_store(advanced)},
        {"storeId": "telegram_bridges", "schemaVersion": 1, "required": False, "data": _clean_telegram_bridge_store(snapshot.get("telegram"))},
        {"storeId": "notification_preferences", "schemaVersion": 1, "required": False, "data": _clean_notification_preferences_store(snapshot.get("notifications"))},
        {"storeId": "presence_preferences", "schemaVersion": 1, "required": False, "data": _clean_presence_preferences_store(snapshot.get("presence"))},
    ]
    if optional_store_ids is None:
        return stores
    selected = set(optional_store_ids)
    return [store for store in stores if store["storeId"] not in WINDOWS_OPTIONAL_STORE_IDS or store["storeId"] in selected]


def _read_json(data_dir: Path, name: str) -> dict[str, Any]:
    file_path = data_dir / name
    try:
        stat = file_path.lstat()
    except FileNotFoundError:
        return {}
    if not file_path.is_file() or file_path.is_symlink() or stat.st_size > 32 * 1024 * 1024:
        raise RuntimeError(f"Fail stor terlalu besar, bukan fail biasa atau pautan simbolik: {name}")
    try:
        value = json.loads(file_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as error:
        raise RuntimeError(f"Data stor rosak; backup dibatalkan untuk mengelakkan data tertinggal ({name}): {error}") from error
    return _object(value)



def data_size(data_dir: Path | str) -> int:
    """Match Node.js full-backup.js safeDataFiles() size accounting."""
    root = Path(data_dir).expanduser()
    try:
        if not root.is_dir():
            return 0
        total = 0
        for file_path in root.rglob("*"):
            try:
                if file_path.is_symlink() or not file_path.is_file():
                    continue
                relative = file_path.relative_to(root).as_posix().lower()
                if relative.endswith((".tmp", ".lock")):
                    continue
                if re.search(r"(^|/)(\.env|credentials?|secrets?|tokens?|passwords?)(\.|$)", relative):
                    continue
                total += file_path.stat().st_size
            except OSError:
                continue
        return total
    except OSError:
        return 0



def collect_stores(data_dir: Path | str) -> list[dict[str, Any]]:
    root = Path(data_dir).resolve()
    snapshots = {
        "settings": _read_json(root, "settings.json"),
        "warnings": _read_json(root, "warnings.json"),
        "features": _read_json(root, "features.json"),
        "advanced": _read_json(root, "advanced.json"),
        "music": _read_json(root, "music.json"),
        "telegram": _read_json(root, "telegram.json"),
        "notifications": _read_json(root, "notification-center.json"),
        "presence": _read_json(root, "presence.json"),
    }
    return collect_stores_from_snapshots(snapshots)


def build_backup(stores: list[dict[str, Any]], *, app_version: str = "0.1.0", created_at_utc: str | None = None, readme: str | None = None) -> dict[str, Any]:
    options: dict[str, Any] = {
        "sourcePlatform": "windows",
        "scope": {"type": "full", "guildId": None},
        "appName": "Kirin Bots",
        "appVersion": app_version,
        "stores": stores,
        "registry": _STORE_REGISTRY,
        "readme": readme or (
            "KirinBots.KirinBackup v1. Portable Windows/Android core data plus optional Windows preferences. "
            "Credentials, tokens, active sessions, caches, logs and runtime queues are excluded."
        ),
    }
    if created_at_utc:
        options["createdAtUtc"] = created_at_utc
    buffer = create_kirin_backup(options)
    timestamp = datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")
    stamp = timestamp.replace(":", "-").replace(".", "-")
    return {
        "buffer": buffer,
        "name": f"KirinBots-{stamp}.kbu",
        "files": len(stores),
        "bytes": len(buffer),
        "stores": [item["storeId"] for item in stores],
    }


def create_backup(data_dir: Path | str, *, app_version: str = "0.1.0", created_at_utc: str | None = None) -> dict[str, Any]:
    return build_backup(collect_stores(data_dir), app_version=app_version, created_at_utc=created_at_utc)


def inspect_backup(value: bytes | bytearray | memoryview) -> dict[str, Any]:
    result = read_kirin_backup(value, {"supported_store_ids": STORE_IDS})
    manifest = result["manifest"]
    stores = []
    for store in result["stores"]:
        data = store.get("data")
        count = len(_object(data).get("guilds", {})) if isinstance(_object(data).get("guilds"), dict) else (
            len(_object(data).get("users", {})) if isinstance(_object(data).get("users"), dict) else 0
        )
        stores.append({
            "storeId": store["storeId"],
            "schemaVersion": store["schemaVersion"],
            "required": store["required"],
            "entries": count,
        })
    return {
        "format": manifest["format"],
        "formatVersion": manifest["formatVersion"],
        "sourcePlatform": manifest["sourcePlatform"],
        "scope": manifest["scope"],
        "createdAtUtc": manifest["createdAtUtc"],
        "appVersion": manifest["app"]["version"],
        "stores": stores,
        "skippedStores": result["skippedStores"],
    }


def _merge_object(target: object, incoming: object) -> dict[str, Any]:
    output = copy.deepcopy(_object(target))
    for key, value in _object(incoming).items():
        output[key] = copy.deepcopy(value)
    return output


def _remove_keys(target: object, keys: Sequence[str]) -> dict[str, Any]:
    output = copy.deepcopy(_object(target))
    for key in keys:
        output.pop(key, None)
    return output


def _apply_bot_store(settings_root: object, warnings_root: object, data: object) -> tuple[dict[str, Any], dict[str, Any]]:
    guilds = _object(_object(data).get("guilds"))
    next_settings = copy.deepcopy(_object(settings_root))
    next_warnings: dict[str, Any] = {}
    for guild_id, raw_guild in guilds.items():
        source = _object(raw_guild)
        cleaned = _remove_keys(next_settings.get(guild_id), BOT_SETTING_FIELDS)
        next_settings[guild_id] = _merge_object(cleaned, _pick(source.get("settings"), BOT_SETTING_FIELDS))
        next_warnings[guild_id] = _clean_warnings(source.get("warnings"))
    for guild_id in list(next_settings):
        if guild_id not in guilds:
            next_settings[guild_id] = _remove_keys(next_settings[guild_id], BOT_SETTING_FIELDS)
    return next_settings, next_warnings


def _apply_community_store(feature_root: object, data: object) -> dict[str, Any]:
    next_root = copy.deepcopy(_object(feature_root))
    next_root["guilds"] = copy.deepcopy(_object(next_root.get("guilds")))
    for guild_id, existing in list(next_root["guilds"].items()):
        guild = copy.deepcopy(_object(existing))
        settings = _remove_keys(guild.get("settings"), (*COMMUNITY_SETTING_FIELDS, "automod"))
        guild["settings"] = settings
        for key in ("suggestions", "tickets", "cases", "roleMenus"):
            guild.pop(key, None)
        next_root["guilds"][guild_id] = guild

    for guild_id, raw in _object(_object(data).get("guilds")).items():
        source = _object(raw)
        current = copy.deepcopy(_object(next_root["guilds"].get(guild_id)))
        settings = copy.deepcopy(_object(current.get("settings")))
        for key in COMMUNITY_SETTING_FIELDS:
            if key in _object(source.get("settings")):
                settings[key] = copy.deepcopy(source["settings"][key])
        settings["automod"] = _pick(_object(source.get("settings")).get("automod"), ("spam", "duplicates", "mentions", "invites", "caps"))
        current["settings"] = settings

        incoming_suggestions = _object(source.get("suggestions"))
        suggestions = {"counter": max(0, int(_number(incoming_suggestions.get("counter")))), "items": {}}
        for item_id, raw_item in _object(incoming_suggestions.get("items")).items():
            item = _object(raw_item)
            suggestions["items"][item_id] = {
                **_pick(item, (
                    "id", "status", "createdAt", "updatedAt", "authorId", "authorTag",
                    "text", "channelId", "messageId",
                )),
                "up": [value for value in item.get("up", []) if isinstance(value, str)] if isinstance(item.get("up"), list) else [],
                "down": [value for value in item.get("down", []) if isinstance(value, str)] if isinstance(item.get("down"), list) else [],
            }

        incoming_tickets = _object(source.get("tickets"))
        tickets = {"counter": max(0, int(_number(incoming_tickets.get("counter")))), "channels": {}, "users": {}}
        for channel_id, raw_ticket in _object(incoming_tickets.get("channels")).items():
            ticket = _object(raw_ticket)
            tickets["channels"][channel_id] = {
                **_pick(ticket, ("id", "channelId", "openedAt", "status")),
                "uid": str(ticket.get("userId") or ticket.get("uid") or "")[:32],
            }
        for user_id, channel_id in _object(incoming_tickets.get("users")).items():
            if isinstance(channel_id, str):
                tickets["users"][user_id] = channel_id

        current["suggestions"] = suggestions
        current["tickets"] = tickets
        current["cases"] = copy.deepcopy(_object(source.get("cases")))
        current["roleMenus"] = copy.deepcopy(_object(source.get("roleMenus")))
        next_root["guilds"][guild_id] = current
    return next_root


def _apply_leveling_store(advanced_root: object, data: object) -> dict[str, Any]:
    next_root = copy.deepcopy(_object(advanced_root))
    next_root["guilds"] = copy.deepcopy(_object(next_root.get("guilds")))
    next_root["reminders"] = []
    for guild_id, raw in list(next_root["guilds"].items()):
        current = copy.deepcopy(_object(raw))
        users = copy.deepcopy(_object(current.get("users")))
        for user_id, user in list(users.items()):
            users[user_id] = _remove_keys(user, ("xp", "chatXp", "voiceXp", "lastChat", "lastChatAt"))
        current["users"] = users
        current["stats"] = _merge_object(current.get("stats"), {"messages": 0, "voiceMinutes": 0})
        current.pop("rewardRoles", None)
        next_root["guilds"][guild_id] = current

    for guild_id, raw in _object(_object(data).get("guilds")).items():
        source = _object(raw)
        current = copy.deepcopy(_object(next_root["guilds"].get(guild_id)))
        current_users = copy.deepcopy(_object(current.get("users")))
        for user_id, raw_user in _object(source.get("users")).items():
            if not _valid_snowflake(user_id):
                continue
            user = _object(raw_user)
            current_users[user_id] = _merge_object(current_users.get(user_id), {
                "xp": _non_negative(user.get("xp")),
                "chatXp": _non_negative(user.get("chatXp")),
                "voiceXp": _non_negative(user.get("voiceXp")),
                "lastChat": _non_negative(user.get("lastChatAt", user.get("lastChat"))),
            })
        current["users"] = current_users
        current["stats"] = _merge_object(current.get("stats"), _pick(source.get("stats"), ("messages", "voiceMinutes")))
        if isinstance(source.get("rewardRoles"), list):
            roles = {}
            for raw_role in source["rewardRoles"]:
                role = _clean_reward_role(raw_role)
                if role:
                    roles[str(role["level"])] = role["roleId"]
            current["levelRewards"] = {**_object(current.get("levelRewards")), "roles": roles}
        current.pop("rewardRoles", None)
        for raw_reminder in _pick_array(source.get("reminders"), lambda item: item if isinstance(item, dict) else None, 10_000):
            reminder = _object(raw_reminder)
            user_id = str(reminder.get("userId") or "")
            channel_id = str(reminder.get("channelId") or "")
            if not _valid_snowflake(user_id) or not _valid_snowflake(channel_id):
                continue
            next_root["reminders"].append({
                "guildId": guild_id,
                "channelId": channel_id,
                "userId": user_id,
                "text": str(reminder.get("text") or "")[:1000],
                "at": _non_negative(reminder.get("dueAt", reminder.get("at"))),
            })
        next_root["guilds"][guild_id] = current
    return next_root


def _apply_music_store(music_root: object, data: object) -> dict[str, Any]:
    next_root = copy.deepcopy(_object(music_root))
    next_root["guilds"] = copy.deepcopy(_object(next_root.get("guilds")))
    next_root["users"] = copy.deepcopy(_object(next_root.get("users")))
    for guild_id, raw in list(next_root["guilds"].items()):
        current = copy.deepcopy(_object(raw))
        current["settings"] = _remove_keys(current.get("settings"), MUSIC_SETTING_FIELDS)
        for key in ("history", "playlists", "stats"):
            current.pop(key, None)
        next_root["guilds"][guild_id] = current
    for user_id, raw in list(next_root["users"].items()):
        next_root["users"][user_id] = _remove_keys(raw, ("favorites",))

    for guild_id, raw in _object(_object(data).get("guilds")).items():
        source = _object(raw)
        current = copy.deepcopy(_object(next_root["guilds"].get(guild_id)))
        current["settings"] = _merge_object(current.get("settings"), _clean_music_settings(source.get("settings")))
        current["history"] = _to_windows_tracks(source.get("history"), 500)
        current["playlists"] = {}
        for user_id, raw_bucket in _object(source.get("playlists")).items():
            bucket = {}
            for key, raw_playlist in _object(raw_bucket).items():
                playlist = _object(raw_playlist)
                tracks = _to_windows_tracks(playlist.get("tracks"), 100)
                if tracks:
                    bucket[key] = {
                        "name": str(playlist.get("name") or key)[:80],
                        "savedAt": _number(playlist.get("savedAt")),
                        "tracks": tracks,
                    }
            if bucket:
                current["playlists"][user_id] = bucket
        current["stats"] = _clean_stats(source.get("stats"))
        next_root["guilds"][guild_id] = current

    for user_id, raw in _object(_object(data).get("users")).items():
        current = copy.deepcopy(_object(next_root["users"].get(user_id)))
        current["favorites"] = _to_windows_tracks(_object(raw).get("favorites"), 100)
        next_root["users"][user_id] = current
    return next_root


def _apply_watchlist_store(feature_root: object, data: object) -> dict[str, Any]:
    next_root = copy.deepcopy(_object(feature_root))
    next_root["users"] = copy.deepcopy(_object(next_root.get("users")))
    for user_id, existing in list(next_root["users"].items()):
        next_root["users"][user_id] = _remove_keys(existing, ("watchlist",))
    for user_id, raw in _object(_object(data).get("users")).items():
        current = copy.deepcopy(_object(next_root["users"].get(user_id)))
        watchlist = {}
        for item in _pick_array(raw, _clean_watch_item, 500):
            watchlist[str(item["id"])] = item
        current["watchlist"] = watchlist
        next_root["users"][user_id] = current
    return next_root


def _apply_server_integrations_store(advanced_root: object, data: object) -> dict[str, Any]:
    next_root = copy.deepcopy(_object(advanced_root))
    next_root["guilds"] = copy.deepcopy(_object(next_root.get("guilds")))
    for guild_id, raw in list(next_root["guilds"].items()):
        next_root["guilds"][guild_id] = _remove_keys(raw, WINDOWS_INTEGRATION_FIELDS)
    cleaned = _clean_server_integrations_store({"guilds": _object(_object(data).get("guilds"))})
    for guild_id, raw in cleaned["guilds"].items():
        next_root["guilds"][guild_id] = _merge_object(next_root["guilds"].get(guild_id), raw)
    return next_root


def _apply_social_subscription_store(advanced_root: object, data: object) -> dict[str, Any]:
    next_root = copy.deepcopy(_object(advanced_root))
    next_root["guilds"] = copy.deepcopy(_object(next_root.get("guilds")))
    for guild_id, raw in list(next_root["guilds"].items()):
        next_root["guilds"][guild_id] = {**_object(raw), "social": []}
    cleaned = _clean_social_subscription_store({"guilds": _object(_object(data).get("guilds"))})
    for guild_id, raw in cleaned["guilds"].items():
        next_root["guilds"][guild_id] = {**_object(next_root["guilds"].get(guild_id)), "social": raw["social"]}
    return next_root


def _apply_telegram_bridge_store(telegram_root: object, data: object) -> dict[str, Any]:
    current = _object(telegram_root)
    next_root = {"version": 1, **copy.deepcopy(current), "guilds": copy.deepcopy(_object(current.get("guilds")))}
    for guild_id, raw in list(next_root["guilds"].items()):
        next_root["guilds"][guild_id] = {**_object(raw), "bridges": []}
    cleaned = _clean_telegram_bridge_store({"guilds": _object(_object(data).get("guilds"))})
    for guild_id, raw in cleaned["guilds"].items():
        next_root["guilds"][guild_id] = {**_object(next_root["guilds"].get(guild_id)), "bridges": raw["bridges"]}
    return next_root


def _apply_notification_preferences_store(notification_root: object, data: object) -> dict[str, Any]:
    current = _object(notification_root)
    next_root = {"version": 1, **copy.deepcopy(current), "guilds": copy.deepcopy(_object(current.get("guilds")))}
    for guild_id, raw in list(next_root["guilds"].items()):
        next_root["guilds"][guild_id] = _remove_keys(raw, ("quiet",))
    cleaned = _clean_notification_preferences_store({"guilds": _object(_object(data).get("guilds"))})
    for guild_id, raw in cleaned["guilds"].items():
        next_root["guilds"][guild_id] = _merge_object(next_root["guilds"].get(guild_id), raw)
    return next_root


def _apply_presence_preferences_store(data: object) -> dict[str, Any]:
    return normalize_config(_object(data).get("config"))


def _json_bytes(value: object) -> bytes:
    try:
        return (json.dumps(value, ensure_ascii=False, allow_nan=False, indent=2) + "\n").encode("utf-8")
    except (TypeError, ValueError, OverflowError) as error:
        raise RuntimeError(f"Data stor tidak boleh diserialkan: {error}") from error


def _atomic_write(file_path: Path, payload: bytes) -> None:
    file_path.parent.mkdir(parents=True, exist_ok=True)
    temporary = file_path.with_name(f".{file_path.name}.tmp-{os.getpid()}-{secrets.token_hex(6)}")
    descriptor = None
    try:
        descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(descriptor, "wb", closefd=True) as stream:
            descriptor = None
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, file_path)
        try:
            directory_fd = os.open(file_path.parent, os.O_RDONLY)
            try:
                os.fsync(directory_fd)
            finally:
                os.close(directory_fd)
        except OSError:
            pass
    except Exception:
        if descriptor is not None:
            os.close(descriptor)
        try:
            temporary.unlink(missing_ok=True)
        except OSError:
            pass
        raise


def _atomic_write_new(file_path: Path, payload: bytes) -> None:
    """Durably create a file without replacing a destination created by a race."""
    file_path.parent.mkdir(parents=True, exist_ok=True)
    temporary = file_path.with_name(
        f".{file_path.name}.tmp-{os.getpid()}-{secrets.token_hex(6)}"
    )
    descriptor = None
    linked = False
    try:
        descriptor = os.open(
            temporary,
            os.O_WRONLY | os.O_CREAT | os.O_EXCL,
            0o600,
        )
        with os.fdopen(descriptor, "wb", closefd=True) as stream:
            descriptor = None
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())

        # A same-directory hard link is atomic and fails when the destination
        # already exists. Unlike os.replace(), it can never overwrite a racer.
        os.link(temporary, file_path)
        linked = True
    except Exception:
        if descriptor is not None:
            os.close(descriptor)
        raise
    finally:
        try:
            temporary.unlink(missing_ok=True)
        except OSError:
            if not linked:
                raise

    try:
        directory_fd = os.open(file_path.parent, os.O_RDONLY)
        try:
            os.fsync(directory_fd)
        finally:
            os.close(directory_fd)
    except OSError:
        pass


def restore_backup(
    value: bytes | bytearray | memoryview,
    data_dir: Path | str,
    *,
    require_stopped: bool = True,
    runtime_active_checker: Any = None,
) -> dict[str, Any]:
    root = Path(data_dir).resolve()
    checker = runtime_active_checker or is_runtime_active
    if require_stopped and checker(root):
        raise RuntimeError("Hentikan Python bot dahulu sebelum restore KirinBackup.")
    parsed = read_kirin_backup(value, {"supported_store_ids": STORE_IDS})
    if parsed["manifest"]["scope"]["type"] != "full":
        raise RuntimeError("Windows adapter hanya menyokong backup full pada masa ini.")

    stores = {item["storeId"]: item["data"] for item in parsed["stores"]}
    plan: dict[str, bytes] = {}
    read = lambda filename: _read_json(root, filename)

    if "bot" in stores:
        settings, warnings = _apply_bot_store(read("settings.json"), read("warnings.json"), stores["bot"])
        plan["settings.json"] = _json_bytes(settings)
        plan["warnings.json"] = _json_bytes(warnings)
    if "community" in stores or "anime_watchlist" in stores:
        features = read("features.json")
        if "community" in stores:
            features = _apply_community_store(features, stores["community"])
        if "anime_watchlist" in stores:
            features = _apply_watchlist_store(features, stores["anime_watchlist"])
        plan["features.json"] = _json_bytes(features)
    if {"server_integrations", "social_subscriptions", "leveling"}.intersection(stores):
        advanced = read("advanced.json")
        if "server_integrations" in stores:
            advanced = _apply_server_integrations_store(advanced, stores["server_integrations"])
        if "social_subscriptions" in stores:
            advanced = _apply_social_subscription_store(advanced, stores["social_subscriptions"])
        if "leveling" in stores:
            advanced = _apply_leveling_store(advanced, stores["leveling"])
        plan["advanced.json"] = _json_bytes(advanced)
    if "telegram_bridges" in stores:
        plan["telegram.json"] = _json_bytes(_apply_telegram_bridge_store(read("telegram.json"), stores["telegram_bridges"]))
    if "notification_preferences" in stores:
        plan["notification-center.json"] = _json_bytes(_apply_notification_preferences_store(read("notification-center.json"), stores["notification_preferences"]))
    if "presence_preferences" in stores:
        plan["presence.json"] = _json_bytes(_apply_presence_preferences_store(stores["presence_preferences"]))
    if "music" in stores:
        plan["music.json"] = _json_bytes(_apply_music_store(read("music.json"), stores["music"]))
    if not plan:
        raise RuntimeError("Arkib tidak mengandungi stor yang boleh dipulihkan.")

    stamp = datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace(":", "-").replace(".", "-")
    snapshot_dir = root.parent / "kirin-backup-snapshots" / f"pre-restore-{stamp}-{secrets.token_hex(3)}"
    snapshot_dir.mkdir(parents=True, exist_ok=False)
    before: dict[str, tuple[bool, bytes | None]] = {}
    for filename in plan:
        target = root / filename
        try:
            stat_result = target.lstat()
        except FileNotFoundError:
            before[filename] = (False, None)
            continue
        if target.is_symlink() or not target.is_file():
            raise RuntimeError(f"Restore dibatalkan kerana sasaran bukan fail biasa: {filename}")
        old_bytes = target.read_bytes()
        before[filename] = (True, old_bytes)
        _atomic_write(snapshot_dir / filename, old_bytes)

    applied: list[str] = []
    try:
        for filename, payload in plan.items():
            _atomic_write(root / filename, payload)
            applied.append(filename)
    except Exception as error:
        rollback_errors = []
        for filename in reversed(applied):
            existed, old_bytes = before[filename]
            try:
                if existed and old_bytes is not None:
                    _atomic_write(root / filename, old_bytes)
                else:
                    (root / filename).unlink(missing_ok=True)
            except Exception as rollback_error:
                rollback_errors.append(f"{filename}: {rollback_error}")
        if rollback_errors:
            detail = f" Rollback tidak lengkap: {'; '.join(rollback_errors)}. Snapshot: {snapshot_dir}"
        else:
            detail = f" Perubahan dipulihkan; snapshot asal disimpan di {snapshot_dir}"
        raise RuntimeError(f"Restore gagal: {error}.{detail}") from error

    return {
        "restored": list(stores),
        "files": list(plan),
        "safetySnapshot": str(snapshot_dir),
    }


def write_backup(
    target_path: Path | str,
    data_dir: Path | str,
    *,
    app_version: str = "0.1.0",
    require_stopped: bool = True,
    runtime_active_checker: Any = None,
) -> dict[str, Any]:
    target = Path(target_path)
    if not target.is_absolute():
        raise ValueError("Pilih laluan simpan backup mutlak.")
    target = target.resolve()
    if target.suffix.lower() != ".kbu":
        raise ValueError("Fail backup universal mesti menggunakan sambungan .kbu.")
    data_root = Path(data_dir).resolve()
    if target == data_root or data_root in target.parents:
        raise ValueError("Simpan fail .kbu di luar folder data bot.")
    checker = runtime_active_checker or is_runtime_active
    if require_stopped and checker(data_root):
        raise RuntimeError("Hentikan Python bot dahulu sebelum membuat backup luaran.")
    result = create_backup(data_root, app_version=app_version)
    _atomic_write(target, result["buffer"])
    return {key: value for key, value in result.items() if key != "buffer"} | {
        "name": target.name,
        "path": str(target),
    }


def import_legacy_windows_backup(
    value: bytes | bytearray | memoryview,
    *,
    app_version: str = "0.1.0",
) -> dict[str, Any]:
    if not isinstance(value, (bytes, bytearray, memoryview)) or not value or len(value) > 64 * 1024 * 1024:
        raise ValueError("Legacy ZIP mesti berupa fail bukan kosong dan tidak melebihi 64 MiB.")
    files = read_zip(
        value,
        {
            "maxArchiveBytes": 64 * 1024 * 1024,
            "maxEntries": 4100,
            "maxEntryBytes": 16 * 1024 * 1024,
            "maxTotalBytes": 64 * 1024 * 1024,
            "maxCompressionRatio": 10_000,
        },
        allow_legacy_data_paths=True,
    )
    manifest_bytes = files.get("BACKUP-MANIFEST.json")
    if manifest_bytes is None:
        raise ValueError("ZIP bukan backup Windows Kirin yang dikenal: manifest tidak dijumpai.")
    try:
        manifest = json.loads(manifest_bytes.decode("utf-8", errors="strict"))
    except (UnicodeError, json.JSONDecodeError) as error:
        raise ValueError(f"Fail legacy manifest rosak: {error}") from error
    if not isinstance(manifest, dict) or manifest.get("format") != "kirin-discord-bot-full-data-backup" or _number(manifest.get("version")) != 1:
        raise ValueError("Format legacy tidak disokong. Hanya kirin-discord-bot-full-data-backup v1 boleh diimport.")
    data_files = [name for name in files if name.startswith("data/")]
    if int(_number(manifest.get("dataFiles"), -1)) != len(data_files):
        raise ValueError("Jumlah fail dalam legacy manifest tidak sepadan dengan kandungan arkib.")
    for name in files:
        if name not in {"BACKUP-MANIFEST.json", "README.txt"} and not name.startswith("data/"):
            raise ValueError(f"Arkib legacy mengandungi laluan di luar skop backup: {name}")

    snapshots: dict[str, dict[str, Any]] = {
        "settings": {}, "warnings": {}, "features": {}, "advanced": {}, "music": {},
        "telegram": {}, "notifications": {}, "presence": {},
    }
    imported = 0
    for filename in LEGACY_JSON_FILES:
        archive_path = f"data/{filename}"
        payload = files.get(archive_path)
        if payload is None:
            continue
        try:
            parsed = json.loads(payload.decode("utf-8", errors="strict"))
        except (UnicodeError, json.JSONDecodeError) as error:
            raise ValueError(f"Fail legacy JSON rosak ({archive_path}): {error}") from error
        if not isinstance(parsed, dict):
            raise ValueError(f"Fail legacy JSON root mesti objek: {archive_path}")
        key = filename.removesuffix(".json")
        if key == "notification-center":
            key = "notifications"
        snapshots[key] = parsed
        imported += 1
    if imported == 0:
        raise ValueError("Backup legacy tidak mengandungi mana-mana JSON data yang disokong.")

    preview = collect_stores_from_snapshots(snapshots)
    preview_by_id = {store["storeId"]: store["data"] for store in preview}
    optional_ids: set[str] = set()
    integrations = _object(preview_by_id.get("server_integrations")).get("guilds", {})
    has_integrations = any(
        bool(guild.get("aiChannelId") or guild.get("tempCreatorId"))
        or bool(guild.get("feeds"))
        or bool(_object(guild.get("anime")).get("channelId") or _object(guild.get("anime")).get("roleId"))
        or bool(_object(guild.get("anime")).get("subscriptions"))
        or any(_object(guild.get("anime")).get("userSubscriptions", {}).values())
        or bool(_object(guild.get("malNews")).get("channelId") or _object(guild.get("malNews")).get("roleId"))
        or bool(_object(guild.get("levelRewards")).get("enabled") or _object(guild.get("levelRewards")).get("channelId"))
        or bool(_object(guild.get("levelRewards")).get("roles"))
        for guild in _object(integrations).values()
    )
    if has_integrations:
        optional_ids.add("server_integrations")
    social_guilds = _object(preview_by_id.get("social_subscriptions")).get("guilds", {})
    if any(_object(guild).get("social") for guild in _object(social_guilds).values()):
        optional_ids.add("social_subscriptions")
    telegram_guilds = _object(preview_by_id.get("telegram_bridges")).get("guilds", {})
    if any(_object(guild).get("bridges") for guild in _object(telegram_guilds).values()):
        optional_ids.add("telegram_bridges")
    notification_guilds = _object(preview_by_id.get("notification_preferences")).get("guilds", {})
    if any(isinstance(_object(guild).get("quiet"), dict) for guild in _object(notification_guilds).values()):
        optional_ids.add("notification_preferences")
    presence = _object(snapshots.get("presence"))
    if any(key in presence for key in ("mode", "manual", "auto")):
        optional_ids.add("presence_preferences")

    legacy_created_at = None
    created = manifest.get("createdAt")
    if isinstance(created, str):
        try:
            parsed_created = datetime.fromisoformat(created.replace("Z", "+00:00"))
            if parsed_created.tzinfo is None:
                parsed_created = parsed_created.replace(tzinfo=timezone.utc)
            legacy_created_at = parsed_created.astimezone(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")
        except ValueError:
            legacy_created_at = None

    stores = collect_stores_from_snapshots(snapshots, optional_store_ids=optional_ids)
    built = build_backup(
        stores,
        app_version=app_version,
        created_at_utc=legacy_created_at,
        readme=(
            "Converted from Kirin Windows legacy ZIP v1. Only explicitly allowlisted JSON stores were imported. "
            "Attachments, logs, caches, temporary files, credentials and runtime queues were excluded."
        ),
    )
    return {
        **built,
        "importedJsonFiles": imported,
        "ignoredFiles": len(data_files) - imported,
        "legacyCreatedAt": legacy_created_at,
    }


def write_imported_backup(
    target_path: Path | str,
    buffer: bytes,
    data_dir: Path | str,
    *,
    require_stopped: bool = True,
    runtime_active_checker: Any = None,
) -> dict[str, Any]:
    target = Path(target_path)
    if not target.is_absolute():
        raise ValueError("Pilih laluan simpan .kbu yang sah dan gunakan laluan mutlak.")
    target = target.resolve()
    if target.suffix.lower() != ".kbu":
        raise ValueError("Fail hasil import mesti menggunakan sambungan .kbu.")
    data_root = Path(data_dir).resolve()
    if target == data_root or data_root in target.parents:
        raise ValueError("Simpan fail .kbu di luar folder data bot.")
    checker = runtime_active_checker or is_runtime_active
    if require_stopped and checker(data_root):
        raise RuntimeError("Hentikan Python bot dahulu sebelum menukar backup legacy.")
    if not isinstance(buffer, bytes) or not buffer:
        raise ValueError("Arkib hasil import kosong atau tidak sah.")
    if target.exists():
        raise FileExistsError("Fail destinasi sudah wujud. Pilih nama fail lain untuk mengelakkan overwrite.")
    _atomic_write_new(target, buffer)
    return {"name": target.name, "path": str(target), "bytes": len(buffer)}
