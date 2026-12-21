"""Python port of the legacy feature-store.js JSON contract."""
from __future__ import annotations

import copy
import math
import time
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from .json_store import JsonStore

DEFAULT_AUTOMOD: dict[str, bool] = {
    "spam": False, "duplicates": False, "mentions": False, "invites": False, "caps": False,
}
DEFAULT_SETTINGS: dict[str, Any] = {
    "suggestionChannelId": None,
    "ticketCategoryId": None,
    "automod": DEFAULT_AUTOMOD,
}
_TEMP_ROLE_IDENTITY = ("guildId", "userId", "roleId", "expiresAt")
_PENDING_DELETE_IDENTITY = ("guildId", "channelId")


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
    return {"guilds": {}, "users": {}, "tempRoles": [], "pendingDeletes": []}


def _validate_root(value: object) -> dict[str, Any]:
    if not isinstance(value, Mapping):
        raise ValueError("Root features.json mesti berupa objek JSON.")
    root = dict(value)
    for key in ("guilds", "users"):
        child = root.get(key, {})
        if not isinstance(child, Mapping):
            raise ValueError(f"features.json.{key} mesti berupa objek JSON.")
        root[key] = dict(child)
    for key in ("tempRoles", "pendingDeletes"):
        child = root.get(key, [])
        if not isinstance(child, list):
            raise ValueError(f"features.json.{key} mesti berupa senarai JSON.")
        if any(not isinstance(item, Mapping) for item in child):
            raise ValueError(f"Semua item features.json.{key} mesti berupa objek JSON.")
        root[key] = [copy.deepcopy(dict(item)) for item in child]
    return root


def _ensure_guild(root: dict[str, Any], guild_id: str) -> dict[str, Any]:
    guild = _mapping(root["guilds"].get(guild_id))
    settings = _mapping(guild.get("settings"))
    automod = {**DEFAULT_AUTOMOD, **_mapping(settings.get("automod"))}
    settings = {**DEFAULT_SETTINGS, **settings, "automod": automod}
    suggestions = _mapping(guild.get("suggestions"))
    suggestions["counter"] = max(0, int(_number(suggestions.get("counter"))))
    suggestions["items"] = _mapping(suggestions.get("items"))
    tickets = _mapping(guild.get("tickets"))
    tickets["counter"] = max(0, int(_number(tickets.get("counter"))))
    tickets["channels"] = _mapping(tickets.get("channels"))
    tickets["users"] = _mapping(tickets.get("users"))
    cases = _mapping(guild.get("cases"))
    cases["counter"] = max(0, int(_number(cases.get("counter"))))
    cases["items"] = _mapping(cases.get("items"))
    guild.update({
        "settings": settings,
        "suggestions": suggestions,
        "tickets": tickets,
        "cases": cases,
        "roleMenus": _mapping(guild.get("roleMenus")),
    })
    root["guilds"][guild_id] = guild
    return guild


def _ensure_user(root: dict[str, Any], user_id: str) -> dict[str, Any]:
    user = _mapping(root["users"].get(user_id))
    user["watchlist"] = _mapping(user.get("watchlist"))
    root["users"][user_id] = user
    return user


class FeatureStore:
    """Thread/process-safe feature data store retaining the JS JSON contract."""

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

    def user(self, user_id: object) -> dict[str, Any]:
        return copy.deepcopy(_ensure_user(self.read(), str(user_id)))

    def settings(self, guild_id: object) -> dict[str, Any]:
        return copy.deepcopy(self.guild(guild_id)["settings"])

    def update_settings(self, guild_id: object, patch: Mapping[str, Any]) -> dict[str, Any]:
        if not isinstance(patch, Mapping):
            raise TypeError("patch mesti berupa objek mapping.")
        gid = str(guild_id)

        def mutate(root: dict[str, Any]) -> dict[str, Any]:
            settings = _ensure_guild(root, gid)["settings"]
            update = copy.deepcopy(dict(patch))
            automod_patch = update.pop("automod", None)
            if isinstance(automod_patch, Mapping):
                settings["automod"].update(automod_patch)
            settings.update(update)
            return root

        root = self._store.update(mutate)
        return copy.deepcopy(_ensure_guild(root, gid)["settings"])

    def add_watch(self, user_id: object, item: Mapping[str, Any], *, now: int | None = None) -> dict[str, Any]:
        if not isinstance(item, Mapping) or item.get("id") is None:
            raise ValueError("Item watchlist mesti mempunyai id.")
        uid, key = str(user_id), str(item["id"])
        saved = {**copy.deepcopy(dict(item)), "savedAt": _now_ms() if now is None else int(now)}

        def mutate(root: dict[str, Any]) -> dict[str, Any]:
            _ensure_user(root, uid)["watchlist"][key] = saved
            return root

        self._store.update(mutate)
        return copy.deepcopy(saved)

    def remove_watch(self, user_id: object, item_id: object) -> bool:
        removed = False

        def mutate(root: dict[str, Any]) -> dict[str, Any]:
            nonlocal removed
            bucket = _ensure_user(root, str(user_id))["watchlist"]
            removed = str(item_id) in bucket
            bucket.pop(str(item_id), None)
            return root

        self._store.update(mutate)
        return removed

    def update_watch(self, user_id: object, item_id: object, patch: Mapping[str, Any], *, now: int | None = None) -> dict[str, Any] | None:
        if not isinstance(patch, Mapping):
            raise TypeError("patch mesti berupa objek mapping.")
        result: dict[str, Any] | None = None

        def mutate(root: dict[str, Any]) -> dict[str, Any]:
            nonlocal result
            user = _ensure_user(root, str(user_id))
            item = user["watchlist"].get(str(item_id))
            if isinstance(item, Mapping):
                updated = {
                    **dict(item),
                    **copy.deepcopy(dict(patch)),
                    "updatedAt": _now_ms() if now is None else int(now),
                }
                user["watchlist"][str(item_id)] = updated
                result = copy.deepcopy(updated)
            return root

        self._store.update(mutate)
        return result

    def watchlist(self, user_id: object) -> list[dict[str, Any]]:
        rows = _ensure_user(self.read(), str(user_id))["watchlist"].values()
        result = (dict(row) for row in rows if isinstance(row, Mapping))
        return copy.deepcopy(sorted(result, key=lambda item: _number(item.get("savedAt")), reverse=True))

    def create_suggestion(self, guild_id: object, data: Mapping[str, Any], *, now: int | None = None) -> dict[str, Any]:
        if not isinstance(data, Mapping):
            raise TypeError("data suggestion mesti berupa objek mapping.")
        gid = str(guild_id)
        result: dict[str, Any] = {}

        def mutate(root: dict[str, Any]) -> dict[str, Any]:
            nonlocal result
            bucket = _ensure_guild(root, gid)["suggestions"]
            item_id = bucket["counter"] + 1
            bucket["counter"] = item_id
            item = {
                "id": item_id, "status": "pending", "up": [], "down": [],
                "createdAt": _now_ms() if now is None else int(now),
                **copy.deepcopy(dict(data)),
            }
            bucket["items"][str(item_id)] = item
            result = copy.deepcopy(item)
            return root

        self._store.update(mutate)
        return result

    def suggestion(self, guild_id: object, item_id: object) -> dict[str, Any] | None:
        item = _ensure_guild(self.read(), str(guild_id))["suggestions"]["items"].get(str(item_id))
        return copy.deepcopy(item) if isinstance(item, Mapping) else None

    def vote_suggestion(self, guild_id: object, item_id: object, user_id: object, direction: str) -> dict[str, Any] | None:
        result: dict[str, Any] | None = None
        gid, uid, key = str(guild_id), str(user_id), str(item_id)

        def mutate(root: dict[str, Any]) -> dict[str, Any]:
            nonlocal result
            bucket = _ensure_guild(root, gid)["suggestions"]["items"]
            item = bucket.get(key)
            if not isinstance(item, Mapping):
                return root
            item = dict(item)
            up = [value for value in item.get("up", []) if value != uid] if isinstance(item.get("up"), list) else []
            down = [value for value in item.get("down", []) if value != uid] if isinstance(item.get("down"), list) else []
            if direction == "up":
                up.append(uid)
            if direction == "down":
                down.append(uid)
            item["up"], item["down"] = up, down
            bucket[key] = item
            result = copy.deepcopy(item)
            return root

        self._store.update(mutate)
        return result

    def update_suggestion_message(self, guild_id: object, item_id: object, message_id: object) -> dict[str, Any] | None:
        result: dict[str, Any] | None = None
        gid, key = str(guild_id), str(item_id)

        def mutate(root: dict[str, Any]) -> dict[str, Any]:
            nonlocal result
            bucket = _ensure_guild(root, gid)["suggestions"]["items"]
            item = bucket.get(key)
            if isinstance(item, Mapping):
                updated = {**dict(item), "messageId": str(message_id)}
                bucket[key] = updated
                result = copy.deepcopy(updated)
            return root

        self._store.update(mutate)
        return result

    def set_suggestion_status(self, guild_id: object, item_id: object, status: str, *, now: int | None = None) -> dict[str, Any] | None:
        result: dict[str, Any] | None = None
        gid, key = str(guild_id), str(item_id)

        def mutate(root: dict[str, Any]) -> dict[str, Any]:
            nonlocal result
            bucket = _ensure_guild(root, gid)["suggestions"]["items"]
            item = bucket.get(key)
            if isinstance(item, Mapping):
                updated = {
                    **dict(item),
                    "status": str(status),
                    "updatedAt": _now_ms() if now is None else int(now),
                }
                bucket[key] = updated
                result = copy.deepcopy(updated)
            return root

        self._store.update(mutate)
        return result

    def open_ticket(self, guild_id: object, user_id: object, channel_id: object, *, now: int | None = None) -> dict[str, Any]:
        gid, uid, cid = str(guild_id), str(user_id), str(channel_id)
        if not cid or not uid:
            raise ValueError("Ticket mesti mempunyai user ID dan channel ID.")
        result: dict[str, Any] = {}

        def mutate(root: dict[str, Any]) -> dict[str, Any]:
            nonlocal result
            tickets = _ensure_guild(root, gid)["tickets"]
            item_id = tickets["counter"] + 1
            tickets["counter"] = item_id
            item = {
                "id": item_id, "uid": uid, "channelId": cid,
                "openedAt": _now_ms() if now is None else int(now), "status": "open",
            }
            tickets["channels"][cid] = item
            tickets["users"][uid] = cid
            result = copy.deepcopy(item)
            return root

        self._store.update(mutate)
        return result

    def ticket_by_channel(self, guild_id: object, channel_id: object) -> dict[str, Any] | None:
        item = _ensure_guild(self.read(), str(guild_id))["tickets"]["channels"].get(str(channel_id))
        return copy.deepcopy(item) if isinstance(item, Mapping) else None

    def ticket_by_user(self, guild_id: object, user_id: object) -> dict[str, Any] | None:
        tickets = _ensure_guild(self.read(), str(guild_id))["tickets"]
        channel_id = tickets["users"].get(str(user_id))
        item = tickets["channels"].get(str(channel_id)) if channel_id else None
        return copy.deepcopy(item) if isinstance(item, Mapping) else None

    def close_ticket(self, guild_id: object, channel_id: object, *, now: int | None = None) -> dict[str, Any] | None:
        result: dict[str, Any] | None = None
        gid, cid = str(guild_id), str(channel_id)

        def mutate(root: dict[str, Any]) -> dict[str, Any]:
            nonlocal result
            tickets = _ensure_guild(root, gid)["tickets"]
            item = tickets["channels"].get(cid)
            if isinstance(item, Mapping):
                closed = {
                    **dict(item),
                    "status": "closed",
                    "closedAt": _now_ms() if now is None else int(now),
                }
                tickets["users"].pop(str(closed.get("uid")), None)
                tickets["channels"].pop(cid, None)
                result = copy.deepcopy(closed)
            return root

        self._store.update(mutate)
        return result

    def close_ticket_and_schedule_delete(
        self,
        guild_id: object,
        channel_id: object,
        pending_delete: Mapping[str, Any],
        *,
        now: int | None = None,
    ) -> dict[str, Any] | None:
        """Close a ticket and persist its delayed deletion in one store transaction."""
        if not isinstance(pending_delete, Mapping):
            raise TypeError("pending_delete mesti berupa objek mapping.")

        gid, cid = str(guild_id), str(channel_id)
        if (
            str(pending_delete.get("guildId") or "") != gid
            or str(pending_delete.get("channelId") or "") != cid
        ):
            raise ValueError("Identiti pending delete mesti sepadan dengan ticket yang ditutup.")

        scheduled = copy.deepcopy(dict(pending_delete))
        result: dict[str, Any] | None = None

        def mutate(root: dict[str, Any]) -> dict[str, Any]:
            nonlocal result
            tickets = _ensure_guild(root, gid)["tickets"]
            item = tickets["channels"].get(cid)
            if not isinstance(item, Mapping):
                return root

            closed = {
                **dict(item),
                "status": "closed",
                "closedAt": _now_ms() if now is None else int(now),
            }
            tickets["users"].pop(str(closed.get("uid")), None)
            tickets["channels"].pop(cid, None)
            root["pendingDeletes"].append(scheduled)
            result = copy.deepcopy(closed)
            return root

        self._store.update(mutate)
        return result

    def record_case(self, guild_id: object, data: Mapping[str, Any], *, now: int | None = None) -> dict[str, Any]:
        if not isinstance(data, Mapping):
            raise TypeError("data case mesti berupa objek mapping.")
        gid = str(guild_id)
        result: dict[str, Any] = {}

        def mutate(root: dict[str, Any]) -> dict[str, Any]:
            nonlocal result
            cases = _ensure_guild(root, gid)["cases"]
            item_id = cases["counter"] + 1
            cases["counter"] = item_id
            item = {
                "id": item_id, "at": _now_ms() if now is None else int(now),
                **copy.deepcopy(dict(data)),
            }
            cases["items"][str(item_id)] = item
            result = copy.deepcopy(item)
            return root

        self._store.update(mutate)
        return result

    def get_case(self, guild_id: object, item_id: object) -> dict[str, Any] | None:
        item = _ensure_guild(self.read(), str(guild_id))["cases"]["items"].get(str(item_id))
        return copy.deepcopy(item) if isinstance(item, Mapping) else None

    def cases_for(self, guild_id: object, user_id: object, limit: int = 20) -> list[dict[str, Any]]:
        items = _ensure_guild(self.read(), str(guild_id))["cases"]["items"].values()
        rows = [
            dict(item) for item in items
            if isinstance(item, Mapping) and item.get("targetId") == str(user_id)
        ]
        rows.sort(key=lambda item: _number(item.get("id")), reverse=True)
        try:
            safe_limit = max(0, int(limit))
        except (TypeError, ValueError, OverflowError):
            safe_limit = 0
        return copy.deepcopy(rows[:safe_limit])

    def delete_case(self, guild_id: object, item_id: object) -> bool:
        removed = False

        def mutate(root: dict[str, Any]) -> dict[str, Any]:
            nonlocal removed
            items = _ensure_guild(root, str(guild_id))["cases"]["items"]
            removed = str(item_id) in items
            items.pop(str(item_id), None)
            return root

        self._store.update(mutate)
        return removed

    def set_role_menu(self, guild_id: object, message_id: object, roles: Sequence[Any], *, now: int | None = None) -> None:
        if isinstance(roles, (str, bytes)) or not isinstance(roles, Sequence):
            raise TypeError("roles mesti berupa senarai.")
        snapshot = copy.deepcopy(list(roles))

        def mutate(root: dict[str, Any]) -> dict[str, Any]:
            _ensure_guild(root, str(guild_id))["roleMenus"][str(message_id)] = {
                "roles": snapshot,
                "createdAt": _now_ms() if now is None else int(now),
            }
            return root

        self._store.update(mutate)

    def role_menu(self, guild_id: object, message_id: object) -> dict[str, Any] | None:
        item = _ensure_guild(self.read(), str(guild_id))["roleMenus"].get(str(message_id))
        return copy.deepcopy(item) if isinstance(item, Mapping) else None

    def add_temp_role(self, item: Mapping[str, Any]) -> dict[str, Any]:
        if not isinstance(item, Mapping):
            raise TypeError("item temp role mesti berupa objek mapping.")
        snapshot = copy.deepcopy(dict(item))
        self._store.update(lambda root: (root["tempRoles"].append(snapshot), root)[1])
        return copy.deepcopy(snapshot)

    def due_temp_roles(self, now: int | None = None) -> list[dict[str, Any]]:
        current = _now_ms() if now is None else int(now)
        return [
            copy.deepcopy(dict(item)) for item in self.read()["tempRoles"]
            if "expiresAt" in item and _number(item.get("expiresAt")) <= current
        ]

    def remove_temp_role(self, item: Mapping[str, Any]) -> bool:
        if not isinstance(item, Mapping):
            return False
        removed = False

        def mutate(root: dict[str, Any]) -> dict[str, Any]:
            nonlocal removed
            for index, current in enumerate(root["tempRoles"]):
                if all(current.get(key) == item.get(key) for key in _TEMP_ROLE_IDENTITY):
                    del root["tempRoles"][index]
                    removed = True
                    break
            return root

        self._store.update(mutate)
        return removed

    def add_pending_delete(self, item: Mapping[str, Any]) -> dict[str, Any]:
        if not isinstance(item, Mapping):
            raise TypeError("item pending delete mesti berupa objek mapping.")
        snapshot = copy.deepcopy(dict(item))
        self._store.update(lambda root: (root["pendingDeletes"].append(snapshot), root)[1])
        return copy.deepcopy(snapshot)

    def due_pending_deletes(self, now: int | None = None) -> list[dict[str, Any]]:
        current = _now_ms() if now is None else int(now)
        return [
            copy.deepcopy(dict(item)) for item in self.read()["pendingDeletes"]
            if _number(item.get("at")) <= current
        ]

    def remove_pending_delete(self, item: Mapping[str, Any]) -> bool:
        if not isinstance(item, Mapping):
            return False
        removed = False

        def mutate(root: dict[str, Any]) -> dict[str, Any]:
            nonlocal removed
            for index, current in enumerate(root["pendingDeletes"]):
                same_at = _number(current.get("at")) == _number(item.get("at"))
                if same_at and all(current.get(key) == item.get(key) for key in _PENDING_DELETE_IDENTITY):
                    del root["pendingDeletes"][index]
                    removed = True
                    break
            return root

        self._store.update(mutate)
        return removed

    def export_guild(self, guild_id: object) -> dict[str, Any]:
        guild = self.guild(guild_id)
        return {
            "settings": copy.deepcopy(guild["settings"]),
            "roleMenus": copy.deepcopy(guild["roleMenus"]),
        }

    def import_guild(self, guild_id: object, data: Mapping[str, Any] | None = None) -> dict[str, Any]:
        source = _mapping(data)
        gid = str(guild_id)

        def mutate(root: dict[str, Any]) -> dict[str, Any]:
            guild = _ensure_guild(root, gid)
            incoming_settings = source.get("settings")
            if isinstance(incoming_settings, Mapping):
                merged = {**guild["settings"], **copy.deepcopy(dict(incoming_settings))}
                merged["automod"] = {
                    **DEFAULT_AUTOMOD,
                    **_mapping(guild["settings"].get("automod")),
                    **_mapping(incoming_settings.get("automod")),
                }
                guild["settings"] = merged
            incoming_menus = source.get("roleMenus")
            if isinstance(incoming_menus, Mapping):
                guild["roleMenus"] = copy.deepcopy(dict(incoming_menus))
            return root

        root = self._store.update(mutate)
        return copy.deepcopy(_ensure_guild(root, gid))

    def cleanup(self, *, now: int | None = None) -> int:
        current = _now_ms() if now is None else int(now)
        cutoff = current - 180 * 24 * 60 * 60_000
        removed = 0

        def mutate(root: dict[str, Any]) -> dict[str, Any]:
            nonlocal removed
            for guild_id in list(root["guilds"]):
                items = _ensure_guild(root, str(guild_id))["suggestions"]["items"]
                for item_id, item in list(items.items()):
                    if _number(_mapping(item).get("createdAt")) < cutoff:
                        del items[item_id]
                        removed += 1
            return root

        self._store.update(mutate)
        return removed
