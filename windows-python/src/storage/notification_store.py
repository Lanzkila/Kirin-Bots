"""Persistent offline notification queue and attachment staging."""
from __future__ import annotations

import copy
import json
import os
import re
import tempfile
import time
import uuid
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from core.notification_policy import (
    is_quiet_hours,
    validate_time,
    validate_timezone,
)
from .json_store import JsonStore, StoreError

LOCAL_RETENTION_MS = 48 * 60 * 60 * 1000
MAX_QUEUE_SEND_PER_FLUSH = 30
MAX_DELIVERY_LOG = 200
MAX_PENDING_ITEMS = 1000
MAX_ATTACHMENTS = 10
MAX_ATTACHMENT_BYTES = 25 * 1024 * 1024
MAX_TOTAL_ATTACHMENT_BYTES = 50 * 1024 * 1024
MAX_PAYLOAD_BYTES = 2 * 1024 * 1024
_DEFAULT_TIMEZONE = "Asia/Kuala_Lumpur"
_INVALID_FILENAME = re.compile(r'[\\/:*?"<>|\x00-\x1f\x7f]')
_QUEUE_FILE_PATTERN = re.compile(r"^[0-9a-f]{32}-\d+-")


def _now_ms() -> int:
    return time.time_ns() // 1_000_000


def _default_state() -> dict[str, Any]:
    return {
        "version": 1,
        "guilds": {},
        "pending": [],
        "deliveryLog": [],
        "runtime": {
            "lastHeartbeatAt": None,
            "lastStartupAt": None,
            "lastOfflineMs": None,
            "lastExpiredOnStartup": 0,
        },
    }


def _validate_state(value: object) -> dict[str, Any]:
    if not isinstance(value, Mapping):
        raise ValueError("Root notification-center.json mesti berupa objek JSON.")
    root = copy.deepcopy(dict(value))
    version = root.get("version", 1)
    if isinstance(version, bool) or version != 1:
        raise ValueError("Versi notification-center.json tidak disokong.")
    guilds = root.get("guilds", {})
    pending = root.get("pending", [])
    delivery_log = root.get("deliveryLog", [])
    runtime = root.get("runtime", {})
    if not isinstance(guilds, Mapping):
        raise ValueError("notification-center.json.guilds mesti berupa objek.")
    if not isinstance(pending, list) or len(pending) > MAX_PENDING_ITEMS:
        raise ValueError("notification-center.json.pending tidak sah atau melebihi had.")
    if not isinstance(delivery_log, list):
        raise ValueError("notification-center.json.deliveryLog mesti berupa senarai.")
    if not isinstance(runtime, Mapping):
        raise ValueError("notification-center.json.runtime mesti berupa objek.")
    normalized_pending: list[dict[str, Any]] = []
    for index, raw in enumerate(pending):
        if not isinstance(raw, Mapping):
            raise ValueError(f"Queue notification item #{index + 1} tidak sah.")
        item = copy.deepcopy(dict(raw))
        required = ("id", "guildId", "channelId", "source", "createdAt", "expiresAt", "payload")
        if any(key not in item for key in required) or not isinstance(item.get("payload"), Mapping):
            raise ValueError(f"Queue notification item #{index + 1} tidak lengkap.")
        item["payload"] = copy.deepcopy(dict(item["payload"]))
        item["attempts"] = max(0, int(item.get("attempts") or 0))
        normalized_pending.append(item)
    normalized_guilds: dict[str, Any] = {}
    for guild_id, raw in guilds.items():
        if not isinstance(raw, Mapping):
            raise ValueError(f"Konfigurasi notification guild {guild_id!r} tidak sah.")
        entry = copy.deepcopy(dict(raw))
        quiet = entry.get("quiet", {})
        if not isinstance(quiet, Mapping):
            raise ValueError(f"Quiet Hours guild {guild_id!r} tidak sah.")
        quiet_value = {
            "enabled": bool(quiet.get("enabled", False)),
            "start": validate_time(quiet.get("start", "23:00")),
            "end": validate_time(quiet.get("end", "07:00")),
            "timezone": validate_timezone(quiet.get("timezone", _DEFAULT_TIMEZONE)),
        }
        entry["quiet"] = quiet_value
        normalized_guilds[str(guild_id)] = entry
    normalized = _default_state()
    normalized.update(root)
    normalized.update({
        "version": 1,
        "guilds": normalized_guilds,
        "pending": normalized_pending,
        "deliveryLog": copy.deepcopy(delivery_log[-MAX_DELIVERY_LOG:]),
        "runtime": {**_default_state()["runtime"], **copy.deepcopy(dict(runtime))},
    })
    return normalized


def _safe_filename(value: object) -> str:
    name = _INVALID_FILENAME.sub("_", str(value or "attachment.bin")).strip(" .")
    name = name[:120]
    return name or "attachment.bin"


def _json_size(value: object) -> int:
    try:
        return len(json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode("utf-8"))
    except (TypeError, ValueError, OverflowError) as error:
        raise ValueError("Payload notification mesti boleh disimpan sebagai JSON.") from error


class NotificationStore:
    """Thread/process-safe notification state with bounded, local attachment storage."""

    def __init__(
        self,
        data_dir: Path | str,
        *,
        default_timezone: str = _DEFAULT_TIMEZONE,
    ) -> None:
        self.data_dir = Path(data_dir).expanduser().resolve()
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.files_dir = (self.data_dir / "notification-pending").resolve()
        self.files_dir.mkdir(parents=True, exist_ok=True)
        self.default_timezone = validate_timezone(default_timezone, _DEFAULT_TIMEZONE)
        self.path = self.data_dir / "notification-center.json"
        self._store: JsonStore[dict[str, Any]] = JsonStore(
            self.path,
            _default_state,
            validator=_validate_state,
            max_bytes=64 * 1024 * 1024,
        )

    def read(self) -> dict[str, Any]:
        return _validate_state(self._store.load())

    def reload(self) -> dict[str, Any]:
        return self.read()

    def quiet_config(self, guild_id: object) -> dict[str, Any]:
        guild = self.read()["guilds"].get(str(guild_id), {})
        quiet = guild.get("quiet", {}) if isinstance(guild, Mapping) else {}
        return {
            "enabled": bool(quiet.get("enabled", False)),
            "start": validate_time(quiet.get("start", "23:00")),
            "end": validate_time(quiet.get("end", "07:00")),
            "timezone": validate_timezone(quiet.get("timezone", self.default_timezone), self.default_timezone),
        }

    def set_quiet_hours(
        self,
        guild_id: object,
        *,
        enabled: bool,
        start: object = "23:00",
        end: object = "07:00",
        time_zone: object | None = None,
    ) -> dict[str, Any]:
        normalized_start = validate_time(start)
        normalized_end = validate_time(end)
        if normalized_start == normalized_end:
            raise ValueError("Masa mula dan tamat Quiet Hours tidak boleh sama.")
        current = self.quiet_config(guild_id)
        normalized_zone = validate_timezone(time_zone or current["timezone"], self.default_timezone)
        value = {
            "enabled": bool(enabled),
            "start": normalized_start,
            "end": normalized_end,
            "timezone": normalized_zone,
        }
        key = str(guild_id)

        def mutate(root: dict[str, Any]) -> dict[str, Any]:
            guild = dict(root["guilds"].get(key) or {})
            guild["quiet"] = value
            root["guilds"][key] = guild
            return root

        self._store.update(mutate)
        return copy.deepcopy(value)

    def is_quiet(self, guild_id: object, *, now: Any = None) -> bool:
        quiet = self.quiet_config(guild_id)
        return is_quiet_hours(
            quiet["enabled"], quiet["start"], quiet["end"], quiet["timezone"], now
        )

    def enqueue(
        self,
        guild_id: object,
        channel_id: object,
        source: object,
        payload: Mapping[str, Any],
        attachments: Sequence[tuple[str, bytes]] = (),
        *,
        now: int | None = None,
    ) -> dict[str, Any]:
        if not isinstance(payload, Mapping):
            raise TypeError("Payload notification mesti berupa objek.")
        if len(attachments) > MAX_ATTACHMENTS:
            raise ValueError(f"Maksimum {MAX_ATTACHMENTS} lampiran bagi satu notifikasi.")
        saved_files: list[dict[str, str]] = []
        total_bytes = 0
        queue_id = uuid.uuid4().hex
        try:
            for index, entry in enumerate(attachments):
                if not isinstance(entry, tuple) or len(entry) != 2:
                    raise TypeError("Lampiran mesti berupa pasangan nama fail dan bytes.")
                name, data = entry
                if not isinstance(data, bytes):
                    raise TypeError("Kandungan lampiran mesti berupa bytes.")
                if len(data) > MAX_ATTACHMENT_BYTES:
                    raise ValueError("Satu lampiran melebihi had 25 MiB.")
                total_bytes += len(data)
                if total_bytes > MAX_TOTAL_ATTACHMENT_BYTES:
                    raise ValueError("Jumlah lampiran melebihi had 50 MiB.")
                disk_name = f"{queue_id}-{index}-{_safe_filename(name)}"
                target = self.files_dir / disk_name
                descriptor, temporary = tempfile.mkstemp(
                    prefix=f".{queue_id}-{index}-", suffix=".tmp", dir=self.files_dir
                )
                try:
                    with os.fdopen(descriptor, "wb") as stream:
                        stream.write(data)
                        stream.flush()
                        os.fsync(stream.fileno())
                    os.replace(temporary, target)
                except Exception:
                    try:
                        os.close(descriptor)
                    except OSError:
                        pass
                    try:
                        os.unlink(temporary)
                    except OSError:
                        pass
                    raise
                saved_files.append({"path": disk_name, "name": _safe_filename(name)})

            payload_value = copy.deepcopy(dict(payload))
            if saved_files:
                payload_value["files"] = saved_files
            if _json_size(payload_value) > MAX_PAYLOAD_BYTES:
                raise ValueError("Payload notification melebihi had simpanan 2 MiB.")
            created_at = _now_ms() if now is None else max(0, int(now))
            item = {
                "id": queue_id,
                "guildId": str(guild_id),
                "channelId": str(channel_id),
                "source": str(source or "Notification")[:100],
                "createdAt": created_at,
                "expiresAt": created_at + LOCAL_RETENTION_MS,
                "payload": payload_value,
                "attempts": 0,
                "lastError": None,
            }

            def mutate(root: dict[str, Any]) -> dict[str, Any]:
                if len(root["pending"]) >= MAX_PENDING_ITEMS:
                    raise StoreError("Notification queue sudah mencapai had 1000 item.")
                root["pending"].append(item)
                self._append_log(root, item["guildId"], item["source"], "queued", {
                    "channelId": item["channelId"],
                }, created_at)
                return root

            self._store.update(mutate)
            return copy.deepcopy(item)
        except Exception:
            self._delete_files(saved_files)
            raise

    def pending_items(self) -> list[dict[str, Any]]:
        items = self.read()["pending"]
        return sorted(items, key=lambda item: int(item.get("createdAt") or 0))

    def record_delivery(
        self,
        guild_id: object,
        source: object,
        status: str,
        extra: Mapping[str, Any] | None = None,
        *,
        now: int | None = None,
    ) -> None:
        timestamp = _now_ms() if now is None else int(now)
        additional = copy.deepcopy(dict(extra or {}))

        def mutate(root: dict[str, Any]) -> dict[str, Any]:
            self._append_log(root, str(guild_id), str(source or "Notification"), status, additional, timestamp)
            return root

        self._store.update(mutate)

    @staticmethod
    def _append_log(
        root: dict[str, Any],
        guild_id: str,
        source: str,
        status: str,
        extra: Mapping[str, Any],
        at: int,
    ) -> None:
        root["deliveryLog"].append({
            "at": int(at),
            "guildId": str(guild_id),
            "source": str(source)[:100],
            "status": str(status)[:40],
            **copy.deepcopy(dict(extra)),
        })
        root["deliveryLog"] = root["deliveryLog"][-MAX_DELIVERY_LOG:]

    def update_attempt(
        self,
        item_id: object,
        error: object,
        *,
        now: int | None = None,
    ) -> bool:
        key = str(item_id)
        message = str(error or "Penghantaran gagal.")[:300]
        timestamp = _now_ms() if now is None else int(now)
        found = False

        def mutate(root: dict[str, Any]) -> dict[str, Any]:
            nonlocal found
            for item in root["pending"]:
                if str(item.get("id")) != key:
                    continue
                found = True
                item["attempts"] = max(0, int(item.get("attempts") or 0)) + 1
                item["lastError"] = message
                self._append_log(root, str(item["guildId"]), str(item["source"]), "retry-failed", {
                    "channelId": str(item["channelId"]),
                    "error": message,
                }, timestamp)
                break
            return root

        self._store.update(mutate)
        return found

    def complete(
        self,
        item_id: object,
        *,
        message_id: object | None = None,
        now: int | None = None,
    ) -> bool:
        key = str(item_id)
        timestamp = _now_ms() if now is None else int(now)
        removed: dict[str, Any] | None = None

        def mutate(root: dict[str, Any]) -> dict[str, Any]:
            nonlocal removed
            retained = []
            for item in root["pending"]:
                if str(item.get("id")) == key and removed is None:
                    removed = copy.deepcopy(item)
                else:
                    retained.append(item)
            root["pending"] = retained
            if removed is not None:
                self._append_log(root, str(removed["guildId"]), str(removed["source"]), "restored", {
                    "channelId": str(removed["channelId"]),
                    "messageId": str(message_id) if message_id is not None else None,
                }, timestamp)
            return root

        self._store.update(mutate)
        if removed is not None:
            self._delete_files(removed.get("payload", {}).get("files", []))
            return True
        return False

    def cleanup_expired(self, *, now: int | None = None) -> int:
        timestamp = _now_ms() if now is None else int(now)
        expired: list[dict[str, Any]] = []

        def mutate(root: dict[str, Any]) -> dict[str, Any]:
            retained = []
            for item in root["pending"]:
                if timestamp > int(item.get("expiresAt") or 0):
                    expired.append(copy.deepcopy(item))
                    self._append_log(root, str(item["guildId"]), str(item["source"]), "expired", {
                        "channelId": str(item["channelId"]),
                    }, timestamp)
                else:
                    retained.append(item)
            root["pending"] = retained
            return root

        self._store.update(mutate)
        for item in expired:
            self._delete_files(item.get("payload", {}).get("files", []))
        return len(expired)

    def mark_startup(self, *, now: int | None = None) -> dict[str, int | None]:
        timestamp = _now_ms() if now is None else int(now)
        expired: list[dict[str, Any]] = []
        result: dict[str, int | None] = {"offlineMs": None, "expired": 0}

        def mutate(root: dict[str, Any]) -> dict[str, Any]:
            retained = []
            for item in root["pending"]:
                if timestamp > int(item.get("expiresAt") or 0):
                    expired.append(copy.deepcopy(item))
                    self._append_log(root, str(item["guildId"]), str(item["source"]), "expired", {
                        "channelId": str(item["channelId"]),
                    }, timestamp)
                else:
                    retained.append(item)
            root["pending"] = retained
            previous = root["runtime"].get("lastHeartbeatAt")
            offline = max(0, timestamp - int(previous)) if previous is not None else None
            root["runtime"].update({
                "lastOfflineMs": offline,
                "lastStartupAt": timestamp,
                "lastExpiredOnStartup": len(expired),
                "lastHeartbeatAt": timestamp,
            })
            result.update({"offlineMs": offline, "expired": len(expired)})
            return root

        self._store.update(mutate)
        for item in expired:
            self._delete_files(item.get("payload", {}).get("files", []))
        return result

    def heartbeat(self, *, now: int | None = None) -> None:
        timestamp = _now_ms() if now is None else int(now)
        self._store.update(lambda root: (root["runtime"].update({"lastHeartbeatAt": timestamp}), root)[1])

    def shutdown(self, *, now: int | None = None) -> None:
        self.heartbeat(now=now)

    def stats(self, guild_id: object | None = None) -> dict[str, Any]:
        state = self.read()
        key = None if guild_id is None else str(guild_id)
        pending = [
            item for item in state["pending"]
            if key is None or str(item.get("guildId")) == key
        ]
        log = [
            item for item in state["deliveryLog"]
            if key is None or str(item.get("guildId")) == key
        ]
        result = {
            "pending": len(pending),
            "sent": sum(item.get("status") == "sent" for item in log),
            "restored": sum(item.get("status") == "restored" for item in log),
            "failed": sum(item.get("status") in {"failed", "retry-failed"} for item in log),
            "expired": sum(item.get("status") == "expired" for item in log),
            "lastOfflineMs": state["runtime"].get("lastOfflineMs"),
            "lastStartupAt": state["runtime"].get("lastStartupAt"),
        }
        if key is not None:
            result["quiet"] = self.quiet_config(key)
        return result

    def attachment_path(self, name: object) -> Path:
        filename = str(name or "")
        if not filename or Path(filename).name != filename or filename in {".", ".."}:
            raise ValueError("Nama fail lampiran queue tidak sah.")
        if not _QUEUE_FILE_PATTERN.match(filename):
            raise ValueError("Nama fail bukan lampiran yang dimiliki notification queue.")
        candidate = (self.files_dir / filename).resolve()
        if candidate.parent != self.files_dir or not candidate.is_file():
            raise FileNotFoundError("Fail lampiran notification queue tidak dijumpai.")
        return candidate

    def cleanup_orphan_attachments(self) -> int:
        state = self.read()
        referenced = {
            str(file.get("path"))
            for item in state["pending"]
            for file in item.get("payload", {}).get("files", [])
            if isinstance(file, Mapping) and file.get("path")
        }
        removed = 0
        for candidate in self.files_dir.iterdir():
            if (
                not candidate.is_file()
                or candidate.name in referenced
                or not _QUEUE_FILE_PATTERN.match(candidate.name)
            ):
                continue
            try:
                candidate.unlink()
                removed += 1
            except OSError:
                continue
        return removed

    def _delete_files(self, files: object) -> None:
        if not isinstance(files, list):
            return
        for entry in files:
            if not isinstance(entry, Mapping):
                continue
            try:
                self.attachment_path(entry.get("path")).unlink(missing_ok=True)
            except (OSError, ValueError):
                continue
