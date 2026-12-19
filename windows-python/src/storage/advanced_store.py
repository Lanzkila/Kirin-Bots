"""Python port of the legacy advanced-store.js data contract."""
from __future__ import annotations

import copy
import math
import time
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from .json_store import JsonStore


def _now_ms() -> int:
    return time.time_ns() // 1_000_000


def _mapping(value: object) -> dict[str, Any]:
    return dict(value) if isinstance(value, Mapping) else {}


def _number(value: object) -> float:
    try:
        number = float(value or 0)
    except (TypeError, ValueError, OverflowError):
        return 0.0
    return number if math.isfinite(number) else 0.0


def _fresh() -> dict[str, Any]:
    return {"guilds": {}, "reminders": [], "voiceSessions": {}}


def _validate_root(value: object) -> dict[str, Any]:
    if not isinstance(value, Mapping):
        raise ValueError("Root advanced.json mesti berupa objek JSON.")
    root = dict(value)
    for key in ("guilds", "voiceSessions"):
        child = root.get(key, {})
        if not isinstance(child, Mapping):
            raise ValueError(f"advanced.json.{key} mesti berupa objek JSON.")
        root[key] = dict(child)
    reminders = root.get("reminders", [])
    if not isinstance(reminders, list):
        raise ValueError("advanced.json.reminders mesti berupa senarai JSON.")
    root["reminders"] = list(reminders)
    return root


def _ensure_guild(root: dict[str, Any], guild_id: str) -> dict[str, Any]:
    guild = _mapping(root["guilds"].get(guild_id))
    guild["users"] = _mapping(guild.get("users"))
    guild["feeds"] = list(guild.get("feeds")) if isinstance(guild.get("feeds"), list) else []
    guild["seen"] = _mapping(guild.get("seen"))
    stats = _mapping(guild.get("stats"))
    stats["messages"] = _number(stats.get("messages"))
    stats["voiceMinutes"] = _number(stats.get("voiceMinutes"))
    guild["stats"] = stats
    root["guilds"][guild_id] = guild
    return guild


def _ensure_user(guild: dict[str, Any], user_id: str) -> dict[str, Any]:
    user = _mapping(guild["users"].get(user_id))
    user.setdefault("xp", 0)
    user.setdefault("chatXp", 0)
    user.setdefault("voiceXp", 0)
    user.setdefault("lastChat", 0)
    for key in ("xp", "chatXp", "voiceXp"):
        user[key] = _number(user.get(key))
    guild["users"][user_id] = user
    return user


def _voice_key(guild_id: str, user_id: str) -> str:
    return f"{guild_id}:{user_id}"


def _checkpoint(root: dict[str, Any], guild_id: str, user_id: str, now: int) -> dict[str, Any]:
    key = _voice_key(guild_id, user_id)
    session = root["voiceSessions"].get(key)
    if not isinstance(session, Mapping):
        root["voiceSessions"].pop(key, None)
        return {"minutes": 0, "session": None}

    session = dict(session)
    base = int(_number(session.get("checkpointAt") or session.get("startedAt") or now))
    minutes = max(0, (now - base) // 60_000)
    if minutes > 0:
        guild = _ensure_guild(root, guild_id)
        user = _ensure_user(guild, user_id)
        earned_xp = minutes * 5
        user["xp"] += earned_xp
        user["voiceXp"] += earned_xp
        guild["stats"]["voiceMinutes"] += minutes
        session["checkpointAt"] = base + minutes * 60_000
    session["lastSeenAt"] = now
    root["voiceSessions"][key] = session
    return {"minutes": int(minutes), "session": copy.deepcopy(session)}


class AdvancedStore:
    """Thread/process-safe advanced store retaining the Node.js JSON schema."""

    def __init__(self, path: Path | str) -> None:
        self._store: JsonStore[dict[str, Any]] = JsonStore(
            path, _fresh, validator=_validate_root, max_bytes=64 * 1024 * 1024
        )

    def read(self) -> dict[str, Any]:
        return _validate_root(self._store.load())

    def reload(self) -> dict[str, Any]:
        return self.read()

    def write(self, value: Mapping[str, Any] | None = None) -> dict[str, Any]:
        return self._store.save(_validate_root(value if value is not None else self.read()))

    def guild(self, guild_id: object) -> dict[str, Any]:
        return copy.deepcopy(_ensure_guild(self.read(), str(guild_id)))

    def user(self, guild_id: object, user_id: object) -> dict[str, Any]:
        root = self.read()
        return copy.deepcopy(_ensure_user(_ensure_guild(root, str(guild_id)), str(user_id)))

    def get_prefix(self, guild_id: object, default: str = "~") -> str:
        """Read a guild prefix without creating or rewriting a guild record."""
        guild = _mapping(self.read()["guilds"].get(str(guild_id)))
        value = guild.get("prefix")
        return value if isinstance(value, str) and value else default

    def set_prefix(self, guild_id: object, prefix: str) -> str:
        """Persist a custom guild prefix without overwriting other guild state."""
        if not isinstance(prefix, str):
            raise TypeError("prefix mesti berupa teks.")
        gid = str(guild_id)

        def mutate(root: dict[str, Any]) -> dict[str, Any]:
            guild = _ensure_guild(root, gid)
            guild["prefix"] = prefix
            return root

        self._store.update(mutate)
        return prefix

    def add_xp(self, guild_id: object, user_id: object, amount: object, kind: str = "chat") -> dict[str, Any]:
        gid, uid = str(guild_id), str(user_id)
        safe_amount = max(0.0, _number(amount))
        result: dict[str, Any] = {}

        def mutate(root: dict[str, Any]) -> dict[str, Any]:
            guild = _ensure_guild(root, gid)
            user = _ensure_user(guild, uid)
            user["xp"] += safe_amount
            target = "voiceXp" if kind == "voice" else "chatXp"
            user[target] += safe_amount
            if kind == "chat":
                guild["stats"]["messages"] += 1
            else:
                guild["stats"]["voiceMinutes"] += max(0, math.floor(safe_amount / 5))
            result.update(copy.deepcopy(user))
            return root

        self._store.update(mutate)
        return result

    def add_voice_minutes(self, guild_id: object, user_id: object, minutes: object) -> dict[str, Any]:
        gid, uid = str(guild_id), str(user_id)
        mins = max(0, math.floor(_number(minutes)))
        result: dict[str, Any] = {}

        def mutate(root: dict[str, Any]) -> dict[str, Any]:
            guild = _ensure_guild(root, gid)
            user = _ensure_user(guild, uid)
            if mins:
                earned_xp = mins * 5
                user["xp"] += earned_xp
                user["voiceXp"] += earned_xp
                guild["stats"]["voiceMinutes"] += mins
            result.update(copy.deepcopy(user))
            return root

        self._store.update(mutate)
        return result

    def start_voice_session(
        self, guild_id: object, user_id: object, channel_id: object, at: object | None = None
    ) -> dict[str, Any]:
        gid, uid = str(guild_id), str(user_id)
        now = int(_number(at) or _now_ms())
        result: dict[str, Any] = {}

        def mutate(root: dict[str, Any]) -> dict[str, Any]:
            key = _voice_key(gid, uid)
            old = root["voiceSessions"].get(key)
            if isinstance(old, Mapping):
                session = dict(old)
                session["channelId"] = channel_id or session.get("channelId") or None
                session["lastSeenAt"] = now
            else:
                session = {
                    "guildId": gid, "userId": uid, "channelId": channel_id or None,
                    "startedAt": now, "checkpointAt": now, "lastSeenAt": now,
                }
            root["voiceSessions"][key] = session
            result.update(copy.deepcopy(session))
            return root

        self._store.update(mutate)
        return result

    def get_voice_session(self, guild_id: object, user_id: object) -> dict[str, Any] | None:
        session = self.read()["voiceSessions"].get(_voice_key(str(guild_id), str(user_id)))
        return copy.deepcopy(session) if isinstance(session, Mapping) else None

    def checkpoint_voice_session(
        self, guild_id: object, user_id: object, now: object | None = None
    ) -> dict[str, Any]:
        gid, uid = str(guild_id), str(user_id)
        current = int(_number(now) or _now_ms())
        result: dict[str, Any] = {"minutes": 0, "session": None}

        def mutate(root: dict[str, Any]) -> dict[str, Any]:
            result.update(_checkpoint(root, gid, uid, current))
            return root

        self._store.update(mutate)
        return result

    def update_voice_session(
        self, guild_id: object, user_id: object, channel_id: object, now: object | None = None
    ) -> dict[str, Any]:
        gid, uid = str(guild_id), str(user_id)
        current = int(_number(now) or _now_ms())
        result: dict[str, Any] = {}

        def mutate(root: dict[str, Any]) -> dict[str, Any]:
            key = _voice_key(gid, uid)
            session = root["voiceSessions"].get(key)
            if not isinstance(session, Mapping):
                session = {
                    "guildId": gid, "userId": uid, "channelId": channel_id or None,
                    "startedAt": current, "checkpointAt": current, "lastSeenAt": current,
                }
            else:
                _checkpoint(root, gid, uid, current)
                session = dict(root["voiceSessions"].get(key) or {})
                session["channelId"] = channel_id or None
                session["lastSeenAt"] = current
            root["voiceSessions"][key] = session
            result.update(copy.deepcopy(session))
            return root

        self._store.update(mutate)
        return result

    def end_voice_session(
        self, guild_id: object, user_id: object, now: object | None = None
    ) -> dict[str, Any]:
        gid, uid = str(guild_id), str(user_id)
        current = int(_number(now) or _now_ms())
        result: dict[str, Any] = {"minutes": 0, "session": None}

        def mutate(root: dict[str, Any]) -> dict[str, Any]:
            result.update(_checkpoint(root, gid, uid, current))
            root["voiceSessions"].pop(_voice_key(gid, uid), None)
            return root

        self._store.update(mutate)
        return result

    def voice_sessions(self) -> list[dict[str, Any]]:
        return [
            copy.deepcopy(dict(item))
            for item in self.read()["voiceSessions"].values()
            if isinstance(item, Mapping)
        ]

    def clear_voice_session(self, guild_id: object, user_id: object) -> bool:
        removed = False

        def mutate(root: dict[str, Any]) -> dict[str, Any]:
            nonlocal removed
            key = _voice_key(str(guild_id), str(user_id))
            removed = key in root["voiceSessions"]
            root["voiceSessions"].pop(key, None)
            return root

        self._store.update(mutate)
        return removed

    @staticmethod
    def level(xp: object) -> int:
        return math.floor(math.sqrt(max(0.0, _number(xp)) / 100))
