"""KirinBackup v1 manifest validator."""

from __future__ import annotations

import re
from collections.abc import Mapping
from datetime import datetime

from .errors import fail
from .path_policy import expected_store_path, validate_archive_path

FORMAT_ID = "kirinbots.kirinbackup"
FORMAT_VERSION = 1
_STORE_ID = re.compile(r"^[a-z][a-z0-9_]{0,63}$")
_SHA256 = re.compile(r"^[a-f0-9]{64}$")
_TIMESTAMP = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,3})?Z$")


def _only_keys(value: Mapping[str, object], allowed: set[str], label: str) -> None:
    for key in value:
        if key not in allowed:
            fail("INVALID_MANIFEST", f"{label} contains an unsupported field: {key}")


def _is_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def validate_manifest(manifest: object) -> dict[str, object]:
    if not isinstance(manifest, dict):
        fail("INVALID_MANIFEST", "Manifest must be a JSON object.")
    _only_keys(manifest, {
        "format", "formatVersion", "minimumReaderVersion", "createdAtUtc",
        "app", "sourcePlatform", "scope", "compression", "encryption", "entries",
    }, "Manifest")

    format_version = manifest.get("formatVersion")
    if manifest.get("format") != FORMAT_ID or not _is_int(format_version) or format_version != FORMAT_VERSION:
        fail("UNSUPPORTED_FORMAT", "Backup format identifier or version is not supported.")
    minimum_reader = manifest.get("minimumReaderVersion")
    if not _is_int(minimum_reader) or not 1 <= minimum_reader <= FORMAT_VERSION:
        fail("UNSUPPORTED_READER", "Backup requires an unsupported reader version.")

    timestamp = manifest.get("createdAtUtc")
    if not isinstance(timestamp, str) or not _TIMESTAMP.fullmatch(timestamp):
        fail("INVALID_MANIFEST", "createdAtUtc must be a valid UTC RFC 3339 timestamp.")
    try:
        datetime.fromisoformat(timestamp[:-1] + "+00:00")
    except ValueError:
        fail("INVALID_MANIFEST", "createdAtUtc must be a valid UTC RFC 3339 timestamp.")

    app = manifest.get("app")
    if not isinstance(app, dict):
        fail("INVALID_MANIFEST", "Manifest app must be an object.")
    _only_keys(app, {"name", "version"}, "Manifest app")
    if not isinstance(app.get("name"), str) or not app["name"].strip() or not isinstance(app.get("version"), str) or not app["version"].strip():
        fail("INVALID_MANIFEST", "Manifest app name and version are required.")
    source_platform = manifest.get("sourcePlatform")
    if not isinstance(source_platform, str) or source_platform not in {"android", "windows"}:
        fail("INVALID_MANIFEST", "sourcePlatform must be android or windows.")

    scope = manifest.get("scope")
    if not isinstance(scope, dict):
        fail("INVALID_SCOPE", "Manifest scope must be an object.")
    _only_keys(scope, {"type", "guildId"}, "Manifest scope")
    scope_type = scope.get("type")
    if not isinstance(scope_type, str) or scope_type not in {"full", "server"}:
        fail("INVALID_SCOPE", "Manifest scope must be full or server.")
    if scope["type"] == "full" and scope.get("guildId") is not None:
        fail("INVALID_SCOPE", "Full backup guildId must be null.")
    if scope["type"] == "server" and (
        not isinstance(scope.get("guildId"), str)
        or not re.fullmatch(r"\d{17,20}", scope["guildId"])
    ):
        fail("INVALID_SCOPE", "Server backup guildId must be a Discord snowflake string.")

    encryption = manifest.get("encryption")
    if not isinstance(encryption, dict):
        fail("UNSUPPORTED_FEATURE", "Encryption metadata must be an object.")
    _only_keys(encryption, {"algorithm"}, "Encryption metadata")
    if manifest.get("compression") != "zip-deflate" or encryption.get("algorithm") != "none":
        fail("UNSUPPORTED_FEATURE", "KirinBackup v1 requires ZIP Deflate and no encryption.")

    entries = manifest.get("entries")
    if not isinstance(entries, list) or len(entries) > 4096:
        fail("INVALID_MANIFEST", "Manifest entries must be an array within the entry limit.")

    paths: set[str] = set()
    stores: set[str] = set()
    for entry in entries:
        if not isinstance(entry, dict):
            fail("INVALID_MANIFEST", "Each manifest entry must be an object.")
        _only_keys(entry, {"path", "storeId", "schemaVersion", "contentType", "size", "sha256", "required"}, "Manifest entry")

        store_id = entry.get("storeId")
        if not isinstance(store_id, str) or not _STORE_ID.fullmatch(store_id):
            fail("INVALID_MANIFEST", "Store ID is invalid.")
        if store_id in stores:
            fail("DUPLICATE_STORE", "Manifest contains a duplicate store ID.")
        stores.add(store_id)

        schema_version = entry.get("schemaVersion")
        if not _is_int(schema_version) or schema_version < 1:
            fail("INVALID_MANIFEST", "Store schemaVersion must be a positive integer.")
        size = entry.get("size")
        if not _is_int(size) or size < 0 or size > 9_007_199_254_740_991:
            fail("INVALID_MANIFEST", "Store size must be a non-negative safe integer.")
        digest = entry.get("sha256")
        if not isinstance(digest, str) or not _SHA256.fullmatch(digest):
            fail("INVALID_MANIFEST", "Store SHA-256 digest is invalid.")
        if entry.get("contentType") != "application/json" or not isinstance(entry.get("required"), bool):
            fail("INVALID_MANIFEST", "Store contentType or required flag is invalid.")

        expected = expected_store_path(scope, store_id)
        path = entry.get("path")
        if not isinstance(path, str) or validate_archive_path(path) != expected:
            fail("INVALID_MANIFEST", "Store path does not match its scope and logical store ID.")
        if path in paths:
            fail("DUPLICATE_PATH", "Manifest contains a duplicate payload path.")
        paths.add(path)
    return manifest
