"""Concurrency-safe music queue and session core for the Python runtime.

This module deliberately has no Discord or audio-process dependency. The
Pycord voice adapter owns connections and AudioSource lifetimes; this manager
owns queue ordering, persistent session snapshots and music statistics.
"""
from __future__ import annotations

import asyncio
import copy
import logging
import math
import secrets
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlsplit

from storage.music_store import MusicStore

MAX_QUEUE_TRACKS = 100
MAX_HISTORY_TRACKS = 30
MIN_VOLUME = 10
MAX_VOLUME = 150


def _now_ms() -> int:
    return time.time_ns() // 1_000_000


def _seconds(value: object, default: float = 0.0) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return default
    return max(0.0, number) if math.isfinite(number) else default


def _valid_http_url(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    url = value.strip()
    if not url or any(ord(character) < 32 for character in url):
        return None
    try:
        parsed = urlsplit(url)
        if parsed.scheme.lower() not in {"http", "https"} or not parsed.hostname:
            return None
        _ = parsed.port
    except ValueError:
        return None
    return url


def _copy_track(track: Mapping[str, Any] | None) -> dict[str, Any] | None:
    return copy.deepcopy(dict(track)) if isinstance(track, Mapping) else None


@dataclass(slots=True)
class _GuildQueue:
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    loaded: bool = False
    queue: list[dict[str, Any]] = field(default_factory=list)
    history: list[dict[str, Any]] = field(default_factory=list)
    current: dict[str, Any] | None = None
    voice_channel_id: str | None = None
    text_channel_id: str | None = None
    volume: int = 70
    loop: bool = False
    autoplay: bool = False
    paused: bool = False
    playback_state: str = "idle"
    position_seconds: float = 0.0
    started_monotonic: float | None = None
    request_count: int = 0


class MusicQueueManager:
    """Manage per-guild queues with atomic batch insertion and session recovery."""

    def __init__(
        self,
        store: MusicStore,
        *,
        max_queue_tracks: int = MAX_QUEUE_TRACKS,
        logger: logging.Logger | None = None,
    ) -> None:
        if isinstance(max_queue_tracks, bool) or not 1 <= int(max_queue_tracks) <= 500:
            raise ValueError("max_queue_tracks mesti antara 1 hingga 500.")
        self._store = store
        self._max_queue_tracks = int(max_queue_tracks)
        self._logger = logger or logging.getLogger(__name__)
        self._guilds: dict[str, _GuildQueue] = {}

    def _state(self, guild_id: object) -> tuple[str, _GuildQueue]:
        key = str(guild_id).strip()
        if not key:
            raise ValueError("Guild ID tidak boleh kosong.")
        state = self._guilds.get(key)
        if state is None:
            state = _GuildQueue()
            self._guilds[key] = state
        return key, state

    async def _store_call(self, function: Any, *args: Any) -> Any:
        """Finish disk work before propagating cancellation to avoid orphan writes."""
        task = asyncio.create_task(asyncio.to_thread(function, *args))
        try:
            return await asyncio.shield(task)
        except asyncio.CancelledError:
            try:
                await asyncio.shield(task)
            except Exception:
                self._logger.exception("[Music] Store operation failed during cancellation.")
            raise

    async def _ensure_loaded(self, guild_id: str, state: _GuildQueue) -> None:
        if state.loaded:
            return
        rows = await self._store_call(self._store.history, guild_id)
        state.history = [row for item in rows if (row := MusicStore.clean_track(item))][-MAX_HISTORY_TRACKS:]
        state.loaded = True

    @staticmethod
    def _normalise_track(
        track: object,
        requester_id: object,
        queue_number: int,
    ) -> dict[str, Any] | None:
        clean = MusicStore.clean_track(track)
        if not clean:
            return None
        url = _valid_http_url(clean.get("url"))
        if not url:
            return None

        requester = str(requester_id).strip() if requester_id is not None else ""
        if not requester:
            requester = str(clean.get("requester") or "").strip() or None

        clean["url"] = url
        clean["title"] = str(clean.get("title") or "Unknown").strip()[:512] or "Unknown"
        clean["author"] = str(clean.get("author") or "Tidak diketahui").strip()[:256] or "Tidak diketahui"
        clean["requester"] = requester
        clean["queueNumber"] = queue_number
        clean["requestId"] = secrets.token_hex(8)
        return clean

    def _position(self, state: _GuildQueue) -> float:
        position = state.position_seconds
        if (
            state.current is not None
            and state.playback_state == "playing"
            and not state.paused
            and state.started_monotonic is not None
        ):
            position += max(0.0, time.monotonic() - state.started_monotonic)
        return max(0.0, position)

    def _session_payload(self, state: _GuildQueue) -> dict[str, Any]:
        return {
            "version": 2,
            "voiceChannelId": state.voice_channel_id,
            "textChannelId": state.text_channel_id,
            "current": MusicStore.clean_track(state.current),
            "queue": [
                clean for item in state.queue
                if (clean := MusicStore.clean_track(item)) is not None
            ],
            "position": self._position(state),
            "paused": state.paused,
            "volume": state.volume,
            "loop": state.loop,
            "autoplay": state.autoplay,
            "savedAt": _now_ms(),
        }

    async def _persist_locked(self, guild_id: str, state: _GuildQueue) -> None:
        if state.voice_channel_id and (state.current is not None or state.queue):
            await self._store_call(
                self._store.save_session,
                guild_id,
                self._session_payload(state),
            )
        else:
            await self._store_call(self._store.clear_session, guild_id)

    def _start_next_locked(self, state: _GuildQueue) -> dict[str, Any] | None:
        if state.current is not None or not state.queue:
            return _copy_track(state.current)
        state.current = state.queue.pop(0)
        state.position_seconds = 0.0
        state.paused = False
        state.playback_state = "buffering"
        state.started_monotonic = None
        return _copy_track(state.current)

    async def set_voice_context(
        self,
        guild_id: object,
        voice_channel_id: object | None,
        *,
        text_channel_id: object = None,
    ) -> None:
        """Track the connected voice/text channels even while the queue is empty."""
        voice_id = str(voice_channel_id).strip() if voice_channel_id is not None else ""
        text_id = str(text_channel_id).strip() if text_channel_id is not None else None
        gid, state = self._state(guild_id)
        async with state.lock:
            await self._ensure_loaded(gid, state)
            state.voice_channel_id = voice_id or None
            if text_id:
                state.text_channel_id = text_id
            await self._persist_locked(gid, state)

    async def enqueue_tracks(
        self,
        guild_id: object,
        requester_id: object,
        tracks: Sequence[object],
        *,
        voice_channel_id: object,
        text_channel_id: object = None,
    ) -> list[dict[str, Any]]:
        """Validate and append a batch as one transaction; no partial playlist adds."""
        if isinstance(tracks, (str, bytes)) or not isinstance(tracks, Sequence):
            raise TypeError("tracks mesti berupa senarai lagu.")
        voice_id = str(voice_channel_id or "").strip()
        if not voice_id:
            raise ValueError("Masuk voice channel dahulu.")

        gid, state = self._state(guild_id)
        async with state.lock:
            await self._ensure_loaded(gid, state)
            prepared: list[dict[str, Any]] = []
            next_number = state.request_count
            for raw in tracks:
                item = self._normalise_track(raw, requester_id, next_number + 1)
                if item is not None:
                    next_number += 1
                    prepared.append(item)
            if not prepared:
                raise ValueError("Tiada lagu yang sah untuk dimasukkan ke queue.")
            if len(state.queue) + len(prepared) > self._max_queue_tracks:
                available = max(0, self._max_queue_tracks - len(state.queue))
                raise ValueError(
                    f"Queue penuh. Ruang tinggal {available} lagu; batch ini mengandungi {len(prepared)} lagu."
                )

            previous = (
                copy.deepcopy(state.queue),
                _copy_track(state.current),
                state.voice_channel_id,
                state.text_channel_id,
                state.request_count,
                state.position_seconds,
                state.paused,
                state.playback_state,
                state.started_monotonic,
            )
            state.queue.extend(prepared)
            state.request_count = next_number
            state.voice_channel_id = voice_id
            if text_channel_id is not None:
                state.text_channel_id = str(text_channel_id)
            self._start_next_locked(state)
            try:
                await self._persist_locked(gid, state)
            except BaseException:
                (
                    state.queue,
                    state.current,
                    state.voice_channel_id,
                    state.text_channel_id,
                    state.request_count,
                    state.position_seconds,
                    state.paused,
                    state.playback_state,
                    state.started_monotonic,
                ) = previous
                raise

            queued = copy.deepcopy(prepared)

        try:
            await self._store_call(self._store.record_requests, gid, requester_id, queued)
        except Exception:
            self._logger.exception("[Music] Request statistics could not be saved for guild %s.", gid)
        return queued

    async def enqueue_autoplay_track(
        self,
        guild_id: object,
        track: object,
        *,
        requester_id: object = None,
    ) -> dict[str, Any] | None:
        """Start one autoplay result only while the queue is still empty."""
        gid, state = self._state(guild_id)
        async with state.lock:
            await self._ensure_loaded(gid, state)
            if not state.autoplay or state.current is not None or state.queue:
                return None
            if not state.voice_channel_id:
                return None

            item = self._normalise_track(track, requester_id, state.request_count + 1)
            if item is None:
                return None

            previous = (
                copy.deepcopy(state.queue),
                _copy_track(state.current),
                state.request_count,
                state.position_seconds,
                state.paused,
                state.playback_state,
                state.started_monotonic,
            )
            state.queue.append(item)
            state.request_count += 1
            self._start_next_locked(state)
            try:
                await self._persist_locked(gid, state)
            except BaseException:
                (
                    state.queue,
                    state.current,
                    state.request_count,
                    state.position_seconds,
                    state.paused,
                    state.playback_state,
                    state.started_monotonic,
                ) = previous
                raise
            return copy.deepcopy(item)

    async def mark_playing(self, guild_id: object) -> bool:
        gid, state = self._state(guild_id)
        async with state.lock:
            if state.current is None:
                return False
            state.playback_state = "playing"
            state.paused = False
            state.started_monotonic = time.monotonic()
            await self._persist_locked(gid, state)
            return True

    async def mark_buffering(
        self, guild_id: object, *, position_seconds: object | None = None
    ) -> bool:
        gid, state = self._state(guild_id)
        async with state.lock:
            if state.current is None:
                return False
            state.position_seconds = (
                self._position(state)
                if position_seconds is None
                else _seconds(position_seconds)
            )
            state.started_monotonic = None
            state.paused = False
            state.playback_state = "buffering"
            await self._persist_locked(gid, state)
            return True

    async def mark_reconnecting(self, guild_id: object, enabled: bool) -> bool:
        gid, state = self._state(guild_id)
        async with state.lock:
            if state.current is None:
                return False
            if enabled:
                state.position_seconds = self._position(state)
                state.started_monotonic = None
                # Keep pause intent so recovery can resume the same user-visible state.
                state.playback_state = "reconnecting"
            else:
                state.playback_state = "buffering"
            await self._persist_locked(gid, state)
            return True

    async def pause(self, guild_id: object) -> bool:
        gid, state = self._state(guild_id)
        async with state.lock:
            if state.current is None or state.paused:
                return False
            state.position_seconds = self._position(state)
            state.started_monotonic = None
            state.paused = True
            state.playback_state = "paused"
            await self._persist_locked(gid, state)
            return True

    async def resume(self, guild_id: object) -> bool:
        gid, state = self._state(guild_id)
        async with state.lock:
            if state.current is None or not state.paused:
                return False
            state.paused = False
            state.playback_state = "playing"
            state.started_monotonic = time.monotonic()
            await self._persist_locked(gid, state)
            return True

    async def set_volume(self, guild_id: object, value: object) -> int:
        if isinstance(value, bool):
            raise ValueError("Volume mesti nombor antara 10 hingga 150.")
        try:
            number = float(value)
        except (TypeError, ValueError, OverflowError) as error:
            raise ValueError("Volume mesti nombor antara 10 hingga 150.") from error
        if not math.isfinite(number):
            raise ValueError("Volume mesti nombor yang sah.")
        gid, state = self._state(guild_id)
        async with state.lock:
            # Match JavaScript Math.round() used by the Node.js player.
            state.volume = max(MIN_VOLUME, min(MAX_VOLUME, math.floor(number + 0.5)))
            await self._persist_locked(gid, state)
            return state.volume

    async def set_loop(self, guild_id: object, enabled: bool) -> bool:
        if not isinstance(enabled, bool):
            raise TypeError("Keadaan loop mesti boolean.")
        gid, state = self._state(guild_id)
        async with state.lock:
            state.loop = enabled
            await self._persist_locked(gid, state)
            return state.loop

    async def set_autoplay(self, guild_id: object, enabled: bool) -> bool:
        if not isinstance(enabled, bool):
            raise TypeError("Keadaan autoplay mesti boolean.")
        gid, state = self._state(guild_id)
        async with state.lock:
            state.autoplay = enabled
            await self._persist_locked(gid, state)
            return state.autoplay

    async def shuffle(self, guild_id: object) -> int:
        import random

        gid, state = self._state(guild_id)
        async with state.lock:
            random.SystemRandom().shuffle(state.queue)
            await self._persist_locked(gid, state)
            return len(state.queue)

    async def remove_queued(self, guild_id: object, request_id: object) -> dict[str, Any] | None:
        wanted = str(request_id or "")
        if not wanted:
            return None
        gid, state = self._state(guild_id)
        async with state.lock:
            index = next(
                (i for i, item in enumerate(state.queue) if item.get("requestId") == wanted),
                None,
            )
            if index is None:
                return None
            removed = state.queue.pop(index)
            try:
                await self._persist_locked(gid, state)
            except BaseException:
                state.queue.insert(index, removed)
                raise
            return copy.deepcopy(removed)

    async def clear_queue(self, guild_id: object) -> int:
        gid, state = self._state(guild_id)
        async with state.lock:
            previous = state.queue
            state.queue = []
            try:
                await self._persist_locked(gid, state)
            except BaseException:
                state.queue = previous
                raise
            return len(previous)

    async def session_snapshot(self, guild_id: object) -> dict[str, Any] | None:
        """Capture the exact active session before a stop mutates the current queue."""
        gid, state = self._state(guild_id)
        async with state.lock:
            await self._ensure_loaded(gid, state)
            if not state.voice_channel_id or (state.current is None and not state.queue):
                return None
            return copy.deepcopy(self._session_payload(state))

    async def reset_after_stop(
        self,
        guild_id: object,
        *,
        preserve_session: Mapping[str, Any] | None = None,
    ) -> int:
        """Clear transient player state while preserving the pre-stop resume snapshot."""
        gid, state = self._state(guild_id)
        async with state.lock:
            if state.current is not None:
                raise RuntimeError("Track aktif mesti dihentikan sebelum reset selepas Stop.")
            if preserve_session is not None:
                if not isinstance(preserve_session, Mapping):
                    raise TypeError("preserve_session mesti berupa objek sesi.")
                await self._store_call(
                    self._store.save_last_session,
                    gid,
                    copy.deepcopy(dict(preserve_session)),
                )
            previous = (
                copy.deepcopy(state.queue),
                copy.deepcopy(state.history),
                state.loop,
                state.autoplay,
                state.request_count,
                state.position_seconds,
                state.paused,
                state.playback_state,
                state.started_monotonic,
            )
            removed = len(state.queue)
            state.queue = []
            state.history = []
            state.loop = False
            state.autoplay = False
            state.request_count = 0
            state.position_seconds = 0.0
            state.paused = False
            state.playback_state = "idle"
            state.started_monotonic = None
            try:
                await self._persist_locked(gid, state)
            except BaseException:
                (
                    state.queue,
                    state.history,
                    state.loop,
                    state.autoplay,
                    state.request_count,
                    state.position_seconds,
                    state.paused,
                    state.playback_state,
                    state.started_monotonic,
                ) = previous
                raise
            return removed

    async def finish_current(
        self,
        guild_id: object,
        *,
        elapsed_seconds: object = 0,
        skipped: bool = False,
    ) -> dict[str, Any] | None:
        """Finish the active item and atomically promote the next queued track."""
        gid, state = self._state(guild_id)
        completed: dict[str, Any] | None = None
        next_track: dict[str, Any] | None = None
        async with state.lock:
            if state.current is None:
                return None
            completed = copy.deepcopy(state.current)
            elapsed = _seconds(elapsed_seconds)
            looped = state.loop and not skipped
            if not skipped and not looped:
                state.history.append(MusicStore.clean_track(completed) or completed)
                del state.history[:-MAX_HISTORY_TRACKS]

            previous = (
                copy.deepcopy(state.queue),
                _copy_track(state.current),
                copy.deepcopy(state.history),
                state.position_seconds,
                state.paused,
                state.playback_state,
                state.started_monotonic,
            )
            if looped:
                state.queue.insert(0, completed)
            state.current = None
            state.position_seconds = 0.0
            state.paused = False
            state.playback_state = "idle"
            state.started_monotonic = None
            next_track = self._start_next_locked(state)

            try:
                if next_track is None:
                    last_session = self._session_payload(state)
                    last_session["current"] = MusicStore.clean_track(completed)
                    last_session["position"] = elapsed
                    last_session["paused"] = False
                    await self._store_call(self._store.save_last_session, gid, last_session)
                await self._persist_locked(gid, state)
            except BaseException:
                (
                    state.queue,
                    state.current,
                    state.history,
                    state.position_seconds,
                    state.paused,
                    state.playback_state,
                    state.started_monotonic,
                ) = previous
                raise

        if not skipped:
            try:
                if not looped:
                    await self._store_call(self._store.add_history, gid, completed)
                await self._store_call(
                    self._store.record_played,
                    gid,
                    completed.get("requester"),
                    completed,
                    elapsed,
                )
            except Exception:
                self._logger.exception("[Music] Completed-track statistics could not be saved for guild %s.", gid)
        return next_track

    async def rewind_history(self, guild_id: object) -> dict[str, Any] | None:
        """Promote the most recently completed track and preserve the active one in front."""
        gid, state = self._state(guild_id)
        async with state.lock:
            await self._ensure_loaded(gid, state)
            if not state.history:
                return None

            previous_track = MusicStore.clean_track(state.history[-1])
            if not previous_track or not previous_track.get("url"):
                return None
            if state.current is not None and len(state.queue) >= self._max_queue_tracks:
                return None

            previous = (
                copy.deepcopy(state.queue),
                _copy_track(state.current),
                state.position_seconds,
                state.paused,
                state.playback_state,
                state.started_monotonic,
            )
            if state.current is not None:
                state.queue.insert(0, copy.deepcopy(state.current))
            state.current = copy.deepcopy(previous_track)
            state.position_seconds = 0.0
            state.paused = False
            state.playback_state = "buffering"
            state.started_monotonic = None
            try:
                await self._persist_locked(gid, state)
            except BaseException:
                (
                    state.queue,
                    state.current,
                    state.position_seconds,
                    state.paused,
                    state.playback_state,
                    state.started_monotonic,
                ) = previous
                raise
            return copy.deepcopy(state.current)

    async def last_session(self, guild_id: object) -> dict[str, Any] | None:
        gid, state = self._state(guild_id)
        async with state.lock:
            await self._ensure_loaded(gid, state)
            saved = await self._store_call(self._store.get_last_session, gid)
            return copy.deepcopy(saved) if isinstance(saved, Mapping) else None

    async def restore_last_session(
        self,
        guild_id: object,
        *,
        text_channel_id: object = None,
    ) -> dict[str, Any]:
        """Restore the saved track order and playback metadata without connecting voice."""
        gid, state = self._state(guild_id)
        async with state.lock:
            await self._ensure_loaded(gid, state)
            saved = await self._store_call(self._store.get_last_session, gid)
            if not isinstance(saved, Mapping) or not str(saved.get("voiceChannelId") or "").strip():
                raise ValueError("Tiada sesi muzik lama untuk dipulihkan.")
            if state.current is not None or state.queue:
                raise RuntimeError("Sesi muzik sedang aktif. Hentikan sesi semasa dahulu.")

            saved_queue = saved.get("queue")
            raw_tracks = [saved.get("current"), *(saved_queue if isinstance(saved_queue, list) else [])]
            restored: list[dict[str, Any]] = []
            next_number = state.request_count
            for raw in raw_tracks:
                next_number += 1
                item = self._normalise_track(raw, None, next_number)
                if item is not None:
                    restored.append(item)
            if not restored:
                raise ValueError("Sesi lama tidak mengandungi pautan lagu yang sah.")

            previous = {
                "queue": copy.deepcopy(state.queue),
                "current": _copy_track(state.current),
                "voice_channel_id": state.voice_channel_id,
                "text_channel_id": state.text_channel_id,
                "volume": state.volume,
                "loop": state.loop,
                "autoplay": state.autoplay,
                "paused": state.paused,
                "playback_state": state.playback_state,
                "position_seconds": state.position_seconds,
                "started_monotonic": state.started_monotonic,
                "request_count": state.request_count,
            }
            state.request_count = next_number
            state.voice_channel_id = str(saved["voiceChannelId"])
            state.text_channel_id = (
                str(text_channel_id).strip()
                if text_channel_id is not None and str(text_channel_id).strip()
                else str(saved.get("textChannelId") or "") or None
            )
            raw_volume = saved.get("volume", 70)
            if isinstance(raw_volume, bool):
                raw_volume = 70
            state.volume = max(MIN_VOLUME, min(MAX_VOLUME, math.floor(_seconds(raw_volume, 70) + 0.5)))
            state.loop = saved.get("loop") is True
            state.autoplay = saved.get("autoplay") is True
            state.queue = restored
            self._start_next_locked(state)
            state.position_seconds = _seconds(saved.get("position"))
            state.paused = bool(saved.get("paused", False))
            state.playback_state = "paused" if state.paused else "buffering"
            state.started_monotonic = None
            try:
                await self._persist_locked(gid, state)
            except BaseException:
                state.queue = previous["queue"]
                state.current = previous["current"]
                state.voice_channel_id = previous["voice_channel_id"]
                state.text_channel_id = previous["text_channel_id"]
                state.volume = previous["volume"]
                state.loop = previous["loop"]
                state.autoplay = previous["autoplay"]
                state.paused = previous["paused"]
                state.playback_state = previous["playback_state"]
                state.position_seconds = previous["position_seconds"]
                state.started_monotonic = previous["started_monotonic"]
                state.request_count = previous["request_count"]
                raise
            return self._snapshot_locked(state)

    async def checkpoint(self, guild_id: object) -> bool:
        """Persist the latest playback offset without changing the playback state."""
        gid, state = self._state(guild_id)
        async with state.lock:
            await self._ensure_loaded(gid, state)
            if state.current is None and not state.queue:
                return False
            await self._persist_locked(gid, state)
            return True

    async def snapshot(self, guild_id: object) -> dict[str, Any]:
        gid, state = self._state(guild_id)
        async with state.lock:
            await self._ensure_loaded(gid, state)
            return self._snapshot_locked(state)

    def _snapshot_locked(self, state: _GuildQueue) -> dict[str, Any]:
        current = _copy_track(state.current)
        playback_state = state.playback_state if current else "idle"
        if current and state.paused and playback_state != "reconnecting":
            playback_state = "paused"
        return {
            "state": playback_state,
            "title": current.get("title", "") if current else "",
            "current": current,
            "queue": copy.deepcopy(state.queue),
            "history": copy.deepcopy(state.history),
            "voiceChannelId": state.voice_channel_id,
            "textChannelId": state.text_channel_id,
            "position": self._position(state),
            "paused": state.paused,
            "volume": state.volume,
            "loop": state.loop,
            "autoplay": state.autoplay,
            "queueLimit": self._max_queue_tracks,
        }

    def presence_snapshot_cached(self) -> dict[str, Any]:
        """Read the in-memory aggregate without disk I/O for Presence callbacks.

        All mutations happen on the bot event loop. This synchronous snapshot
        avoids blocking PresenceManager's synchronous provider with an await.
        """
        active = [state for state in self._guilds.values() if state.current is not None]
        if any(state.playback_state == "reconnecting" for state in active):
            return {"state": "reconnecting"}
        for state_name in ("playing", "paused", "buffering"):
            candidates = [
                state for state in active
                if (state_name == "paused" and state.paused)
                or (state_name != "paused" and state.playback_state == state_name)
            ]
            if candidates:
                selected = max(
                    candidates,
                    key=lambda state: state.started_monotonic or 0.0,
                )
                return {
                    "state": state_name,
                    "title": str(selected.current.get("title") or ""),
                }
        return {"state": "idle", "title": ""}

    async def presence_snapshot(self, guild_id: object | None = None) -> dict[str, Any]:
        """Return aggregate playback state compatible with PresencePolicy."""
        if guild_id is not None:
            snapshot = await self.snapshot(guild_id)
            return {"state": snapshot["state"], "title": snapshot["title"]}
        return self.presence_snapshot_cached()


    def stats(self) -> dict[str, int]:
        """Return a synchronous in-memory summary for owner diagnostics.

        Queue mutations run on the bot event loop and do not yield while changing
        these structures, so the aggregate is safe for command rendering.
        """
        states = tuple(self._guilds.values())
        return {
            "guilds": len(states),
            "playing": sum(
                1 for state in states
                if state.current is not None
                and state.playback_state == "playing"
                and not state.paused
            ),
            "queued": sum(len(state.queue) for state in states),
        }
