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

    async def recent_schedules(self, *, now_seconds: int | None = None) -> list[dict[str, Any]]:
        import time

        now = int(time.time()) if now_seconds is None else int(now_seconds)
        start = now - CATCHUP_WINDOW_SECONDS
        end = now + 60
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
                    if airing_at > now + 30 or airing_at < start:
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
