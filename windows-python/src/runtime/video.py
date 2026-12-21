"""Interactive yt-dlp video metadata cards for Pycord."""
from __future__ import annotations

import hashlib
import logging
import time
from collections import OrderedDict
from collections.abc import Mapping
from typing import Any
from urllib.parse import urlsplit

from runtime.music_commands import _defer, _send
from services.yt_dlp import YtDlpError


INFO_TTL_SECONDS = 6 * 60 * 60
INFO_CACHE_LIMIT = 256


def _clean(value: object, maximum: int) -> str:
    text = str(value or "").replace("@", "@\u200b")
    text = "".join(char for char in text if char in "\n\t" or ord(char) >= 32)
    text = " ".join(text.split())
    return text[:maximum]


def _safe_url(value: object) -> str | None:
    if not isinstance(value, str) or len(value) > 2048:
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


def format_video_time(value: object) -> str:
    try:
        seconds = float(value)
    except (TypeError, ValueError, OverflowError):
        return "LIVE / tidak diketahui"
    if not seconds > 0 or not seconds < 10**12:
        return "LIVE / tidak diketahui"
    whole = int(seconds)
    hours, remainder = divmod(whole, 3600)
    minutes, seconds_part = divmod(remainder, 60)
    return f"{hours}:{minutes:02d}:{seconds_part:02d}" if hours else f"{minutes}:{seconds_part:02d}"


def video_info_key(url: str) -> str:
    return hashlib.sha256(url.encode("utf-8")).hexdigest()[:20]


def _compact_count(value: object) -> str | None:
    try:
        number = int(value)
    except (TypeError, ValueError, OverflowError):
        return None
    if number < 0:
        return None
    if number >= 1_000_000_000:
        return f"{number / 1_000_000_000:.1f}B".rstrip("0").rstrip(".")
    if number >= 1_000_000:
        return f"{number / 1_000_000:.1f}M".rstrip("0").rstrip(".")
    if number >= 10_000:
        return f"{number / 1_000:.1f}K".rstrip("0").rstrip(".")
    return f"{number:,}"


class VideoRuntime:
    """Render video cards and keep metadata available for the info control."""

    def __init__(self, ytdlp: Any, logger: logging.Logger, *, discord_module: Any) -> None:
        self.ytdlp = ytdlp
        self.logger = logger
        self.discord = discord_module
        self._cache: OrderedDict[str, tuple[float, dict[str, Any]]] = OrderedDict()

    def _remember(self, url: str, info: Mapping[str, Any]) -> str:
        key = video_info_key(url)
        self._cache.pop(key, None)
        self._cache[key] = (time.monotonic() + INFO_TTL_SECONDS, dict(info))
        while len(self._cache) > INFO_CACHE_LIMIT:
            self._cache.popitem(last=False)
        return key

    def _recall(self, key: str) -> dict[str, Any] | None:
        item = self._cache.get(key)
        if item is None:
            return None
        expires, info = item
        if time.monotonic() >= expires:
            self._cache.pop(key, None)
            return None
        self._cache.move_to_end(key)
        return dict(info)

    def _video_embed(self, info: Mapping[str, Any], *, details: bool = False) -> Any:
        url = _safe_url(info.get("url"))
        if not url:
            raise ValueError("Pautan sumber video tidak sah.")
        title = _clean(info.get("title") or "Video", 250)
        source = _clean(info.get("source") or "Video", 100)
        uploader = _clean(info.get("uploader") or "Tidak diketahui", 180)
        live = bool(info.get("live"))
        duration = format_video_time(info.get("duration"))
        views = _compact_count(info.get("views"))
        meta = [
            "🔴 LIVE" if live else f"⏱️ {duration}",
            f"👁️ {views} tontonan" if views else None,
        ]
        meta_text = " · ".join(item for item in meta if item)
        description = f"**{uploader}**"
        if meta_text:
            description += f"\n{meta_text}"
        if details:
            summary = _clean(info.get("description") or "", 3900)
            if summary:
                description += f"\n\n**Penerangan**\n{summary}"
            else:
                description += "\n\nTiada penerangan disediakan oleh sumber."
        embed = self.discord.Embed(
            title=title,
            url=url,
            description=description[:4096],
            colour=0x9B7DE3,
        )
        embed.set_author(name="🔴 Kirin Video · LIVE" if live else "🎬 Kirin Video")
        embed.set_footer(text=f"{source} · Kirin Video")
        thumbnail = _safe_url(info.get("thumbnail"))
        if thumbnail:
            embed.set_image(url=thumbnail)
        return embed

    def _view(self, key: str, url: str) -> Any:
        ui = getattr(self.discord, "ui", None)
        view_type = getattr(ui, "View", None)
        button_type = getattr(ui, "Button", None)
        styles = getattr(self.discord, "ButtonStyle", None)
        if not callable(view_type) or not callable(button_type) or styles is None:
            return None
        view = view_type(timeout=INFO_TTL_SECONDS)
        link_style = getattr(styles, "link", None)
        secondary = getattr(styles, "secondary", None)
        if link_style is not None and len(url) <= 512:
            view.add_item(button_type(
                style=link_style,
                label="Tonton LIVE" if (self._recall(key) or {}).get("live") else "Tonton Video",
                url=url,
            ))
        if secondary is not None:
            button = button_type(style=secondary, emoji="ℹ️", custom_id=f"kirin_video:info:{key}")

            async def show_info(interaction: Any) -> None:
                info = self._recall(key)
                if info is None:
                    await interaction.response.send_message(
                        "Maklumat video telah tamat tempoh. Gunakan semula /video untuk membaca link itu.",
                        ephemeral=True, allowed_mentions=self.discord.AllowedMentions.none(),
                    )
                    return
                ui = getattr(self.discord, "ui", None)
                modal_type = getattr(ui, "DesignerModal", None)
                text_type = getattr(ui, "TextDisplay", None)
                if callable(modal_type) and callable(text_type):
                    title = _clean(info.get("title") or "Video", 240)
                    source = _clean(info.get("source") or "Video", 100)
                    uploader = _clean(info.get("uploader") or "Tidak diketahui", 160)
                    duration = format_video_time(info.get("duration"))
                    views = _compact_count(info.get("views")) or "—"
                    description = _clean(info.get("description") or "Tiada penerangan disediakan oleh sumber.", 2200)
                    url = _safe_url(info.get("url")) or ""
                    blocks = [
                        f"### {title}\n**Sumber** · {source}\n**Uploader** · {uploader}\n**{'Status' if info.get('live') else 'Durasi'}** · {'🔴 LIVE' if info.get('live') else duration}\n**Tontonan** · {views}",
                        f"**Penerangan**\n{description}",
                        f"**Pautan sumber**\n<{url}>",
                    ]
                    modal = modal_type(
                        *(text_type(block[:3900]) for block in blocks),
                        title="Maklumat video", custom_id=f"kirin_video:modal:{interaction.user.id}", timeout=120,
                    )
                    class VideoInfoModal(modal_type):
                        async def on_submit(self, modal_interaction: Any) -> None:
                            if str(getattr(getattr(modal_interaction, "user", None), "id", "")) != str(interaction.user.id):
                                await modal_interaction.response.send_message("❌ Popup ini bukan untuk pengguna ini.", ephemeral=True)
                            else:
                                await modal_interaction.response.defer()
                    await interaction.response.send_modal(VideoInfoModal(*modal.children, title="Maklumat video", custom_id=f"kirin_video:modal:{interaction.user.id}", timeout=120))
                    return
                await interaction.response.send_message(
                    embed=self._video_embed(info, details=True), ephemeral=True,
                    allowed_mentions=self.discord.AllowedMentions.none(),
                )

            button.callback = show_info
            view.add_item(button)
        return view

    def build_payload(self, info: Mapping[str, Any]) -> dict[str, Any]:
        url = _safe_url(info.get("url"))
        if not url:
            raise ValueError("Pautan sumber video tidak sah.")
        key = self._remember(url, info)
        view = self._view(key, url)
        payload: dict[str, Any] = {
            "embed": self._video_embed(info),
            "allowed_mentions": self.discord.AllowedMentions.none(),
        }
        if view is not None:
            payload["view"] = view
        return payload

    def register_commands(self, bot: Any, bridge: Any) -> None:
        @bot.bridge_command(
            name="video",
            description="Tonton video daripada link pelbagai sumber yt-dlp",
        )
        @bridge.bridge_option(
            "link",
            str,
            description="Link video daripada sumber yang disokong yt-dlp",
            min_length=8,
            max_length=2048,
        )
        async def _handle_video(ctx: Any, link: str) -> None:
            await _defer(ctx)
            try:
                info = await self.ytdlp.fetch_video_info(link)
                await _send(ctx, embed=self._video_embed(info), view=self._view(
                    self._remember(str(info["url"]), info),
                    str(info["url"]),
                ))
            except (ValueError, YtDlpError) as error:
                await _send(ctx, f"❌ { _clean(error, 300) }", ephemeral=True)
            except Exception:
                self.logger.exception("[Video] Gagal membaca link video.")
                await _send(ctx, "❌ Tidak dapat membaca link video itu. Semak yt-dlp dan cuba lagi.", ephemeral=True)

        async def video(ctx: Any, link: str) -> None:
            await _handle_video(ctx, link)

        @bot.command(name="vid")
        async def video_prefix(ctx: Any, *, link: str) -> None:
            await _handle_video(ctx, link)


def register_video_commands(
    bot: Any,
    bridge: Any,
    ytdlp: Any,
    logger: logging.Logger,
    *,
    discord_module: Any,
) -> VideoRuntime:
    runtime = VideoRuntime(ytdlp, logger, discord_module=discord_module)
    runtime.register_commands(bot, bridge)
    return runtime
