"""Explicit registry for portable stores and their platform adapters."""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from types import MappingProxyType
from typing import Any

from .errors import fail

_STORE_ID = re.compile(r"^[a-z][a-z0-9_]{0,63}$")


@dataclass(frozen=True, slots=True)
class StoreDefinition:
    store_id: str
    schema_version: int
    scope: str
    required: bool
    portable_fields: tuple[str, ...]
    excluded_fields: tuple[str, ...]
    adapters: Mapping[str, str]


class StoreRegistry:
    def __init__(self, definitions: Sequence[StoreDefinition]) -> None:
        self._definitions = {item.store_id: item for item in definitions}

    def has(self, store_id: object) -> bool:
        return str(store_id) in self._definitions

    def get(self, store_id: object) -> StoreDefinition | None:
        return self._definitions.get(str(store_id))

    def ids(self) -> tuple[str, ...]:
        return tuple(self._definitions)

    def entries(self) -> tuple[StoreDefinition, ...]:
        return tuple(self._definitions.values())


def create_store_registry(definitions: object) -> StoreRegistry:
    if not isinstance(definitions, list):
        fail("INVALID_REGISTRY", "Store registry definitions must be an array.")

    result: list[StoreDefinition] = []
    seen: set[str] = set()
    for definition in definitions:
        if not isinstance(definition, Mapping):
            fail("INVALID_REGISTRY", "Store registry entry must be an object.")
        store_id = definition.get("storeId")
        if not isinstance(store_id, str) or not _STORE_ID.fullmatch(store_id):
            fail("INVALID_REGISTRY", "Registry storeId is invalid.")
        if store_id in seen:
            fail("INVALID_REGISTRY", f"Registry contains a duplicate storeId: {store_id}")
        seen.add(store_id)

        version = definition.get("schemaVersion")
        if isinstance(version, bool) or not isinstance(version, int) or version < 1:
            fail("INVALID_REGISTRY", "Registry schemaVersion must be positive.")
        scope = definition.get("scope")
        if not isinstance(scope, str) or scope not in {"global", "guild", "mixed"}:
            fail("INVALID_REGISTRY", "Registry scope must be global, guild or mixed.")

        portable = definition.get("portableFields")
        excluded = definition.get("excludedFields")
        if not isinstance(portable, list) or any(not isinstance(item, str) or not item.strip() for item in portable):
            fail("INVALID_REGISTRY", "Each store must declare explicit portableFields.")
        if not isinstance(excluded, list) or any(not isinstance(item, str) or not item.strip() for item in excluded):
            fail("INVALID_REGISTRY", "Each store must declare explicit excludedFields.")
        if set(portable).intersection(excluded):
            fail("INVALID_REGISTRY", "A field cannot be both portable and excluded.")

        adapters = definition.get("adapters")
        if not isinstance(adapters, Mapping) or any(
            not isinstance(adapters.get(platform), str)
            for platform in ("android", "windows")
        ):
            fail("INVALID_REGISTRY", "Each store must define Android and Windows adapter mappings.")

        result.append(StoreDefinition(
            store_id=store_id,
            schema_version=version,
            scope=scope,
            required=definition.get("required") is True,
            portable_fields=tuple(portable),
            excluded_fields=tuple(excluded),
            adapters=MappingProxyType({
                "android": adapters["android"],
                "windows": adapters["windows"],
            }),
        ))
    return StoreRegistry(tuple(result))


def validate_stores_against_registry(stores: object, registry: object) -> bool:
    if not callable(getattr(registry, "get", None)):
        fail("INVALID_REGISTRY", "A validated store registry is required.")
    if not isinstance(stores, Sequence) or isinstance(stores, (str, bytes, bytearray)):
        fail("INVALID_ARGUMENT", "Store snapshots must be an array.")
    for store in stores:
        if not isinstance(store, Mapping):
            fail("INVALID_ARGUMENT", "Each store snapshot must be an object.")
        store_id = store.get("storeId")
        registered = registry.get(store_id)
        if registered is None:
            fail("UNKNOWN_STORE", f"Store is not registered: {store_id}")
        if registered.schema_version != store.get("schemaVersion"):
            fail("SCHEMA_MISMATCH", f"Store schemaVersion differs from registry: {store_id}")
    return True
