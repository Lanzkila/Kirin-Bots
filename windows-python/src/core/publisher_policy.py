"""Safe URL classification and bounded preview extraction for automatic publishers."""
from __future__ import annotations

import html
import ipaddress
import re
import socket
from html.parser import HTMLParser
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urljoin, urlsplit, urlunsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

ADULT_PREVIEW_HOSTS = (
    "cosplaytele.com", "hentainexus.com", "hentaifox.com",
    "hentaimama.io", "hentaimama.com", "oppai.stream",
)
ADULT_AUTO_HOSTS = {
    "cosplay": ("cosplaytele.com",),
    "manga": ("hentainexus.com", "hentaifox.com"),
    "anime": ("hentaimama.io", "hentaimama.com", "oppai.stream"),
}
L4D2_HOSTS = ("steamcommunity.com", "gamemaps.com")
MAX_MESSAGE_URLS = 5
MAX_PREVIEW_BYTES = 1024 * 1024
MAX_REDIRECTS = 5
_PREVIEW_TIMEOUT = 7.0
_URL_RE = re.compile(r"https?://[^\s<>]+", re.IGNORECASE)
_L4D2_CHANNEL_RE = re.compile(r"l4d2|left[-_ ]?4[-_ ]?dead", re.IGNORECASE)


def safe_http_url(value: object, base: str | None = None) -> str | None:
    """Normalize HTTP(S) URLs and reject credentials, IP literals and local names."""
    raw = str(value or "").strip()
    if not raw:
        return None
    try:
        parsed = urlsplit(urljoin(base, raw) if base else raw)
        host = (parsed.hostname or "").rstrip(".").lower()
        if parsed.scheme.lower() not in {"http", "https"} or not host:
            return None
        if parsed.username is not None or parsed.password is not None:
            return None
        try:
            address = ipaddress.ip_address(host.strip("[]"))
        except ValueError:
            address = None
        if address is not None:
            return None
        if host in {"localhost", "localhost.localdomain"} or host.endswith((".localhost", ".local", ".internal", ".test", ".invalid")):
            return None
        port = parsed.port
        if port is not None and not 1 <= port <= 65535:
            return None
        netloc = host
        if ":" in host and not host.startswith("["):
            netloc = f"[{host}]"
        if port is not None:
            netloc = f"{netloc}:{port}"
        return urlunsplit((parsed.scheme.lower(), netloc, parsed.path or "/", parsed.query, parsed.fragment))
    except (TypeError, ValueError):
        return None


def allowed_host_root(hostname: object, allowed_hosts: tuple[str, ...] | list[str]) -> str | None:
    host = str(hostname or "").lower().rstrip(".")
    for raw in allowed_hosts:
        root = str(raw or "").lower().removeprefix("www.").rstrip(".")
        if root and (host == root or host == f"www.{root}" or host.endswith(f".{root}")):
            return root
    return None


def extract_urls(content: object, limit: int = MAX_MESSAGE_URLS) -> list[str]:
    """Return unique message URLs with common trailing punctuation removed."""
    if isinstance(limit, bool) or not isinstance(limit, int) or limit < 1:
        return []
    results: list[str] = []
    seen: set[str] = set()
    for raw in _URL_RE.findall(str(content or "")):
        candidate = raw.rstrip(")]}>.,!?;:'\"")
        normalized = safe_http_url(candidate)
        if normalized and normalized not in seen:
            seen.add(normalized)
            results.append(normalized)
            if len(results) >= min(limit, MAX_MESSAGE_URLS):
                break
    return results


def classify_adult_url(raw_url: object) -> str | None:
    normalized = safe_http_url(raw_url)
    if not normalized:
        return None
    host = urlsplit(normalized).hostname or ""
    for kind, roots in ADULT_AUTO_HOSTS.items():
        if allowed_host_root(host, roots):
            return kind
    return None


def classify_l4d2_url(raw_url: object) -> str | None:
    normalized = safe_http_url(raw_url)
    if not normalized:
        return None
    parsed = urlsplit(normalized)
    host = parsed.hostname or ""
    root = allowed_host_root(host, L4D2_HOSTS)
    if root == "steamcommunity.com":
        if "/sharedfiles/filedetails/" not in parsed.path:
            return None
        return "steam" if re.search(r"(?:^|&)id=\d+(?:&|$)", parsed.query) else None
    if root == "gamemaps.com":
        return "gamemaps"
    return None


def is_l4d2_channel_name(value: object) -> bool:
    return bool(_L4D2_CHANNEL_RE.search(str(value or "")))


class _PreviewParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.values: dict[str, str] = {}
        self.title_parts: list[str] = []
        self._inside_title = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = {str(key).lower(): str(value or "") for key, value in attrs}
        if tag.lower() == "title":
            self._inside_title = True
        elif tag.lower() == "meta":
            key = (values.get("property") or values.get("name") or values.get("itemprop") or "").lower()
            content = values.get("content", "").strip()
            if key and content and key not in self.values:
                self.values[key] = content
        elif tag.lower() == "link":
            rel = values.get("rel", "").lower().split()
            if "image_src" in rel and values.get("href") and "image_src" not in self.values:
                self.values["image_src"] = values["href"]

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() == "title":
            self._inside_title = False

    def handle_data(self, data: str) -> None:
        if self._inside_title:
            self.title_parts.append(data)

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.handle_starttag(tag, attrs)


def extract_page_info(document: str, final_url: str) -> dict[str, str]:
    parser = _PreviewParser()
    try:
        parser.feed(str(document or "")[:MAX_PREVIEW_BYTES])
        parser.close()
    except Exception:
        pass
    values = parser.values
    title_value = values.get("og:title") or values.get("twitter:title") or " ".join(parser.title_parts)
    description = values.get("og:description") or values.get("twitter:description") or values.get("description") or ""
    image_value = (
        values.get("og:image") or values.get("og:image:secure_url")
        or values.get("twitter:image") or values.get("twitter:image:src")
        or values.get("image_src") or ""
    )
    image_url = safe_http_url(html.unescape(image_value), final_url) if image_value else None
    return {
        "title": html.unescape(title_value).strip()[:250],
        "description": html.unescape(description).strip()[:900],
        "image": image_url or "",
    }


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req: Request, fp: Any, code: int, msg: str, headers: Any, newurl: str) -> None:
        return None


def _host_resolves_publicly(host: str, port: int) -> bool:
    try:
        rows = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except OSError:
        return False
    if not rows:
        return False
    for row in rows:
        try:
            address = ipaddress.ip_address(row[4][0].split("%", 1)[0])
        except ValueError:
            return False
        if not address.is_global:
            return False
    return True


def fetch_page_info(
    raw_url: object,
    allowed_hosts: tuple[str, ...] | list[str] = ADULT_PREVIEW_HOSTS,
    *,
    timeout: float = _PREVIEW_TIMEOUT,
    max_bytes: int = MAX_PREVIEW_BYTES,
) -> dict[str, str]:
    """Fetch only HTML from an allowlisted public host with bounded redirects/body."""
    current = safe_http_url(raw_url)
    if not current or not allowed_host_root(urlsplit(current).hostname, allowed_hosts):
        return {}
    source_root = allowed_host_root(urlsplit(current).hostname, allowed_hosts)
    opener = build_opener(_NoRedirect)
    for redirect_index in range(MAX_REDIRECTS + 1):
        parsed = urlsplit(current)
        port = parsed.port or (443 if parsed.scheme == "https" else 80)
        expected_port = 443 if parsed.scheme == "https" else 80
        if port != expected_port or not _host_resolves_publicly(parsed.hostname or "", port):
            return {}
        request_url = urlunsplit((parsed.scheme, parsed.netloc, parsed.path or "/", parsed.query, ""))
        request = Request(
            request_url,
            headers={
                "User-Agent": "KirinBots-Python-LinkPreview/1.0",
                "Accept": "text/html,application/xhtml+xml;q=0.9",
            },
            method="GET",
        )
        response = None
        try:
            response = opener.open(request, timeout=max(1.0, min(float(timeout), 15.0)))
        except HTTPError as error:
            if error.code not in {301, 302, 303, 307, 308}:
                error.close()
                return {}
            location = error.headers.get("Location")
            error.close()
            if not location or redirect_index >= MAX_REDIRECTS:
                return {}
            next_url = safe_http_url(location, current)
            if not next_url:
                return {}
            next_parts = urlsplit(next_url)
            if allowed_host_root(next_parts.hostname, allowed_hosts) != source_root:
                return {}
            if parsed.scheme == "https" and next_parts.scheme != "https":
                return {}
            current = next_url
            continue
        except (URLError, OSError, TimeoutError, ValueError):
            return {}

        try:
            content_type = str(response.headers.get("Content-Type", "")).lower()
            if response.status < 200 or response.status >= 300:
                return {}
            if "text/html" not in content_type and "application/xhtml+xml" not in content_type:
                return {}
            declared = response.headers.get("Content-Length")
            if declared:
                try:
                    if int(declared) > max_bytes:
                        return {}
                except ValueError:
                    return {}
            payload = response.read(max_bytes + 1)
            if len(payload) > max_bytes:
                return {}
            charset = response.headers.get_content_charset() or "utf-8"
            try:
                document = payload.decode(charset, errors="replace")
            except LookupError:
                document = payload.decode("utf-8", errors="replace")
            return extract_page_info(document, current)
        except (OSError, ValueError):
            return {}
        finally:
            response.close()
    return {}
