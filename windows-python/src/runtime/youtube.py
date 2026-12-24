"""Dedicated YouTube preview/player runtime ported from window-nodejs/src/youtube.js."""
from __future__ import annotations

import asyncio
import inspect
import io
import logging
import re
from collections.abc import Mapping
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from core.youtube import (
    DEFAULT_MAX_SOURCE_BYTES,
    DEFAULT_MAX_UPLOAD_BYTES,
    YouTubeError,
    format_live_duration,
    format_size,
    format_viewer_count,
    highest_video_resolution,
    live_thumbnail,
    parse_source_limit,
    parse_upload_limit,
    parse_youtube_url,
    progressive_formats,
    resolve_live_state,
    safe_youtube_filename,
    safe_youtube_message,
    select_compression_source,
    select_progressive_mp4,
)
from runtime.music_commands import _defer, _send
from services.youtube_media import download_youtube_candidate, transcode_mp4_for_discord
from services.yt_dlp import YtDlpError, YtDlpTimeoutError


LIVE_PANEL_FOOTER = "Kirin-Bots · YouTube Live"
LIVE_PANEL_REFRESH_PREFIX = "kirin:ytlive:refresh:"
VIDEO_PANEL_FOOTER = "Kirin-Bots · YouTube Video"
VIDEO_PLAYER_PANEL_FOOTER = "Kirin-Bots · YouTube Video Player"
VIDEO_PANEL_REFRESH_PREFIX = "kirin:ytvideo:refresh:"
REFRESH_ID_PATTERN = re.compile(r"^kirin:ytvideo:refresh:([A-Za-z0-9_-]{11})$")


def _id(value: object) -> str:
    raw = getattr(value, "id", value)
    return str(raw).strip() if raw is not None else ""


def _embed_footer_text(embed: Any) -> str:
    footer = getattr(embed, "footer", None)
    if isinstance(footer, Mapping):
        return str(footer.get("text") or "")
    return str(getattr(footer, "text", "") or "")


def _clean_description(value: object, maximum: int) -> str:
    text = str(value or "")
    text = "".join(
        character if character in "\n\t" or ord(character) >= 32 and ord(character) != 127 else " "
        for character in text
    )
    text = text.replace("@", "@\u200b").strip()
    return text[:maximum]


OEMBED_ENDPOINT = "https://www.youtube.com/oembed"
OEMBED_TIMEOUT_SECONDS = 12.0
LIVE_METADATA_TIMEOUT_SECONDS = 25.0
LIVE_PANEL_FOOTER = "Kirin-Bots · YouTube Live"
LIVE_PANEL_REFRESH_PREFIX = "kirin:ytlive:refresh:"
VIDEO_PANEL_FOOTER = "Kirin-Bots · YouTube Video"
VIDEO_PANEL_REFRESH_PREFIX = "kirin:ytvideo:refresh:"


def _fetch_oembed_sync(url: str, timeout_seconds: float) -> tuple[int, Any]:
    request = Request(
        url,
        headers={"Accept": "application/json", "User-Agent": "Kirin-Bots-YouTube/1.0"},
    )
    try:
        with urlopen(request, timeout=timeout_seconds) as response:
            return int(getattr(response, "status", response.getcode()) or 0), response.read(512 * 1024 + 1)
    except HTTPError as error:
        try:
            return int(error.code), b""
        finally:
            error.close()
    except (URLError, TimeoutError, OSError, ValueError) as error:
        raise RuntimeError(str(error)) from error


async def check_embeddability(
    parsed: Mapping[str, Any],
    *,
    fetch_impl: Any = None,
    timeout_seconds: float = OEMBED_TIMEOUT_SECONDS,
) -> dict[str, Any]:
    video_id = str(parsed.get("videoId") or "") if isinstance(parsed, Mapping) else ""
    canonical_url = str(parsed.get("canonicalUrl") or "") if isinstance(parsed, Mapping) else ""
    if not re.fullmatch(r"[A-Za-z0-9_-]{11}", video_id) or not canonical_url:
        return {
            "status": "PRECHECK_FAILED",
            "reason": "Maklumat video untuk semakan embedding tidak sah.",
        }

    endpoint = OEMBED_ENDPOINT + "?" + urlencode({"url": canonical_url, "format": "json"})
    try:
        if fetch_impl is None:
            status, payload = await asyncio.wait_for(
                asyncio.to_thread(_fetch_oembed_sync, endpoint, timeout_seconds),
                timeout=timeout_seconds + 1.0,
            )
            if isinstance(payload, bytes):
                import json
                if len(payload) > 512 * 1024:
                    return {
                        "status": "PRECHECK_FAILED",
                        "reason": "Respons oEmbed YouTube melebihi had saiz.",
                    }
                try:
                    metadata = json.loads(payload) if payload else None
                except (UnicodeDecodeError, ValueError):
                    metadata = None
            else:
                metadata = payload
        else:
            if inspect.iscoroutinefunction(fetch_impl):
                response = await asyncio.wait_for(
                    fetch_impl(endpoint, method="GET", headers={"accept": "application/json"}),
                    timeout=timeout_seconds,
                )
            else:
                response = await asyncio.wait_for(
                    asyncio.to_thread(
                        fetch_impl,
                        endpoint,
                        method="GET",
                        headers={"accept": "application/json"},
                    ),
                    timeout=timeout_seconds,
                )
                if inspect.isawaitable(response):
                    response = await asyncio.wait_for(response, timeout=timeout_seconds)
            status = int(getattr(response, "status", 0) or 0)
            json_reader = getattr(response, "json", None)
            metadata = json_reader() if callable(json_reader) else None
            if inspect.isawaitable(metadata):
                metadata = await asyncio.wait_for(metadata, timeout=timeout_seconds)
    except Exception as error:
        return {
            "status": "PRECHECK_UNAVAILABLE",
            "reason": "Semakan YouTube gagal: " + str(error)[:240],
        }

    if status == 401:
        return {
            "status": "PRECHECK_UNAVAILABLE",
            "reason": (
                "YouTube oEmbed memulangkan HTTP 401. Respons ini tidak membuktikan "
                "embedding disekat dan status video belum dapat dipastikan; proses dihentikan."
            ),
        }
    if status == 403:
        return {
            "status": "ACCESS_RESTRICTED",
            "reason": "YouTube menolak akses oEmbed (HTTP 403). Puncanya tidak dapat disahkan; proses dihentikan.",
        }
    if status == 404:
        return {"status": "VIDEO_UNAVAILABLE", "reason": "Video tidak tersedia menurut YouTube."}
    if status < 200 or status >= 300:
        return {
            "status": "PRECHECK_UNAVAILABLE" if status == 429 or status >= 500 else "PRECHECK_FAILED",
            "reason": f"YouTube oEmbed memulangkan HTTP {status}.",
        }
    if not isinstance(metadata, Mapping) or not isinstance(metadata.get("title"), str) or not metadata["title"].strip():
        return {
            "status": "PRECHECK_FAILED",
            "reason": "YouTube tidak memulangkan metadata video yang sah.",
        }
    return {
        "status": "EMBEDDING_ALLOWED",
        "title": str(metadata["title"]).strip()[:300],
        "author": (
            str(metadata.get("author_name")).strip()[:160]
            if isinstance(metadata.get("author_name"), str)
            else None
        ),
    }


def _map_ytdlp_youtube_error(error: BaseException) -> YouTubeError:
    if isinstance(error, YtDlpTimeoutError):
        return YouTubeError("EXTRACTION_TIMEOUT", "Pemeriksaan yt-dlp melebihi had masa.")
    detail = str(error) or "yt-dlp gagal membaca video."
    lower = detail.lower()
    if re.search(r"playback on other websites has been disabled|embedding.*disabled|embed.*disabled", lower):
        return YouTubeError("EMBEDDING_RESTRICTED", "Pemilik video menyekat playback di laman luar.")
    if re.search(r"private video|video unavailable|has been removed", lower):
        return YouTubeError("VIDEO_UNAVAILABLE", "yt-dlp melaporkan video tidak tersedia.")
    if re.search(r"sign in to confirm|login required|members.?only", lower):
        return YouTubeError(
            "ACCESS_RESTRICTED",
            "Video memerlukan akses akaun atau keahlian. Bot tidak akan cuba log masuk.",
        )
    return YouTubeError("EXTRACTION_FAILED", "yt-dlp gagal membaca video: " + detail[:420])


def _has_live_lifecycle(metadata: Mapping[str, Any]) -> bool:
    status = str(metadata.get("live_status") or "").lower()
    return (
        metadata.get("is_live") is True
        or metadata.get("is_upcoming") is True
        or metadata.get("was_live") is True
        or status in {"is_live", "is_upcoming", "was_live", "post_live", "is_post_live", "ended"}
    )


class YouTubeRuntime:
    """Send native YouTube previews and manage a separate metadata panel."""

    def __init__(
        self,
        ytdlp: Any,
        logger: logging.Logger,
        *,
        discord_module: Any,
        ffmpeg_path: str = "ffmpeg",
        max_upload_bytes: int = DEFAULT_MAX_UPLOAD_BYTES,
        max_source_bytes: int = DEFAULT_MAX_SOURCE_BYTES,
    ) -> None:
        if isinstance(max_upload_bytes, bool) or not isinstance(max_upload_bytes, int):
            raise ValueError("Had attachment YouTube mesti nombor bulat.")
        if isinstance(max_source_bytes, bool) or not isinstance(max_source_bytes, int):
            raise ValueError("Had sumber YouTube mesti nombor bulat.")
        self.ytdlp = ytdlp
        self.logger = logger
        self.discord = discord_module
        self.ffmpeg_path = str(ffmpeg_path or "ffmpeg")
        self.max_upload_bytes = parse_upload_limit(max_upload_bytes)
        self.max_source_bytes = parse_source_limit(max_source_bytes)

    async def inspect_youtube(
        self,
        link: object,
        *,
        fetch_impl: Any = None,
    ) -> dict[str, Any]:
        """Inspect embedding, lifecycle and MP4 candidates without downloading media."""
        try:
            parsed = parse_youtube_url(link)
        except YouTubeError as error:
            return {"status": error.code, "reason": str(error)}

        precheck = await check_embeddability(parsed, fetch_impl=fetch_impl)
        if precheck.get("status") != "EMBEDDING_ALLOWED":
            return {
                "status": precheck.get("status") or "PRECHECK_FAILED",
                "videoId": parsed["videoId"],
                "watchUrl": parsed["canonicalUrl"],
                "reason": precheck.get("reason"),
            }

        try:
            metadata = await self.ytdlp.fetch_youtube_metadata(parsed["canonicalUrl"])
        except Exception as error:
            mapped = _map_ytdlp_youtube_error(error)
            return {
                "status": mapped.code,
                "videoId": parsed["videoId"],
                "watchUrl": parsed["canonicalUrl"],
                "title": precheck.get("title"),
                "reason": str(mapped),
            }

        title = safe_youtube_message(metadata.get("title") or precheck.get("title") or "YouTube Video", 300)
        live_status = str(metadata.get("live_status") or "").lower()
        if _has_live_lifecycle(metadata):
            resolved = live_status or (
                "is_upcoming" if metadata.get("is_upcoming") is True
                else "was_live" if metadata.get("was_live") is True
                else "is_live"
            )
            live_metadata = {
                "title": title,
                "channel": metadata.get("channel") or metadata.get("uploader") or metadata.get("creator"),
                "description": metadata.get("description"),
                "thumbnail": metadata.get("thumbnail"),
                "thumbnails": metadata.get("thumbnails"),
                "is_live": metadata.get("is_live") is True,
                "is_upcoming": metadata.get("is_upcoming") is True,
                "was_live": metadata.get("was_live") is True,
                "live_status": resolved,
                "concurrent_view_count": metadata.get("concurrent_view_count"),
                "duration": metadata.get("duration"),
                "release_timestamp": metadata.get("release_timestamp"),
            }
            return {
                "status": "LIVE_STREAM_DETECTED",
                "videoId": parsed["videoId"],
                "watchUrl": parsed["canonicalUrl"],
                "title": title,
                "liveStatus": resolved,
                "liveMetadata": live_metadata,
                "reason": "Siaran atau arkib YouTube Live dikesan.",
            }

        candidates = progressive_formats(metadata.get("formats"))
        candidate = select_progressive_mp4(metadata.get("formats"), self.max_upload_bytes)
        compression_candidate = candidate or select_compression_source(
            metadata.get("formats"),
            self.max_source_bytes,
        )
        video_metadata = {
            "title": title,
            "channel": (
                metadata.get("channel") or metadata.get("uploader")
                or metadata.get("creator") or precheck.get("author")
            ),
            "description": metadata.get("description"),
            "thumbnail": metadata.get("thumbnail"),
            "thumbnails": metadata.get("thumbnails"),
            "duration": metadata.get("duration"),
            "height": (
                (candidate or compression_candidate).get("height")
                if (candidate or compression_candidate)
                else None
            ),
        }

        if candidate is None:
            known_sizes = [format_size(item) for item in candidates]
            all_known_too_large = bool(candidates) and all(
                size is not None and size > self.max_upload_bytes
                for size in known_sizes
            )
            if all_known_too_large and compression_candidate:
                return {
                    "status": "COMPRESS_REQUIRED",
                    "videoId": parsed["videoId"],
                    "watchUrl": parsed["canonicalUrl"],
                    "title": title,
                    "author": precheck.get("author"),
                    "compressionCandidate": compression_candidate,
                    "videoMetadata": video_metadata,
                    "reason": (
                        "Semua MP4 progresif melebihi had attachment; "
                        "video akan dimampatkan menggunakan FFmpeg."
                    ),
                }
            return {
                "status": "FILE_TOO_LARGE" if all_known_too_large else "NO_DISCORD_FRIENDLY_MP4",
                "videoId": parsed["videoId"],
                "watchUrl": parsed["canonicalUrl"],
                "title": title,
                "liveStatus": metadata.get("live_status") or ("is_live" if metadata.get("is_live") else None),
                "reason": (
                    "Semua MP4 progresif melebihi had attachment dan saiz sumber "
                    f"melebihi had pemprosesan {self.max_source_bytes} bait."
                    if all_known_too_large
                    else (
                        "Live stream tidak menyediakan satu MP4 progresif dengan audio dan video."
                        if metadata.get("is_live") is True or metadata.get("live_status") == "is_live"
                        else "Tiada MP4 progresif yang sesuai dengan audio dan video dalam satu fail."
                    )
                ),
            }

        return {
            "status": "CANDIDATE_READY",
            "videoId": parsed["videoId"],
            "watchUrl": parsed["canonicalUrl"],
            "title": title,
            "author": precheck.get("author"),
            "candidate": candidate,
            "compressionCandidate": compression_candidate,
            "videoMetadata": video_metadata,
        }

    async def prepare_player_request(self, link: object) -> dict[str, Any]:
        try:
            parsed = parse_youtube_url(link)
        except YouTubeError as error:
            return {"status": error.code, "reason": str(error)}

        try:
            metadata = await self.ytdlp.fetch_youtube_metadata(parsed["canonicalUrl"])
            metadata_available = True
        except (YtDlpError, ValueError, OSError) as error:
            metadata = {"_lookupError": str(error)[:220]}
            metadata_available = False
        except Exception as error:
            self.logger.exception("[YouTube] Metadata extraction failed.")
            metadata = {"_lookupError": str(error)[:220]}
            metadata_available = False

        # Match Node.js: all accepted URLs use Discord's native YouTube preview,
        # including Live URLs. The separate KIRIN LIVE PLAYER route stays disabled.
        return {
            "status": "VIDEO_PLAYER_READY",
            "videoId": parsed["videoId"],
            "watchUrl": parsed["canonicalUrl"],
            "parsed": parsed,
            "metadata": metadata,
            "metadataAvailable": metadata_available,
        }

    def create_player_embed(self, parsed: Mapping[str, Any], metadata: Mapping[str, Any] | None = None) -> Any:
        source = metadata if isinstance(metadata, Mapping) else {}
        video_id = str(parsed.get("videoId") or "")
        canonical_url = str(parsed.get("canonicalUrl") or "")
        title = safe_youtube_message(source.get("title") or "YouTube Video", 256)
        channel = safe_youtube_message(
            source.get("channel") or source.get("uploader") or source.get("creator") or "Channel YouTube",
            256,
        )
        if source.get("_lookupError"):
            description = "Metadata video belum tersedia. Gunakan preview YouTube asal yang dihantar di atas."
        else:
            description = safe_youtube_message(
                source.get("description")
                or "Gunakan player preview YouTube yang dipaparkan oleh Discord untuk menonton video.",
                900,
            )
        duration = format_live_duration(source.get("duration")) or "Tidak tersedia"
        height = highest_video_resolution(source)
        resolution = f"{height}p maksimum sumber" if height else "Auto"
        embed = self.discord.Embed(
            title=title,
            url=canonical_url,
            description=description[:4096],
            colour=0x5865F2,
        )
        embed.set_author(name="KIRIN VIDEO PLAYER")
        embed.add_field(name="CHANNEL", value=channel or "Channel YouTube", inline=True)
        embed.add_field(name="DURASI", value=duration, inline=True)
        embed.add_field(name="RESOLUSI SUMBER", value=resolution, inline=True)
        embed.add_field(
            name="PLAYER",
            value="YouTube · Discord native preview",
            inline=False,
        )
        thumbnail = live_thumbnail(source, video_id)
        if thumbnail:
            embed.set_image(url=thumbnail)
        embed.set_footer(text=VIDEO_PLAYER_PANEL_FOOTER)
        return embed

    def _build_view(self, parsed: Mapping[str, Any], metadata: Mapping[str, Any] | None = None) -> Any:
        ui = getattr(self.discord, "ui", None)
        view_type = getattr(ui, "View", None)
        button_type = getattr(ui, "Button", None)
        styles = getattr(self.discord, "ButtonStyle", None)
        if not callable(view_type) or not callable(button_type) or styles is None:
            raise RuntimeError("Pycord tidak menyediakan Discord UI View/Button.")

        canonical_url = str(parsed.get("canonicalUrl") or "")
        video_id = str(parsed.get("videoId") or "")
        if len(canonical_url) > 512 or not video_id:
            raise ValueError("Pautan YouTube untuk butang tidak sah.")

        view = view_type(timeout=15 * 60)
        link_style = getattr(styles, "link", None)
        secondary_style = getattr(styles, "secondary", None)
        if link_style is None or secondary_style is None:
            raise RuntimeError("Pycord tidak menyediakan ButtonStyle link/secondary.")

        live = bool(metadata and (
            metadata.get("is_live") is True
            or resolve_live_state(metadata).get("key") == "LIVE"
        ))
        view.add_item(button_type(
            style=link_style,
            label="BUKA YOUTUBE" if not live else "TONTON LIVE",
            url=canonical_url,
        ))
        refresh = button_type(
            style=secondary_style,
            label="REFRESH",
            custom_id=VIDEO_PANEL_REFRESH_PREFIX + video_id,
        )

        async def refresh_callback(interaction: Any) -> None:
            result = await self.refresh_panel(interaction, video_id)
            if result.get("status") != "VIDEO_PANEL_REFRESHED":
                await self._send_interaction_error(
                    interaction,
                    "❌ Panel YouTube Video tidak dapat dikemas kini: "
                    + str(result.get("reason") or "metadata tidak tersedia.")[:400],
                )

        refresh.callback = refresh_callback
        view.add_item(refresh)
        return view

    def build_panel_payload(
        self,
        parsed: Mapping[str, Any],
        metadata: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        return {
            "embed": self.create_player_embed(parsed, metadata),
            "view": self._build_view(parsed, metadata),
            "allowed_mentions": self.discord.AllowedMentions.none(),
        }

    @staticmethod
    def _channel_access(
        channel: Any,
        *,
        require_attachments: bool = False,
    ) -> tuple[bool, bool]:
        if channel is None or not callable(getattr(channel, "send", None)):
            raise YouTubeError("INVALID_CHANNEL", "Channel ini tidak menyokong penghantaran player YouTube.")
        is_text_based = getattr(channel, "is_text_based", None)
        if callable(is_text_based) and not is_text_based():
            raise YouTubeError("INVALID_CHANNEL", "Command /yt hanya boleh digunakan dalam text channel.")
        guild = getattr(channel, "guild", None)
        bot_member = getattr(guild, "me", None)
        permissions_for = getattr(channel, "permissions_for", None)
        if callable(permissions_for) and bot_member is not None:
            permissions = permissions_for(bot_member)
            if permissions is None:
                raise YouTubeError(
                    "MISSING_CHANNEL_PERMISSIONS",
                    "Bot memerlukan permission View Channel dan Send Messages.",
                )
            required = (
                bool(getattr(permissions, "view_channel", False))
                and bool(getattr(permissions, "send_messages", False))
            )
            if require_attachments:
                required = required and bool(getattr(permissions, "attach_files", False))
            if not required:
                missing = (
                    "View Channel, Send Messages dan Attach Files"
                    if require_attachments
                    else "View Channel dan Send Messages"
                )
                raise YouTubeError(
                    "MISSING_CHANNEL_PERMISSIONS",
                    "Bot memerlukan permission " + missing + ".",
                )
            return True, bool(getattr(permissions, "embed_links", False))
        return True, True

    def create_video_attachment_embed(
        self,
        parsed: Mapping[str, Any],
        metadata: Mapping[str, Any],
        candidate: Mapping[str, Any] | None = None,
    ) -> Any:
        title = safe_youtube_message(metadata.get("title") or "YouTube Video", 256)
        channel = safe_youtube_message(
            metadata.get("channel") or metadata.get("uploader") or metadata.get("creator") or "Channel YouTube",
            256,
        )
        description = safe_youtube_message(
            metadata.get("description")
            or "Video YouTube berjaya diproses sebagai attachment MP4.",
            900,
        )
        duration = format_live_duration(metadata.get("duration")) or "Tidak tersedia"
        selected = candidate if isinstance(candidate, Mapping) else {}
        height = selected.get("height") or metadata.get("height")
        try:
            height_number = int(height)
        except (TypeError, ValueError, OverflowError):
            height_number = 0
        resolution = f"{height_number}p" if height_number > 0 else "Tidak tersedia"
        embed = self.discord.Embed(
            title=title,
            url=str(parsed.get("canonicalUrl") or ""),
            description=description[:4096],
            colour=0x5865F2,
        )
        embed.add_field(name="DURASI", value=duration, inline=True)
        embed.add_field(name="RESOLUSI", value=resolution, inline=True)
        embed.add_field(name="FORMAT", value="MP4", inline=True)
        embed.add_field(name="CHANNEL", value=channel or "Channel YouTube", inline=False)
        thumbnail = live_thumbnail(metadata, str(parsed.get("videoId") or ""))
        if thumbnail:
            embed.set_image(url=thumbnail)
        embed.set_footer(text="Kirin-Bots · YouTube Video")
        return embed

    def _build_video_attachment_view(
        self,
        parsed: Mapping[str, Any],
        metadata: Mapping[str, Any] | None = None,
    ) -> Any:
        ui = getattr(self.discord, "ui", None)
        view_type = getattr(ui, "View", None)
        button_type = getattr(ui, "Button", None)
        styles = getattr(self.discord, "ButtonStyle", None)
        if not callable(view_type) or not callable(button_type) or styles is None:
            raise RuntimeError("Pycord tidak menyediakan Discord UI View/Button.")
        canonical_url = str(parsed.get("canonicalUrl") or "")
        video_id = str(parsed.get("videoId") or "")
        if not canonical_url or len(canonical_url) > 512 or not re.fullmatch(r"[A-Za-z0-9_-]{11}", video_id):
            raise ValueError("Pautan YouTube untuk panel MP4 tidak sah.")
        link_style = getattr(styles, "link", None)
        secondary_style = getattr(styles, "secondary", None)
        if link_style is None or secondary_style is None:
            raise RuntimeError("Pycord tidak menyediakan ButtonStyle link/secondary.")

        view = view_type(timeout=15 * 60)
        view.add_item(button_type(
            style=link_style,
            label="TONTON VIDEO",
            url=canonical_url,
        ))
        refresh = button_type(
            style=secondary_style,
            label="REFRESH",
            custom_id=VIDEO_PANEL_REFRESH_PREFIX + video_id,
        )

        async def refresh_callback(interaction: Any) -> None:
            result = await self.refresh_panel(interaction, video_id)
            if result.get("status") != "VIDEO_PANEL_REFRESHED":
                await self._send_interaction_error(
                    interaction,
                    "❌ Panel YouTube Video tidak dapat dikemas kini: "
                    + str(result.get("reason") or "metadata tidak tersedia.")[:400],
                )

        refresh.callback = refresh_callback
        view.add_item(refresh)
        return view

    async def send_to_channel(
        self,
        channel: Any,
        link: object,
        *,
        fetch_impl: Any = None,
    ) -> dict[str, Any]:
        """Compatibility MP4 attachment path; active /yt remains the native preview route."""
        try:
            _can_send, embed_allowed = self._channel_access(
                channel,
                require_attachments=True,
            )
        except YouTubeError as error:
            return {"status": error.code, "reason": str(error)}

        inspected = await self.inspect_youtube(link, fetch_impl=fetch_impl)
        if inspected.get("status") not in {"CANDIDATE_READY", "COMPRESS_REQUIRED"}:
            return inspected

        was_compressed = inspected["status"] == "COMPRESS_REQUIRED"
        selected_candidate = (
            inspected.get("candidate") or inspected.get("compressionCandidate") or {}
        )
        media: dict[str, Any] | None = None
        try:
            if not was_compressed:
                try:
                    media = await download_youtube_candidate(
                        self.ytdlp,
                        str(inspected["watchUrl"]),
                        selected_candidate,
                        max_bytes=self.max_upload_bytes,
                    )
                except YouTubeError as error:
                    if error.code != "FILE_TOO_LARGE":
                        raise
                    was_compressed = True
                    selected_candidate = inspected.get("compressionCandidate") or selected_candidate

            if was_compressed:
                try:
                    original = await download_youtube_candidate(
                        self.ytdlp,
                        str(inspected["watchUrl"]),
                        selected_candidate,
                        max_bytes=self.max_source_bytes,
                        timeout_seconds=90.0,
                        ytdlp_timeout_seconds=180.0,
                    )
                except YouTubeError as error:
                    if error.code == "FILE_TOO_LARGE":
                        raise YouTubeError(
                            "SOURCE_FILE_TOO_LARGE",
                            f"Sumber MP4 melebihi had pemprosesan {self.max_source_bytes} bait.",
                        ) from error
                    raise
                video_metadata = inspected.get("videoMetadata")
                video_metadata = video_metadata if isinstance(video_metadata, Mapping) else {}
                media = await transcode_mp4_for_discord(
                    original["buffer"],
                    max_bytes=self.max_upload_bytes,
                    duration=video_metadata.get("duration"),
                    ffmpeg_path=self.ffmpeg_path,
                    source_height=selected_candidate.get("height"),
                    source_width=selected_candidate.get("width"),
                )

            if media is None:
                raise YouTubeError("EMPTY_MEDIA", "Muat turun MP4 tidak menghasilkan kandungan.")
            filename = safe_youtube_filename(inspected.get("title"))
            parsed_video = {
                "videoId": inspected["videoId"],
                "canonicalUrl": inspected["watchUrl"],
            }
            video_metadata = inspected.get("videoMetadata")
            video_metadata = video_metadata if isinstance(video_metadata, Mapping) else {}
            file = self.discord.File(
                io.BytesIO(media["buffer"]),
                filename=filename,
            )

            if embed_allowed:
                payload = {
                    "content": None,
                    "embed": self.create_video_attachment_embed(
                        parsed_video,
                        video_metadata,
                        {
                            **dict(selected_candidate),
                            "height": media.get("height") or selected_candidate.get("height"),
                        },
                    ),
                    "view": self._build_video_attachment_view(parsed_video, video_metadata),
                    "file": file,
                    "allowed_mentions": self.discord.AllowedMentions.none(),
                }
            else:
                payload = {
                    "content": safe_youtube_message(inspected.get("title")),
                    "view": self._build_video_attachment_view(parsed_video, video_metadata),
                    "file": file,
                    "allowed_mentions": self.discord.AllowedMentions.none(),
                }
            sent = await channel.send(**payload)
            return {
                "status": "ATTACHMENT_SENT",
                "title": inspected.get("title"),
                "videoId": inspected["videoId"],
                "messageId": _id(sent) or None,
                "filename": filename,
                "bytes": media["bytes"],
                "compressed": bool(media.get("compressed")),
                "panel": embed_allowed,
                "previewAllowed": embed_allowed,
            }
        except YouTubeError as error:
            return {
                "status": error.code,
                "title": inspected.get("title"),
                "videoId": inspected.get("videoId"),
                "reason": str(error)[:500],
            }
        except Exception as error:
            self.logger.exception("[YouTube] MP4 attachment delivery failed.")
            return {
                "status": "DISCORD_SEND_FAILED",
                "title": inspected.get("title"),
                "videoId": inspected.get("videoId"),
                "reason": str(error)[:500],
            }

    @staticmethod
    def format_result(result: Mapping[str, Any]) -> str:
        status = str(result.get("status") or "UNKNOWN")
        if status == "LIVE_PREVIEW_SENT":
            reason = str(result.get("reason") or "")
            if result.get("previewAllowed") is False:
                message = (
                    "✅ Pautan YouTube Live dihantar sebagai mesej berasingan. "
                    "Bot tiada permission Embed Links, jadi panel status tidak dihantar."
                )
            else:
                message = "✅ Preview YouTube Live dihantar secara berasingan. Panel status gagal dihantar."
            return message + ((" " + reason[:320]) if reason else "")
        if status == "LIVE_PANEL_SENT":
            return (
                "✅ Preview YouTube Live dan panel status dihantar sebagai dua mesej berasingan. "
                "Cuba player pada preview asal; gunakan REFRESH pada panel untuk mengemas kini status."
            )
        if status == "ATTACHMENT_SENT":
            panel_text = (
                "Panel metadata YouTube turut dipaparkan."
                if result.get("panel") is not False
                else "Panel metadata tidak dipaparkan kerana permission Embed Links tiada."
            )
            compression_text = (
                " Video dimampatkan semula menggunakan FFmpeg."
                if result.get("compressed")
                else ""
            )
            return (
                "✅ Video **" + safe_youtube_message(result.get("title")) +
                "** dihantar sebagai attachment MP4. " + panel_text +
                compression_text + " Semak paparan player dalam channel."
            )
        messages = {
            "EMBEDDING_RESTRICTED": "Video ini menyekat embedding luar. Tiada cubaan memintas sekatan dibuat.",
            "ACCESS_RESTRICTED": "Akses video disekat atau memerlukan akaun. Bot tidak akan cuba log masuk.",
            "VIDEO_UNAVAILABLE": "Video tidak tersedia atau telah dipadam.",
            "NO_DISCORD_FRIENDLY_MP4": "Tiada MP4 progresif dengan audio dan video dalam satu fail.",
            "FILE_TOO_LARGE": "Saiz MP4 melebihi had attachment Discord yang ditetapkan.",
            "SOURCE_FILE_TOO_LARGE": "Fail sumber YouTube melebihi had pemprosesan yang dikonfigurasi.",
            "FFMPEG_NOT_AVAILABLE": "FFmpeg tidak ditemui. Pasang FFmpeg atau tetapkan FFMPEG_PATH untuk pemampatan automatik.",
            "TRANSCODE_METADATA_MISSING": "Durasi video tiada; pemampatan automatik tidak dapat mengira bitrate dengan selamat.",
            "TRANSCODE_TIMEOUT": "Pemampatan video mengambil masa terlalu lama dan dihentikan.",
            "TRANSCODE_TARGET_NOT_MET": "Video masih melebihi had selepas pemampatan; tiada attachment dihantar.",
            "INVALID_YOUTUBE_URL": "Pautan YouTube tidak sah.",
            "INVALID_VIDEO_ID": "Pautan mesti menuju kepada satu video YouTube.",
            "PRECHECK_UNAVAILABLE": "Semakan YouTube tidak dapat disahkan. Cuba semula kemudian.",
            "PRECHECK_FAILED": "Semakan YouTube gagal. Proses dihentikan.",
            "EXTRACTION_FAILED": "yt-dlp gagal membaca video. Semak pemasangan atau versi yt-dlp.",
            "EXTRACTION_TIMEOUT": "Pemeriksaan yt-dlp mengambil masa terlalu lama.",
            "MEDIA_DOWNLOAD_FAILED": "CDN gagal menghantar MP4 atau URL sementara telah tamat tempoh.",
            "MEDIA_REDIRECT_BLOCKED": "Redirect media ke host yang tidak dibenarkan telah ditolak.",
            "INVALID_MP4": "Data yang diterima bukan fail MP4 yang sah.",
            "INVALID_MEDIA_TYPE": "Sumber media bukan MP4.",
            "MISSING_CHANNEL_PERMISSIONS": "Bot memerlukan permission View Channel, Send Messages dan Attach Files.",
            "DISCORD_SEND_FAILED": "Discord gagal menerima attachment.",
        }
        heading = messages.get(status, f"Video tidak dapat dihantar ({status}).")
        reason = str(result.get("reason") or "")
        return "❌ " + heading + (("\nSebab: " + reason[:400]) if reason else "")

    async def send_player_to_channel(self, channel: Any, link: object) -> dict[str, Any]:
        try:
            _can_send, embed_allowed = self._channel_access(channel)
        except YouTubeError as error:
            return {"status": error.code, "reason": str(error)}

        prepared = await self.prepare_player_request(link)
        if prepared.get("status") != "VIDEO_PLAYER_READY":
            return prepared

        preview_message = None
        try:
            preview_message = await channel.send(
                prepared["watchUrl"],
                allowed_mentions=self.discord.AllowedMentions.none(),
            )
        except Exception as error:
            return {
                "status": "PLAYER_PANEL_SEND_FAILED",
                "videoId": prepared.get("videoId"),
                "reason": str(error)[:400],
            }

        if not embed_allowed:
            return {
                "status": "VIDEO_PREVIEW_SENT",
                "videoId": prepared["videoId"],
                "watchUrl": prepared["watchUrl"],
                "previewMessageId": _id(preview_message) or None,
                "previewAllowed": False,
                "metadataAvailable": prepared["metadataAvailable"],
            }

        try:
            payload = self.build_panel_payload(prepared["parsed"], prepared["metadata"])
            panel_message = await channel.send(**payload)
            return {
                "status": "VIDEO_PLAYER_PANEL_SENT",
                "videoId": prepared["videoId"],
                "watchUrl": prepared["watchUrl"],
                "title": safe_youtube_message(prepared["metadata"].get("title") or "YouTube Video"),
                "previewMessageId": _id(preview_message) or None,
                "panelMessageId": _id(panel_message) or None,
                "messageId": _id(panel_message) or None,
                "previewAllowed": True,
                "metadataAvailable": prepared["metadataAvailable"],
            }
        except Exception as error:
            return {
                "status": "VIDEO_PREVIEW_SENT",
                "videoId": prepared["videoId"],
                "watchUrl": prepared["watchUrl"],
                "previewMessageId": _id(preview_message) or None,
                "previewAllowed": True,
                "metadataAvailable": prepared["metadataAvailable"],
                "reason": (
                    "Preview YouTube berjaya dihantar tetapi panel metadata gagal dihantar: "
                    + str(error)[:320]
                ),
            }

    @staticmethod
    def format_player_result(result: Mapping[str, Any]) -> str:
        status = str(result.get("status") or "UNKNOWN")
        if status == "VIDEO_PLAYER_PANEL_SENT":
            metadata_text = (
                "Panel metadata Kirin turut dihantar."
                if result.get("metadataAvailable")
                else "Metadata belum tersedia; pautan asal tetap dihantar."
            )
            return (
                "✅ Preview YouTube dihantar ke channel menggunakan player native Discord. "
                + metadata_text
            )
        if status == "VIDEO_PREVIEW_SENT":
            permission_text = (
                "Panel metadata tambahan tidak dapat dihantar."
                if result.get("previewAllowed")
                else "Permission Embed Links tiada, jadi Discord mungkin hanya memaparkan pautan tanpa player preview."
            )
            reason = str(result.get("reason") or "")
            return (
                "✅ Pautan YouTube dihantar ke channel. "
                + permission_text
                + (("\nSebab: " + reason[:320]) if reason else "")
            )
        messages = {
            "INVALID_YOUTUBE_URL": "Pautan YouTube tidak sah.",
            "INVALID_VIDEO_ID": "Pautan mesti menuju kepada satu video YouTube.",
            "MISSING_CHANNEL_PERMISSIONS": "Bot memerlukan permission View Channel dan Send Messages.",
            "INVALID_CHANNEL": "Channel ini tidak menyokong penghantaran player YouTube.",
            "PLAYER_PANEL_SEND_FAILED": "Discord gagal menghantar pautan preview YouTube.",
        }
        heading = messages.get(status, f"Video Player tidak dapat dibuka ({status}).")
        reason = str(result.get("reason") or "")
        return "❌ " + heading + (("\nSebab: " + reason[:400]) if reason else "")

    async def _send_interaction_error(self, interaction: Any, content: str) -> None:
        response = getattr(interaction, "response", None)
        is_done = getattr(response, "is_done", None)
        done = bool(is_done()) if callable(is_done) else False
        allowed_mentions = self.discord.AllowedMentions.none()
        if not done and callable(getattr(response, "send_message", None)):
            await response.send_message(content, ephemeral=True, allowed_mentions=allowed_mentions)
            return
        followup = getattr(interaction, "followup", None)
        sender = getattr(followup, "send", None)
        if callable(sender):
            await sender(content, ephemeral=True, allowed_mentions=allowed_mentions)

    async def refresh_panel(self, interaction: Any, video_id: str | None = None) -> dict[str, Any]:
        data = getattr(interaction, "data", {})
        custom_id = str(
            getattr(interaction, "custom_id", "")
            or (data.get("custom_id") if isinstance(data, Mapping) else "")
            or (VIDEO_PANEL_REFRESH_PREFIX + str(video_id or ""))
        )
        match = REFRESH_ID_PATTERN.fullmatch(custom_id)
        if not match:
            return {"status": "INVALID_VIDEO_PANEL", "reason": "ID refresh panel video tidak sah."}

        message = getattr(interaction, "message", None)
        client = getattr(interaction, "client", None)
        bot_user_id = _id(getattr(client, "user", None))
        author_id = _id(getattr(message, "author", None))
        embeds = getattr(message, "embeds", None)
        matched_footer = next(
            (
                _embed_footer_text(embed)
                for embed in (embeds if isinstance(embeds, (list, tuple)) else [])
                if _embed_footer_text(embed) in {VIDEO_PLAYER_PANEL_FOOTER, "Kirin-Bots · YouTube Video"}
            ),
            "",
        )
        footer_matches = bool(matched_footer)
        if (
            message is None
            or not bot_user_id
            or author_id != bot_user_id
            or not footer_matches
            or not callable(getattr(message, "edit", None))
        ):
            return {
                "status": "INVALID_VIDEO_PANEL",
                "reason": "Mesej ini bukan panel YouTube Video milik bot.",
            }

        selected_video_id = match.group(1)
        parsed = {
            "videoId": selected_video_id,
            "canonicalUrl": f"https://www.youtube.com/watch?v={selected_video_id}",
        }
        response = getattr(interaction, "response", None)
        is_done = getattr(response, "is_done", None)
        if not (callable(is_done) and is_done()):
            defer = getattr(response, "defer", None)
            if callable(defer):
                await defer()

        try:
            metadata = await self.ytdlp.fetch_youtube_metadata(parsed["canonicalUrl"])
        except Exception as error:
            return {
                "status": "VIDEO_PANEL_REFRESH_FAILED",
                "reason": str(error)[:300],
            }

        try:
            allowed_mentions = self.discord.AllowedMentions.none()
            if matched_footer == "Kirin-Bots · YouTube Video":
                selected = None
                try:
                    selected = select_progressive_mp4(
                        metadata.get("formats"),
                        self.max_upload_bytes,
                    )
                except YouTubeError:
                    selected = None
                embed = self.create_video_attachment_embed(parsed, metadata, selected or {})
                view = self._build_video_attachment_view(parsed, metadata)
                attachments = list(getattr(message, "attachments", []) or [])
                edit_kwargs: dict[str, Any] = {
                    "embed": embed,
                    "view": view,
                    "allowed_mentions": allowed_mentions,
                    "attachments": attachments,
                }
            else:
                payload = self.build_panel_payload(parsed, metadata)
                edit_kwargs = {
                    "embed": payload["embed"],
                    "view": payload["view"],
                    "allowed_mentions": payload["allowed_mentions"],
                }
            await message.edit(**edit_kwargs)
        except Exception as error:
            return {
                "status": "VIDEO_PANEL_REFRESH_FAILED",
                "reason": str(error)[:300],
            }

        return {
            "status": "VIDEO_PANEL_REFRESHED",
            "videoId": selected_video_id,
            "title": safe_youtube_message(metadata.get("title") or "YouTube Video"),
        }

    def create_live_panel_embed(
        self,
        parsed: Mapping[str, Any],
        metadata: Mapping[str, Any] | None = None,
    ) -> Any:
        source = metadata if isinstance(metadata, Mapping) else {}
        state = resolve_live_state(source)
        title = safe_youtube_message(source.get("title") or "YouTube Live", 256)
        channel = safe_youtube_message(
            source.get("channel") or source.get("uploader") or source.get("creator") or "Channel YouTube",
            256,
        )
        if source.get("_lookupError"):
            description = (
                "Metadata siaran belum dapat dibaca. Preview YouTube masih dicuba melalui "
                "pautan asal; tekan REFRESH untuk menyemak semula metadata."
            )
        else:
            defaults = {
                "LIVE": "Siaran langsung sedang berlangsung.",
                "UPCOMING": "Siaran langsung belum bermula.",
                "ENDED": "Siaran langsung ini telah tamat.",
                "NOT_LIVE": "Video ini bukan siaran langsung.",
                "UNKNOWN": "Status siaran belum dapat dipastikan.",
            }
            description = safe_youtube_message(
                source.get("description") or defaults.get(state["key"], defaults["UNKNOWN"]),
                900,
            )
        duration = format_live_duration(source.get("duration")) or {
            "LIVE": "Sedang berlangsung",
            "UPCOMING": "Belum bermula",
        }.get(state["key"], "Tidak tersedia")
        viewer_value = (
            format_viewer_count(source.get("concurrent_view_count"))
            if state["key"] == "LIVE"
            else "—"
        )
        embed = self.discord.Embed(
            title=title,
            description=description[:4096],
            colour=state["color"],
        )
        embed.set_author(name="KIRIN LIVE PLAYER")
        embed.add_field(name="STATUS", value=state["label"], inline=True)
        embed.add_field(name="PENONTON", value=viewer_value, inline=True)
        embed.add_field(name="DURASI", value=duration, inline=True)
        embed.add_field(name="CHANNEL", value=channel or "Channel YouTube", inline=False)
        if state["key"] == "UPCOMING":
            try:
                timestamp = int(source.get("release_timestamp"))
            except (TypeError, ValueError, OverflowError):
                timestamp = 0
            if timestamp > 0:
                embed.add_field(name="MULA", value=f"<t:{timestamp}:R>", inline=True)
        thumbnail = live_thumbnail(source, str(parsed.get("videoId") or ""))
        if thumbnail:
            embed.set_image(url=thumbnail)
        embed.set_footer(text=LIVE_PANEL_FOOTER)
        return embed

    def _build_live_panel_view(
        self,
        parsed: Mapping[str, Any],
    ) -> Any:
        ui = getattr(self.discord, "ui", None)
        view_type = getattr(ui, "View", None)
        button_type = getattr(ui, "Button", None)
        styles = getattr(self.discord, "ButtonStyle", None)
        if not callable(view_type) or not callable(button_type) or styles is None:
            raise RuntimeError("Pycord tidak menyediakan Discord UI View/Button.")
        video_id = str(parsed.get("videoId") or "")
        if not re.fullmatch(r"[A-Za-z0-9_-]{11}", video_id):
            raise ValueError("ID YouTube Live tidak sah.")
        link_style = getattr(styles, "link", None)
        secondary_style = getattr(styles, "secondary", None)
        if link_style is None or secondary_style is None:
            raise RuntimeError("Pycord tidak menyediakan ButtonStyle link/secondary.")
        view = view_type(timeout=15 * 60)
        view.add_item(button_type(
            style=link_style,
            label="TONTON LIVE",
            url=f"https://www.youtube.com/live/{video_id}",
        ))
        refresh = button_type(
            style=secondary_style,
            label="REFRESH",
            custom_id=LIVE_PANEL_REFRESH_PREFIX + video_id,
        )

        async def refresh_callback(interaction: Any) -> None:
            result = await self.refresh_live_panel(interaction, video_id)
            if result.get("status") != "LIVE_PANEL_REFRESHED":
                await self._send_interaction_error(
                    interaction,
                    "❌ Panel YouTube Live tidak dapat dikemas kini: "
                    + str(result.get("reason") or "metadata tidak tersedia.")[:400],
                )

        refresh.callback = refresh_callback
        view.add_item(refresh)
        return view

    async def read_live_metadata(self, parsed: Mapping[str, Any]) -> dict[str, Any]:
        try:
            metadata = await asyncio.wait_for(
                self.ytdlp.fetch_youtube_metadata(str(parsed.get("canonicalUrl") or "")),
                timeout=LIVE_METADATA_TIMEOUT_SECONDS,
            )
            return dict(metadata)
        except Exception as error:
            return {"_lookupError": str(error)[:220]}

    async def send_live_link_to_channel(
        self,
        channel: Any,
        parsed: Mapping[str, Any],
        *,
        metadata: Mapping[str, Any] | None = None,
        title: object = None,
    ) -> dict[str, Any]:
        try:
            _can_send, embed_allowed = self._channel_access(channel, require_attachments=False)
        except YouTubeError as error:
            return {"status": error.code, "reason": str(error)}

        selected_metadata = metadata if isinstance(metadata, Mapping) else {}
        selected_title = safe_youtube_message(title or selected_metadata.get("title") or "YouTube Live")
        preview_url = f"https://www.youtube.com/live/{parsed.get('videoId')}"
        try:
            preview = await channel.send(
                preview_url,
                allowed_mentions=self.discord.AllowedMentions.none(),
            )
        except Exception as error:
            return {
                "status": "DISCORD_SEND_FAILED",
                "videoId": parsed.get("videoId"),
                "watchUrl": parsed.get("canonicalUrl"),
                "reason": "Discord gagal menghantar pautan preview YouTube Live: " + str(error)[:400],
            }

        live_state = resolve_live_state(selected_metadata)["key"]
        if not embed_allowed:
            return {
                "status": "LIVE_PREVIEW_SENT",
                "videoId": parsed.get("videoId"),
                "watchUrl": parsed.get("canonicalUrl"),
                "title": selected_title,
                "previewMessageId": _id(preview) or None,
                "liveState": live_state,
                "previewAllowed": False,
            }

        try:
            panel = await channel.send(
                embed=self.create_live_panel_embed(parsed, selected_metadata),
                view=self._build_live_panel_view(parsed),
                allowed_mentions=self.discord.AllowedMentions.none(),
            )
            return {
                "status": "LIVE_PANEL_SENT",
                "videoId": parsed.get("videoId"),
                "watchUrl": parsed.get("canonicalUrl"),
                "title": selected_title,
                "previewMessageId": _id(preview) or None,
                "panelMessageId": _id(panel) or None,
                "messageId": _id(panel) or None,
                "liveState": live_state,
                "previewAllowed": True,
            }
        except Exception as error:
            return {
                "status": "LIVE_PREVIEW_SENT",
                "videoId": parsed.get("videoId"),
                "watchUrl": parsed.get("canonicalUrl"),
                "title": selected_title,
                "previewMessageId": _id(preview) or None,
                "liveState": live_state,
                "previewAllowed": True,
                "reason": (
                    "Preview asal berjaya dihantar tetapi panel metadata gagal dihantar: "
                    + str(error)[:320]
                ),
            }

    async def refresh_live_panel(
        self,
        interaction: Any,
        video_id: str | None = None,
    ) -> dict[str, Any]:
        data = getattr(interaction, "data", {})
        custom_id = str(
            getattr(interaction, "custom_id", "")
            or (data.get("custom_id") if isinstance(data, Mapping) else "")
            or (LIVE_PANEL_REFRESH_PREFIX + str(video_id or ""))
        )
        match = re.fullmatch(r"kirin:ytlive:refresh:([A-Za-z0-9_-]{11})", custom_id)
        if not match:
            return {"status": "INVALID_LIVE_PANEL", "reason": "ID refresh panel tidak sah."}
        message = getattr(interaction, "message", None)
        client = getattr(interaction, "client", None)
        bot_user_id = _id(getattr(client, "user", None))
        author_id = _id(getattr(message, "author", None))
        embeds = getattr(message, "embeds", None)
        footer_matches = isinstance(embeds, (list, tuple)) and any(
            _embed_footer_text(embed) == LIVE_PANEL_FOOTER for embed in embeds
        )
        if (
            not message
            or not bot_user_id
            or author_id != bot_user_id
            or not footer_matches
            or not callable(getattr(message, "edit", None))
        ):
            return {
                "status": "INVALID_LIVE_PANEL",
                "reason": "Mesej ini bukan panel YouTube Live milik bot.",
            }

        parsed = {
            "videoId": match.group(1),
            "canonicalUrl": f"https://www.youtube.com/watch?v={match.group(1)}",
        }
        response = getattr(interaction, "response", None)
        is_done = getattr(response, "is_done", None)
        if not (callable(is_done) and is_done()):
            defer = getattr(response, "defer", None)
            if callable(defer):
                await defer()
        metadata = await self.read_live_metadata(parsed)
        try:
            await message.edit(
                embed=self.create_live_panel_embed(parsed, metadata),
                view=self._build_live_panel_view(parsed),
                allowed_mentions=self.discord.AllowedMentions.none(),
            )
        except Exception as error:
            return {
                "status": "LIVE_PANEL_REFRESH_FAILED",
                "reason": str(error)[:300],
            }
        return {
            "status": "LIVE_PANEL_REFRESHED",
            "videoId": parsed["videoId"],
            "liveState": resolve_live_state(metadata)["key"],
            "metadataAvailable": not bool(metadata.get("_lookupError")),
        }

    def register_commands(self, bot: Any, bridge: Any) -> None:
        @bot.bridge_command(
            name="yt",
            description="Tonton YouTube melalui player preview Discord",
        )
        @bridge.bridge_option(
            "link",
            str,
            description="Pautan satu video YouTube",
            min_length=8,
            max_length=2048,
        )
        async def youtube_command(ctx: Any, link: str) -> None:
            await _defer(ctx, ephemeral=True)
            try:
                result = await self.send_player_to_channel(getattr(ctx, "channel", None), link)
                await _send(ctx, self.format_player_result(result), ephemeral=True)
            except Exception as error:
                self.logger.exception("[YouTube] /yt failed.")
                await _send(
                    ctx,
                    "❌ YouTube Player gagal: " + safe_youtube_message(error, 350),
                    ephemeral=True,
                )

        async def prefix_youtube(ctx: Any, *, link: str) -> None:
            try:
                result = await self.send_player_to_channel(getattr(ctx, "channel", None), link)
                await _send(ctx, self.format_player_result(result))
            except Exception as error:
                self.logger.exception("[YouTube] Prefix yt failed.")
                await _send(
                    ctx,
                    "❌ YouTube Player gagal: " + safe_youtube_message(error, 350),
                )

        bot.command(name="yt")(prefix_youtube)
        bot.command(name="youtube")(prefix_youtube)


def register_youtube_commands(
    bot: Any,
    bridge: Any,
    ytdlp: Any,
    logger: logging.Logger,
    *,
    discord_module: Any,
    ffmpeg_path: str = "ffmpeg",
    max_upload_bytes: int = DEFAULT_MAX_UPLOAD_BYTES,
    max_source_bytes: int = DEFAULT_MAX_SOURCE_BYTES,
) -> YouTubeRuntime:
    runtime = YouTubeRuntime(
        ytdlp,
        logger,
        discord_module=discord_module,
        ffmpeg_path=ffmpeg_path,
        max_upload_bytes=max_upload_bytes,
        max_source_bytes=max_source_bytes,
    )
    runtime.register_commands(bot, bridge)
    return runtime
