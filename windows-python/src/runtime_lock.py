"""Python port of the Node-compatible PID-file single-instance lock."""
from __future__ import annotations

import errno
import os
from pathlib import Path
from collections.abc import Callable

LOCK_FILENAME = ".kirin-runtime.lock"
MAX_SAFE_PID = 2**53 - 1


def read_lock_pid(path: Path | str) -> int | None:
    try:
        pid = int(Path(path).read_text(encoding="utf-8").strip())
    except (OSError, UnicodeError, ValueError):
        return None
    return pid if 0 < pid <= MAX_SAFE_PID else None


def pid_is_running(pid: int) -> bool:
    if isinstance(pid, bool) or not isinstance(pid, int) or not 0 < pid <= 2**53 - 1:
        return False
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError as error:
        return error.errno == errno.EPERM


def is_runtime_active(data_dir: Path | str) -> bool:
    path = Path(data_dir).expanduser() / LOCK_FILENAME
    if not path.exists():
        return False
    pid = read_lock_pid(path)
    if pid is not None and pid_is_running(pid):
        return True
    try:
        path.unlink()
    except FileNotFoundError:
        pass
    except OSError:
        return True
    return False


def acquire_runtime_lock(data_dir: Path | str) -> Callable[[], None]:
    """Acquire a PID file and return an idempotent owner-only release callback."""
    directory = Path(data_dir).expanduser().resolve()
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / LOCK_FILENAME
    pid = os.getpid()
    for _attempt in range(2):
        try:
            descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            try:
                with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
                    handle.write(f"{pid}\n")
                    handle.flush()
                    os.fsync(handle.fileno())
            except Exception:
                try:
                    path.unlink()
                except OSError:
                    pass
                raise
            released = False
            def release() -> None:
                nonlocal released
                if released:
                    return
                released = True
                if read_lock_pid(path) == pid:
                    try:
                        path.unlink()
                    except OSError:
                        pass
            return release
        except FileExistsError as error:
            existing = read_lock_pid(path)
            if existing is not None and pid_is_running(existing):
                raise RuntimeError(f"Kirin Bots sudah berjalan menggunakan PID {existing}.") from error
            try:
                path.unlink()
            except FileNotFoundError:
                pass
            except OSError as unlink_error:
                raise RuntimeError("Tidak dapat membersihkan runtime lock yang lapuk.") from unlink_error
    raise RuntimeError("Tidak dapat memperoleh lock runtime Kirin Bots.")
