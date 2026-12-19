"""Bounded ZIP writer/reader for the KirinBackup v1 contract."""

from __future__ import annotations

import io
import stat
import zipfile
from collections.abc import Mapping
from typing import Any

from .errors import BackupError, fail
from .path_policy import validate_archive_path


_DEFAULT_LIMITS = {
    "maxArchiveBytes": 64 * 1024 * 1024,
    "maxEntries": 4100,
    "maxEntryBytes": 16 * 1024 * 1024,
    "maxTotalBytes": 64 * 1024 * 1024,
    "maxCompressionRatio": 10_000,
}


def _legacy_path(value: str) -> str:
    if value in {"BACKUP-MANIFEST.json", "README.txt"}:
        return value
    if not value.startswith("data/"):
        fail("INVALID_PATH", "Legacy archive contains a path outside its data root.")
    relative = value[5:]
    if not relative or relative.startswith("/") or "\\" in relative:
        fail("INVALID_PATH", "Legacy data path is invalid.")
    parts = relative.split("/")
    if any(not part or part in {".", ".."} or any(ord(ch) < 32 or ord(ch) == 127 for ch in part) for part in parts):
        fail("INVALID_PATH", "Legacy data path contains an unsafe segment.")
    return value


def read_zip(
    value: bytes | bytearray | memoryview,
    limits: Mapping[str, Any] | None = None,
    *,
    allow_legacy_data_paths: bool = False,
) -> dict[str, bytes]:
    if not isinstance(value, (bytes, bytearray, memoryview)):
        fail("INVALID_ZIP", "Archive input must be bytes.")
    raw = bytes(value)
    selected = {**_DEFAULT_LIMITS, **dict(limits or {})}
    if len(raw) > int(selected["maxArchiveBytes"]):
        fail("ZIP_LIMIT", "Archive exceeds the configured compressed-size limit.")
    if len(raw) < 22:
        fail("INVALID_ZIP", "Archive is too short to be a ZIP file.")

    files: dict[str, bytes] = {}
    total = 0
    try:
        with zipfile.ZipFile(io.BytesIO(raw), mode="r") as archive:
            entries = archive.infolist()
            if len(entries) > int(selected["maxEntries"]):
                fail("ZIP_LIMIT", "ZIP directory exceeds configured bounds.")

            for info in entries:
                name = info.filename
                if not isinstance(name, str) or not name or "\x00" in name:
                    fail("INVALID_ZIP", "ZIP entry name is invalid.")
                if allow_legacy_data_paths:
                    _legacy_path(name)
                else:
                    validate_archive_path(name)
                if name.endswith("/") or info.is_dir():
                    fail("INVALID_ZIP", "Directory entries are not allowed.")
                if name in files:
                    fail("DUPLICATE_PATH", "ZIP archive contains duplicate entry names.")
                if info.flag_bits & 0x0001 or info.flag_bits & 0x0040:
                    fail("UNSUPPORTED_FEATURE", "Encrypted ZIP entries are not supported.")
                if info.compress_type not in {zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED}:
                    fail("UNSUPPORTED_FEATURE", "Only ZIP STORE and DEFLATE methods are supported.")

                unix_mode = (info.external_attr >> 16) & 0xFFFF
                if info.create_system == 3 and stat.S_ISLNK(unix_mode):
                    fail("INVALID_ZIP", "Symbolic links are not allowed in backup archives.")

                compressed_size = int(info.compress_size)
                uncompressed_size = int(info.file_size)
                max_entry = int(selected["maxEntryBytes"])
                if compressed_size < 0 or uncompressed_size < 0 or compressed_size > max_entry or uncompressed_size > max_entry:
                    fail("ZIP_LIMIT", "ZIP entry exceeds its configured size limit.")
                ratio_limit = float(selected["maxCompressionRatio"])
                if (compressed_size == 0 and uncompressed_size > 0) or (
                    compressed_size > 0 and uncompressed_size / compressed_size > ratio_limit
                ):
                    fail("ZIP_LIMIT", "ZIP entry exceeds the compression-ratio limit.")
                total += uncompressed_size
                if total > int(selected["maxTotalBytes"]):
                    fail("ZIP_LIMIT", "Archive exceeds the total expanded-size limit.")

                try:
                    with archive.open(info, "r") as stream:
                        payload = stream.read(max_entry + 1)
                        if len(payload) > max_entry:
                            fail("ZIP_LIMIT", "ZIP entry expands beyond its configured size limit.")
                        if stream.read(1):
                            fail("ZIP_LIMIT", "ZIP entry expands beyond its configured size limit.")
                except BackupError:
                    raise
                except (OSError, RuntimeError, EOFError, zipfile.BadZipFile, NotImplementedError) as error:
                    fail("INVALID_ZIP", "ZIP entry could not be decompressed.", {"cause": str(error)})
                if len(payload) != uncompressed_size:
                    fail("INVALID_ZIP", "ZIP entry size or CRC32 does not match.")
                files[name] = payload
    except BackupError:
        raise
    except (OSError, ValueError, zipfile.BadZipFile, zipfile.LargeZipFile) as error:
        fail("INVALID_ZIP", "ZIP archive is malformed or unreadable.", {"cause": str(error)})
    return files


def write_zip(files: Mapping[str, bytes]) -> bytes:
    if not isinstance(files, Mapping) or len(files) > 4100:
        fail("ZIP_LIMIT", "Too many ZIP entries.")
    output = io.BytesIO()
    seen: set[str] = set()
    try:
        with zipfile.ZipFile(
            output,
            mode="w",
            compression=zipfile.ZIP_DEFLATED,
            compresslevel=6,
            allowZip64=True,
        ) as archive:
            for name, payload in files.items():
                valid_name = validate_archive_path(name)
                if valid_name in seen:
                    fail("DUPLICATE_PATH", "ZIP writer received a duplicate path.")
                seen.add(valid_name)
                if not isinstance(payload, bytes):
                    fail("INVALID_ARGUMENT", "ZIP entry payload must be bytes.")
                info = zipfile.ZipInfo(valid_name, date_time=(1980, 1, 1, 0, 0, 0))
                info.compress_type = zipfile.ZIP_DEFLATED
                info.create_system = 0
                archive.writestr(info, payload, compress_type=zipfile.ZIP_DEFLATED, compresslevel=6)
    except BackupError:
        raise
    except (OSError, ValueError, zipfile.LargeZipFile) as error:
        fail("INVALID_ZIP", "ZIP archive could not be written.", {"cause": str(error)})
    return output.getvalue()
