"""Adapter-neutral asyncio Presence manager; Discord Gateway is a later adapter."""
from __future__ import annotations

import asyncio
import inspect
import logging
from collections.abc import Callable, Mapping
from copy import deepcopy
from pathlib import Path
from typing import Any, Awaitable

from core.presence_policy import (
    DEFAULT_INTERVAL_SECONDS, default_config, effective_activity, make_chat_activity,
    normalize_activity, normalize_config, normalize_interval,
)
from storage import JsonStore

ActivityCallback = Callable[[dict[str, str]], Awaitable[None] | None]
MusicSnapshotProvider = Callable[[], Mapping[str, Any] | None]


class PresenceManager:
    """Manage priority, expiry, rotation, persistence and serialized callbacks."""
    def __init__(self, config_path: Path | str, *, logger: logging.Logger | None = None) -> None:
        self._store = JsonStore(config_path, default_config, validator=normalize_config, max_bytes=64 * 1024)
        self._logger = logger or logging.getLogger(__name__)
        self._config = default_config()
        self._callback: ActivityCallback | None = None
        self._music_snapshot: MusicSnapshotProvider = lambda: {"state": "idle"}
        self._rotation_index = 0
        self._chat_activity: dict[str, Any] | None = None
        self._rotation_task: asyncio.Task[None] | None = None
        self._chat_task: asyncio.Task[None] | None = None
        self._running = False
        self._last_applied: tuple[str, str] | None = None
        self._apply_lock = asyncio.Lock()

    @property
    def config(self) -> dict[str, Any]:
        return deepcopy(self._config)

    @property
    def running(self) -> bool:
        return self._running

    async def start(self, apply_activity: ActivityCallback, music_snapshot_provider: MusicSnapshotProvider | None = None) -> None:
        if not callable(apply_activity):
            raise TypeError("apply_activity mesti boleh dipanggil.")
        await self.stop()
        self._config = await asyncio.to_thread(self._store.load)
        self._callback = apply_activity
        self._music_snapshot = music_snapshot_provider or (lambda: {"state": "idle"})
        self._rotation_index = 0
        self._chat_activity = None
        self._last_applied = None
        self._running = True
        try:
            await self._sync_rotation_task()
            await self.refresh(force=True)
        except BaseException:
            await self.stop()
            raise

    async def stop(self) -> None:
        self._running = False
        tasks = [task for task in (self._rotation_task, self._chat_task) if task]
        self._rotation_task = self._chat_task = None
        self._chat_activity = None
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        async with self._apply_lock:
            self._callback = None
            self._last_applied = None

    def current_activity(self) -> dict[str, str]:
        return effective_activity(self._config, self._safe_music_snapshot(), self._chat_activity, self._rotation_index)

    async def refresh(self, *, force: bool = False) -> bool:
        async with self._apply_lock:
            if not self._running or self._callback is None:
                return False
            activity = self.current_activity()
            key = (activity["type"], activity["text"])
            if not force and key == self._last_applied:
                return False
            result = self._callback(activity)
            if inspect.isawaitable(result):
                await result
            self._last_applied = key
            return True

    async def notify_chat_activity(self, kind: str, value: object = "", duration_ms: object = None) -> bool:
        if not self._running or self._config["mode"] != "auto":
            return False
        activity = make_chat_activity(kind, value, duration_ms)
        if activity is None:
            return False
        previous = self._chat_task
        self._chat_task = None
        if previous:
            previous.cancel()
            await asyncio.gather(previous, return_exceptions=True)
        self._chat_activity = activity
        self._chat_task = asyncio.create_task(self._expire_chat_activity(activity), name="kirin-presence-chat-expiry")
        await self.refresh()
        return True

    async def reset(self) -> None:
        """Restore the original global Presence defaults and apply them immediately."""
        previous = deepcopy(self._config)
        self._config = default_config()
        try:
            await self._persist()
        except Exception:
            self._config = previous
            raise
        self._rotation_index = 0
        self._chat_activity = None
        await self._cancel_chat_task()
        await self._sync_rotation_task(restart=True)
        await self.refresh(force=True)

    async def set_manual(self, activity_type: object, text: object) -> None:
        previous = deepcopy(self._config)
        self._config["manual"] = normalize_activity(activity_type, text)
        self._config["mode"] = "manual"
        try:
            await self._persist()
        except Exception:
            self._config = previous
            raise
        self._chat_activity = None
        await self._cancel_chat_task()
        await self._sync_rotation_task()
        await self.refresh(force=True)

    async def set_mode(self, mode: str) -> None:
        value = str(mode).strip().lower()
        if value not in {"manual", "auto"}:
            raise ValueError("Mode Presence mesti manual atau auto.")
        if value == self._config["mode"]:
            return
        previous = self._config["mode"]
        self._config["mode"] = value
        try:
            await self._persist()
        except Exception:
            self._config["mode"] = previous
            raise
        if value == "manual":
            self._chat_activity = None
            await self._cancel_chat_task()
        await self._sync_rotation_task()
        await self.refresh(force=True)

    async def set_auto(self, enabled: object, interval_seconds: object = None) -> int:
        """Persist Auto mode and its optional interval as one rollback-safe update."""
        if not isinstance(enabled, bool):
            raise ValueError("Keadaan Auto mesti ON atau OFF.")

        previous = deepcopy(self._config)
        current_interval = self._config["auto"]["intervalSeconds"]
        resolved_interval = normalize_interval(interval_seconds, current_interval)
        self._config["auto"]["intervalSeconds"] = resolved_interval
        self._config["mode"] = "auto" if enabled else "manual"
        try:
            await self._persist()
        except Exception:
            self._config = previous
            raise

        if not enabled:
            self._chat_activity = None
            await self._cancel_chat_task()
        await self._sync_rotation_task(restart=True)
        await self.refresh(force=True)
        return resolved_interval

    async def set_interval(self, seconds: object) -> int:
        value = normalize_interval(seconds, DEFAULT_INTERVAL_SECONDS)
        previous = self._config["auto"]["intervalSeconds"]
        self._config["auto"]["intervalSeconds"] = value
        try:
            await self._persist()
        except Exception:
            self._config["auto"]["intervalSeconds"] = previous
            raise
        await self._sync_rotation_task(restart=True)
        return value

    async def _persist(self) -> None:
        self._config = normalize_config(self._config)
        await asyncio.to_thread(self._store.save, self._config)

    async def _sync_rotation_task(self, *, restart: bool = False) -> None:
        if self._rotation_task and (restart or self._config["mode"] != "auto"):
            previous = self._rotation_task
            self._rotation_task = None
            previous.cancel()
            await asyncio.gather(previous, return_exceptions=True)
        if self._running and self._config["mode"] == "auto" and self._rotation_task is None:
            self._rotation_task = asyncio.create_task(self._rotation_loop(), name="kirin-presence-auto-rotation")

    async def _rotation_loop(self) -> None:
        try:
            while self._running and self._config["mode"] == "auto":
                await asyncio.sleep(self._config["auto"]["intervalSeconds"])
                if not self._running or self._config["mode"] != "auto":
                    break
                music = self._safe_music_snapshot()
                if str(music.get("state", "idle")).lower() == "idle" and self._chat_activity is None:
                    self._rotation_index = (self._rotation_index + 1) % 3
                try:
                    await self.refresh()
                except Exception:
                    self._logger.exception("[Presence] Auto rotation gagal.")
        except asyncio.CancelledError:
            raise
        finally:
            if self._rotation_task is asyncio.current_task():
                self._rotation_task = None

    def _safe_music_snapshot(self) -> Mapping[str, Any]:
        try:
            value = self._music_snapshot()
            if inspect.isawaitable(value):
                close = getattr(value, "close", None)
                if callable(close):
                    close()
                raise TypeError("Music snapshot provider mesti synchronous.")
            return value if isinstance(value, Mapping) else {"state": "idle"}
        except Exception as error:
            self._logger.warning("[Presence] Gagal membaca Music snapshot: %s", error)
            return {"state": "idle"}

    async def _expire_chat_activity(self, activity: dict[str, Any]) -> None:
        try:
            await asyncio.sleep(activity["duration_ms"] / 1000)
            if self._chat_activity is activity:
                self._chat_activity = None
                await self.refresh()
        except asyncio.CancelledError:
            raise
        except Exception:
            self._logger.exception("[Presence] Chat activity tamat dengan ralat.")
        finally:
            if self._chat_task is asyncio.current_task():
                self._chat_task = None

    async def _cancel_chat_task(self) -> None:
        task = self._chat_task
        self._chat_task = None
        if task:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
