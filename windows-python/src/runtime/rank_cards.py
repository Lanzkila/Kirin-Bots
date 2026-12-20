"""Pillow renderer for the active Kirin rank profile and leaderboard cards."""
from __future__ import annotations

import io
import math
import socket
import ipaddress
from collections.abc import Mapping, Sequence
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener


RANK_VARIANTS = ("CLASSIC", "AURORA", "SPLIT", "GLASS", "EDGE")
WIDTH = 880
HEIGHT = 636
MAX_IMAGE_BYTES = 4 * 1024 * 1024
_DISCORD_IMAGE_HOSTS = {
    "cdn.discordapp.com",
    "media.discordapp.net",
    "images-ext-1.discordapp.net",
    "images-ext-2.discordapp.net",
}


def _number(value: object) -> int:
    if isinstance(value, bool):
        return 0
    try:
        number = float(value or 0)
    except (TypeError, ValueError, OverflowError):
        return 0
    if not math.isfinite(number) or number < 0:
        return 0
    return min(2**63 - 1, int(number))


def _compact(value: object) -> str:
    number = _number(value)
    for threshold, suffix in ((1_000_000_000, "B"), (1_000_000, "M"), (1_000, "K")):
        if number >= threshold:
            return f"{number / threshold:.1f}".rstrip("0").rstrip(".") + suffix
    return str(number)


def _text(value: object, fallback: str = "") -> str:
    text = " ".join(str(value or fallback).replace(chr(0), "").split())
    return text[:180] or fallback


def rank_variant_for(user_id: object) -> str:
    """Match the original deterministic FNV-1a user-to-variant selection."""
    value = str(user_id or "0")
    result = 2166136261
    encoded = value.encode("utf-16-le", errors="surrogatepass")
    for index in range(0, len(encoded), 2):
        unit = encoded[index] | (encoded[index + 1] << 8)
        result ^= unit
        result = (result * 16777619) & 0xFFFFFFFF
    return RANK_VARIANTS[result % len(RANK_VARIANTS)]


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req: Request, fp: Any, code: int, msg: str, headers: Any, newurl: str) -> None:
        return None


def load_discord_image(url: object) -> bytes | None:
    """Load only bounded HTTPS images from Discord's asset CDN hosts."""
    raw = str(url or "").strip()
    try:
        parsed = urlsplit(raw)
        host = (parsed.hostname or "").lower().rstrip(".")
        if parsed.scheme != "https" or host not in _DISCORD_IMAGE_HOSTS or parsed.username or parsed.password:
            return None
        rows = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
        if not rows or any(not ipaddress.ip_address(row[4][0].split("%", 1)[0]).is_global for row in rows):
            return None
        request = Request(raw, headers={"User-Agent": "KirinBots-RankCard/1.0", "Accept": "image/png,image/jpeg,image/webp"})
        opener = build_opener(_NoRedirect)
        with opener.open(request, timeout=4.0) as response:
            content_type = str(response.headers.get("Content-Type", "")).lower()
            if response.status != 200 or not content_type.startswith("image/"):
                return None
            payload = response.read(MAX_IMAGE_BYTES + 1)
            return payload if 0 < len(payload) <= MAX_IMAGE_BYTES else None
    except (HTTPError, URLError, OSError, ValueError, TimeoutError):
        return None


def _pillow() -> tuple[Any, Any, Any]:
    try:
        from PIL import Image, ImageDraw, ImageFont, ImageOps
    except ImportError as error:
        raise RuntimeError('Pillow belum dipasang. Pasang dependency optional "discord".') from error
    return Image, ImageDraw, ImageFont, ImageOps


def _font(ImageFont: Any, size: int, bold: bool = False) -> Any:
    candidates = (
        "C:/Windows/Fonts/arialbd.ttf" if bold else "C:/Windows/Fonts/arial.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation2/LiberationSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/liberation2/LiberationSans-Regular.ttf",
    )
    for candidate in candidates:
        try:
            return ImageFont.truetype(candidate, size=size)
        except OSError:
            continue
    return ImageFont.load_default()


def _fit(text_draw: Any, text: str, font_module: Any, size: int, max_width: int, *, bold: bool = True) -> tuple[str, Any]:
    font = _font(font_module, size, bold)
    candidate = _text(text, "Unknown")
    while len(candidate) > 1 and text_draw.textbbox((0, 0), candidate, font=font)[2] > max_width:
        candidate = candidate[:-2].rstrip() + "…"
        if len(candidate) <= 1:
            break
    return candidate, font


def _paste_cover(image_module: Any, image_ops: Any, canvas: Any, payload: bytes | None, box: tuple[int, int, int, int], radius: int) -> None:
    x, y, width, height = box
    try:
        avatar = image_module.open(io.BytesIO(payload)).convert("RGBA") if payload else None
        if avatar is None:
            return
        avatar = image_ops.fit(avatar, (width, height), method=image_module.Resampling.LANCZOS)
        mask = image_module.new("L", (width, height), 0)
        from PIL import ImageDraw
        ImageDraw.Draw(mask).rounded_rectangle((0, 0, width - 1, height - 1), radius=radius, fill=255)
        canvas.paste(avatar, (x, y), mask)
    except Exception:
        return


def _gradient(image: Any, top: tuple[int, int, int], bottom: tuple[int, int, int]) -> None:
    draw = __import__("PIL.ImageDraw", fromlist=["Draw"]).Draw(image)
    height = image.height
    for y in range(height):
        ratio = y / max(1, height - 1)
        color = tuple(round(top[index] + (bottom[index] - top[index]) * ratio) for index in range(3))
        draw.line((0, y, image.width, y), fill=color + (255,))


def render_rank_card(data: Mapping[str, Any]) -> bytes:
    """Render the current polished profile card (880×636) to PNG bytes."""
    Image, ImageDraw, ImageFont, ImageOps = _pillow()
    image = Image.new("RGBA", (WIDTH, HEIGHT), (28, 32, 48, 255))
    draw = ImageDraw.Draw(image)
    _gradient(image, (37, 38, 68), (20, 25, 39))
    draw = ImageDraw.Draw(image)

    purple = (199, 182, 255, 255)
    muted = (177, 179, 203, 255)
    ink = (240, 239, 249, 255)
    accent = (153, 128, 227, 255)

    draw.rounded_rectangle((0, 0, WIDTH - 1, HEIGHT - 1), radius=30, fill=(28, 32, 48, 255), outline=(78, 68, 106, 255), width=2)
    draw.rounded_rectangle((0, 0, WIDTH, 150), radius=30, fill=(48, 50, 81, 255))
    draw.rectangle((0, 118, WIDTH, 150), fill=(48, 50, 81, 255))
    for x in range(-180, WIDTH + 200, 115):
        draw.line((x, 150, x + 220, 0), fill=(196, 167, 242, 48), width=2)
    draw.ellipse((540, -110, 1000, 180), outline=(196, 167, 242, 48), width=2)
    draw.ellipse((500, -135, 1040, 200), outline=(196, 167, 242, 38), width=2)

    guild_name = _text(data.get("guild_name"), "Discord Server")
    display_name = _text(data.get("display_name"), "Unknown")
    username = _text(data.get("username"), "user")
    xp = _number(data.get("xp"))
    chat_xp = _number(data.get("chat_xp"))
    voice_xp = _number(data.get("voice_xp"))
    level = _number(data.get("level"))
    rank = _number(data.get("rank"))
    current = _number(data.get("current"))
    needed = max(1, _number(data.get("needed")))
    percent = max(0, min(100, _number(data.get("percent"))))
    reward_name = _text(data.get("reward_name"), "")

    draw.text((40, 27), "KIRIN RANK", fill=purple, font=_font(ImageFont, 25, True))
    guild_text, guild_font = _fit(draw, guild_name, ImageFont, 22, 420, bold=False)
    draw.text((840 - draw.textbbox((0, 0), guild_text, font=guild_font)[2], 29), guild_text, fill=(221, 211, 240, 255), font=guild_font)
    if reward_name:
        draw.rounded_rectangle((198, 104, 510, 144), radius=12, fill=(40, 36, 61, 255))
        draw.text((213, 109), f"Tier · {reward_name[:35]}", fill=purple, font=_font(ImageFont, 20, True))

    draw.rounded_rectangle((33, 103, 179, 249), radius=39, fill=(28, 32, 48, 255), outline=(157, 115, 216, 255), width=4)
    draw.rounded_rectangle((42, 112, 170, 240), radius=31, fill=(74, 63, 104, 255))
    _paste_cover(Image, ImageOps, image, data.get("avatar_bytes"), (46, 116, 120, 120), 28)
    draw = ImageDraw.Draw(image)
    if not data.get("avatar_bytes"):
        initials = "".join(part[:1] for part in display_name.split()[:2]).upper() or "K!"
        draw.text((106, 153), initials, anchor="mm", fill=ink, font=_font(ImageFont, 40, True))

    name_text, name_font = _fit(draw, display_name, ImageFont, 42, 620)
    draw.text((198, 154), name_text, fill=ink, font=name_font)
    user_text, user_font = _fit(draw, f"@{username}", ImageFont, 27, 620, bold=False)
    draw.text((200, 202), user_text, fill=muted, font=user_font)

    draw.rounded_rectangle((40, 269, 840, 395), radius=20, fill=(36, 41, 59, 255))
    draw.text((69, 286), "LEVEL", fill=muted, font=_font(ImageFont, 24, False))
    draw.text((480, 286), "SERVER RANK", fill=muted, font=_font(ImageFont, 24, False))
    draw.line((440, 290, 440, 373), fill=(55, 59, 81, 255), width=2)
    draw.text((68, 318), str(level), fill=purple, font=_font(ImageFont, 58, True))
    draw.text((478, 318), f"#{rank}" if rank else "—", fill=ink, font=_font(ImageFont, 58, True))

    draw.text((40, 409), f"Menuju Level {level + 1}", fill=ink, font=_font(ImageFont, 27, True))
    draw.rounded_rectangle((752, 410, 840, 450), radius=8, fill=(57, 48, 79, 255))
    draw.text((796, 430), f"{percent}%", fill=purple, font=_font(ImageFont, 23, True), anchor="mm")
    draw.rounded_rectangle((40, 464, 840, 480), radius=8, fill=(59, 54, 84, 255))
    fill_width = round(800 * percent / 100)
    if fill_width:
        draw.rounded_rectangle((40, 464, 40 + fill_width, 480), radius=8, fill=accent)
    draw.text((40, 495), f"{current:,} / {needed:,} XP", fill=muted, font=_font(ImageFont, 23, False))
    remaining = max(0, _number(data.get("next_level_xp")) - xp)
    draw.text((840, 495), f"{remaining:,} XP lagi", fill=muted, font=_font(ImageFont, 23, False), anchor="ra")
    draw.line((40, 553, 840, 553), fill=(55, 59, 81, 255), width=2)
    draw.text((40, 576), "Jumlah terkumpul", fill=muted, font=_font(ImageFont, 22, False))
    draw.text((840, 570), f"{xp:,} XP", fill=ink, font=_font(ImageFont, 28, True), anchor="ra")

    output = io.BytesIO()
    image.convert("RGB").save(output, format="PNG", optimize=True)
    return output.getvalue()


def render_leaderboard_card(
    guild_name: str,
    entries: Sequence[tuple[str, Mapping[str, Any]]],
    *,
    page: int = 0,
    page_size: int = 10,
    requester_id: object = "",
    member_names: Mapping[str, str] | None = None,
    member_levels: Mapping[str, int] | None = None,
    avatar_bytes_by_user: Mapping[str, bytes] | None = None,
    guild_icon_bytes: bytes | None = None,
) -> bytes:
    """Render a bounded leaderboard page with optional Discord profile and guild images."""
    Image, ImageDraw, ImageFont, ImageOps = _pillow()
    safe_page_size = max(1, min(10, int(page_size)))
    total_pages = max(1, (len(entries) + safe_page_size - 1) // safe_page_size)
    selected_page = max(0, min(total_pages - 1, int(page)))
    start = selected_page * safe_page_size
    visible = list(entries[start : start + safe_page_size])
    height = 230 + max(1, len(visible)) * 76 + 68
    image = Image.new("RGBA", (820, height), (27, 28, 32, 255))
    draw = ImageDraw.Draw(image)
    draw.rectangle((0, 0, 8, height), fill=(118, 87, 232, 255))
    draw.text((36, 22), _text(guild_name, "Discord Server")[:55], fill=(244, 244, 246, 255), font=_font(ImageFont, 34, True))
    draw.text((36, 68), "Server Score  |  All-time Rankings", fill=(185, 187, 195, 255), font=_font(ImageFont, 18, True))
    draw.rounded_rectangle((702, 26, 786, 110), radius=12, fill=(43, 45, 51, 255))
    if guild_icon_bytes:
        _paste_cover(Image, ImageOps, image, guild_icon_bytes, (702, 26, 84, 84), 12)
    else:
        initials = "".join(part[:1] for part in _text(guild_name, "G").split()[:2]).upper() or "G"
        draw.text((744, 68), initials, fill=(220, 220, 228, 255), font=_font(ImageFont, 25, True), anchor="mm")

    own_index = next((index for index, (user_id, _data) in enumerate(entries) if str(user_id) == str(requester_id)), None)
    own_data = entries[own_index][1] if own_index is not None else None
    draw.text((36, 123), "YOUR RANK", fill=(255, 255, 255, 255), font=_font(ImageFont, 21, True))
    if own_data is not None:
        status_line = f"You are rank #{own_index + 1} on this server"
        score_line = f"with a total of {_number(own_data.get('xp')):,} Server Score"
    else:
        status_line = "You do not have a server rank yet"
        score_line = "Chat or join voice to start earning Server Score"
    draw.text((36, 151), status_line, fill=(215, 216, 222, 255), font=_font(ImageFont, 18, False))
    draw.text((36, 178), score_line, fill=(231, 232, 236, 255), font=_font(ImageFont, 17, False))
    draw.rounded_rectangle((30, 201, 790, 230), radius=7, fill=(37, 39, 45, 255))
    draw.text((44, 207), "SERVER RANKINGS", fill=(155, 158, 168, 255), font=_font(ImageFont, 13, True))
    draw.text((776, 207), f"PAGE {selected_page + 1}/{total_pages}", fill=(155, 158, 168, 255), font=_font(ImageFont, 13, True), anchor="ra")

    names = member_names or {}
    levels = member_levels or {}
    avatars = avatar_bytes_by_user or {}
    rank_colors = ((244, 214, 78, 255), (213, 217, 224, 255), (216, 148, 97, 255))
    for offset, (user_id, data) in enumerate(visible):
        absolute = start + offset
        y = 244 + offset * 76
        is_self = str(user_id) == str(requester_id)
        background = (76, 79, 91, 255) if is_self else (74, 77, 85, 255)
        draw.rounded_rectangle((30, y, 790, y + 65), radius=9, fill=background)
        if is_self:
            draw.rounded_rectangle((30, y, 790, y + 65), radius=9, outline=(118, 87, 232, 255), width=2)

        draw.rounded_rectangle((37, y + 7, 88, y + 58), radius=8, fill=(52, 54, 60, 255))
        avatar = avatars.get(str(user_id))
        if avatar:
            _paste_cover(Image, ImageOps, image, avatar, (37, y + 7, 51, 51), 8)

        rank_color = rank_colors[absolute] if absolute < 3 else (240, 241, 243, 255)
        draw.text((103, y + 19), f"#{absolute + 1}", fill=rank_color, font=_font(ImageFont, 22, True))
        display = _text(names.get(str(user_id)) if isinstance(names, Mapping) else None, f"User {str(user_id)[-4:]}")
        display, display_font = _fit(draw, display, ImageFont, 22, 350, bold=True)
        draw.text((164, y + 17), display, fill=(245, 246, 249, 255), font=display_font)

        xp = _number(data.get("xp"))
        level = levels.get(str(user_id), data.get("level", 0))
        chat_xp = _number(data.get("chatXp"))
        voice_xp = _number(data.get("voiceXp"))
        draw.text(
            (164, y + 45),
            f"Lv.{_number(level)}  •  {xp:,} XP  •  Chat {chat_xp:,}  •  Voice {voice_xp:,}",
            fill=(213, 216, 224, 255),
            font=_font(ImageFont, 13, False),
        )

    footer_y = 244 + max(1, len(visible)) * 76 + 22
    draw.text((32, footer_y), "KIRIN SERVER SCORE", fill=(142, 145, 155, 255), font=_font(ImageFont, 12, True))
    draw.text((790, footer_y), f"{len(entries)} ranked members", fill=(185, 187, 195, 255), font=_font(ImageFont, 12, True), anchor="ra")
    output = io.BytesIO()
    image.convert("RGB").save(output, format="PNG", optimize=True)
    return output.getvalue()


__all__ = ["RANK_VARIANTS", "rank_variant_for", "load_discord_image", "render_rank_card", "render_leaderboard_card"]
