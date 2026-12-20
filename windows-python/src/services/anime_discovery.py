"""AniList discovery and rate-limited MyAnimeList (Jikan) lookup clients."""
from __future__ import annotations

import asyncio
import json
from collections.abc import Mapping
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from .anilist import AniListClient

MAX_JIKAN_RESPONSE_BYTES = 2 * 1024 * 1024
JIKAN_TIMEOUT_SECONDS = 12.0
JIKAN_MIN_INTERVAL_SECONDS = 0.40
JIKAN_USER_AGENT = "KirinBots-WindowsPython/1.0 (anime comparison)"


def _name(value: object) -> str:
    if not isinstance(value, str):
        raise ValueError("Nama carian mesti berupa teks.")
    selected = value.strip()
    if not selected or len(selected) > 100 or any(ord(char) < 32 for char in selected):
        raise ValueError("Nama carian mesti 1 hingga 100 aksara.")
    return selected


def _positive_id(value: object) -> int:
    if isinstance(value, bool):
        raise ValueError("ID mesti nombor positif.")
    try:
        identifier = int(value)
    except (TypeError, ValueError, OverflowError) as error:
        raise ValueError("ID mesti nombor positif.") from error
    if not 0 < identifier <= 2_147_483_647:
        raise ValueError("ID mesti nombor positif.")
    return identifier


def _mapping(value: object) -> dict[str, Any] | None:
    return dict(value) if isinstance(value, Mapping) else None


def _decode_json(payload: bytes, source: str) -> dict[str, Any]:
    try:
        result = json.loads(payload.decode("utf-8"))
    except (UnicodeError, json.JSONDecodeError) as error:
        raise RuntimeError(f"Respons {source} bukan JSON UTF-8 yang sah.") from error
    if not isinstance(result, dict):
        raise RuntimeError(f"Struktur respons {source} tidak sah.")
    return result


class AniListDiscovery:
    """Bounded discovery queries sharing the existing AniList transport client."""

    def __init__(self, client: AniListClient | None = None) -> None:
        self.client = client or AniListClient()

    async def find_character(self, name: object) -> dict[str, Any]:
        search = _name(name)
        query = """
        query($search:String!){
          Character(search:$search){
            id siteUrl favourites name{full native} image{large}
            description(asHtml:false)
            media(perPage:6,sort:POPULARITY_DESC){nodes{id type siteUrl title{romaji english native}}}
          }
        }
        """
        data = await self.client.request(query, {"search": search})
        result = _mapping(data.get("Character"))
        if not result or not _positive_or_none(result.get("id")):
            raise ValueError("Watak tidak dijumpai.")
        return result

    async def find_staff(self, name: object) -> dict[str, Any]:
        search = _name(name)
        query = """
        query($search:String!){
          Staff(search:$search){
            id siteUrl favourites primaryOccupations name{full native} image{large}
            description(asHtml:false)
            characters(perPage:10,sort:FAVOURITES_DESC){nodes{id siteUrl name{full native}}}
            staffMedia(perPage:6,sort:POPULARITY_DESC){nodes{id type isAdult siteUrl title{romaji english native}}}
          }
        }
        """
        data = await self.client.request(query, {"search": search})
        result = _mapping(data.get("Staff"))
        if not result or not _positive_or_none(result.get("id")):
            raise ValueError("Seiyuu / staff tidak dijumpai.")
        return result

    async def find_anime(self, *, name: object | None = None, media_id: object | None = None) -> dict[str, Any]:
        if (name is None) == (media_id is None):
            raise ValueError("Pilih nama anime atau AniList ID.")
        fields = """
          id idMal type isAdult countryOfOrigin format status episodes duration season seasonYear
          averageScore popularity favourites source genres siteUrl
          title{romaji english native} coverImage{large}
          description(asHtml:false) studios(isMain:true){nodes{name}}
          nextAiringEpisode{airingAt episode timeUntilAiring}
        """
        if media_id is not None:
            query = f"query($id:Int!){{Media(id:$id,type:ANIME,isAdult:false){{{fields}}}}}"
            variables = {"id": _positive_id(media_id)}
        else:
            query = f"query($search:String!){{Media(search:$search,type:ANIME,isAdult:false){{{fields}}}}}"
            variables = {"search": _name(name)}
        data = await self.client.request(query, variables)
        media = _mapping(data.get("Media"))
        if not media or media.get("isAdult") is True or not _positive_or_none(media.get("id")):
            raise ValueError("Anime tidak dijumpai.")
        return media

    async def random_anime(
        self, *, genre: object = None, min_score: object = 60, status: object = None
    ) -> dict[str, Any]:
        score = 60 if min_score is None else min(100, max(0, _positive_score(min_score)))
        selected_genre = _name(genre) if genre else None
        selected_status = str(status or "").strip().upper() or None
        allowed_status = {"RELEASING", "FINISHED", "NOT_YET_RELEASED", "CANCELLED"}
        if selected_status and selected_status not in allowed_status:
            raise ValueError("Status anime tidak sah.")
        query = """
        query($genre:String,$score:Int!,$status:MediaStatus){
          Page(page:1,perPage:50){
            media(type:ANIME,isAdult:false,genre:$genre,averageScore_greater:$score,status:$status,sort:POPULARITY_DESC){
              id idMal isAdult format status episodes averageScore popularity favourites genres siteUrl
              title{romaji english native} coverImage{large}
              description(asHtml:false) season seasonYear nextAiringEpisode{airingAt episode}
            }
          }
        }
        """
        data = await self.client.request(query, {"genre": selected_genre, "score": score, "status": selected_status})
        page = data.get("Page")
        rows = page.get("media") if isinstance(page, Mapping) else []
        safe_rows = [
            dict(row) for row in rows
            if isinstance(row, Mapping) and row.get("isAdult") is not True and _positive_or_none(row.get("id"))
        ] if isinstance(rows, list) else []
        if not safe_rows:
            raise ValueError("Tiada anime yang sesuai dengan filter itu.")
        import random
        return random.choice(safe_rows)


def _positive_score(value: object) -> int:
    if isinstance(value, bool):
        raise ValueError("Minimum score mesti antara 0 hingga 100.")
    try:
        number = int(value)
    except (TypeError, ValueError, OverflowError) as error:
        raise ValueError("Minimum score mesti antara 0 hingga 100.") from error
    if not 0 <= number <= 100:
        raise ValueError("Minimum score mesti antara 0 hingga 100.")
    return number


def _positive_or_none(value: object) -> int | None:
    try:
        return _positive_id(value)
    except ValueError:
        return None


def _read_jikan(url: str) -> dict[str, Any]:
    request = Request(url, headers={"Accept": "application/json", "User-Agent": JIKAN_USER_AGENT})
    try:
        with urlopen(request, timeout=JIKAN_TIMEOUT_SECONDS) as response:
            payload = response.read(MAX_JIKAN_RESPONSE_BYTES + 1)
            if len(payload) > MAX_JIKAN_RESPONSE_BYTES:
                raise RuntimeError("Respons MyAnimeList melebihi had 2 MiB.")
            return _decode_json(payload, "MyAnimeList")
    except HTTPError as error:
        if error.code == 429:
            raise RuntimeError("MyAnimeList sedang mengehadkan carian. Cuba semula sebentar lagi.") from error
        raise RuntimeError(f"MyAnimeList API gagal ({error.code}).") from error
    except URLError as error:
        raise RuntimeError("MyAnimeList tidak dapat dicapai.") from error
    except TimeoutError as error:
        raise RuntimeError("Carian MyAnimeList tamat masa.") from error


class JikanClient:
    """Jikan v4 client with serialized requests and a conservative request interval."""

    def __init__(self, *, minimum_interval: float = JIKAN_MIN_INTERVAL_SECONDS) -> None:
        self._minimum_interval = max(0.25, min(float(minimum_interval), 3.0))
        self._lock = asyncio.Lock()
        self._last_request = 0.0

    async def _get(self, path: str, params: Mapping[str, object] | None = None) -> dict[str, Any]:
        query = urlencode({key: value for key, value in (params or {}).items() if value is not None})
        url = "https://api.jikan.moe/v4/" + path.lstrip("/")
        if query:
            url += "?" + query
        async with self._lock:
            delay = self._minimum_interval - (time.monotonic() - self._last_request)
            if delay > 0:
                await asyncio.sleep(delay)
            try:
                result = await asyncio.to_thread(_read_jikan, url)
            finally:
                self._last_request = time.monotonic()
        return result

    async def search_anime(self, name: object) -> dict[str, Any]:
        query = _name(name)
        body = await self._get("anime", {"q": query, "limit": 1, "sfw": "true"})
        rows = body.get("data")
        if not isinstance(rows, list) or not rows or not isinstance(rows[0], Mapping):
            raise ValueError("Anime tidak dijumpai di MyAnimeList.")
        return dict(rows[0])

    async def anime_by_id(self, mal_id: object) -> dict[str, Any]:
        identifier = _positive_id(mal_id)
        body = await self._get(f"anime/{identifier}/full")
        media = _mapping(body.get("data"))
        if not media or _positive_or_none(media.get("mal_id")) != identifier:
            raise ValueError("Data MyAnimeList tidak dijumpai.")
        return media


def duration_minutes(value: object) -> int | None:
    import re
    text = str(value or "")
    hours = re.search(r"([0-9]+)\s*hr", text, re.IGNORECASE)
    minutes = re.search(r"([0-9]+)\s*min", text, re.IGNORECASE)
    if not hours and not minutes:
        return None
    return int(hours.group(1) if hours else 0) * 60 + int(minutes.group(1) if minutes else 0)


def anime_from_mal(media: Mapping[str, Any]) -> dict[str, Any]:
    """Map Jikan's v4 fields to the AniList-shaped fields used by the card renderer."""
    status_map = {
        "Finished Airing": "FINISHED",
        "Currently Airing": "RELEASING",
        "Not yet aired": "NOT_YET_RELEASED",
    }
    return {
        "id": media.get("mal_id"),
        "idMal": media.get("mal_id"),
        "title": {
            "english": media.get("title_english") or media.get("title"),
            "romaji": media.get("title"),
            "native": media.get("title_japanese"),
        },
        "format": media.get("type"),
        "status": status_map.get(str(media.get("status") or ""), media.get("status")),
        "episodes": media.get("episodes"),
        "duration": duration_minutes(media.get("duration")),
        "season": media.get("season"),
        "seasonYear": media.get("year"),
        "studios": {"nodes": list(media.get("studios") or [])},
        "genres": [item.get("name") for item in media.get("genres") or [] if isinstance(item, Mapping)],
        "source": media.get("source"),
        "description": media.get("synopsis"),
        "averageScore": None,
        "popularity": media.get("members"),
        "favourites": media.get("favorites"),
        "siteUrl": media.get("url"),
        "coverImage": {"large": ((media.get("images") or {}).get("jpg") or {}).get("large_image_url")},
    }


class AnimeComparisonService:
    def __init__(
        self,
        anilist: AniListDiscovery | None = None,
        jikan: JikanClient | None = None,
    ) -> None:
        self.anilist = anilist or AniListDiscovery()
        self.jikan = jikan or JikanClient()

    async def compare(self, name: object) -> dict[str, Any]:
        search = _name(name)
        ani: dict[str, Any] | None = None
        mal: dict[str, Any] | None = None
        try:
            ani = await self.anilist.find_anime(name=search)
        except Exception:
            ani = None
        try:
            linked_id = _positive_or_none(ani.get("idMal")) if ani else None
            if linked_id:
                mal = await self.jikan.anime_by_id(linked_id)
            elif ani is None:
                mal = await self.jikan.search_anime(search)
        except Exception:
            mal = None
        if ani is None and mal is None:
            raise ValueError("Anime tidak dijumpai atau kedua-dua sumber belum tersedia. Cuba nama lain sebentar lagi.")
        if ani and mal and _positive_or_none(ani.get("idMal")) != _positive_or_none(mal.get("mal_id")):
            mal = None
        return {"ani": ani, "mal": mal, "malMapped": anime_from_mal(mal) if mal else None}
