"""Python port of the legacy settings.json and warnings.json stores."""
from __future__ import annotations

import copy
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from .json_store import JsonStore


def _mapping(value: object) -> dict[str, Any]:
    return dict(value) if isinstance(value, Mapping) else {}


def _validate_settings(value: object) -> dict[str, Any]:
    if not isinstance(value, Mapping):
        raise ValueError("Root settings.json mesti berupa objek JSON.")
    root: dict[str, Any] = {}
    for guild_id, settings in value.items():
        if not isinstance(settings, Mapping):
            raise ValueError(f"settings.json[{guild_id!r}] mesti berupa objek JSON.")
        root[str(guild_id)] = copy.deepcopy(dict(settings))
    return root


def _validate_warnings(value: object) -> dict[str, Any]:
    if not isinstance(value, Mapping):
        raise ValueError("Root warnings.json mesti berupa objek JSON.")

    root: dict[str, Any] = {}
    for guild_id, users in value.items():
        if not isinstance(users, Mapping):
            raise ValueError(f"warnings.json[{guild_id!r}] mesti berupa objek JSON.")
        normalized_users: dict[str, Any] = {}
        for user_id, warnings in users.items():
            if not isinstance(warnings, list):
                raise ValueError(
                    f"warnings.json[{guild_id!r}][{user_id!r}] mesti berupa senarai JSON."
                )
            normalized_users[str(user_id)] = copy.deepcopy(warnings)
        root[str(guild_id)] = normalized_users
    return root


class SettingsWarningStore:
    """Process-safe access to the existing Windows bot settings and warnings files.

    The on-disk shapes remain unchanged:
      settings.json: {guildId: {...settings}}
      warnings.json: {guildId: {userId: [warning, ...]}}
    """

    def __init__(self, data_dir: Path | str) -> None:
        directory = Path(data_dir).expanduser()
        self._settings: JsonStore[dict[str, Any]] = JsonStore(
            directory / "settings.json",
            dict,
            validator=_validate_settings,
            max_bytes=16 * 1024 * 1024,
        )
        self._warnings: JsonStore[dict[str, Any]] = JsonStore(
            directory / "warnings.json",
            dict,
            validator=_validate_warnings,
            max_bytes=32 * 1024 * 1024,
        )

    def get_settings(self, guild_id: object) -> dict[str, Any]:
        settings = self._settings.load().get(str(guild_id), {})
        return copy.deepcopy(_mapping(settings))

    def update_settings(
        self, guild_id: object, patch: Mapping[str, Any]
    ) -> dict[str, Any]:
        if not isinstance(patch, Mapping):
            raise TypeError("patch tetapan mesti berupa objek mapping.")
        key = str(guild_id)
        result: dict[str, Any] = {}

        def mutate(root: dict[str, Any]) -> dict[str, Any]:
            merged = {
                **_mapping(root.get(key)),
                **copy.deepcopy(dict(patch)),
            }
            root[key] = merged
            result.update(copy.deepcopy(merged))
            return root

        self._settings.update(mutate)
        return result

    def add_warning(
        self, guild_id: object, user_id: object, warning: Any
    ) -> list[Any]:
        guild_key, user_key = str(guild_id), str(user_id)
        result: list[Any] = []

        def mutate(root: dict[str, Any]) -> dict[str, Any]:
            users = _mapping(root.get(guild_key))
            current = users.get(user_key, [])
            if not isinstance(current, list):
                raise ValueError("Data warnings untuk pengguna ini bukan senarai.")
            warnings = copy.deepcopy(current)
            warnings.append(copy.deepcopy(warning))
            users[user_key] = warnings
            root[guild_key] = users
            result.extend(copy.deepcopy(warnings))
            return root

        self._warnings.update(mutate)
        return result

    def get_warnings(self, guild_id: object, user_id: object) -> list[Any]:
        users = _mapping(self._warnings.load().get(str(guild_id)))
        warnings = users.get(str(user_id), [])
        if not isinstance(warnings, list):
            # Defensive guard; validated persisted records should never reach this branch.
            return []
        return copy.deepcopy(warnings)

    def clear_warnings(self, guild_id: object, user_id: object) -> None:
        guild_key, user_key = str(guild_id), str(user_id)

        def mutate(root: dict[str, Any]) -> dict[str, Any]:
            users = root.get(guild_key)
            if isinstance(users, Mapping):
                updated = dict(users)
                updated.pop(user_key, None)
                root[guild_key] = updated
            return root

        self._warnings.update(mutate)
