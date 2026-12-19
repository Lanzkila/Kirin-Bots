"""Typed errors shared by the KirinBackup archive core."""

from __future__ import annotations

from typing import Any


class BackupError(RuntimeError):
    """Archive error with a stable cross-runtime error code."""

    def __init__(self, code: str, message: str, details: Any = None) -> None:
        super().__init__(message)
        self.code = code
        if details is not None:
            self.details = details


def fail(code: str, message: str, details: Any = None) -> None:
    raise BackupError(code, message, details)
