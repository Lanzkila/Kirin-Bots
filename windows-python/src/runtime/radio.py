"""Dedicated internet-radio runtime for the Windows Python bot.

Radio owns its FFmpeg source, station store, metadata reader and control panel.
Pycord exposes one VoiceClient per guild, so this runtime reuses an idle guild
VoiceClient and blocks Music Player audio operations until the radio stops.
"""
from __future__ import annotations

import asyncio
import ipaddress
import json
import logging
import os
import re
import secrets
import socket
import time
import unicodedata
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import urljoin, urlsplit, urlunsplit


MAX_STATIONS_PER_GUILD = 30
MAX_STORE_BYTES = 2 * 1024 * 1024
MAX_STATION_NAME = 50
MAX_URL_LENGTH = 2048
MAX_METADATA_INTERVAL = 10_000_000
MAX_METADATA_BLOCK = 255 * 16
MAX_METADATA_HISTORY = 5
MAX_ARTWORK_CACHE = 20
ARTWORK_LOOKUP_TIMEOUT = 7.0
MAX_RECONNECT_ATTEMPTS = 6
DEFAULT_RECONNECT_DELAY = 2.0
MAX_RECONNECT_DELAY = 30.0
_REDIRECT_STATUSES = frozenset({301, 302, 303, 307, 308})
_RESERVED_SUFFIXES = (".local", ".internal", ".lan", ".home", ".test", ".invalid", ".example")


def clean_text(value: object, limit: int = 450) -> str:
    """Normalize untrusted station metadata before displaying it in Discord."""
    text = re.sub(r"[\x00-\x1f\x7f]+", " ", str(value or ""))
    text = " ".join(text.split()).strip()
    return text[: max(0, int(limit))]


def _public_ip(value: object) -> bool:
    try:
        return ipaddress.ip_address(str(value).split("%", 1)[0]).is_global
    except ValueError:
        return False


async def validate_radio_url(value: object, *, lookup_host: Any = None) -> str:
    """Accept only public HTTP(S) endpoints and reject private/reserved DNS answers."""
    raw = str(value or "").strip()
    if not raw or len(raw) > MAX_URL_LENGTH:
        raise ValueError("URL radio kosong atau terlalu panjang.")

    try:
        parsed = urlsplit(raw)
        scheme = parsed.scheme.lower()
        host = (parsed.hostname or "").rstrip(".").lower()
        port = parsed.port
    except ValueError as error:
        raise ValueError("URL radio tidak sah. Gunakan URL HTTP atau HTTPS penuh.") from error

    if scheme not in {"http", "https"} or not host:
        raise ValueError("Radio hanya menerima URL HTTP atau HTTPS yang sah.")
    if parsed.username or parsed.password:
        raise ValueError("URL radio tidak boleh mengandungi username atau password.")
    if parsed.fragment:
        raise ValueError("Buang fragment (#...) daripada URL radio.")
    if host == "localhost" or host.endswith(".localhost") or host.endswith(_RESERVED_SUFFIXES):
        raise ValueError("Host radio tempatan atau reserved tidak dibenarkan.")

    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        if "." not in host:
            raise ValueError("Host radio mesti menggunakan domain awam yang lengkap.")
        try:
            if lookup_host is None:
                loop = asyncio.get_running_loop()
                records = await loop.getaddrinfo(
                    host,
                    port or (443 if scheme == "https" else 80),
                    type=socket.SOCK_STREAM,
                )
            else:
                result = lookup_host(host)
                records = await result if hasattr(result, "__await__") else result
        except (OSError, socket.gaierror, TimeoutError) as error:
            raise ValueError("Domain radio tidak dapat diselesaikan melalui DNS.") from error

        addresses: list[str] = []
        for record in records or ():
            if isinstance(record, str):
                addresses.append(record)
            elif isinstance(record, Mapping):
                candidate = record.get("address")
                if candidate:
                    addresses.append(str(candidate))
            elif isinstance(record, (tuple, list)) and len(record) >= 5:
                candidate = record[4][0] if record[4] else None
                if candidate:
                    addresses.append(str(candidate))
        if not addresses or any(not _public_ip(item) for item in addresses):
            raise ValueError("Domain radio mesti menyelesaikan kepada alamat IP awam sahaja.")
    else:
        if not address.is_global:
            raise ValueError("Alamat IP private, loopback atau reserved tidak dibenarkan.")

    return urlunsplit((scheme, parsed.netloc, parsed.path or "/", parsed.query, ""))


def parse_icy_metadata(block: bytes | bytearray | memoryview) -> dict[str, str] | None:
    """Parse a single ICY StreamTitle metadata block."""
    raw = bytes(block).decode("utf-8", errors="replace").replace("\x00", "").strip()
    match = re.search(
        r"""StreamTitle\s*=\s*(?:"((?:\\.|[^"])*)"|'((?:\\.|[^'])*)')""",
        raw,
        flags=re.IGNORECASE,
    )
    if not match:
        return None
    value = clean_text(match.group(1) if match.group(1) is not None else match.group(2))
    value = re.sub(r"""\\(['"\\])""", r"\1", value)
    if not value:
        return {"stream_title": "", "artist": "", "title": ""}
    split = re.match(r"^(.+?)\s+[-–—]\s+(.+)$", value)
    return {
        "stream_title": value,
        "artist": clean_text(split.group(1)) if split else "",
        "title": clean_text(split.group(2)) if split else "",
    }


def normalize_catalog_text(value: object) -> str:
    """Normalize artist and track names for exact iTunes catalogue matching."""
    normalized = unicodedata.normalize("NFKD", clean_text(value, 450))
    normalized = "".join(char for char in normalized if not unicodedata.combining(char))
    normalized = re.sub(r"\b(?:feat|ft)\.?\b.*$", "", normalized, flags=re.IGNORECASE)
    return re.sub(r"[\W_]+", "", normalized.casefold())


def is_trusted_artwork_url(value: object) -> bool:
    """Accept only HTTPS artwork hosted on Apple's static media CDN."""
    try:
        parsed = urlsplit(str(value or ""))
        host = (parsed.hostname or "").lower()
        return (
            parsed.scheme.lower() == "https"
            and bool(host)
            and not parsed.username
            and not parsed.password
            and (host == "mzstatic.com" or host.endswith(".mzstatic.com"))
            and len(str(value)) <= MAX_URL_LENGTH
        )
    except ValueError:
        return False


async def lookup_track_artwork(artist_value: object, title_value: object) -> dict[str, str] | None:
    """Find exact track artwork using the public iTunes Search API."""
    artist = clean_text(artist_value, 200)
    title = clean_text(title_value, 200)
    if not title or not normalize_catalog_text(title):
        return None

    try:
        import aiohttp
    except ImportError:
        return None

    params = {
        "term": f"{artist} {title}" if artist else title,
        "entity": "song",
        "limit": "15",
    }
    headers = {
        "Accept": "application/json",
        "User-Agent": "KirinRadio-Python/1.0",
    }
    expected_artist = normalize_catalog_text(artist)
    expected_title = normalize_catalog_text(title)
    timeout = aiohttp.ClientTimeout(total=ARTWORK_LOOKUP_TIMEOUT)

    try:
        async with aiohttp.ClientSession(timeout=timeout) as client:
            async with client.get(
                "https://itunes.apple.com/search",
                params=params,
                headers=headers,
            ) as response:
                if response.status < 200 or response.status >= 300:
                    return None
                payload = await response.json(content_type=None)

        results = payload.get("results", []) if isinstance(payload, dict) else []
        if not isinstance(results, list):
            return None
        for item in results[:15]:
            if not isinstance(item, dict):
                continue
            if normalize_catalog_text(item.get("trackName")) != expected_title:
                continue
            if expected_artist and normalize_catalog_text(item.get("artistName")) != expected_artist:
                continue
            artwork_url = item.get("artworkUrl100")
            if not is_trusted_artwork_url(artwork_url):
                continue

            parsed = urlsplit(str(artwork_url))
            artwork_path = re.sub(r"/100x100bb(?=\.|/|$)", "/600x600bb", parsed.path, flags=re.IGNORECASE)
            return {
                "url": urlunsplit((parsed.scheme, parsed.netloc, artwork_path, parsed.query, "")),
                "album": clean_text(item.get("collectionName"), 200),
                "artist": clean_text(item.get("artistName"), 200),
                "title": clean_text(item.get("trackName"), 200),
            }
    except asyncio.CancelledError:
        raise
    except Exception:
        return None
    return None


def parse_icy_station_info(headers: Mapping[str, object]) -> dict[str, Any] | None:
    """Extract the standard ICY station response headers."""
    values = {str(key).lower(): value for key, value in headers.items()}
    name = clean_text(values.get("icy-name"), 300)
    genre = clean_text(values.get("icy-genre"), 300)
    description = clean_text(values.get("icy-description"), 300)
    bitrate_match = re.search(r"\d{1,4}", clean_text(values.get("icy-br"), 20))
    bitrate = int(bitrate_match.group(0)) if bitrate_match else 0
    bitrate = bitrate if 8 <= bitrate <= 10_000 else 0
    if not any((name, genre, description, bitrate)):
        return None
    return {"name": name, "genre": genre, "description": description, "bitrate": bitrate}


class RadioStationStore:
    """Atomic per-guild persistent store for named internet-radio stations."""

    def __init__(self, file_path: Path | str) -> None:
        import threading

        self.path = Path(file_path)
        self._lock = threading.RLock()
        self._store = self._load()

    def _load(self) -> dict[str, Any]:
        try:
            if self.path.stat().st_size > MAX_STORE_BYTES:
                raise ValueError("Fail stesen radio melebihi had saiz.")
            parsed = json.loads(self.path.read_text(encoding="utf-8"))
            if parsed.get("version") != 1 or not isinstance(parsed.get("guilds"), dict):
                raise ValueError("Format simpanan stesen radio tidak disokong.")
            guilds: dict[str, list[dict[str, str]]] = {}
            for guild_id, raw_items in parsed["guilds"].items():
                if not isinstance(raw_items, list):
                    continue
                items: list[dict[str, str]] = []
                for item in raw_items[:MAX_STATIONS_PER_GUILD]:
                    if not isinstance(item, Mapping):
                        continue
                    station_id = str(item.get("id") or "").strip()
                    name = clean_text(item.get("name"), MAX_STATION_NAME)
                    url = str(item.get("url") or "").strip()
                    if re.fullmatch(r"[a-f0-9]{8}", station_id) and name and url and len(url) <= MAX_URL_LENGTH:
                        items.append({"id": station_id, "name": name, "url": url})
                if items:
                    guilds[str(guild_id)] = items
            return {"version": 1, "guilds": guilds}
        except FileNotFoundError:
            return {"version": 1, "guilds": {}}
        except (OSError, ValueError, TypeError, json.JSONDecodeError):
            logging.getLogger(__name__).exception("[Radio] Simpanan stesen tidak dapat dibaca.")
            return {"version": 1, "guilds": {}}

    def _save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temp_path = self.path.with_name(
            self.path.name + f".{os.getpid()}.{secrets.token_hex(6)}.tmp"
        )
        try:
            temp_path.write_text(
                json.dumps(self._store, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            os.replace(temp_path, self.path)
        except OSError as error:
            try:
                temp_path.unlink(missing_ok=True)
            except OSError:
                pass
            raise RuntimeError(f"Simpanan stesen radio gagal dikemas kini: {error}") from error

    def list(self, guild_id: object) -> list[dict[str, str]]:
        with self._lock:
            return [dict(item) for item in self._store["guilds"].get(str(guild_id), [])]

    def add(self, guild_id: object, name: object, url: str) -> dict[str, str]:
        gid = str(guild_id or "").strip()
        station_name = clean_text(name, MAX_STATION_NAME)
        if not gid:
            raise ValueError("Server tidak sah.")
        if not station_name:
            raise ValueError("Nama stesen mesti antara 1 hingga 50 aksara.")
        with self._lock:
            items = self._store["guilds"].setdefault(gid, [])
            if len(items) >= MAX_STATIONS_PER_GUILD:
                raise ValueError(f"Hanya {MAX_STATIONS_PER_GUILD} stesen dibenarkan bagi setiap server.")
            if any(item["url"] == url for item in items):
                raise ValueError("URL radio itu sudah berada dalam senarai.")
            station_id = secrets.token_hex(4)
            while any(item["id"] == station_id for item in items):
                station_id = secrets.token_hex(4)
            station = {"id": station_id, "name": station_name, "url": url}
            items.append(station)
            try:
                self._save()
            except Exception:
                items.pop()
                if not items:
                    self._store["guilds"].pop(gid, None)
                raise
            return dict(station)

    def remove(self, guild_id: object, station_id: object) -> dict[str, str] | None:
        gid = str(guild_id or "")
        wanted = str(station_id or "").strip().lower()
        with self._lock:
            items = self._store["guilds"].get(gid, [])
            index = next((i for i, item in enumerate(items) if item["id"].lower() == wanted), -1)
            if index < 0:
                return None
            removed = items.pop(index)
            if not items:
                self._store["guilds"].pop(gid, None)
            try:
                self._save()
            except Exception:
                self._store["guilds"].setdefault(gid, []).insert(index, removed)
                raise
            return dict(removed)


@dataclass(slots=True)
class RadioSession:
    guild: Any
    voice: Any
    station: dict[str, Any]
    voice_channel_id: str
    owned_connection: bool
    volume: float = 0.7
    muted: bool = False
    status: str = "CONNECTING"
    live_since: float = 0.0
    metadata: dict[str, str] | None = None
    station_info: dict[str, Any] | None = None
    metadata_status: str = "checking"
    history: list[dict[str, Any]] = field(default_factory=list)
    artwork: dict[str, str] | None = None
    artwork_status: str = "unavailable"
    artwork_request_key: str = ""
    artwork_generation: int = 0
    artwork_cache: dict[str, dict[str, str] | None] = field(default_factory=dict)
    artwork_task: asyncio.Task[Any] | None = None
    panel_message: Any = None
    source: Any = None
    generation: int = 0
    stopping: bool = False
    reconnect_task: asyncio.Task[Any] | None = None
    metadata_task: asyncio.Task[Any] | None = None
    manual_reconnect: bool = False


class RadioPanelView:
    """Five-button, single-row radio control view."""

    def __init__(self, runtime: "RadioRuntime", session: RadioSession, *, stopped: bool = False) -> None:
        self.runtime = runtime
        self.session = session
        self.view = runtime.discord.ui.View(timeout=None)
        style = runtime.discord.ButtonStyle
        buttons = (
            ("pause", "Resume" if session.status == "PAUSED" else "Pause",
             style.success if session.status == "PAUSED" else style.primary),
            ("volume_down", "Vol −", style.secondary),
            ("volume_up", "Vol +", style.secondary),
            ("mute", "Unmute" if session.muted else "Mute",
             style.success if session.muted else style.secondary),
            ("stop", "Stop", style.danger),
        )
        for action, label, button_style in buttons:
            button = runtime.discord.ui.Button(
                label=label,
                style=button_style,
                custom_id=f"kirin_radio_py:{action}:{session.guild.id}",
                row=0,
                disabled=stopped,
            )

            async def callback(interaction: Any, selected: str = action) -> None:
                await runtime.handle_button(interaction, selected)

            button.callback = callback
            self.view.add_item(button)


class RadioRuntime:
    """Own radio station storage, FFmpeg playback, metadata and its Discord panel."""

    def __init__(
        self,
        station_file: Path | str,
        *,
        ffmpeg_path: str = "ffmpeg",
        queue: Any = None,
        music_player: Any = None,
        discord_module: Any = None,
        lookup_host: Any = None,
        artwork_lookup: Any = None,
        logger: logging.Logger | None = None,
    ) -> None:
        self.store = RadioStationStore(station_file)
        self.ffmpeg_path = str(ffmpeg_path or "ffmpeg")
        self.queue = queue
        self.music_player = music_player
        self.discord = discord_module
        self.lookup_host = lookup_host
        self.artwork_lookup = artwork_lookup or lookup_track_artwork
        self.logger = logger or logging.getLogger(__name__)
        self.sessions: dict[str, RadioSession] = {}
        self._starting: set[str] = set()
        self._locks: dict[str, asyncio.Lock] = {}
        self._tasks: set[asyncio.Task[Any]] = set()
        if music_player is not None:
            setter = getattr(music_player, "set_external_audio_guard", None)
            if callable(setter):
                setter(self.is_active)

    def is_active(self, guild_id: object) -> bool:
        gid = str(guild_id or "")
        return gid in self.sessions or gid in self._starting

    def stations(self, guild_id: object) -> list[dict[str, str]]:
        return self.store.list(guild_id)

    async def add_station(self, guild_id: object, name: object, url: object) -> dict[str, str]:
        safe_url = await validate_radio_url(url, lookup_host=self.lookup_host)
        return await asyncio.to_thread(self.store.add, guild_id, name, safe_url)

    def remove_station(self, guild_id: object, station_id: object) -> dict[str, str] | None:
        return self.store.remove(guild_id, station_id)

    async def _resolve_station(self, guild_id: object, source: object) -> dict[str, Any]:
        raw = str(source or "").strip()
        if not raw:
            raise ValueError("Masukkan URL stream HTTP/HTTPS atau Station ID.")
        if re.match(r"^https?://", raw, flags=re.IGNORECASE):
            safe_url = await validate_radio_url(raw, lookup_host=self.lookup_host)
            host = urlsplit(safe_url).hostname or "stream"
            display_host = host[: MAX_STATION_NAME - 7]
            return {
                "id": None,
                "name": clean_text("Radio: " + display_host, MAX_STATION_NAME),
                "url": safe_url,
                "temporary": True,
            }
        station = next(
            (item for item in self.store.list(guild_id) if item["id"].lower() == raw.lower()),
            None,
        )
        if station is None:
            raise ValueError("Station ID tidak dijumpai. Gunakan /radio list atau masukkan URL stream penuh.")
        station["url"] = await validate_radio_url(station["url"], lookup_host=self.lookup_host)
        station["temporary"] = False
        return station

    @staticmethod
    def _connected(voice: Any) -> bool:
        method = getattr(voice, "is_connected", None)
        return bool(method()) if callable(method) else voice is not None

    @staticmethod
    def _is_playing(voice: Any) -> bool:
        method = getattr(voice, "is_playing", None)
        return bool(method()) if callable(method) else False

    @staticmethod
    def _is_paused(voice: Any) -> bool:
        method = getattr(voice, "is_paused", None)
        return bool(method()) if callable(method) else False

    @staticmethod
    def _manage_guild(member: Any) -> bool:
        permissions = getattr(member, "guild_permissions", None)
        if permissions is None:
            permissions = getattr(member, "permissions", None)
        return bool(getattr(permissions, "manage_guild", False))

    async def _voice_context(self, context: Any) -> tuple[Any, Any, Any]:
        guild = getattr(context, "guild", None)
        member = getattr(context, "author", None) or getattr(context, "user", None)
        channel = getattr(getattr(member, "voice", None), "channel", None)
        if guild is None or member is None:
            raise ValueError("Radio hanya boleh digunakan dalam server.")
        if channel is None:
            raise ValueError("Masuk voice channel dahulu.")
        return guild, member, channel

    async def _check_music_idle(self, guild: Any) -> None:
        if self.queue is not None:
            snapshot = await self.queue.snapshot(guild.id)
            if snapshot.get("current") is not None or snapshot.get("queue"):
                raise RuntimeError("Hentikan Music Player dan kosongkan queue sebelum memulakan Radio.")
        voice = getattr(guild, "voice_client", None)
        if self._connected(voice) and (self._is_playing(voice) or self._is_paused(voice)):
            raise RuntimeError("Voice channel masih digunakan oleh audio lain. Hentikan Music Player dahulu.")

    async def play(self, context: Any, source: object) -> RadioSession:
        guild, _member, channel = await self._voice_context(context)
        gid = str(guild.id)
        lock = self._locks.setdefault(gid, asyncio.Lock())
        async with lock:
            if self.is_active(gid):
                raise RuntimeError("Radio sudah aktif dalam server ini.")
            self._starting.add(gid)
            try:
                await self._check_music_idle(guild)
                station = await self._resolve_station(gid, source)
                permissions_for = getattr(channel, "permissions_for", None)
                if callable(permissions_for):
                    permissions = permissions_for(getattr(guild, "me", None))
                    if permissions is not None:
                        if not getattr(permissions, "connect", False):
                            raise PermissionError("Bot memerlukan permission Connect dalam voice channel.")
                        if not getattr(permissions, "speak", False):
                            raise PermissionError("Bot memerlukan permission Speak dalam voice channel.")

                voice = getattr(guild, "voice_client", None)
                owned_connection = False
                if self._connected(voice):
                    current_channel = getattr(voice, "channel", None)
                    if str(getattr(current_channel, "id", "")) != str(channel.id):
                        raise RuntimeError("Bot sudah berada dalam voice channel lain. Gunakan channel yang sama.")
                else:
                    if voice is not None:
                        await voice.disconnect(force=True)
                    voice = await channel.connect(timeout=20.0, reconnect=True)
                    owned_connection = True
                    change_voice_state = getattr(guild, "change_voice_state", None)
                    if callable(change_voice_state):
                        await change_voice_state(channel=channel, self_deaf=True)

                if not self._connected(voice):
                    raise RuntimeError("Sambungan voice Discord tidak berjaya.")

                session = RadioSession(
                    guild=guild,
                    voice=voice,
                    station=station,
                    voice_channel_id=str(channel.id),
                    owned_connection=owned_connection,
                )
                self.sessions[gid] = session
                if self.music_player is not None:
                    cancel_idle = getattr(self.music_player, "_cancel_idle", None)
                    if callable(cancel_idle):
                        cancel_idle(gid)
                try:
                    self._start_audio(session)
                except Exception:
                    self.sessions.pop(gid, None)
                    if owned_connection and self._connected(voice):
                        await voice.disconnect(force=True)
                    raise
                self._start_metadata_reader(session)
                return session
            finally:
                self._starting.discard(gid)

    def _make_source(self, session: RadioSession) -> Any:
        discord = self.discord
        if discord is None:
            try:
                import discord as discord
            except ImportError as error:
                raise RuntimeError('Pycord belum dipasang. Pasang dengan python -m pip install -e ".[voice]".') from error
        ffmpeg_type = getattr(discord, "FFmpegPCMAudio", None)
        volume_type = getattr(discord, "PCMVolumeTransformer", None)
        if not callable(ffmpeg_type) or not callable(volume_type):
            raise RuntimeError("Pycord tidak menyediakan FFmpegPCMAudio atau PCMVolumeTransformer.")
        before_options = (
            "-nostdin -reconnect 1 -reconnect_streamed 1 "
            "-reconnect_delay_max 10 -rw_timeout 15000000 "
            "-protocol_whitelist http,https,tcp,tls,crypto"
        )
        raw = ffmpeg_type(
            session.station["url"],
            executable=self.ffmpeg_path,
            before_options=before_options,
            options="-vn -sn -dn -loglevel error",
        )
        return volume_type(raw, volume=0.0 if session.muted else session.volume)

    def _start_audio(self, session: RadioSession) -> None:
        gid = str(session.guild.id)
        if session.stopping or self.sessions.get(gid) is not session:
            raise RuntimeError("Sesi Radio sudah tamat.")
        if not self._connected(session.voice):
            raise RuntimeError("Voice connection terputus.")
        if self._is_playing(session.voice) or self._is_paused(session.voice):
            raise RuntimeError("Voice channel sedang memainkan audio lain.")
        source = self._make_source(session)
        loop = asyncio.get_running_loop()
        generation = session.generation

        def after(error: Exception | None) -> None:
            try:
                loop.call_soon_threadsafe(self._after_audio, gid, generation, error)
            except RuntimeError:
                cleanup = getattr(source, "cleanup", None)
                if callable(cleanup):
                    cleanup()

        session.source = source
        try:
            session.voice.play(source, after=after)
        except Exception:
            session.source = None
            cleanup = getattr(source, "cleanup", None)
            if callable(cleanup):
                cleanup()
            raise
        session.status = "LIVE"
        session.live_since = session.live_since or time.time()
        self._schedule_panel_update(session)

    def _after_audio(self, guild_id: str, generation: int, error: Exception | None) -> None:
        session = self.sessions.get(guild_id)
        if session is None or session.stopping or session.generation != generation:
            return
        source = session.source
        session.source = None
        cleanup = getattr(source, "cleanup", None)
        if callable(cleanup):
            try:
                cleanup()
            except Exception:
                self.logger.debug("[Radio] AudioSource cleanup selepas tamat gagal.", exc_info=True)
        if error is not None:
            self.logger.warning("[Radio] Audio stream terhenti untuk guild %s: %s", guild_id, error)
        if session.manual_reconnect or session.reconnect_task is not None:
            return
        task = asyncio.create_task(
            self._reconnect_after_failure(session),
            name=f"kirin-radio-reconnect-{guild_id}",
        )
        session.reconnect_task = task
        self._track_task(task)

    async def _reconnect_after_failure(self, session: RadioSession) -> None:
        delay = DEFAULT_RECONNECT_DELAY
        try:
            for attempt in range(1, MAX_RECONNECT_ATTEMPTS + 1):
                if session.stopping or self.sessions.get(str(session.guild.id)) is not session:
                    return
                session.status = "RECONNECTING"
                self._schedule_panel_update(session)
                await asyncio.sleep(delay)
                try:
                    voice = getattr(session.guild, "voice_client", None)
                    channel = self._find_voice_channel(session.guild, session.voice_channel_id)
                    if channel is None:
                        raise RuntimeError("Voice channel radio tidak lagi wujud.")
                    if self._connected(voice):
                        current_channel = getattr(voice, "channel", None)
                        if str(getattr(current_channel, "id", "")) != session.voice_channel_id:
                            mover = getattr(voice, "move_to", None)
                            if callable(mover):
                                await mover(channel)
                            else:
                                await voice.disconnect(force=True)
                                voice = await channel.connect(timeout=20.0, reconnect=True)
                                session.owned_connection = True
                    else:
                        voice = await channel.connect(timeout=20.0, reconnect=True)
                        session.owned_connection = True
                    session.voice = voice
                    session.generation += 1
                    self._start_audio(session)
                    return
                except Exception as error:
                    self.logger.warning(
                        "[Radio] Reconnect guild %s gagal (%d/%d): %s",
                        session.guild.id, attempt, MAX_RECONNECT_ATTEMPTS, error,
                    )
                    delay = min(delay * 2, MAX_RECONNECT_DELAY)
            session.status = "STOPPED"
            await self._finish_session(session, stopped_panel=True)
        except asyncio.CancelledError:
            raise
        finally:
            if session.reconnect_task is asyncio.current_task():
                session.reconnect_task = None

    @staticmethod
    def _find_voice_channel(guild: Any, channel_id: str) -> Any:
        getter = getattr(guild, "get_channel", None)
        if callable(getter) and channel_id.isdigit():
            channel = getter(int(channel_id))
            if channel is not None:
                return channel
        return next(
            (channel for channel in (getattr(guild, "channels", ()) or ())
             if str(getattr(channel, "id", "")) == channel_id),
            None,
        )

    async def reconnect(self, guild_id: object) -> RadioSession:
        gid = str(guild_id or "")
        session = self.sessions.get(gid)
        if session is None or session.stopping:
            raise ValueError("Tiada sesi radio aktif untuk reconnect.")
        task = session.reconnect_task
        if task is not None and task is not asyncio.current_task() and not task.done():
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
            session.reconnect_task = None
        session.manual_reconnect = True
        session.generation += 1
        try:
            if self._connected(session.voice) and (self._is_playing(session.voice) or self._is_paused(session.voice)):
                session.voice.stop()
                await asyncio.sleep(0.15)
            voice = getattr(session.guild, "voice_client", None)
            channel = self._find_voice_channel(session.guild, session.voice_channel_id)
            if channel is None:
                raise RuntimeError("Voice channel radio tidak lagi wujud.")
            if self._connected(voice):
                current_channel = getattr(voice, "channel", None)
                if str(getattr(current_channel, "id", "")) != session.voice_channel_id:
                    mover = getattr(voice, "move_to", None)
                    if callable(mover):
                        await mover(channel)
                    else:
                        await voice.disconnect(force=True)
                        voice = await channel.connect(timeout=20.0, reconnect=True)
                        session.owned_connection = True
            else:
                voice = await channel.connect(timeout=20.0, reconnect=True)
                session.owned_connection = True
            session.voice = voice
            session.status = "RECONNECTING"
            self._start_audio(session)
            self._schedule_panel_update(session)
            return session
        finally:
            session.manual_reconnect = False

    def _start_metadata_reader(self, session: RadioSession) -> None:
        task = session.metadata_task
        if task is not None and not task.done():
            task.cancel()
        task = asyncio.create_task(
            self._metadata_loop(session),
            name=f"kirin-radio-metadata-{session.guild.id}",
        )
        session.metadata_task = task
        self._track_task(task)

    async def _metadata_loop(self, session: RadioSession) -> None:
        """Read ICY metadata separately from FFmpeg without sharing its audio stream."""
        try:
            import aiohttp
        except ImportError:
            session.metadata_status = "unsupported"
            self._schedule_panel_update(session)
            return

        timeout = aiohttp.ClientTimeout(total=None, connect=15, sock_read=None)
        try:
            async with aiohttp.ClientSession(timeout=timeout) as client:
                url = session.station["url"]
                for redirect_count in range(5):
                    if session.stopping:
                        return
                    await validate_radio_url(url, lookup_host=self.lookup_host)
                    async with client.get(
                        url,
                        headers={"Icy-MetaData": "1", "User-Agent": "KirinRadio-Python/1.0"},
                        allow_redirects=False,
                    ) as response:
                        if response.status in _REDIRECT_STATUSES:
                            location = response.headers.get("Location")
                            if not location or redirect_count >= 4:
                                raise RuntimeError("Had redirect metadata radio dicapai.")
                            url = urljoin(url, location)
                            continue
                        if response.status < 200 or response.status >= 300:
                            raise RuntimeError(f"Metadata radio HTTP {response.status}.")
                        session.station_info = parse_icy_station_info(response.headers)
                        try:
                            interval = int(response.headers.get("icy-metaint", "0"))
                        except (TypeError, ValueError):
                            interval = 0
                        if interval < 1 or interval > MAX_METADATA_INTERVAL:
                            session.metadata_status = "unsupported"
                            self._schedule_panel_update(session)
                            return
                        session.metadata_status = "listening"
                        self._schedule_panel_update(session)
                        while not session.stopping:
                            await response.content.readexactly(interval)
                            length_units = (await response.content.readexactly(1))[0]
                            block_size = length_units * 16
                            if not block_size:
                                continue
                            if block_size > MAX_METADATA_BLOCK:
                                raise RuntimeError("Blok metadata ICY melebihi had.")
                            metadata = parse_icy_metadata(await response.content.readexactly(block_size))
                            if metadata and metadata.get("stream_title"):
                                self._accept_metadata(session, metadata)
                        return
        except asyncio.CancelledError:
            raise
        except Exception as error:
            if not session.stopping:
                session.metadata_status = "unavailable"
                self.logger.debug(
                    "[Radio] Metadata ICY tidak tersedia untuk %s: %s",
                    session.station["name"], error,
                )
                self._schedule_panel_update(session)

    def _accept_metadata(self, session: RadioSession, metadata: dict[str, str]) -> None:
        session.metadata = metadata
        self._update_track_artwork(session, metadata)
        title = metadata["stream_title"]
        previous = session.history[0]["stream_title"] if session.history else None
        if title and title != previous:
            session.history.insert(0, {
                "stream_title": title,
                "artist": metadata.get("artist", ""),
                "title": metadata.get("title", ""),
                "seen_at": time.time(),
            })
            del session.history[MAX_METADATA_HISTORY:]
        self._schedule_panel_update(session)

    def _update_track_artwork(self, session: RadioSession, metadata: dict[str, str]) -> None:
        artist = clean_text(metadata.get("artist"), 200)
        title = clean_text(metadata.get("title") or metadata.get("stream_title"), 200)
        cache_key = f"{normalize_catalog_text(artist)}\0{normalize_catalog_text(title)}" if title else ""

        if not cache_key or not normalize_catalog_text(title):
            session.artwork_generation += 1
            session.artwork_request_key = ""
            session.artwork = None
            session.artwork_status = "unavailable"
            previous_task = session.artwork_task
            if previous_task is not None and not previous_task.done():
                previous_task.cancel()
            session.artwork_task = None
            self._schedule_panel_update(session)
            return

        if session.artwork_request_key == cache_key:
            return

        session.artwork_request_key = cache_key
        session.artwork_generation += 1
        generation = session.artwork_generation
        previous_task = session.artwork_task
        if previous_task is not None and not previous_task.done():
            previous_task.cancel()
        session.artwork_task = None

        if cache_key in session.artwork_cache:
            session.artwork = session.artwork_cache[cache_key]
            session.artwork_status = "available" if session.artwork else "not_found"
            self._schedule_panel_update(session)
            return

        session.artwork = None
        session.artwork_status = "searching"
        self._schedule_panel_update(session)
        task = asyncio.create_task(
            self._resolve_track_artwork(session, generation, cache_key, artist, title),
            name=f"kirin-radio-artwork-{session.guild.id}",
        )
        session.artwork_task = task
        self._track_task(task)

    async def _resolve_track_artwork(
        self,
        session: RadioSession,
        generation: int,
        cache_key: str,
        artist: str,
        title: str,
    ) -> None:
        try:
            result = await self.artwork_lookup(artist, title)
            current = (
                not session.stopping
                and self.sessions.get(str(session.guild.id)) is session
                and session.artwork_generation == generation
            )
            if not current:
                return

            artwork = None
            if isinstance(result, Mapping) and is_trusted_artwork_url(result.get("url")):
                artwork = {
                    "url": str(result["url"]),
                    "album": clean_text(result.get("album"), 200),
                    "artist": clean_text(result.get("artist") or artist, 200),
                    "title": clean_text(result.get("title") or title, 200),
                }
            session.artwork_cache[cache_key] = artwork
            while len(session.artwork_cache) > MAX_ARTWORK_CACHE:
                session.artwork_cache.pop(next(iter(session.artwork_cache)))
            session.artwork = artwork
            session.artwork_status = "available" if artwork else "not_found"
            self._schedule_panel_update(session)
        except asyncio.CancelledError:
            raise
        except Exception as error:
            self.logger.debug("[Radio] Artwork track tidak dapat dicari: %s", error)
            if (
                not session.stopping
                and self.sessions.get(str(session.guild.id)) is session
                and session.artwork_generation == generation
            ):
                session.artwork_cache[cache_key] = None
                session.artwork = None
                session.artwork_status = "not_found"
                self._schedule_panel_update(session)
        finally:
            if session.artwork_task is asyncio.current_task():
                session.artwork_task = None

    def _track_task(self, task: asyncio.Task[Any]) -> None:
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)
        task.add_done_callback(self._report_task)

    def _report_task(self, task: asyncio.Task[Any]) -> None:
        if task.cancelled():
            return
        error = task.exception()
        if error is not None:
            self.logger.error(
                "[Radio] Background task gagal.",
                exc_info=(type(error), error, error.__traceback__),
            )

    def _schedule_panel_update(self, session: RadioSession) -> None:
        if session.panel_message is None or session.stopping:
            return
        try:
            task = asyncio.create_task(
                self._update_panel(session),
                name=f"kirin-radio-panel-{session.guild.id}",
            )
        except RuntimeError:
            return
        self._track_task(task)

    async def _update_panel(self, session: RadioSession, *, stopped: bool = False) -> None:
        message = session.panel_message
        if message is None:
            return
        embed, view = self.panel_payload(session, stopped=stopped)
        try:
            await message.edit(embed=embed, view=view)
        except Exception as error:
            if getattr(error, "status", None) == 404 or getattr(error, "code", None) == 10008:
                session.panel_message = None
            else:
                self.logger.debug("[Radio] Panel gagal dikemas kini: %s", error)

    def panel_payload(self, session: RadioSession, *, stopped: bool = False) -> tuple[Any, Any]:
        discord = self.discord
        if discord is None:
            try:
                import discord as discord
            except ImportError as error:
                raise RuntimeError("Pycord belum dipasang.") from error
        status = "SESI TAMAT" if stopped else session.status
        volume_text = "MUTED" if session.muted else f"{round(session.volume * 100)}%"
        current = session.metadata
        if current and current.get("artist") and current.get("title"):
            now_playing = f"**{current['artist'][:300]}**\n{current['title'][:400]}"
        elif current and current.get("stream_title"):
            now_playing = current["stream_title"][:450]
        elif stopped:
            now_playing = "Tiada metadata lagu direkodkan."
        elif session.metadata_status == "checking":
            now_playing = "Mencari metadata ICY..."
        elif session.metadata_status == "listening":
            now_playing = "Menunggu tajuk lagu..."
        elif session.metadata_status == "unsupported":
            now_playing = "Metadata tidak tersedia"
        else:
            now_playing = "Metadata belum tersedia"

        host = urlsplit(session.station["url"]).netloc or "Stream radio"
        if stopped:
            connection = (
                "Bersambung · sedia untuk Music Player"
                if self._connected(session.voice)
                else "Terputus"
            )
            description = (
                f"**{session.station['name']}**\n\n"
                "### Sesi radio tamat\n"
                "Radio dihentikan dan sesi audio ditutup.\n\n"
                f"🔈 <#{session.voice_channel_id}> • {connection}"
            )
        else:
            description = f"**{session.station['name']}**\nRadio internet • Dedicated playback"

        embed = discord.Embed(
            title="KIRIN RADIO • SESSION ENDED" if stopped else "KIRIN RADIO • LIVE PLAYER",
            description=description,
            colour=0x747F8D if stopped else (0x57F287 if status == "LIVE" else 0xFAA61A),
        )
        started = f"<t:{int(session.live_since)}:R>" if session.live_since else "Belum LIVE"
        embed.add_field(name="STATUS", value=status, inline=True)
        embed.add_field(name="VOLUME", value=volume_text, inline=True)
        embed.add_field(name="LIVE SINCE", value=started, inline=True)
        embed.add_field(name="VOICE CHANNEL", value=f"<#{session.voice_channel_id}>", inline=True)
        embed.add_field(name="STREAM SOURCE", value=host[:1024], inline=True)
        station_label = (
            "Direct Stream"
            if session.station.get("temporary")
            else f"Saved Station · ID: {session.station.get('id')}"
        )
        embed.add_field(name="STATION", value=station_label, inline=True)
        embed.add_field(
            name="LAST TRACK" if stopped else "NOW PLAYING",
            value=now_playing,
            inline=False,
        )

        info = session.station_info or {}
        info_lines = []
        if info.get("name") and info["name"] != session.station["name"]:
            info_lines.append(f"**Name:** {clean_text(info['name'])}")
        if info.get("genre"):
            info_lines.append(f"**Genre:** {clean_text(info['genre'])}")
        if info.get("bitrate"):
            info_lines.append(f"**Bitrate:** {int(info['bitrate'])} kbps")
        if info.get("description"):
            info_lines.append(f"**Info:** {clean_text(info['description'])}")
        if info_lines:
            embed.add_field(name="STATION INFO", value="\n".join(info_lines)[:1024], inline=False)

        history_lines = []
        for index, item in enumerate(session.history[:MAX_METADATA_HISTORY], 1):
            label = (
                f"{item['artist']} — {item['title']}"
                if item.get("artist") and item.get("title")
                else item.get("stream_title", "")
            )
            seen_at = int(item.get("seen_at") or 0)
            relative = f" · <t:{seen_at}:R>" if seen_at else ""
            history_lines.append(f"**{index}.** {clean_text(label)}{relative}")
        embed.add_field(
            name="RECENT TRACKS · LAST 5",
            value="\n".join(history_lines)[:1024] if history_lines else "Belum ada rekod lagu.",
            inline=False,
        )
        if session.artwork and is_trusted_artwork_url(session.artwork.get("url")):
            embed.set_thumbnail(url=session.artwork["url"])

        embed.set_footer(
            text=(
                "Kirin Radio • Sesi tamat • Gunakan /radio play untuk mula semula"
                if stopped
                else "Kirin Radio • Panel kawalan khas radio • Tidak berkongsi kawalan Music Player"
            )
        )
        from datetime import datetime, timezone
        embed.timestamp = datetime.now(timezone.utc)
        view = RadioPanelView(self, session, stopped=stopped).view
        return embed, view

    async def set_panel_message(self, guild_id: object, message: Any) -> bool:
        session = self.sessions.get(str(guild_id))
        if session is None or message is None:
            return False
        session.panel_message = message
        await self._update_panel(session)
        return True

    async def _private_interaction_error(self, interaction: Any, content: str) -> None:
        response = getattr(interaction, "response", None)
        done_method = getattr(response, "is_done", None)
        done = bool(done_method()) if callable(done_method) else False
        allowed_type = getattr(self.discord, "AllowedMentions", None)
        allowed = allowed_type.none() if allowed_type is not None else None
        payload = {"content": content, "ephemeral": True}
        if allowed is not None:
            payload["allowed_mentions"] = allowed
        if not done and response is not None:
            await response.send_message(**payload)
        else:
            await interaction.followup.send(**payload)

    async def handle_button(self, interaction: Any, action: str) -> None:
        gid = str(getattr(interaction, "guild_id", None) or getattr(getattr(interaction, "guild", None), "id", ""))
        session = self.sessions.get(gid)
        if (
            session is None
            or session.panel_message is None
            or str(getattr(session.panel_message, "id", "")) != str(getattr(getattr(interaction, "message", None), "id", ""))
        ):
            await self._private_interaction_error(interaction, "Panel radio ini sudah tamat atau bukan panel yang aktif.")
            return
        member = getattr(interaction, "user", None)
        member_channel = getattr(getattr(member, "voice", None), "channel", None)
        in_same_voice = str(getattr(member_channel, "id", "")) == session.voice_channel_id
        if not in_same_voice and not self._manage_guild(member):
            await self._private_interaction_error(
                interaction,
                "Masuk voice channel radio yang sama atau gunakan permission Manage Server.",
            )
            return

        try:
            if action == "stop":
                response = getattr(interaction, "response", None)
                done_method = getattr(response, "is_done", None)
                if response is not None and not (done_method() if callable(done_method) else False):
                    await response.defer()
                await self.stop(gid)
                return
            if action == "pause":
                if session.status == "PAUSED":
                    if not self._is_paused(session.voice):
                        raise RuntimeError("Radio tidak berada dalam keadaan pause.")
                    session.voice.resume()
                    session.status = "LIVE"
                else:
                    if not self._is_playing(session.voice):
                        raise RuntimeError("Radio belum boleh dipause sekarang.")
                    session.voice.pause()
                    session.status = "PAUSED"
            elif action == "volume_down":
                session.volume = max(0.0, round(session.volume - 0.1, 2))
                self._apply_volume(session)
            elif action == "volume_up":
                session.volume = min(1.5, round(session.volume + 0.1, 2))
                self._apply_volume(session)
            elif action == "mute":
                session.muted = not session.muted
                self._apply_volume(session)
            else:
                raise ValueError("Kawalan radio tidak dikenali.")
            embed, view = self.panel_payload(session)
            await interaction.response.edit_message(embed=embed, view=view)
        except Exception as error:
            await self._private_interaction_error(interaction, f"Kawalan Radio gagal: {str(error)[:400]}")

    @staticmethod
    def _apply_volume(session: RadioSession) -> None:
        if session.source is not None and hasattr(session.source, "volume"):
            session.source.volume = 0.0 if session.muted else session.volume

    async def _authorized_context(self, context: Any, session: RadioSession, action: str) -> None:
        member = getattr(context, "author", None) or getattr(context, "user", None)
        member_channel = getattr(getattr(member, "voice", None), "channel", None)
        in_same_voice = str(getattr(member_channel, "id", "")) == session.voice_channel_id
        if not in_same_voice and not self._manage_guild(member):
            raise PermissionError(
                f"Masuk voice channel radio yang sama atau gunakan permission Manage Server untuk {action}."
            )

    async def stop(self, guild_id: object) -> bool:
        gid = str(guild_id or "")
        session = self.sessions.get(gid)
        if session is None:
            return False
        await self._finish_session(session, stopped_panel=True)
        return True

    async def _finish_session(self, session: RadioSession, *, stopped_panel: bool) -> None:
        gid = str(session.guild.id)
        if session.stopping:
            return
        session.stopping = True
        session.generation += 1
        session.artwork_generation += 1
        session.status = "STOPPED"
        for task in (session.metadata_task, session.reconnect_task, session.artwork_task):
            if task is not None and task is not asyncio.current_task() and not task.done():
                task.cancel()
        voice = session.voice
        if self._connected(voice) and (self._is_playing(voice) or self._is_paused(voice)):
            try:
                voice.stop()
            except Exception:
                self.logger.debug("[Radio] VoiceClient.stop gagal semasa cleanup.", exc_info=True)
        cleanup = getattr(session.source, "cleanup", None)
        if callable(cleanup):
            try:
                cleanup()
            except Exception:
                self.logger.debug("[Radio] AudioSource cleanup gagal.", exc_info=True)
        session.source = None
        if session.owned_connection and self._connected(voice):
            try:
                await voice.disconnect(force=True)
            except Exception:
                self.logger.warning("[Radio] Voice disconnect gagal untuk guild %s.", gid, exc_info=True)
        if self.sessions.get(gid) is session:
            self.sessions.pop(gid, None)
        if stopped_panel and session.panel_message is not None:
            try:
                embed, view = self.panel_payload(session, stopped=True)
                await session.panel_message.edit(embed=embed, view=view)
            except Exception:
                self.logger.debug("[Radio] Panel STOPPED tidak dapat dikemas kini.", exc_info=True)
        await asyncio.gather(
            *(
                task for task in (session.metadata_task, session.reconnect_task, session.artwork_task)
                if task is not None and task is not asyncio.current_task()
            ),
            return_exceptions=True,
        )

    async def on_voice_state_update(self, member: Any, before: Any, after: Any) -> None:
        for session in tuple(self.sessions.values()):
            bot_member = getattr(session.guild, "me", None)
            if bot_member is None or str(getattr(member, "id", "")) != str(getattr(bot_member, "id", "")):
                continue
            after_channel = getattr(after, "channel", None)
            if str(getattr(after_channel, "id", "")) != session.voice_channel_id:
                if session.reconnect_task is None and not session.stopping:
                    self._after_audio(
                        str(session.guild.id),
                        session.generation,
                        RuntimeError("Voice state berubah"),
                    )
            return

    async def shutdown(self) -> None:
        sessions = tuple(self.sessions.values())
        await asyncio.gather(
            *(self._finish_session(session, stopped_panel=False) for session in sessions),
            return_exceptions=True,
        )
        for task in tuple(self._tasks):
            if task is not asyncio.current_task() and not task.done():
                task.cancel()
        if self._tasks:
            await asyncio.gather(*self._tasks, return_exceptions=True)
        self._tasks.clear()


async def _ctx_reply(context: Any, content: str, *, ephemeral: bool = True) -> None:
    if bool(getattr(context, "is_app", False)):
        responder = getattr(context, "respond", None)
        if callable(responder):
            await responder(content=content, ephemeral=ephemeral)
            return
    sender = getattr(context, "send", None) or getattr(context, "reply", None)
    if not callable(sender):
        raise RuntimeError("Discord context tidak menyediakan kaedah reply.")
    await sender(content)


def register_radio_commands(
    bot: Any,
    bridge: Any,
    runtime: RadioRuntime,
    *,
    discord_module: Any,
    logger: logging.Logger | None = None,
) -> None:
    """Register slash/prefix radio group commands matching the Node.js interface."""
    resolved_logger = logger or logging.getLogger(__name__)

    async def command_error(context: Any, error: Exception) -> None:
        resolved_logger.info("[Radio] Command ditolak/gagal: %s", error)
        await _ctx_reply(context, f"❌ {error}")

    def require_manage_guild(context: Any) -> None:
        member = getattr(context, "author", None) or getattr(context, "user", None)
        if not runtime._manage_guild(member):
            raise PermissionError("Command ini memerlukan permission Manage Server.")

    @bot.bridge_group(
        name="radio",
        description="Radio internet LIVE dan pengurusan stesen",
        invoke_without_command=True,
    )
    async def radio_group(context: Any) -> None:
        await _ctx_reply(
            context,
            "Kirin Radio: /radio list, /radio play, /radio nowplaying, /radio reconnect, /radio stop, /radio add dan /radio remove.",
        )

    @radio_group.command(name="list", description="Lihat senarai stesen radio server")
    async def radio_list(context: Any) -> None:
        try:
            guild = getattr(context, "guild", None)
            if guild is None:
                raise ValueError("Senarai radio hanya tersedia dalam server.")
            stations = runtime.stations(guild.id)
            content = (
                "\n\n".join(
                    f"**{index}. {item['name']}**\nID: {item['id']}"
                    for index, item in enumerate(stations, 1)
                )
                if stations else
                "Belum ada stesen radio. Admin boleh gunakan /radio add."
            )
            await _ctx_reply(context, content)
        except Exception as error:
            await command_error(context, error)

    @radio_group.command(name="play", description="Mainkan URL stream atau Station ID")
    @bridge.bridge_option(
        "source", str,
        description="URL HTTP/HTTPS atau Station ID daripada /radio add",
        min_length=1,
        max_length=2048,
    )
    async def radio_play(context: Any, source: str) -> None:
        try:
            if bool(getattr(context, "is_app", False)):
                defer = getattr(context, "defer", None)
                if callable(defer):
                    await defer()
            session = await runtime.play(context, source)
            embed, view = runtime.panel_payload(session)
            sender = getattr(context, "send", None)
            if not callable(sender):
                raise RuntimeError("Discord context tidak menyediakan kaedah menghantar panel.")
            message = await sender(embed=embed, view=view)
            await runtime.set_panel_message(session.guild.id, message)
        except Exception as error:
            await command_error(context, error)

    @radio_group.command(name="nowplaying", description="Lihat status radio semasa")
    async def radio_nowplaying(context: Any) -> None:
        try:
            guild = getattr(context, "guild", None)
            session = runtime.sessions.get(str(getattr(guild, "id", "")))
            if session is None:
                await _ctx_reply(context, "Tiada stesen radio sedang dimainkan.")
                return
            embed, _view = runtime.panel_payload(session)
            await context.send(embed=embed)
        except Exception as error:
            await command_error(context, error)

    @radio_group.command(name="reconnect", description="Sambung semula stream radio aktif")
    async def radio_reconnect(context: Any) -> None:
        try:
            guild = getattr(context, "guild", None)
            session = runtime.sessions.get(str(getattr(guild, "id", "")))
            if session is None:
                raise ValueError("Tiada sesi radio aktif untuk reconnect.")
            await runtime._authorized_context(context, session, "reconnect")
            if bool(getattr(context, "is_app", False)):
                defer = getattr(context, "defer", None)
                if callable(defer):
                    await defer(ephemeral=True)
            await runtime.reconnect(guild.id)
            await _ctx_reply(context, "Sambungan radio berjaya dimulakan semula.")
        except Exception as error:
            await command_error(context, error)

    @radio_group.command(name="stop", description="Hentikan radio dan sesi voice")
    async def radio_stop(context: Any) -> None:
        try:
            guild = getattr(context, "guild", None)
            session = runtime.sessions.get(str(getattr(guild, "id", "")))
            if session is None:
                await _ctx_reply(context, "Tiada radio sedang dimainkan.")
                return
            await runtime._authorized_context(context, session, "menghentikan radio")
            await runtime.stop(guild.id)
            await _ctx_reply(context, "Radio dihentikan.")
        except Exception as error:
            await command_error(context, error)

    @radio_group.command(name="add", description="Simpan stesen radio untuk server ini")
    @bridge.bridge_option("name", str, description="Nama stesen radio", min_length=1, max_length=50)
    @bridge.bridge_option("url", str, description="URL HTTP/HTTPS stream sebenar", min_length=1, max_length=2048)
    async def radio_add(context: Any, name: str, url: str) -> None:
        try:
            require_manage_guild(context)
            guild = getattr(context, "guild", None)
            if guild is None:
                raise ValueError("Stesen radio hanya boleh disimpan dalam server.")
            station = await runtime.add_station(guild.id, name, url)
            await _ctx_reply(context, f"Stesen **{station['name']}** disimpan. ID: {station['id']}.")
        except Exception as error:
            await command_error(context, error)

    @radio_group.command(name="remove", description="Buang stesen radio tersimpan")
    @bridge.bridge_option(
        "station_id", str,
        description="ID daripada /radio list",
        min_length=8,
        max_length=8,
    )
    async def radio_remove(context: Any, station_id: str) -> None:
        try:
            require_manage_guild(context)
            guild = getattr(context, "guild", None)
            if guild is None:
                raise ValueError("Stesen radio hanya boleh dibuang dalam server.")
            removed = await asyncio.to_thread(runtime.remove_station, guild.id, station_id)
            await _ctx_reply(
                context,
                f"Stesen **{removed['name']}** dibuang." if removed else "ID stesen tidak dijumpai.",
            )
        except Exception as error:
            await command_error(context, error)

    resolved_logger.info(
        "Registered Python Kirin Radio commands: list, play, nowplaying, reconnect, stop, add and remove."
    )
