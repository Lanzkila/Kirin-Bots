"""Portable KirinBackup v1 archive and Windows data adapter."""

from .core import create_kirin_backup, read_kirin_backup
from .errors import BackupError
from .manifest import FORMAT_ID, FORMAT_VERSION, validate_manifest
from .path_policy import expected_store_path, validate_archive_path
from .registry import StoreRegistry, create_store_registry, validate_stores_against_registry
from .windows_adapter import (
    STORE_IDS,
    build_backup,
    collect_stores,
    collect_stores_from_snapshots,
    create_backup,
    import_legacy_windows_backup,
    inspect_backup,
    restore_backup,
    write_backup,
    write_imported_backup,
)

__all__ = [
    "BackupError",
    "FORMAT_ID",
    "FORMAT_VERSION",
    "STORE_IDS",
    "StoreRegistry",
    "build_backup",
    "collect_stores",
    "collect_stores_from_snapshots",
    "create_backup",
    "create_kirin_backup",
    "create_store_registry",
    "expected_store_path",
    "import_legacy_windows_backup",
    "inspect_backup",
    "read_kirin_backup",
    "restore_backup",
    "validate_archive_path",
    "validate_manifest",
    "validate_stores_against_registry",
    "write_backup",
    "write_imported_backup",
]
