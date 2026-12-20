"""Python port of the Node-compatible PID-file single-instance lock."""
from __future__ import annotations

import errno
import os
import threading
import time
from pathlib import Path
from collections.abc import Callable

LOCK_FILENAME = ".kirin-runtime.lock"
MAX_SAFE_PID = 2**53 - 1
_PENDING_PID_WRITE_SECONDS = 1.0
_PENDING_PID_POLL_SECONDS = 0.005

# Node's runtime is single-threaded. Python can call startup/backup lock checks
# from worker threads, so serialize the lock lifecycle inside this process.
_RUNTIME_LOCK_GUARD = threading.RLock()


def read_lock_pid(path: Path | str) -> int | None:
    try:
        pid = int(Path(path).read_text(encoding="utf-8").strip())
    except (OSError, UnicodeError, ValueError):
        return None
    return pid if 0 < pid <= MAX_SAFE_PID else None


def _read_lock_pid_when_ready(path: Path) -> int | None:
    """Wait briefly when a Node/Python process has opened, but not written, its PID."""
    deadline = time.monotonic() + _PENDING_PID_WRITE_SECONDS
    while True:
        pid = read_lock_pid(path)
        if pid is not None:
            return pid
        try:
            stat = path.stat()
        except FileNotFoundError:
            return None
        except OSError:
            return None
        # Non-empty malformed data is stale. Only a newly-created empty file
        # receives a grace period for the open('wx') + write sequence.
        if stat.st_size > 0 or time.monotonic() >= deadline:
            return None
        time.sleep(_PENDING_PID_POLL_SECONDS)


def pid_is_running(pid: int) -> bool:
    if isinstance(pid, bool) or not isinstance(pid, int) or not 0 < pid <= MAX_SAFE_PID:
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


def _is_runtime_active_unlocked(data_dir: Path | str) -> bool:
    path = Path(data_dir).expanduser() / LOCK_FILENAME
    if not path.exists():
        return False
    pid = _read_lock_pid_when_ready(path)
    if pid is not None and pid_is_running(pid):
        return True
    try:
        path.unlink()
    except FileNotFoundError:
        pass
    except OSError:
        return True
    return False


def is_runtime_active(data_dir: Path | str) -> bool:
    with _RUNTIME_LOCK_GUARD:
        return _is_runtime_active_unlocked(data_dir)


def _acquire_runtime_lock_unlocked(data_dir: Path | str) -> Callable[[], None]:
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
                with _RUNTIME_LOCK_GUARD:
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
            existing = _read_lock_pid_when_ready(path)
            if existing is not None and pid_is_running(existing):
                raise RuntimeError(
                    f"Kirin Bots sudah berjalan menggunakan PID {existing}."
                ) from error
            try:
                path.unlink()
            except FileNotFoundError:
                pass
            except OSError as unlink_error:
                raise RuntimeError(
                    "Tidak dapat membersihkan runtime lock yang lapuk."
                ) from unlink_error

    raise RuntimeError("Tidak dapat memperoleh lock runtime Kirin Bots.")


def acquire_runtime_lock(data_dir: Path | str) -> Callable[[], None]:
    """Acquire a PID file and return an idempotent owner-only release callback."""
    with _RUNTIME_LOCK_GUARD:
        return _acquire_runtime_lock_unlocked(data_dir)
