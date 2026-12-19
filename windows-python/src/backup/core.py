"""Portable KirinBackup v1 creator and reader."""

from __future__ import annotations

import json
import math
import re
from collections.abc import Mapping, Sequence
from datetime import datetime, timezone
from typing import Any

from .checksum import create_checksum_file, parse_checksum_file, sha256
from .errors import fail
from .manifest import FORMAT_ID, FORMAT_VERSION, validate_manifest
from .path_policy import expected_store_path, validate_archive_path
from .registry import validate_stores_against_registry
from .zip_archive import read_zip, write_zip

_MAX_STORE_BYTES = 16 * 1024 * 1024
_MAX_TOTAL_STORE_BYTES = 56 * 1024 * 1024
_MAX_SAFE_INTEGER = 9_007_199_254_740_991
_STORE_ID = re.compile(r"^[a-z][a-z0-9_]{0,63}$")


def _validate_json_value(value: object, seen: set[int] | None = None) -> None:
    seen = seen if seen is not None else set()
    if value is None or isinstance(value, (str, bool)):
        return
    if isinstance(value, int) and not isinstance(value, bool):
        return
    if isinstance(value, float):
        if not math.isfinite(value):
            fail("INVALID_STORE_DATA", "Store JSON cannot contain non-finite numbers.")
        return
    if isinstance(value, list):
        identity = id(value)
        if identity in seen:
            fail("INVALID_STORE_DATA", "Store JSON cannot contain circular references.")
        seen.add(identity)
        for item in value:
            _validate_json_value(item, seen)
        seen.remove(identity)
        return
    if isinstance(value, dict):
        identity = id(value)
        if identity in seen:
            fail("INVALID_STORE_DATA", "Store JSON cannot contain circular references.")
        if any(not isinstance(key, str) for key in value):
            fail("INVALID_STORE_DATA", "Store JSON object keys must be strings.")
        seen.add(identity)
        for item in value.values():
            _validate_json_value(item, seen)
        seen.remove(identity)
        return
    fail("INVALID_STORE_DATA", "Store data contains a value that is not JSON serializable.")


def stable_json(value: object) -> str:
    _validate_json_value(value)
    try:
        return json.dumps(
            value,
            ensure_ascii=False,
            allow_nan=False,
            sort_keys=True,
            separators=(",", ":"),
        )
    except (TypeError, ValueError, OverflowError) as error:
        fail("INVALID_STORE_DATA", "Store data could not be serialized as JSON.", {"cause": str(error)})


def _now_utc() -> str:
    current = datetime.now(timezone.utc)
    now = current.replace(microsecond=(current.microsecond // 1000) * 1000)
    return now.isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _get(options: Mapping[str, Any], snake: str, camel: str, default: Any = None) -> Any:
    if snake in options:
        return options[snake]
    return options.get(camel, default)


def create_kirin_backup(options: Mapping[str, Any]) -> bytes:
    if not isinstance(options, Mapping):
        fail("INVALID_ARGUMENT", "Backup options must be an object.")
    source_platform = _get(options, "source_platform", "sourcePlatform")
    scope = _get(options, "scope", "scope", {"type": "full", "guildId": None})
    stores = _get(options, "stores", "stores")
    if not isinstance(source_platform, str) or source_platform not in {"android", "windows"}:
        fail("INVALID_ARGUMENT", "sourcePlatform must be android or windows.")
    if not isinstance(stores, list) or not stores:
        fail("INVALID_ARGUMENT", "At least one explicitly selected store snapshot is required.")
    registry = options.get("registry")
    if registry is not None:
        validate_stores_against_registry(stores, registry)
    if len(stores) > 4096:
        fail("ZIP_LIMIT", "Store count exceeds the manifest limit.")

    files: dict[str, bytes] = {}
    entries: list[dict[str, Any]] = []
    seen_store_ids: set[str] = set()
    total_payload_bytes = 0
    for store in stores:
        if not isinstance(store, Mapping):
            fail("INVALID_ARGUMENT", "Each store snapshot must be an object.")
        required = store.get("required", False)
        if "required" in store and not isinstance(required, bool):
            fail("INVALID_ARGUMENT", "Store required flag must be a boolean when supplied.")
        store_id = store.get("storeId")
        if not isinstance(store_id, str) or not _STORE_ID.fullmatch(store_id):
            fail("INVALID_ARGUMENT", "Each store needs a valid logical storeId.")
        if store_id in seen_store_ids:
            fail("DUPLICATE_STORE", f"Duplicate store snapshot: {store_id}")
        seen_store_ids.add(store_id)

        schema_version = store.get("schemaVersion")
        if isinstance(schema_version, bool) or not isinstance(schema_version, int) or schema_version < 1:
            fail("INVALID_ARGUMENT", "Each store needs a positive schemaVersion.")
        path = validate_archive_path(expected_store_path(scope, store_id))
        payload = stable_json(store.get("data")).encode("utf-8")
        if len(payload) > _MAX_STORE_BYTES:
            fail("ZIP_LIMIT", "A single store exceeds 16 MiB.")
        total_payload_bytes += len(payload)
        if total_payload_bytes > _MAX_TOTAL_STORE_BYTES:
            fail("ZIP_LIMIT", "Combined store data exceeds the configured 56 MiB limit.")
        entries.append({
            "path": path,
            "storeId": store_id,
            "schemaVersion": schema_version,
            "contentType": "application/json",
            "size": len(payload),
            "sha256": sha256(payload),
            "required": required is True,
        })
        files[path] = payload

    created_at = _get(options, "created_at_utc", "createdAtUtc") or _now_utc()
    app_name = _get(options, "app_name", "appName", "Kirin Bots")
    app_version = _get(options, "app_version", "appVersion", "0.0.0")
    manifest = {
        "format": FORMAT_ID,
        "formatVersion": FORMAT_VERSION,
        "minimumReaderVersion": 1,
        "createdAtUtc": created_at,
        "app": {"name": app_name, "version": app_version},
        "sourcePlatform": source_platform,
        "scope": dict(scope) if isinstance(scope, Mapping) else scope,
        "compression": "zip-deflate",
        "encryption": {"algorithm": "none"},
        "entries": entries,
    }
    validate_manifest(manifest)
    files["manifest.json"] = (json.dumps(
        manifest,
        ensure_ascii=False,
        allow_nan=False,
        indent=2,
    ) + "\n").encode("utf-8")

    readme = _get(options, "readme", "readme")
    if readme is not None:
        if not isinstance(readme, str) or len(readme.encode("utf-8")) > 32 * 1024:
            fail("INVALID_ARGUMENT", "Optional readme must be text no larger than 32 KiB.")
        files["metadata/readme.txt"] = readme.encode("utf-8")
    files["checksums.sha256"] = create_checksum_file(files)

    archive = write_zip(files)
    read_kirin_backup(archive, {"supported_store_ids": [item["storeId"] for item in stores]})
    return archive


def _decode_utf8(payload: bytes, label: str) -> str:
    try:
        return payload.decode("utf-8", errors="strict")
    except UnicodeDecodeError as error:
        fail("INVALID_UTF8", f"{label} is not valid UTF-8.", {"cause": str(error)})


def _reject_json_constant(value: str) -> None:
    fail("INVALID_STORE_JSON", f"Non-standard JSON constant is not allowed: {value}")


def _parse_json(payload: bytes, label: str, error_code: str) -> Any:
    text = _decode_utf8(payload, label)
    try:
        return json.loads(text, parse_constant=_reject_json_constant)
    except Exception as error:
        if getattr(error, "code", None):
            raise
        fail(error_code, f"{label} is not valid JSON.", {"cause": str(error)})


def read_kirin_backup(
    value: bytes | bytearray | memoryview,
    options: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    settings = options or {}
    if not isinstance(settings, Mapping):
        fail("INVALID_ARGUMENT", "Reader options must be an object.")
    limits = settings.get("limits")
    if not isinstance(limits, Mapping):
        limits = {}
    files = read_zip(value, limits)

    if "manifest.json" not in files or "checksums.sha256" not in files:
        fail("INVALID_BACKUP", "manifest.json and checksums.sha256 are required.")
    manifest_bytes = files["manifest.json"]
    manifest_text = _decode_utf8(manifest_bytes, "manifest.json")
    if manifest_text.startswith("\ufeff"):
        fail("INVALID_MANIFEST", "Manifest must not contain a UTF-8 BOM.")
    try:
        manifest = json.loads(manifest_text, parse_constant=_reject_json_constant)
    except Exception as error:
        if getattr(error, "code", None):
            raise
        fail("INVALID_MANIFEST", "manifest.json is not valid JSON.", {"cause": str(error)})
    validate_manifest(manifest)

    expected_names = {"manifest.json", "checksums.sha256"}
    if "metadata/readme.txt" in files:
        if len(files["metadata/readme.txt"]) > 32 * 1024:
            fail("ZIP_LIMIT", "metadata/readme.txt exceeds 32 KiB.")
        expected_names.add("metadata/readme.txt")
    for entry in manifest["entries"]:
        expected_names.add(entry["path"])

    for name in files:
        validate_archive_path(name)
        if name not in expected_names:
            fail("UNDECLARED_ENTRY", f"Archive contains an entry not declared by the v1 manifest: {name}")
    for name in expected_names:
        if name != "checksums.sha256" and name not in files:
            fail("MISSING_ENTRY", f"Declared archive entry is missing: {name}")

    checksums = parse_checksum_file(files["checksums.sha256"])
    actual_names = sorted(name for name in files if name != "checksums.sha256")
    if actual_names != list(checksums):
        fail("INVALID_CHECKSUMS", "Checksum list does not exactly cover the archive files.")
    for name in actual_names:
        if sha256(files[name]) != checksums[name]:
            fail("CHECKSUM_MISMATCH", f"SHA-256 verification failed for {name}")

    supported_raw = _get(settings, "supported_store_ids", "supportedStoreIds")
    if supported_raw is None:
        supported = None
    elif isinstance(supported_raw, (list, tuple, set, frozenset)):
        try:
            supported = set(supported_raw)
        except TypeError:
            fail("INVALID_ARGUMENT", "supportedStoreIds must contain hashable store IDs.")
    else:
        fail("INVALID_ARGUMENT", "supportedStoreIds must be an array or set.")
    stores: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []
    for entry in manifest["entries"]:
        payload = files[entry["path"]]
        if len(payload) != entry["size"]:
            fail("SIZE_MISMATCH", f"Manifest payload size does not match {entry['storeId']}")
        store_id = entry["storeId"]
        is_supported = supported is None or store_id in supported
        if not is_supported and entry["required"]:
            fail("UNKNOWN_REQUIRED_STORE", f"Backup contains an unknown required store: {store_id}")
        if not is_supported:
            skipped.append({
                "storeId": store_id,
                "reason": "unsupported-optional-store",
                "schemaVersion": entry["schemaVersion"],
            })
            continue
        data = _parse_json(payload, f"Store payload {store_id}", "INVALID_STORE_JSON")
        stores.append({
            "storeId": store_id,
            "schemaVersion": entry["schemaVersion"],
            "required": entry["required"],
            "path": entry["path"],
            "data": data,
        })

    readme = _decode_utf8(files["metadata/readme.txt"], "metadata/readme.txt") if "metadata/readme.txt" in files else None
    return {
        "manifest": manifest,
        "stores": stores,
        "skippedStores": skipped,
        "metadata": {"readme": readme} if readme is not None else {},
    }
