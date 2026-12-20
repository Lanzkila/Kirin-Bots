"""Async, bounded AniList GraphQL client used by the Discord anime feed."""
from __future__ import annotations

import asyncio
import json
from collections.abc import Mapping
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

API_URL = "https://graphql.anilist.co"
USER_AGENT = "KirinBots/WindowsPython AniList integration"
REQUEST_TIMEOUT_SECONDS = 15.0
MAX_RESPONSE_BYTES = 4 * 1024 * 1024
CATCHUP_WINDOW_SECONDS = 48 * 60 * 60
MAX_SCHEDULE_PAGES = 5
SCHEDULE_PAGE_SIZE = 50

INFO_FIELDS = """
id idMal type isAdult countryOfOrigin episodes duration format status siteUrl
title{romaji english native}
coverImage{large color}
description(asHtml:false) season seasonYear source genres
studios(isMain:true){nodes{name}}
"""

RECENT_SCHEDULE_QUERY = """
query($page:Int!,$from:Int!,$to:Int!){
  Page(page:$page,perPage:50){
    pageInfo{hasNextPage}
    airingSchedules(airingAt_greater:$from,airingAt_lesser:$to,sort:TIME){
      id airingAt episode
      media{
        %s
      }
    }
  }
}
""" % INFO_FIELDS

FIND_ANIME_QUERY = """
query($id:Int!){
  Media(id:$id,type:ANIME){
    id idMal type isAdult countryOfOrigin episodes siteUrl
    title{romaji english native}
    coverImage{large}
  }
}
"""


SEASONAL_QUERY = """
query($season:MediaSeason!,$year:Int!){
  Page(page:1,perPage:50){
    media(
      type:ANIME,
      season:$season,
      seasonYear:$year,
      countryOfOrigin:"JP",
      isAdult:false,
      sort:[POPULARITY_DESC,SCORE_DESC]
    ){
      id idMal format status episodes averageScore popularity siteUrl
      title{romaji english}
      coverImage{large color}
      nextAiringEpisode{airingAt episode}
    }
  }
}
"""

SEASON_SCHEDULE_QUERY = """
query($season:MediaSeason!,$year:Int!){
  Page(page:1,perPage:50){
    media(
      type:ANIME,
      season:$season,
      seasonYear:$year,
      countryOfOrigin:"JP",
      isAdult:false,
      sort:[POPULARITY_DESC,SCORE_DESC]
    ){
      id siteUrl format status
      title{romaji english}
      startDate{year month day}
      nextAiringEpisode{airingAt episode}
      airingSchedule(page:1,perPage:1){nodes{airingAt episode}}
    }
  }
}
"""

STUDIO_QUERY = """
query($name:String!){
  Studio(search:$name){
    id name isAnimationStudio siteUrl favourites
    media(page:1,perPage:25,sort:POPULARITY_DESC,isMain:true){
      nodes{
        id type isAdult format status season seasonYear siteUrl
        title{romaji english}
      }
    }
  }
}
"""

MANGA_QUERY = """
query($name:String!){
  Media(search:$name,type:MANGA,isAdult:false){
    id idMal type format status chapters volumes averageScore popularity siteUrl
    title{romaji english native}
    description(asHtml:false)
    genres
    startDate{year month day}
    endDate{year month day}
    coverImage{large color}
  }
}
"""

STAFF_QUERY = """
query($name:String!){
  Staff(search:$name){
    id siteUrl languageV2 primaryOccupations description
    name{full native}
    image{large}
    staffMedia(page:1,perPage:10,sort:POPULARITY_DESC){
      nodes{id type isAdult siteUrl title{romaji english}}
    }
  }
}
"""

TRENDING_QUERY = """
query($type:MediaType!){
  Page(page:1,perPage:15){
    media(type:$type,isAdult:false,sort:TRENDING_DESC){
      id type format status episodes chapters averageScore popularity trending siteUrl
      title{romaji english}
    }
  }
}
"""


def _validate_search_name(value: object) -> str:
    if not isinstance(value, str):
        raise ValueError("Nama carian AniList mesti berupa teks.")
    name = value.strip()
    if not name or len(name) > 80 or any(ord(char) < 32 for char in name):
        raise ValueError("Nama carian AniList mesti 1 hingga 80 aksara.")
    return name


def _validate_season_year(season: object, year: object) -> tuple[str, int]:
    normalized_season = str(season or "").strip().upper()
    if normalized_season not in {"WINTER", "SPRING", "SUMMER", "FALL"}:
        raise ValueError("Season mesti WINTER, SPRING, SUMMER atau FALL.")
    if isinstance(year, bool):
        raise ValueError("Tahun season tidak sah.")
    try:
        normalized_year = int(year)
    except (TypeError, ValueError, OverflowError) as error:
        raise ValueError("Tahun season tidak sah.") from error
    if not 1940 <= normalized_year <= 2100:
        raise ValueError("Tahun season mesti antara 1940 hingga 2100.")
    return normalized_season, normalized_year


class AniListError(RuntimeError):
    """AniList transport or API response error."""


def _read_response(request: Request, *, timeout: float = REQUEST_TIMEOUT_SECONDS) -> bytes:
    try:
        with urlopen(request, timeout=timeout) as response:
            payload = response.read(MAX_RESPONSE_BYTES + 1)
            if len(payload) > MAX_RESPONSE_BYTES:
                raise AniListError("Respons AniList melebihi had 4 MiB.")
            return payload
    except HTTPError as error:
        raise AniListError(f"AniList API gagal ({error.code}).") from error
    except URLError as error:
        raise AniListError(f"AniList tidak dapat dicapai: {error.reason}.") from error
    except TimeoutError as error:
        raise AniListError("Permintaan AniList tamat masa.") from error


def _decode_payload(payload: bytes) -> Mapping[str, Any]:
    try:
        parsed = json.loads(payload.decode("utf-8"))
    except (UnicodeError, json.JSONDecodeError) as error:
        raise AniListError("Respons AniList bukan JSON UTF-8 yang sah.") from error
    if not isinstance(parsed, Mapping):
        raise AniListError("Struktur respons AniList tidak sah.")
    errors = parsed.get("errors")
    if isinstance(errors, list) and errors:
        first = errors[0] if isinstance(errors[0], Mapping) else {}
        message = str(first.get("message") or "GraphQL error")
        raise AniListError(message[:300])
    data = parsed.get("data")
    if not isinstance(data, Mapping):
        raise AniListError("Respons AniList tidak mengandungi data GraphQL.")
    return data


def _safe_positive_int(value: object) -> int | None:
    if isinstance(value, bool):
        return None
    try:
        number = int(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return number if 0 < number <= 2_147_483_647 else None


class AniListClient:
    """Fetch AniList media metadata and recent Japanese airing schedules."""

    async def request(self, query: str, variables: Mapping[str, Any] | None = None) -> Mapping[str, Any]:
        payload = json.dumps(
            {"query": query, "variables": dict(variables or {})},
            ensure_ascii=False,
            allow_nan=False,
        ).encode("utf-8")
        request = Request(
            API_URL,
            data=payload,
            headers={
                "content-type": "application/json",
                "accept": "application/json",
                "user-agent": USER_AGENT,
            },
            method="POST",
        )
        response = await asyncio.to_thread(_read_response, request)
        return _decode_payload(response)

    async def find_anime(self, media_id: object) -> dict[str, Any] | None:
        identifier = _safe_positive_int(media_id)
        if identifier is None:
            raise ValueError("AniList ID mesti nombor positif yang sah.")
        data = await self.request(FIND_ANIME_QUERY, {"id": identifier})
        media = data.get("Media")
        return dict(media) if isinstance(media, Mapping) else None

    async def seasonal_anime(self, season: object, year: object) -> list[dict[str, Any]]:
        selected_season, selected_year = _validate_season_year(season, year)
        data = await self.request(SEASONAL_QUERY, {"season": selected_season, "year": selected_year})
        page = data.get("Page")
        media = page.get("media") if isinstance(page, Mapping) else []
        return [dict(item) for item in media if isinstance(item, Mapping)] if isinstance(media, list) else []

    async def season_schedule(self, season: object, year: object) -> list[dict[str, Any]]:
        selected_season, selected_year = _validate_season_year(season, year)
        data = await self.request(SEASON_SCHEDULE_QUERY, {"season": selected_season, "year": selected_year})
        page = data.get("Page")
        media = page.get("media") if isinstance(page, Mapping) else []
        return [dict(item) for item in media if isinstance(item, Mapping)] if isinstance(media, list) else []

    async def find_studio(self, name: object) -> dict[str, Any] | None:
        search = _validate_search_name(name)
        data = await self.request(STUDIO_QUERY, {"name": search})
        studio = data.get("Studio")
        return dict(studio) if isinstance(studio, Mapping) else None

    async def find_manga(self, name: object) -> dict[str, Any] | None:
        search = _validate_search_name(name)
        data = await self.request(MANGA_QUERY, {"name": search})
        media = data.get("Media")
        return dict(media) if isinstance(media, Mapping) else None

    async def find_staff(self, name: object) -> dict[str, Any] | None:
        search = _validate_search_name(name)
        data = await self.request(STAFF_QUERY, {"name": search})
        staff = data.get("Staff")
        return dict(staff) if isinstance(staff, Mapping) else None

    async def trending(self, media_type: object = "ANIME") -> list[dict[str, Any]]:
        selected_type = str(media_type or "ANIME").strip().upper()
        if selected_type not in {"ANIME", "MANGA"}:
            raise ValueError("Jenis trending mesti ANIME atau MANGA.")
        data = await self.request(TRENDING_QUERY, {"type": selected_type})
        page = data.get("Page")
        media = page.get("media") if isinstance(page, Mapping) else []
        return [dict(item) for item in media if isinstance(item, Mapping)] if isinstance(media, list) else []

    async def _schedules_between(
        self,
        *,
        start: int,
        end: int,
        minimum_airing_at: int,
        maximum_airing_at: int,
    ) -> list[dict[str, Any]]:
        schedules: list[dict[str, Any]] = []
        seen: set[str] = set()
        for page in range(1, MAX_SCHEDULE_PAGES + 1):
            data = await self.request(
                RECENT_SCHEDULE_QUERY,
                {"page": page, "from": start, "to": end},
            )
            page_data = data.get("Page")
            if not isinstance(page_data, Mapping):
                break
            rows = page_data.get("airingSchedules")
            if isinstance(rows, list):
                for raw in rows:
                    if not isinstance(raw, Mapping):
                        continue
                    schedule_id = _safe_positive_int(raw.get("id"))
                    airing_at = _safe_positive_int(raw.get("airingAt"))
                    episode = _safe_positive_int(raw.get("episode"))
                    media = raw.get("media")
                    if schedule_id is None or airing_at is None or episode is None or not isinstance(media, Mapping):
                        continue
                    media_id = _safe_positive_int(media.get("id"))
                    if media_id is None or media.get("isAdult") is True or media.get("countryOfOrigin") != "JP":
                        continue
                    if airing_at < minimum_airing_at or airing_at > maximum_airing_at:
                        continue
                    key = str(schedule_id)
                    if key in seen:
                        continue
                    clean_media = dict(media)
                    clean_media["id"] = media_id
                    schedules.append({
                        "id": schedule_id,
                        "airingAt": airing_at,
                        "episode": episode,
                        "media": clean_media,
                    })
                    seen.add(key)
            page_info = page_data.get("pageInfo")
            if not isinstance(page_info, Mapping) or page_info.get("hasNextPage") is not True:
                break
        schedules.sort(key=lambda item: (item["airingAt"], item["id"]))
        return schedules

    async def recent_schedules(self, *, now_seconds: int | None = None) -> list[dict[str, Any]]:
        import time

        now = int(time.time()) if now_seconds is None else int(now_seconds)
        start = now - CATCHUP_WINDOW_SECONDS
        return await self._schedules_between(
            start=start,
            end=now + 60,
            minimum_airing_at=start,
            maximum_airing_at=now + 30,
        )

    async def upcoming_schedules(
        self,
        hours: object = 24,
        *,
        now_seconds: int | None = None,
    ) -> list[dict[str, Any]]:
        """Return Japanese non-adult airing schedules in the next 1–168 hours."""
        if isinstance(hours, bool):
            raise ValueError("Tempoh mesti antara 1 hingga 168 jam.")
        try:
            window_hours = int(hours)
        except (TypeError, ValueError, OverflowError) as error:
            raise ValueError("Tempoh mesti antara 1 hingga 168 jam.") from error
        if window_hours < 1 or window_hours > 168 or str(window_hours) != str(hours).strip():
            raise ValueError("Tempoh mesti antara 1 hingga 168 jam.")

        import time

        now = int(time.time()) if now_seconds is None else int(now_seconds)
        end = now + window_hours * 3600
        return await self._schedules_between(
            start=now,
            end=end,
            minimum_airing_at=now,
            maximum_airing_at=end,
        )
