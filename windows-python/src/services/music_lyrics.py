"""Async lyrics lookup adapter for the Kirin Music player."""
from __future__ import annotations

import asyncio
import logging
import time
from collections import OrderedDict
from collections.abc import Mapping
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from core.music_lyrics import (
    best_match,
    lyrics_pages,
    normalize,
    to_liriqo_record,
    to_record,
    title_similarity,
    artist_similarity,
    youtube_video_id,
)

LRCLIB_API = "https://lrclib.net"
LIRIQO_API = "https://api.liriqo-alfarrizi.my.id/v1"
USER_AGENT = "Kirin-Bots/2.1.0 (https://github.com/Lanzkila/Kirin-Bots)"
SUCCESS_TTL = 600.0
MISS_TTL = 90.0
MAX_CACHE_ENTRIES = 256


class MusicLyricsService:
    """LiriQo-first lookup with LRCLIB fallback and a bounded in-memory cache."""

    def __init__(
        self,
        *,
        timeout: float = 12.0,
        logger: logging.Logger | None = None,
    ) -> None:
        if isinstance(timeout, bool) or not 3.0 <= float(timeout) <= 30.0:
            raise ValueError("Lyrics timeout mesti antara 3 hingga 30 saat.")
        self._timeout = float(timeout)
        self._logger = logger or logging.getLogger(__name__)
        self._cache: OrderedDict[str, tuple[float, dict[str, Any]]] = OrderedDict()
        self._lock = asyncio.Lock()

    @staticmethod
    def _cache_key(track: Mapping[str, Any]) -> str:
        duration = track.get("duration") or 0
        try:
            duration_key = str(round(float(duration)))
        except (TypeError, ValueError, OverflowError):
            duration_key = "0"
        return "|".join((
            normalize(track.get("title")),
            normalize(track.get("author")),
            normalize(track.get("album")),
            duration_key,
            youtube_video_id(track.get("url")) or "",
        ))

    def _fetch_json(self, url: str) -> Any:
        request = Request(
            url,
            headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
        )
        try:
            with urlopen(request, timeout=self._timeout) as response:
                import json
                return json.loads(response.read().decode("utf-8"))
        except HTTPError as error:
            if error.code == 404:
                return None
            if error.code in {429, 503}:
                retry_after = error.headers.get("Retry-After") if error.headers else None
                suffix = f" Cuba semula selepas {retry_after} saat." if retry_after else " Cuba semula kemudian."
                raise RuntimeError(f"Server lirik mengehadkan permintaan ({error.code}).{suffix}") from error
            raise RuntimeError(f"Server lirik memberi respons HTTP {error.code}.") from error
        except (URLError, TimeoutError, OSError, UnicodeError, ValueError) as error:
            raise RuntimeError(f"Sambungan atau respons server lirik gagal: {error}") from error

    async def _request(self, url: str) -> Any:
        return await asyncio.to_thread(self._fetch_json, url)

    async def _lookup_liriqo(self, track: Mapping[str, Any]) -> dict[str, Any] | None:
        params: dict[str, str] = {
            "title": str(track.get("title") or "").strip(),
            "artist": str(track.get("author") or "").strip(),
            "full": "1",
        }
        video_id = youtube_video_id(track.get("url"))
        if video_id:
            params["v"] = video_id
        try:
            duration = round(float(track.get("duration") or 0))
        except (TypeError, ValueError, OverflowError):
            duration = 0
        if 1 <= duration <= 3600:
            params["duration"] = str(duration)
        album = str(track.get("album") or "").strip()
        if album:
            params["album"] = album

        data = await self._request(f"{LIRIQO_API}/lyrics?{urlencode(params)}")
        return to_liriqo_record(data, track)

    async def _lookup_lrclib(self, track: Mapping[str, Any]) -> dict[str, Any] | None:
        title = str(track.get("title") or "").strip()
        artist = str(track.get("author") or "").strip()
        album = str(track.get("album") or "").strip()
        try:
            duration = round(float(track.get("duration") or 0))
        except (TypeError, ValueError, OverflowError):
            duration = 0

        raw: Any = None
        if album and 1 <= duration <= 3600:
            params = urlencode({
                "track_name": title,
                "artist_name": artist,
                "album_name": album,
                "duration": str(duration),
            })
            raw = await self._request(f"{LRCLIB_API}/api/get?{params}")
        if isinstance(raw, Mapping) and (
            title_similarity(title, raw.get("trackName") or raw.get("name")) < 0.72
            or artist_similarity(artist, raw.get("artistName")) < 0.72
        ):
            raw = None

        if raw is None:
            params = urlencode({"track_name": title, "artist_name": artist})
            records = await self._request(f"{LRCLIB_API}/api/search?{params}")
            raw = best_match(records, track)

        record = to_record(raw)
        if record and (record.get("plainLyrics") or record.get("syncedLyrics")):
            record.update({
                "providerId": "lrclib",
                "providerName": "LRCLIB",
                "sourceUrl": LRCLIB_API,
            })
            return record
        return None

    async def lookup(self, track: Mapping[str, Any], *, use_cache: bool = True) -> dict[str, Any]:
        """Return a verified lyrics record, or an explicit no-match reason."""
        title = str(track.get("title") or "").strip()
        artist = str(track.get("author") or "").strip()
        if not title or not artist or artist.casefold() == "unknown":
            return {"record": None, "reason": "Metadata tajuk atau artis lagu tidak mencukupi."}

        key = self._cache_key(track)
        now = time.monotonic()
        async with self._lock:
            cached = self._cache.get(key)
            if use_cache and cached and cached[0] > now:
                self._cache.move_to_end(key)
                return dict(cached[1])
            if cached and (not use_cache or cached[0] <= now):
                self._cache.pop(key, None)

        liriqo_error: Exception | None = None
        try:
            record = await self._lookup_liriqo(track)
            if record:
                result = {"record": record, "reason": None}
                await self._cache_result(key, result, SUCCESS_TTL)
                return result
        except Exception as error:
            liriqo_error = error
            self._logger.info("[Music] LiriQo lyrics lookup failed: %s", error)

        try:
            record = await self._lookup_lrclib(track)
        except Exception as error:
            self._logger.info("[Music] LRCLIB lyrics lookup failed: %s", error)
            record = None
            fallback_error = error
        else:
            fallback_error = None

        if record:
            result = {"record": record, "reason": None}
            await self._cache_result(key, result, SUCCESS_TTL)
            return result

        if liriqo_error and fallback_error:
            reason = "LiriQo dan LRCLIB tidak dapat menemukan lirik untuk lagu ini."
        else:
            reason = "Lirik untuk lagu ini belum dijumpai di LiriQo atau LRCLIB."
        result = {"record": None, "reason": reason}
        await self._cache_result(key, result, MISS_TTL)
        return result

    async def _cache_result(self, key: str, value: dict[str, Any], ttl: float) -> None:
        async with self._lock:
            self._cache[key] = (time.monotonic() + ttl, dict(value))
            self._cache.move_to_end(key)
            while len(self._cache) > MAX_CACHE_ENTRIES:
                self._cache.popitem(last=False)

    async def clear_cache(self) -> None:
        async with self._lock:
            self._cache.clear()

    @staticmethod
    def pages(record: Mapping[str, Any]) -> list[str]:
        return lyrics_pages(record)
