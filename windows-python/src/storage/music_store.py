"""Python implementation of the legacy windows/src/music-store.js JSON contract."""
from __future__ import annotations

import copy
import math
import re
import time
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from .json_store import JsonStore

DEFAULT_SETTINGS: dict[str, Any] = {
    "djMode": False, "djRoleId": None, "idleMinutes": 5, "requestChannelId": None,
    "twentyFourSeven": False, "voteSkip": False, "filter": "off",
    "playerColor": "#5865F2", "playerColorMode": "rgb", "karaokeMode": False,
    "equalizer": {"bass": 0, "mid": 0, "treble": 0},
}


def _now_ms() -> int:
    return time.time_ns() // 1_000_000


def _dict(value: object) -> dict[str, Any]:
    return dict(value) if isinstance(value, Mapping) else {}


def _number(value: object) -> float:
    try:
        result = float(value)
        return result if math.isfinite(result) else 0.0
    except (TypeError, ValueError, OverflowError):
        return 0.0


def _fresh() -> dict[str, Any]:
    return {"guilds": {}, "users": {}}


def _validate_root(value: object) -> dict[str, Any]:
    if not isinstance(value, Mapping):
        raise ValueError("Root music.json mesti berupa objek JSON.")
    root = dict(value)
    for name in ("guilds", "users"):
        child = root.get(name, {})
        if not isinstance(child, Mapping):
            raise ValueError(f"music.json.{name} mesti berupa objek JSON.")
        root[name] = dict(child)
    return root


def _guild(root: dict[str, Any], guild_id: str) -> dict[str, Any]:
    guild = _dict(root["guilds"].get(guild_id))
    old_settings = _dict(guild.get("settings"))
    settings = {**DEFAULT_SETTINGS, **old_settings}
    if ("playerColorMode" not in old_settings and old_settings.get("playerColor")
            and str(old_settings["playerColor"]).upper() != DEFAULT_SETTINGS["playerColor"]):
        settings["playerColorMode"] = "static"

    # Normalize untrusted legacy JSON once at the storage boundary so a malformed
    # setting cannot make FFmpeg preparation or panel rendering fail at runtime.
    settings["djMode"] = settings.get("djMode") is True
    settings["twentyFourSeven"] = settings.get("twentyFourSeven") is True
    settings["voteSkip"] = settings.get("voteSkip") is True
    settings["karaokeMode"] = settings.get("karaokeMode") is True
    raw_idle = settings.get("idleMinutes", 5)
    settings["idleMinutes"] = (
        max(0, min(30, int(_number(raw_idle))))
        if raw_idle is not None and not isinstance(raw_idle, bool) else 5
    )
    supported_filters = {"off", "bass", "nightcore", "vaporwave", "karaoke"}
    selected_filter = str(settings.get("filter") or "off").strip().lower()
    settings["filter"] = selected_filter if selected_filter in supported_filters else "off"

    raw_equalizer = _dict(settings.get("equalizer"))
    settings["equalizer"] = {
        band: max(
            -12,
            min(12, math.floor(_number(raw_equalizer.get(band, 0)) + 0.5)),
        )
        for band in ("bass", "mid", "treble")
    }
    color = str(settings.get("playerColor") or DEFAULT_SETTINGS["playerColor"]).strip()
    settings["playerColor"] = color if re.fullmatch(r"#?[0-9a-fA-F]{6}", color) else DEFAULT_SETTINGS["playerColor"]
    settings["playerColor"] = "#" + settings["playerColor"].lstrip("#").upper()
    if settings.get("playerColorMode") not in ("rgb", "static"):
        settings["playerColorMode"] = "rgb"
    if settings.get("djRoleId") is not None:
        role_id = str(settings["djRoleId"]).strip()
        settings["djRoleId"] = role_id if role_id.isdigit() else None
    if settings.get("requestChannelId") is not None:
        channel_id = str(settings["requestChannelId"]).strip()
        settings["requestChannelId"] = channel_id if channel_id.isdigit() else None
    guild.update({
        "settings": settings,
        "history": list(guild.get("history")) if isinstance(guild.get("history"), list) else [],
        "playlists": _dict(guild.get("playlists")),
        "session": guild.get("session"),
        "lastSession": guild.get("lastSession"),
    })
    stats = _dict(guild.get("stats"))
    guild["stats"] = {
        **stats,
        "users": _dict(stats.get("users")),
        "tracks": _dict(stats.get("tracks")),
        "artists": _dict(stats.get("artists")),
    }
    root["guilds"][guild_id] = guild
    return guild


def _user(root: dict[str, Any], user_id: str) -> dict[str, Any]:
    user = _dict(root["users"].get(user_id))
    user["favorites"] = list(user.get("favorites")) if isinstance(user.get("favorites"), list) else []
    root["users"][user_id] = user
    return user


class MusicStore:
    """Thread/process-safe music storage retaining the old guilds/users JSON shape."""
    def __init__(self, path: Path | str) -> None:
        self._store: JsonStore[dict[str, Any]] = JsonStore(
            path, _fresh, validator=_validate_root, max_bytes=64 * 1024 * 1024
        )

    def read(self) -> dict[str, Any]:
        return _validate_root(self._store.load())

    def reload(self) -> dict[str, Any]:
        return self.read()

    def write(self, value: Mapping[str, Any] | None = None) -> dict[str, Any]:
        return self._store.save(_validate_root(value if value is not None else self.read()))

    @staticmethod
    def clean_track(track: object) -> dict[str, Any] | None:
        if not isinstance(track, Mapping):
            return None
        return {
            "url": track.get("url"), "title": track.get("title"),
            "duration": _number(track.get("duration")), "thumbnail": track.get("thumbnail") or None,
            "author": track.get("author") or "Tidak diketahui", "source": track.get("source") or "Unknown",
            "album": track.get("album") or None, "year": track.get("year") or None,
            "bitrate": track.get("bitrate") or None, "requester": track.get("requester") or None,
        }

    def settings(self, guild_id: object) -> dict[str, Any]:
        return copy.deepcopy(_guild(self.read(), str(guild_id))["settings"])

    def update_settings(self, guild_id: object, patch: Mapping[str, Any]) -> dict[str, Any]:
        key = str(guild_id)
        def mutate(root: dict[str, Any]) -> dict[str, Any]:
            target = _guild(root, key)["settings"]
            if isinstance(patch.get("equalizer"), Mapping):
                equalizer = {**_dict(target.get("equalizer")), **dict(patch["equalizer"])}
                other_settings = {
                    name: value for name, value in patch.items() if name != "equalizer"
                }
                target.update(copy.deepcopy(other_settings))
                target["equalizer"] = {
                    "bass": 0, "mid": 0, "treble": 0, **equalizer,
                }
            else:
                target.update(copy.deepcopy(dict(patch)))
            return root
        return copy.deepcopy(_guild(self._store.update(mutate), key)["settings"])

    def add_history(self, guild_id: object, track: object) -> None:
        item = self.clean_track(track)
        if not item or not item.get("url"):
            return
        def mutate(root: dict[str, Any]) -> dict[str, Any]:
            history = _guild(root, str(guild_id))["history"]
            history.append({**item, "playedAt": _now_ms()})
            del history[:-50]
            return root
        self._store.update(mutate)

    def history(self, guild_id: object) -> list[dict[str, Any]]:
        return copy.deepcopy(_guild(self.read(), str(guild_id))["history"])

    def favorites(self, user_id: object) -> list[dict[str, Any]]:
        return copy.deepcopy(_user(self.read(), str(user_id))["favorites"])

    def toggle_favorite(self, user_id: object, track: object) -> dict[str, Any]:
        item = self.clean_track(track)
        if not item or not item.get("url"):
            return {"added": False, "item": None}
        result: dict[str, Any] = {"added": False, "item": None}
        def mutate(root: dict[str, Any]) -> dict[str, Any]:
            nonlocal result
            rows = _user(root, str(user_id))["favorites"]
            index = next((i for i, row in enumerate(rows) if isinstance(row, Mapping) and row.get("url") == item["url"]), -1)
            if index >= 0:
                result = {"added": False, "item": copy.deepcopy(rows.pop(index))}
            else:
                saved = {**item, "savedAt": _now_ms()}
                rows.insert(0, saved)
                del rows[100:]
                result = {"added": True, "item": copy.deepcopy(saved)}
            return root
        self._store.update(mutate)
        return result

    @staticmethod
    def _playlist_bucket(root: dict[str, Any], guild_id: str, user_id: str) -> dict[str, Any]:
        guild = _guild(root, guild_id)
        bucket = _dict(guild["playlists"].get(user_id))
        guild["playlists"][user_id] = bucket
        return bucket

    def save_playlist(self, guild_id: object, user_id: object, name: object, tracks: Sequence[object]) -> dict[str, Any]:
        display = str(name or "").strip()
        if not display:
            raise ValueError("Nama playlist tidak boleh kosong.")
        clean = [item for track in tracks if (item := self.clean_track(track)) and item.get("url")][:100]
        if not clean:
            raise ValueError("Tiada lagu untuk disimpan.")
        saved = {"name": display[:50], "savedAt": _now_ms(), "tracks": clean}
        def mutate(root: dict[str, Any]) -> dict[str, Any]:
            self._playlist_bucket(root, str(guild_id), str(user_id))[display.lower()] = saved
            return root
        self._store.update(mutate)
        return copy.deepcopy(saved)

    def get_playlist(self, guild_id: object, user_id: object, name: object) -> dict[str, Any] | None:
        bucket = self._playlist_bucket(self.read(), str(guild_id), str(user_id))
        return copy.deepcopy(bucket.get(str(name or "").strip().lower()))

    def delete_playlist(self, guild_id: object, user_id: object, name: object) -> bool:
        removed = False
        def mutate(root: dict[str, Any]) -> dict[str, Any]:
            nonlocal removed
            bucket = self._playlist_bucket(root, str(guild_id), str(user_id))
            key = str(name or "").strip().lower()
            removed = key in bucket
            bucket.pop(key, None)
            return root
        self._store.update(mutate)
        return removed

    def rename_playlist(
        self,
        guild_id: object,
        user_id: object,
        old_name: object,
        new_name: object,
    ) -> dict[str, Any]:
        display = str(new_name or "").strip()
        if not display:
            raise ValueError("Nama playlist tidak boleh kosong.")
        if len(display) > 50:
            raise ValueError("Nama playlist maksimum 50 aksara.")

        old_key = str(old_name or "").strip().lower()
        new_key = display.lower()
        result: dict[str, Any] | None = None

        def mutate(root: dict[str, Any]) -> dict[str, Any]:
            nonlocal result
            bucket = self._playlist_bucket(root, str(guild_id), str(user_id))
            existing = bucket.get(old_key)
            if not isinstance(existing, dict):
                raise ValueError("Playlist itu tidak dijumpai.")
            if new_key != old_key and new_key in bucket:
                raise ValueError("Nama playlist itu sudah digunakan.")
            renamed = copy.deepcopy(existing)
            renamed["name"] = display
            if new_key != old_key:
                del bucket[old_key]
            bucket[new_key] = renamed
            result = copy.deepcopy(renamed)
            return root

        self._store.update(mutate)
        if result is None:
            raise RuntimeError("Playlist gagal dikemas kini.")
        return result

    def list_playlists(self, guild_id: object, user_id: object) -> list[dict[str, Any]]:
        bucket = self._playlist_bucket(self.read(), str(guild_id), str(user_id))
        return copy.deepcopy(sorted(bucket.values(), key=lambda row: _number(_dict(row).get("savedAt")), reverse=True))

    @staticmethod
    def _stat_user(guild: dict[str, Any], user_id: str) -> dict[str, Any]:
        stats = guild["stats"]["users"]
        row = _dict(stats.get(user_id))
        for key in ("requests", "played", "seconds"):
            row[key] = int(_number(row.get(key)))
        row["tracks"], row["artists"] = _dict(row.get("tracks")), _dict(row.get("artists"))
        stats[user_id] = row
        return row

    @staticmethod
    def _increment(bucket: dict[str, Any], key: object) -> None:
        if key is None or str(key) == "":
            return
        value = _number(bucket.get(str(key))) + 1
        bucket[str(key)] = int(value) if value.is_integer() else value

    def record_request(self, guild_id: object, user_id: object, track: object) -> None:
        self.record_requests(guild_id, user_id, [track])

    def record_requests(self, guild_id: object, user_id: object, tracks: Sequence[object]) -> None:
        rows = [track for track in tracks if isinstance(track, Mapping)]
        if not user_id or not rows:
            return
        def mutate(root: dict[str, Any]) -> dict[str, Any]:
            guild = _guild(root, str(guild_id))
            stats = self._stat_user(guild, str(user_id))
            stats["requests"] += len(rows)
            for track in rows:
                self._increment(stats["tracks"], track.get("title") or track.get("url"))
                self._increment(stats["artists"], track.get("author") or "Unknown")
            return root
        self._store.update(mutate)

    def record_played(self, guild_id: object, user_id: object, track: object, seconds: object = 0) -> None:
        if not user_id or not isinstance(track, Mapping):
            return
        elapsed = max(0, math.floor(_number(seconds) + 0.5))
        def mutate(root: dict[str, Any]) -> dict[str, Any]:
            guild = _guild(root, str(guild_id))
            stats = self._stat_user(guild, str(user_id))
            stats["played"] += 1
            stats["seconds"] += elapsed
            self._increment(guild["stats"]["tracks"], track.get("title") or track.get("url"))
            self._increment(guild["stats"]["artists"], track.get("author") or "Unknown")
            return root
        self._store.update(mutate)

    @staticmethod
    def _top(mapping: object) -> list[Any] | None:
        if not isinstance(mapping, Mapping) or not mapping:
            return None
        key, value = max(mapping.items(), key=lambda pair: _number(pair[1]))
        return [key, value]

    def user_stats(self, guild_id: object, user_id: object) -> dict[str, Any]:
        stats = copy.deepcopy(self._stat_user(_guild(self.read(), str(guild_id)), str(user_id)))
        stats["topTrack"], stats["topArtist"] = self._top(stats["tracks"]), self._top(stats["artists"])
        return stats

    def server_stats(self, guild_id: object) -> dict[str, Any]:
        stats = _guild(self.read(), str(guild_id))["stats"]
        top = max(stats["users"].items(), key=lambda row: _number(_dict(row[1]).get("requests")), default=None)
        return {"topRequester": list(top) if top else None, "topTrack": self._top(stats["tracks"]), "topArtist": self._top(stats["artists"])}

    def save_session(self, guild_id: object, session: Mapping[str, Any] | None) -> None:
        snapshot = copy.deepcopy(dict(session)) if session is not None else None
        def mutate(root: dict[str, Any]) -> dict[str, Any]:
            guild = _guild(root, str(guild_id))
            guild["session"] = copy.deepcopy(snapshot)
            if snapshot is not None:
                guild["lastSession"] = copy.deepcopy(snapshot)
            return root
        self._store.update(mutate)

    def get_session(self, guild_id: object) -> dict[str, Any] | None:
        return copy.deepcopy(_guild(self.read(), str(guild_id)).get("session"))

    def clear_session(self, guild_id: object) -> None:
        def mutate(root: dict[str, Any]) -> dict[str, Any]:
            guild = _guild(root, str(guild_id))
            if guild.get("lastSession") is None and guild.get("session") is not None:
                guild["lastSession"] = copy.deepcopy(guild["session"])
            guild["session"] = None
            return root
        self._store.update(mutate)

    def save_last_session(self, guild_id: object, session: Mapping[str, Any] | None) -> None:
        snapshot = copy.deepcopy(dict(session)) if session is not None else None
        def mutate(root: dict[str, Any]) -> dict[str, Any]:
            _guild(root, str(guild_id))["lastSession"] = copy.deepcopy(snapshot)
            return root
        self._store.update(mutate)

    def get_last_session(self, guild_id: object) -> dict[str, Any] | None:
        guild = _guild(self.read(), str(guild_id))
        saved = guild.get("lastSession")
        return copy.deepcopy(guild.get("session") if saved is None else saved)

    def sessions(self) -> list[tuple[str, dict[str, Any]]]:
        result = []
        for guild_id, raw in self.read()["guilds"].items():
            session = _dict(_dict(raw).get("session"))
            queue = session.get("queue")
            if session.get("voiceChannelId") and (session.get("current") or (isinstance(queue, list) and queue)):
                result.append((str(guild_id), copy.deepcopy(session)))
        return result
