"""Public HTTPS-only RSS/Atom fetcher with bounded I/O and redirect checks."""
from __future__ import annotations

import asyncio
import ipaddress
import socket
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit, urlunsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from .social_sources import SocialSourceError, _feed_items

TIMEOUT_SECONDS = 15
MAX_BYTES = 4 * 1024 * 1024
MAX_REDIRECTS = 3


def normalize_public_feed_url(value: object) -> str:
    if not isinstance(value, str) or not value.strip() or len(value) > 2048:
        raise ValueError("Masukkan URL RSS/Atom yang sah.")
    try:
        parts = urlsplit(value.strip())
        if parts.scheme.lower() != "https" or not parts.hostname or parts.username or parts.password or parts.port is not None:
            raise ValueError("Feed RSS mesti HTTPS tanpa credential atau port tersuai.")
        host = parts.hostname.encode("idna").decode("ascii").lower().rstrip(".")
    except (UnicodeError, ValueError) as error:
        raise ValueError("URL RSS tidak sah.") from error
    if host == "localhost" or host.endswith((".localhost", ".local", ".internal", ".test")):
        raise ValueError("Alamat feed tempatan tidak dibenarkan.")
    try:
        addresses = [ipaddress.ip_address(host)]
    except ValueError:
        try:
            rows = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
        except OSError as error:
            raise ValueError("Host RSS tidak dapat disahkan melalui DNS.") from error
        addresses = []
        for row in rows:
            try:
                addresses.append(ipaddress.ip_address(row[4][0].split("%", 1)[0]))
            except (ValueError, IndexError):
                continue
    if not addresses or any(not address.is_global for address in addresses):
        raise ValueError("Feed RSS mesti menuju ke alamat IP awam.")
    netloc = f"[{host}]" if ":" in host else host
    return urlunsplit(("https", netloc, parts.path or "/", parts.query, ""))


class _PublicRedirectHandler(HTTPRedirectHandler):
    max_redirections = MAX_REDIRECTS
    max_repeats = 1

    def redirect_request(self, request, fp, code, message, headers, new_url):
        try:
            safe_url = normalize_public_feed_url(new_url)
        except ValueError as error:
            raise SocialSourceError("Redirect RSS ke destinasi bukan awam ditolak.") from error
        return super().redirect_request(request, fp, code, message, headers, safe_url)


def _download(url: str) -> bytes:
    safe_url = normalize_public_feed_url(url)
    request = Request(safe_url, headers={
        "user-agent": "KirinBots/WindowsPython RSS",
        "accept": "application/atom+xml, application/rss+xml, application/xml, text/xml",
    })
    try:
        with build_opener(_PublicRedirectHandler()).open(request, timeout=TIMEOUT_SECONDS) as response:
            normalize_public_feed_url(response.geturl())
            payload = response.read(MAX_BYTES + 1)
            if len(payload) > MAX_BYTES:
                raise SocialSourceError("Feed RSS melebihi had saiz 4 MiB.")
            return payload
    except HTTPError as error:
        raise SocialSourceError(f"Feed RSS memberi HTTP {error.code}.") from error
    except URLError as error:
        raise SocialSourceError("Feed RSS tidak dapat dicapai.") from error
    except TimeoutError as error:
        raise SocialSourceError("Permintaan feed RSS tamat masa.") from error
    except OSError as error:
        raise SocialSourceError("Sambungan feed RSS gagal.") from error


async def fetch_rss_items(url: str) -> list[dict[str, object]]:
    normalized = await asyncio.to_thread(normalize_public_feed_url, url)
    payload = await asyncio.to_thread(_download, normalized)
    return _feed_items(payload, feed_type="rss")
