"""Portable KirinBackup v1 archive implementation."""

from .core import create_kirin_backup, read_kirin_backup
from .errors import BackupError
from .manifest import FORMAT_ID, FORMAT_VERSION, validate_manifest
from .path_policy import expected_store_path, validate_archive_path
from .registry import StoreRegistry, create_store_registry, validate_stores_against_registry

__all__ = [
    "BackupError",
    "FORMAT_ID",
    "FORMAT_VERSION",
    "StoreRegistry",
    "create_kirin_backup",
    "create_store_registry",
    "expected_store_path",
    "read_kirin_backup",
    "validate_archive_path",
    "validate_manifest",
    "validate_stores_against_registry",
]
