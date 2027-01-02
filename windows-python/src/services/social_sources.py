"""Bounded social feed adapters for YouTube, Twitch and GitHub."""
from __future__ import annotations

import asyncio
import json
import re
import time
import xml.etree.ElementTree as ET
from collections.abc import Mapping
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlsplit, urlunsplit
from urllib.request import Request, urlopen

YOUTUBE_HOSTS = frozenset({"youtube.com", "www.youtube.com", "m.youtube.com", "youtu.be"})
TWITCH_HOSTS = frozenset({"twitch.tv", "www.twitch.tv", "m.twitch.tv"})
GITHUB_HOSTS = frozenset({"github.com", "www.github.com"})
USER_AGENT = "KirinBots/WindowsPython SocialFeed"
FEED_TIMEOUT_SECONDS = 15.0
API_TIMEOUT_SECONDS = 12.0
MAX_FEED_BYTES = 4 * 1024 * 1024
MAX_HTML_BYTES = 6 * 1024 * 1024
MAX_DESCRIPTION_LENGTH = 1900
ATOM = "{http://www.w3.org/2005/Atom}"
YOUTUBE_ATOM = "{http://www.youtube.com/xml/schemas/2015}"
MEDIA_RSS = "{http://search.yahoo.com/mrss/}"


class SocialSourceError(RuntimeError):
    """Social source network or payload error."""


def safe_http_url(value: object, *, hosts: frozenset[str] | set[str] | None = None) -> str | None:
    if not isinstance(value, str) or not value.strip() or len(value) > 2048:
        return None
    try:
        parts = urlsplit(value.strip())
        if parts.scheme.lower() != "https" or not parts.hostname:
            return None
        if parts.username or parts.password or parts.port:
            return None
        hostname = parts.hostname.lower().rstrip(".")
    except ValueError:
        return None
    if hosts is not None and hostname not in hosts:
        return None
    return urlunsplit(("https", hostname, parts.path or "/", parts.query, ""))


def parse_social_link(value: object) -> dict[str, str]:
    if not isinstance(value, str) or not value.strip():
        raise ValueError("Masukkan pautan YouTube, Twitch atau GitHub yang sah.")
    url = safe_http_url(value)
    if not url:
        raise ValueError("Pautan sumber mesti menggunakan HTTPS tanpa credential atau port tersuai.")
    parsed = urlsplit(url)
    host = parsed.hostname or ""
    segments = [item for item in parsed.path.split("/") if item]

    if host in YOUTUBE_HOSTS:
        if host == "youtu.be":
            raise ValueError("Gunakan pautan channel YouTube, bukan pautan video.")
        channel_match = re.fullmatch(r"channel/(UC[A-Za-z0-9_-]{20,30})", parsed.path.strip("/"))
        if channel_match:
            channel_id = channel_match.group(1)
            return {
                "type": "youtube",
                "source": channel_id,
                "url": f"https://www.youtube.com/channel/{channel_id}",
            }
        if segments and segments[0].startswith("@") and len(segments[0]) > 1:
            handle = segments[0][1:]
            if not re.fullmatch(r"[A-Za-z0-9._-]{3,50}", handle):
                raise ValueError("Handle channel YouTube tidak sah.")
            return {"type": "youtube", "source": url, "url": f"https://www.youtube.com/@{handle}"}
        if segments and segments[0] in {"c", "user"} and len(segments) >= 2:
            return {"type": "youtube", "source": url, "url": url}
        raise ValueError("Masukkan pautan channel YouTube (/channel/ID atau /@handle).")

    if host in TWITCH_HOSTS:
        login = segments[0].lower() if segments else ""
        if not re.fullmatch(r"[a-z0-9_]{4,25}", login) or login in {"directory", "downloads", "jobs", "p"}:
            raise ValueError("Pautan profil Twitch tidak sah.")
        return {"type": "twitch", "source": login, "url": f"https://www.twitch.tv/{login}"}

    if host in GITHUB_HOSTS:
        if len(segments) < 2:
            raise ValueError("Masukkan pautan repository GitHub, bukan profil sahaja.")
        owner = segments[0]
        repository = re.sub(r"\.git$", "", segments[1], flags=re.IGNORECASE)
        if not re.fullmatch(r"[A-Za-z0-9_.-]{1,100}", owner) or not re.fullmatch(r"[A-Za-z0-9_.-]{1,100}", repository):
            raise ValueError("Nama repository GitHub tidak sah.")
        slug = f"{owner}/{repository}"
        return {"type": "github", "source": slug, "url": f"https://github.com/{slug}"}

    raise ValueError("Sumber disokong: YouTube, Twitch dan GitHub.")


def _read_url(request: Request, *, timeout: float, maximum: int) -> bytes:
    try:
        with urlopen(request, timeout=timeout) as response:
            payload = response.read(maximum + 1)
            if len(payload) > maximum:
                raise SocialSourceError("Respons sumber sosial melebihi had saiz.")
            return payload
    except HTTPError as error:
        raise SocialSourceError(f"Sumber sosial memberi HTTP {error.code}.") from error
    except URLError as error:
        raise SocialSourceError(f"Sumber sosial tidak dapat dicapai: {error.reason}.") from error
    except TimeoutError as error:
        raise SocialSourceError("Permintaan sumber sosial tamat masa.") from error


def _text(node: ET.Element | None) -> str:
    if node is None:
        return ""
    return " ".join("".join(node.itertext()).split())


def _parse_date(value: object) -> int | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return int(parsed.timestamp() * 1000)
    except (TypeError, ValueError, OverflowError):
        try:
            return int(parsedate_to_datetime(value.strip()).timestamp() * 1000)
        except (TypeError, ValueError, OverflowError):
            return None


def _feed_items(payload: bytes, *, feed_type: str, repository: str = "") -> list[dict[str, Any]]:
    if b"<!DOCTYPE" in payload.upper() or b"<!ENTITY" in payload.upper():
        raise SocialSourceError("DTD/entity XML tidak dibenarkan dalam feed sosial.")
    try:
        root = ET.fromstring(payload)
    except ET.ParseError as error:
        raise SocialSourceError("Feed sosial bukan XML yang sah.") from error

    entries = root.findall(f"{ATOM}entry")
    if not entries:
        entries = root.findall("./channel/item")
    items: list[dict[str, Any]] = []
    for entry in entries[:100]:
        title = _text(entry.find(f"{ATOM}title")) or _text(entry.find("title")) or "Kemas kini baru"
        author = _text(entry.find(f"{ATOM}author/{ATOM}name")) or _text(entry.find("author")) or repository
        link = ""
        for candidate in entry.findall(f"{ATOM}link"):
            rel = candidate.attrib.get("rel", "alternate")
            if rel == "alternate" and candidate.attrib.get("href"):
                link = candidate.attrib["href"]
                break
        link = link or _text(entry.find("link"))
        published = (
            _text(entry.find(f"{ATOM}published"))
            or _text(entry.find(f"{ATOM}updated"))
            or _text(entry.find("pubDate"))
            or _text(entry.find("date"))
        )
        video_id = _text(entry.find(f"{YOUTUBE_ATOM}videoId"))
        if feed_type == "youtube" and not video_id and link:
            match = re.search(r"[?&]v=([A-Za-z0-9_-]{6,20})", link)
            video_id = match.group(1) if match else ""
        description = (
            _text(entry.find(f"{ATOM}content"))
            or _text(entry.find(f"{ATOM}summary"))
            or _text(entry.find("description"))
        )
        image = None
        if video_id:
            image = f"https://i.ytimg.com/vi/{video_id}/hqdefault.jpg"
        if not image:
            image_candidates = []
            for tag in ("enclosure", f"{MEDIA_RSS}content", f"{MEDIA_RSS}thumbnail", "image"):
                node = entry.find(tag)
                if node is not None:
                    image_candidates.extend((node.attrib.get("url"), node.attrib.get("href"), _text(node)))
            for candidate in image_candidates:
                image = safe_http_url(candidate)
                if image:
                    break
        safe_link = safe_http_url(link)
        if not safe_link:
            continue
        date = _parse_date(published)
        key = _text(entry.find(f"{ATOM}id")) or _text(entry.find("guid")) or safe_link
        items.append({
            "key": key[:240],
            "title": title[:1000],
            "author": author[:300],
            "link": safe_link,
            "date": date,
            "dateIso": published[:100],
            "description": description[:MAX_DESCRIPTION_LENGTH],
            "image": image,
        })
    items.sort(key=lambda item: item["date"] if item["date"] is not None else 0, reverse=True)
    return items


class SocialSourcesClient:
    """Resolve and poll supported social sources with bounded external I/O."""

    def __init__(self, *, twitch_client_id: str = "", twitch_client_secret: str = "") -> None:
        self.twitch_client_id = twitch_client_id.strip()
        self.twitch_client_secret = twitch_client_secret.strip()
        self._twitch_token = ""
        self._twitch_token_until = 0.0

    async def resolve_youtube(self, source: str) -> dict[str, str]:
        parsed = parse_social_link(source)
        if parsed["type"] != "youtube":
            raise ValueError("Pautan itu bukan channel YouTube.")
        if parsed["source"].startswith("UC"):
            return {
                "type": "youtube",
                "source": parsed["source"],
                "url": f"https://www.youtube.com/channel/{parsed['source']}",
            }
        url = parsed["source"]
        request = Request(url, headers={"user-agent": "Mozilla/5.0 " + USER_AGENT, "accept": "text/html"})
        payload = await asyncio.to_thread(_read_url, request, timeout=FEED_TIMEOUT_SECONDS, maximum=MAX_HTML_BYTES)
        html = payload.decode("utf-8", errors="replace")
        match = (
            re.search(r'"channelId"\s*:\s*"(UC[A-Za-z0-9_-]{20,30})"', html)
            or re.search(r'<meta\s+itemprop="channelId"\s+content="(UC[A-Za-z0-9_-]{20,30})"', html, re.IGNORECASE)
        )
        if not match:
            raise SocialSourceError("Channel ID YouTube tidak dapat dikesan daripada pautan tersebut.")
        channel_id = match.group(1)
        return {
            "type": "youtube",
            "source": channel_id,
            "url": f"https://www.youtube.com/channel/{channel_id}",
        }

    async def youtube_items(self, channel_id: str) -> list[dict[str, Any]]:
        if not re.fullmatch(r"UC[A-Za-z0-9_-]{20,30}", str(channel_id)):
            raise ValueError("YouTube channel ID tidak sah.")
        url = f"https://www.youtube.com/feeds/videos.xml?channel_id={quote(channel_id, safe='')}"
        request = Request(url, headers={"user-agent": USER_AGENT, "accept": "application/atom+xml, application/xml"})
        payload = await asyncio.to_thread(_read_url, request, timeout=FEED_TIMEOUT_SECONDS, maximum=MAX_FEED_BYTES)
        return _feed_items(payload, feed_type="youtube")

    async def github_items(self, repository: str) -> list[dict[str, Any]]:
        parts = str(repository).split("/")
        if len(parts) != 2 or not all(re.fullmatch(r"[A-Za-z0-9_.-]{1,100}", item) for item in parts):
            raise ValueError("Repository GitHub tidak sah.")
        url = f"https://github.com/{parts[0]}/{parts[1]}/releases.atom"
        request = Request(url, headers={"user-agent": USER_AGENT, "accept": "application/atom+xml, application/xml"})
        payload = await asyncio.to_thread(_read_url, request, timeout=FEED_TIMEOUT_SECONDS, maximum=MAX_FEED_BYTES)
        return _feed_items(payload, feed_type="github", repository=repository)

    async def _app_token(self) -> str:
        if not self.twitch_client_id or not self.twitch_client_secret:
            raise SocialSourceError("Isi TWITCH_CLIENT_ID dan TWITCH_CLIENT_SECRET dalam .env dahulu.")
        now = time.monotonic()
        if self._twitch_token and now < self._twitch_token_until:
            return self._twitch_token
        import urllib.parse
        url = "https://id.twitch.tv/oauth2/token"
        body = urllib.parse.urlencode({
            "client_id": self.twitch_client_id,
            "client_secret": self.twitch_client_secret,
            "grant_type": "client_credentials",
        }).encode("ascii")
        request = Request(url, data=body, headers={"content-type": "application/x-www-form-urlencoded", "user-agent": USER_AGENT})
        payload = await asyncio.to_thread(_read_url, request, timeout=API_TIMEOUT_SECONDS, maximum=64 * 1024)
        try:
            data = json.loads(payload.decode("utf-8"))
            token = str(data.get("access_token") or "")
            expires = int(data.get("expires_in") or 0)
        except (UnicodeError, json.JSONDecodeError, TypeError, ValueError) as error:
            raise SocialSourceError("Respons token Twitch tidak sah.") from error
        if not token or expires <= 60:
            raise SocialSourceError("Twitch tidak memulangkan access token yang sah.")
        self._twitch_token = token
        self._twitch_token_until = now + expires - 60
        return token

    async def twitch_live(self, login: str) -> list[dict[str, Any]]:
        normalized = str(login or "").strip().lower()
        if not re.fullmatch(r"[a-z0-9_]{4,25}", normalized):
            raise ValueError("Twitch username tidak sah.")
        token = await self._app_token()
        query = f"https://api.twitch.tv/helix/streams?user_login={quote(normalized, safe='')}"
        request = Request(query, headers={
            "Client-Id": self.twitch_client_id,
            "Authorization": f"Bearer {token}",
            "user-agent": USER_AGENT,
        })
        payload = await asyncio.to_thread(_read_url, request, timeout=API_TIMEOUT_SECONDS, maximum=512 * 1024)
        try:
            data = json.loads(payload.decode("utf-8"))
            streams = data.get("data")
        except (UnicodeError, json.JSONDecodeError, AttributeError) as error:
            raise SocialSourceError("Respons Twitch Helix tidak sah.") from error
        if not isinstance(streams, list) or not streams:
            return []
        live = streams[0]
        if not isinstance(live, Mapping):
            return []
        started = str(live.get("started_at") or "")
        date = _parse_date(started)
        image = str(live.get("thumbnail_url") or "")
        if "{width}" in image and "{height}" in image:
            image = image.replace("{width}", "1280").replace("{height}", "720")
            image += "?t=" + str(int(time.time()))
        return [{
            "key": str(live.get("id") or ""),
            "title": str(live.get("title") or "Live stream"),
            "author": str(live.get("user_name") or normalized),
            "link": f"https://www.twitch.tv/{normalized}",
            "date": date,
            "dateIso": started,
            "description": f"{live.get('game_name') or 'Streaming'} • {int(live.get('viewer_count') or 0)} penonton",
            "image": safe_http_url(image, hosts={"static-cdn.jtvnw.net"}),
        }]

    async def get_items(self, source: Mapping[str, Any]) -> list[dict[str, Any]]:
        kind = str(source.get("type") or "").lower()
        identifier = str(source.get("source") or "")
        if kind == "youtube":
            return await self.youtube_items(identifier)
        if kind == "github":
            return await self.github_items(identifier)
        if kind == "twitch":
            return await self.twitch_live(identifier)
        raise ValueError("Jenis sumber sosial tidak disokong.")
