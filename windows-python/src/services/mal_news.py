"""Bounded MyAnimeList RSS client and article metadata normalizer."""
from __future__ import annotations

import asyncio
import html
import re
import time
import xml.etree.ElementTree as ET
from collections import OrderedDict
from email.utils import parsedate_to_datetime
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

FEED_URL = "https://myanimelist.net/rss/news.xml"
USER_AGENT = "KirinBots/WindowsPython MyAnimeList RSS reader"
FETCH_TIMEOUT_SECONDS = 15.0
ARTICLE_TIMEOUT_SECONDS = 3.5
MAX_FEED_BYTES = 4 * 1024 * 1024
MAX_ARTICLE_BYTES = 2 * 1024 * 1024
CATCHUP_WINDOW_MS = 48 * 60 * 60 * 1000
TAG_CACHE_TTL_MS = 6 * 60 * 60 * 1000
TAG_CACHE_LIMIT = 300
THUMBNAIL_NAMESPACE = "{http://search.yahoo.com/mrss/}thumbnail"

TAG_GROUPS: dict[int, dict[str, Any]] = {
    1: {"name": "Anime", "emoji": "🔴", "color": 0xBE3A47, "tags": (
        "New Anime", "Preview", "Broadcast", "English Dub", "BD DVD", "More Info", "Screening",
    )},
    2: {"name": "Manga", "emoji": "🟡", "color": 0xEEB438, "tags": (
        "Adapts Manga", "Light Novels", "New Manga", "Series End", "Hiatus", "Special Chapter", "Adapts Novel",
    )},
    3: {"name": "People", "emoji": "🟢", "color": 0x3CBB32, "tags": (
        "Seiyuu", "Mangaka", "Life Event", "Staff", "Interview",
    )},
    4: {"name": "Music", "emoji": "🔵", "color": 0x3E5EA6, "tags": (
        "Musician", "New CD", "OP ED",
    )},
    5: {"name": "Events", "emoji": "🟣", "color": 0xBF3F93, "tags": (
        "Anime Expo", "Exhibition", "Interest", "Manga Awards", "Live", "Anime Awards",
        "People Awards", "Otakon", "Anime Festival Asia", "Comiket", "Wonder Festival",
        "Japan Expo", "AnimeJapan", "Machi Asobi", "Anime NYC", "Anime Central",
        "SMASH", "NYCC", "Jump Festa", "AOF",
    )},
    6: {"name": "Industry", "emoji": "⚪", "color": 0x787878, "tags": (
        "Anime Sales", "Licenses", "Manga Sales", "Music Sales", "Light Novel Sales",
        "First Volume Sales", "Live Action", "Magazines", "Companies", "KonoSugoi",
        "Yearly Rankings", "Crowdfunding", "Editorial",
    )},
}
_TAG_GROUP_BY_NAME = {
    name.casefold(): group
    for group, details in TAG_GROUPS.items()
    for name in details["tags"]
}
_TAG_BLOCK = re.compile(
    r"<(?:div|p)\b[^>]*class\s*=\s*(['\"])[^'\"]*\btags\b[^'\"]*\1[^>]*>([\s\S]*?)</(?:div|p)>",
    re.IGNORECASE,
)
_TAG_LINK = re.compile(r"<a\b([^>]*)>([\s\S]*?)</a>", re.IGNORECASE)
_CLASS_ATTRIBUTE = re.compile(r"\bclass\s*=\s*(['\"])(.*?)\1", re.IGNORECASE)
_TAG_GROUP = re.compile(r"(?:^|\s)tag-color([1-6])(?:\s|$)")


class MalNewsError(RuntimeError):
    """MAL RSS transport or payload error."""


def clean_text(value: object, *, limit: int = 12_000) -> str:
    text = str(value or "")
    text = re.sub(r"<(script|style)\b[^>]*>[\s\S]*?</\1>", " ", text, flags=re.IGNORECASE)
    text = re.sub(r"<[^>]+>", " ", text)
    text = html.unescape(text)
    text = re.sub(r"[\x00-\x1f\x7f]", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text[:limit]


def safe_web_url(value: object, *, max_length: int = 2048) -> str | None:
    if not isinstance(value, str) or not value.strip() or len(value) > max_length:
        return None
    try:
        parsed = urlsplit(value.strip())
        if parsed.scheme.lower() not in {"http", "https"} or not parsed.hostname:
            return None
        if parsed.username or parsed.password:
            return None
        _ = parsed.port
    except ValueError:
        return None
    return value.strip()


def article_url(value: object) -> str | None:
    candidate = safe_web_url(value)
    if not candidate:
        return None
    parsed = urlsplit(candidate)
    if parsed.hostname.casefold() not in {"myanimelist.net", "www.myanimelist.net"}:
        return None
    match = re.fullmatch(r"/news/(\d+)/?", parsed.path)
    if not match:
        return None
    return f"https://myanimelist.net/news/{match.group(1)}"


def parse_item_time(value: object) -> int | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = parsedate_to_datetime(value.strip())
        if parsed.tzinfo is None:
            from datetime import timezone
            parsed = parsed.replace(tzinfo=timezone.utc)
        return int(parsed.timestamp() * 1000)
    except (TypeError, ValueError, OverflowError):
        try:
            from datetime import datetime
            candidate = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
            return int(candidate.timestamp() * 1000)
        except (TypeError, ValueError, OverflowError):
            return None


def item_id(item: dict[str, Any]) -> str:
    return str(item.get("guid") or item.get("link") or f"{item.get('title', '')}:{item.get('pubDate', '')}")[:2048]


def normalize_tags(values: object) -> list[dict[str, Any]]:
    if isinstance(values, (str, dict)):
        values = [values]
    if not isinstance(values, list):
        return []
    output: list[dict[str, Any]] = []
    seen: set[str] = set()
    for value in values:
        if isinstance(value, str):
            name = clean_text(value, limit=80)
            explicit_group = 0
        elif isinstance(value, dict):
            name = clean_text(value.get("name") or value.get("_") or value.get("term"), limit=80)
            try:
                explicit_group = int(value.get("group") or 0)
            except (TypeError, ValueError, OverflowError):
                explicit_group = 0
        else:
            continue
        key = name.casefold()
        if not name or key in seen:
            continue
        group = explicit_group if explicit_group in TAG_GROUPS else _TAG_GROUP_BY_NAME.get(key, 0)
        if group == 0 and re.fullmatch(r"(spring|summer|fall|winter)\s+\d{4}", name, re.IGNORECASE):
            group = 1
        output.append({"name": name, "group": group})
        seen.add(key)
        if len(output) == 12:
            break
    return output


def tag_text(tags: object) -> str:
    normalized = normalize_tags(tags)
    return " · ".join(
        f"{TAG_GROUPS.get(item['group'], {}).get('emoji', '🏷️')} {item['name']}"
        for item in normalized
    )


def _extract_article_tags(payload: str) -> list[dict[str, Any]]:
    block = _TAG_BLOCK.search(payload)
    if not block:
        return []
    found: list[dict[str, Any]] = []
    for attributes, contents in _TAG_LINK.findall(block.group(2)):
        class_match = _CLASS_ATTRIBUTE.search(attributes)
        classes = class_match.group(2) if class_match else ""
        group_match = _TAG_GROUP.search(classes)
        raw_group = int(group_match.group(1)) if group_match else 0
        found.append({"name": clean_text(contents, limit=80), "group": raw_group})
    return normalize_tags(found)


def parse_rss(payload: bytes | str) -> list[dict[str, Any]]:
    raw = payload.encode("utf-8") if isinstance(payload, str) else bytes(payload)
    if len(raw) > MAX_FEED_BYTES:
        raise MalNewsError("MyAnimeList RSS melebihi had 4 MiB.")
    if b"<!DOCTYPE" in raw.upper() or b"<!ENTITY" in raw.upper():
        raise MalNewsError("DTD/entity XML tidak dibenarkan dalam RSS MAL.")
    try:
        root = ET.fromstring(raw)
    except ET.ParseError as error:
        raise MalNewsError("MyAnimeList RSS bukan XML yang sah.") from error
    items: list[dict[str, Any]] = []
    for node in root.findall("./channel/item"):
        title = clean_text(node.findtext("title") or "", limit=1000)
        link = str(node.findtext("link") or "").strip()
        guid = str(node.findtext("guid") or "").strip()
        encoded = node.findtext("{http://purl.org/rss/1.0/modules/content/}encoded")
        description = node.findtext("description") or encoded or ""
        published = node.findtext("pubDate") or node.findtext("date") or ""
        thumbnail_node = node.find(THUMBNAIL_NAMESPACE)
        thumbnail = (
            thumbnail_node.attrib.get("url", "")
            if thumbnail_node is not None else ""
        )
        categories = [clean_text(item.text or "", limit=80) for item in node.findall("category")]
        items.append({
            "title": title or "Berita anime terbaru",
            "link": link,
            "guid": guid,
            "description": clean_text(description, limit=12_000),
            "pubDate": published,
            "publishedAt": parse_item_time(published),
            "thumbnail": safe_web_url(thumbnail),
            "tags": normalize_tags(categories),
        })
        if len(items) >= 100:
            break
    items.sort(
        key=lambda item: item["publishedAt"] if item["publishedAt"] is not None else 0,
        reverse=True,
    )
    return items


def _read_url(request: Request, *, timeout: float, max_bytes: int) -> bytes:
    try:
        with urlopen(request, timeout=timeout) as response:
            payload = response.read(max_bytes + 1)
            if len(payload) > max_bytes:
                raise MalNewsError("Respons MyAnimeList melebihi had saiz.")
            return payload
    except HTTPError as error:
        raise MalNewsError(f"MyAnimeList gagal memberi respons ({error.code}).") from error
    except URLError as error:
        raise MalNewsError(f"MyAnimeList tidak dapat dicapai: {error.reason}.") from error
    except TimeoutError as error:
        raise MalNewsError("Permintaan MyAnimeList tamat masa.") from error


class MalNewsClient:
    """Fetch RSS articles and optionally enrich their MAL article tags."""

    def __init__(self) -> None:
        self._tag_cache: OrderedDict[str, tuple[int, list[dict[str, Any]]]] = OrderedDict()

    async def latest(self) -> list[dict[str, Any]]:
        request = Request(
            FEED_URL,
            headers={
                "accept": "application/rss+xml, application/xml, text/xml;q=0.9",
                "user-agent": USER_AGENT,
            },
        )
        payload = await asyncio.to_thread(
            _read_url, request, timeout=FETCH_TIMEOUT_SECONDS, max_bytes=MAX_FEED_BYTES
        )
        return parse_rss(payload)

    async def enrich(self, item: dict[str, Any]) -> dict[str, Any]:
        enriched = dict(item)
        existing = normalize_tags(item.get("tags") or item.get("categories"))
        if existing:
            enriched["tags"] = existing
            return enriched
        link = article_url(item.get("link")) or article_url(item.get("guid"))
        if not link:
            enriched["tags"] = []
            return enriched
        now = int(time.time() * 1000)
        cached = self._tag_cache.get(link)
        if cached and cached[0] > now:
            self._tag_cache.move_to_end(link)
            enriched["tags"] = cached[1]
            return enriched
        if cached:
            self._tag_cache.pop(link, None)
        request = Request(
            link,
            headers={"accept": "text/html", "user-agent": USER_AGENT},
        )
        tags: list[dict[str, Any]] = []
        try:
            payload = await asyncio.to_thread(
                _read_url, request, timeout=ARTICLE_TIMEOUT_SECONDS, max_bytes=MAX_ARTICLE_BYTES
            )
            tags = _extract_article_tags(payload.decode("utf-8", errors="replace"))
        except (MalNewsError, UnicodeError):
            tags = []
        ttl = TAG_CACHE_TTL_MS if tags else 2 * 60 * 1000
        self._tag_cache[link] = (now + ttl, tags)
        self._tag_cache.move_to_end(link)
        while len(self._tag_cache) > TAG_CACHE_LIMIT:
            self._tag_cache.popitem(last=False)
        enriched["tags"] = tags
        return enriched
