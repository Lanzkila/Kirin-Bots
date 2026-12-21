"""Command-line interface for creating, inspecting and restoring KirinBackup files."""
from __future__ import annotations

import argparse
import importlib.metadata
import json
import os
import sys
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any, TextIO

from .windows_adapter import (
    import_legacy_windows_backup,
    inspect_backup,
    restore_backup,
    write_backup,
    write_imported_backup,
)

MAX_INPUT_BYTES = 64 * 1024 * 1024
APP_VERSION_FALLBACK = "0.1.0"


def _app_version() -> str:
    try:
        return importlib.metadata.version("kirin-bots-windows-python")
    except importlib.metadata.PackageNotFoundError:
        return APP_VERSION_FALLBACK


def _data_directory(override: Path | str | None = None) -> Path:
    if override is not None:
        return Path(override).expanduser().resolve()
    configured = os.environ.get("KIRIN_DATA_DIR", "").strip()
    if configured:
        return Path(configured).expanduser().resolve()
    # src/backup/cli.py -> windows-python/
    project_root = Path(__file__).resolve().parents[2]
    return (project_root / "data").resolve()


def _input_file(value: str, extension: str) -> Path:
    candidate = Path(value).expanduser()
    try:
        status = candidate.lstat()
    except OSError as error:
        raise ValueError(f"Fail input tidak dapat dibaca: {candidate}") from error
    if candidate.is_symlink() or not candidate.is_file():
        raise ValueError("Fail input mesti fail biasa; pautan simbolik tidak dibenarkan.")
    if candidate.suffix.lower() != extension:
        raise ValueError(f"Fail input mesti menggunakan sambungan {extension}.")
    if status.st_size <= 0:
        raise ValueError("Fail input kosong.")
    if status.st_size > MAX_INPUT_BYTES:
        raise ValueError("Fail input melebihi had 64 MiB.")
    return candidate.resolve(strict=True)


def _destination(value: str, extension: str) -> Path:
    candidate = Path(value).expanduser()
    if candidate.suffix.lower() != extension:
        raise ValueError(f"Fail destinasi mesti menggunakan sambungan {extension}.")
    return candidate.resolve(strict=False)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="kirin-backup",
        description="Cipta, periksa, pulihkan atau import arkib KirinBackup universal.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "Contoh:\n"
            "  kirin-backup create C:\\Backups\\kirin.kbu\n"
            "  kirin-backup inspect C:\\Backups\\kirin.kbu\n"
            "  kirin-backup restore C:\\Backups\\kirin.kbu --yes\n"
            "  kirin-backup import C:\\Backups\\legacy.zip C:\\Backups\\converted.kbu\n"
        ),
    )
    commands = parser.add_subparsers(dest="action", required=True)

    create = commands.add_parser("create", help="Cipta backup universal .kbu")
    create.add_argument("destination", help="Lokasi .kbu; mesti di luar folder data bot")

    inspect = commands.add_parser("inspect", help="Sahkan dan papar ringkasan .kbu")
    inspect.add_argument("backup", help="Fail backup .kbu")

    restore = commands.add_parser("restore", help="Pulihkan .kbu dengan snapshot keselamatan")
    restore.add_argument("backup", help="Fail backup .kbu")
    restore.add_argument(
        "--yes",
        action="store_true",
        required=True,
        help="Pengesahan eksplisit sebelum fail stor ditulis",
    )

    legacy = commands.add_parser("import", help="Tukar ZIP full-backup Node.js lama kepada .kbu")
    legacy.add_argument("legacy_zip", help="Backup Windows legacy .zip")
    legacy.add_argument("destination", help="Lokasi .kbu baharu; fail sedia ada tidak ditindih")
    return parser


def _write_json(stream: TextIO, value: Any) -> None:
    stream.write(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n")


def main(
    argv: Sequence[str] | None = None,
    *,
    data_dir: Path | str | None = None,
    app_version: str | None = None,
    stdout: TextIO | None = None,
    stderr: TextIO | None = None,
    runtime_active_checker: Callable[[Path], bool] | None = None,
) -> int:
    """Run the backup CLI. Optional dependencies make the workflow unit-testable."""
    output = stdout or sys.stdout
    errors = stderr or sys.stderr
    try:
        args = _parser().parse_args(list(argv) if argv is not None else None)
    except SystemExit as exit_error:
        return int(exit_error.code or 0)

    root = _data_directory(data_dir)
    version = app_version or _app_version()
    options: dict[str, Any] = {}
    if runtime_active_checker is not None:
        options["runtime_active_checker"] = runtime_active_checker

    try:
        if args.action == "create":
            destination = _destination(args.destination, ".kbu")
            result = write_backup(
                destination,
                root,
                app_version=version,
                **options,
            )
            _write_json(output, result)
            return 0

        if args.action == "inspect":
            source = _input_file(args.backup, ".kbu")
            result = inspect_backup(source.read_bytes())
            result["path"] = str(source)
            _write_json(output, result)
            return 0

        if args.action == "restore":
            source = _input_file(args.backup, ".kbu")
            result = restore_backup(source.read_bytes(), root, **options)
            result["backup"] = str(source)
            _write_json(output, result)
            return 0

        if args.action == "import":
            source = _input_file(args.legacy_zip, ".zip")
            destination = _destination(args.destination, ".kbu")
            legacy = import_legacy_windows_backup(source.read_bytes(), app_version=version)
            written = write_imported_backup(
                destination,
                legacy["buffer"],
                root,
                **options,
            )
            result = {
                **written,
                "source": str(source),
                "importedJsonFiles": legacy["importedJsonFiles"],
                "ignoredFiles": legacy["ignoredFiles"],
                "stores": legacy["stores"],
                "instruction": "Inspect fail .kbu sebelum jalankan restore secara berasingan.",
            }
            _write_json(output, result)
            return 0

        raise ValueError(f"Arahan tidak dikenali: {args.action}")
    except Exception as error:
        _write_json(errors, {"error": str(error) or type(error).__name__})
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
