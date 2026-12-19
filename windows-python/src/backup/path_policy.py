"""Strict archive path policy shared by all platform adapters."""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Mapping

from .errors import fail

_CONTROL = re.compile(r"[\x00-\x1f\x7f]")
_DRIVE = re.compile(r"^[a-zA-Z]:")


def validate_archive_path(value: object) -> str:
    if not isinstance(value, str) or not value or len(value) > 512:
        fail("INVALID_PATH", "Archive path must be a non-empty string of at most 512 characters.")
    if value != unicodedata.normalize("NFC", value):
        fail("INVALID_PATH", "Archive path must use NFC Unicode normalization.")
    if _CONTROL.search(value) or "\\" in value:
        fail("INVALID_PATH", "Archive path contains a control character or backslash.")
    if value.startswith("/") or _DRIVE.match(value):
        fail("INVALID_PATH", "Absolute and drive-letter paths are forbidden.")

    parts = value.split("/")
    if any(not part or part in {".", ".."} for part in parts):
        fail("INVALID_PATH", "Archive path contains an empty, current-directory or parent-directory segment.")
    if parts[0] not in {"data", "metadata"} and value not in {"manifest.json", "checksums.sha256"}:
        fail("INVALID_PATH", "Archive path is outside the declared KirinBackup roots.")
    if value in {"manifest.json", "checksums.sha256"}:
        return value
    if parts[0] == "metadata" and value != "metadata/readme.txt":
        fail("INVALID_PATH", "Only metadata/readme.txt is currently allowed in metadata/.")
    if parts[0] == "data" and not (
        value.startswith("data/stores/") or value.startswith("data/guilds/")
    ):
        fail("INVALID_PATH", "Data entries must be under data/stores/ or data/guilds/.")
    return value


def expected_store_path(scope: Mapping[str, object] | object, store_id: str) -> str:
    if not isinstance(scope, Mapping):
        fail("INVALID_SCOPE", "Backup scope must be full or server.")
    scope_type = scope.get("type")
    if not isinstance(scope_type, str) or scope_type not in {"full", "server"}:
        fail("INVALID_SCOPE", "Backup scope must be full or server.")
    if scope_type == "full":
        if scope.get("guildId") is not None:
            fail("INVALID_SCOPE", "Full backups must have a null guildId.")
        return f"data/stores/{store_id}.json"

    guild_id = scope.get("guildId")
    if not isinstance(guild_id, str) or not re.fullmatch(r"\d{17,20}", guild_id):
        fail("INVALID_SCOPE", "Server backups require a Discord snowflake guildId.")
    return f"data/guilds/{guild_id}/{store_id}.json"
