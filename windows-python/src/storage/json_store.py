"""Atomic JSON storage with thread and cross-process write coordination."""
from __future__ import annotations

import copy
import errno
import json
import os
import tempfile
import threading
import time
from collections.abc import Callable
from contextlib import contextmanager
from pathlib import Path
from typing import Any, TypeVar

T = TypeVar("T")
_DEFAULT_MAX_BYTES = 32 * 1024 * 1024
_LOCKS_GUARD = threading.Lock()
_PATH_LOCKS: dict[str, threading.RLock] = {}


class StoreError(RuntimeError):
    """Base class for persistent-store errors."""


class StoreCorruptionError(StoreError):
    """The existing JSON file is unreadable or exceeds the safety limit."""


class StoreLockTimeoutError(StoreError):
    """A store lock could not be acquired within its configured timeout."""


def _thread_lock_for(path: Path) -> threading.RLock:
    key = str(path.resolve()).casefold() if os.name == "nt" else str(path.resolve())
    with _LOCKS_GUARD:
        return _PATH_LOCKS.setdefault(key, threading.RLock())


class JsonStore:
    """Durable JSON file with safe atomic read-modify-write operations.

    Corrupt data is never silently replaced by defaults, preventing the next
    write from accidentally destroying recoverable user data.
    """
    def __init__(
        self,
        path: Path | str,
        default_factory: Callable[[], T],
        *,
        validator: Callable[[Any], Any] | None = None,
        max_bytes: int = _DEFAULT_MAX_BYTES,
        lock_timeout: float = 10.0,
    ) -> None:
        if max_bytes <= 0 or lock_timeout <= 0:
            raise ValueError("max_bytes dan lock_timeout mesti lebih besar daripada sifar.")
        self.path = Path(path).expanduser().resolve()
        self.lock_path = self.path.with_name(self.path.name + ".lock")
        self._default_factory = default_factory
        self._validator = validator
        self._max_bytes = int(max_bytes)
        self._lock_timeout = float(lock_timeout)
        self._thread_lock = _thread_lock_for(self.path)

    def load(self) -> T:
        with self._locked():
            return copy.deepcopy(self._load_unlocked())

    def save(self, value: T) -> T:
        with self._locked():
            normalized = self._validate(value)
            self._write_unlocked(normalized)
            return copy.deepcopy(normalized)

    def update(self, mutator: Callable[[T], T | None]) -> T:
        """Mutate under one lock, then validate and atomically replace the file."""
        if not callable(mutator):
            raise TypeError("mutator mesti boleh dipanggil.")
        with self._locked():
            current = self._load_unlocked()
            replacement = mutator(current)
            updated = current if replacement is None else replacement
            normalized = self._validate(updated)
            self._write_unlocked(normalized)
            return copy.deepcopy(normalized)

    def _validate(self, value: Any) -> Any:
        try:
            normalized = self._validator(value) if self._validator else value
            if normalized is None:
                normalized = value
            encoded = json.dumps(normalized, ensure_ascii=False, indent=2, allow_nan=False).encode("utf-8") + b"\n"
        except (TypeError, ValueError, OverflowError) as error:
            raise StoreError(f"Data JSON tidak sah untuk {self.path.name}.") from error
        if len(encoded) > self._max_bytes:
            raise StoreError(f"Data {self.path.name} melebihi had {self._max_bytes} bait.")
        return normalized

    def _load_unlocked(self) -> T:
        try:
            size = self.path.stat().st_size
        except FileNotFoundError:
            return self._validate(self._default_factory())
        except OSError as error:
            raise StoreError(f"Tidak dapat memeriksa {self.path.name}.") from error
        if size > self._max_bytes:
            raise StoreCorruptionError(f"Fail {self.path.name} melebihi had saiz yang dibenarkan.")
        try:
            value = json.loads(self.path.read_text(encoding="utf-8"))
            return self._validate(value)
        except (OSError, UnicodeError, json.JSONDecodeError, StoreError) as error:
            raise StoreCorruptionError(f"Fail JSON {self.path.name} rosak atau tidak sah.") from error

    def _write_unlocked(self, value: Any) -> None:
        encoded = json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False).encode("utf-8") + b"\n"
        self.path.parent.mkdir(parents=True, exist_ok=True)
        descriptor = -1
        temporary_path: str | None = None
        try:
            descriptor, temporary_path = tempfile.mkstemp(prefix=f".{self.path.name}.", suffix=".tmp", dir=self.path.parent)
            if os.name != "nt":
                os.fchmod(descriptor, 0o600)
            with os.fdopen(descriptor, "wb") as handle:
                descriptor = -1
                handle.write(encoded)
                handle.flush()
                os.fsync(handle.fileno())
            replace_attempts = 8 if os.name == "nt" else 1
            for attempt in range(replace_attempts):
                try:
                    os.replace(temporary_path, self.path)
                    break
                except PermissionError:
                    # Windows security scanners can briefly hold the destination open.
                    # Keep retries bounded; never fall back to a non-atomic overwrite.
                    if os.name != "nt" or attempt + 1 >= replace_attempts:
                        raise
                    time.sleep(min(0.025 * (2 ** attempt), 0.2))
            temporary_path = None
            self._fsync_parent()
        except OSError as error:
            raise StoreError(f"Gagal menyimpan {self.path.name} secara atomik.") from error
        finally:
            if descriptor >= 0:
                os.close(descriptor)
            if temporary_path:
                try:
                    os.unlink(temporary_path)
                except OSError:
                    pass

    def _fsync_parent(self) -> None:
        if os.name == "nt":
            return
        descriptor = -1
        try:
            descriptor = os.open(self.path.parent, os.O_RDONLY)
            os.fsync(descriptor)
        except OSError:
            return
        finally:
            if descriptor >= 0:
                os.close(descriptor)

    @contextmanager
    def _locked(self):
        if not self._thread_lock.acquire(timeout=self._lock_timeout):
            raise StoreLockTimeoutError(f"Masa menunggu lock {self.path.name} tamat.")
        handle = None
        os_locked = False
        deadline = time.monotonic() + self._lock_timeout
        try:
            self.lock_path.parent.mkdir(parents=True, exist_ok=True)
            handle = self.lock_path.open("a+b")
            if os.name == "nt":
                handle.seek(0, os.SEEK_END)
                if handle.tell() == 0:
                    handle.write(b"\0")
                    handle.flush()
            while not os_locked:
                try:
                    handle.seek(0)
                    if os.name == "nt":
                        import msvcrt
                        msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                    else:
                        import fcntl
                        fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                    os_locked = True
                except OSError as error:
                    busy = error.errno in {errno.EACCES, errno.EAGAIN, errno.EDEADLK, errno.EBUSY}
                    if not busy:
                        raise StoreError(f"Gagal memperoleh lock {self.path.name}.") from error
                    if time.monotonic() >= deadline:
                        raise StoreLockTimeoutError(f"Masa menunggu lock {self.path.name} tamat.") from error
                    time.sleep(0.05)
            yield
        finally:
            if handle is not None:
                if os_locked:
                    try:
                        handle.seek(0)
                        if os.name == "nt":
                            import msvcrt
                            msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
                        else:
                            import fcntl
                            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
                    except OSError:
                        pass
                handle.close()
            self._thread_lock.release()
