"""Automatic Adult and L4D2 link-card publisher for incoming Discord messages."""
from __future__ import annotations

import asyncio
import logging
import re
from typing import Any
from urllib.parse import urlsplit

from core.publisher_policy import (
    ADULT_PREVIEW_HOSTS, L4D2_HOSTS, classify_adult_url, classify_l4d2_url,
    extract_urls, fetch_page_info, is_l4d2_channel_name, safe_http_url,
)


def _can_post(channel: Any, guild: Any, *, adult: bool) -> bool:
    if channel is None or not callable(getattr(channel, "send", None)):
        return False
    if adult and not bool(getattr(channel, "nsfw", False)):
        return False
    member = getattr(guild, "me", None)
    if member is None:
        return False
    permissions = channel.permissions_for(member)
    return all(bool(getattr(permissions, key, False)) for key in ("view_channel", "send_messages", "embed_links"))


def _adult_card(discord: Any, kind: str, info: dict[str, str], url: str) -> tuple[Any, str]:
    labels = {"cosplay": "COSPLAY", "manga": "MANGA", "anime": "HENTAI ANIME"}
    colors = {"cosplay": 0xD66BA0, "manga": 0x9B7AE6, "anime": 0xB84B9B}
    embed = discord.Embed(
        title=(info.get("title") or url.split("/")[2]).strip()[:250],
        description=(info.get("description") or "Sumber asal dibuka melalui pautan di bawah.")[:900],
        color=colors[kind], url=url,
    )
    embed.set_author(name=f"KIRIN • ADULT COLLECTION • 18+ • {labels[kind]}")
    embed.set_footer(text="Kirin Bots • 18+ Age-Restricted Channel")
    image = safe_http_url(info.get("image"))
    if image:
        embed.set_image(url=image)
    button_label = {"cosplay": "Open Cosplay", "manga": "Open Manga", "anime": "Open Hentai Anime"}[kind]
    return embed, button_label


def _l4d2_card(discord: Any, kind: str, info: dict[str, str], url: str) -> tuple[Any, str]:
    title = info.get("title") or ("Steam Workshop Item" if kind == "steam" else "GameMaps Download")
    text = f"{title} {info.get('description', '')} {urlsplit(url).path}".lower()
    is_map = bool(re.search(r"campaign|map|mission|survival|map pack|level", text, re.IGNORECASE))
    category = "MAP / CAMPAIGN" if is_map else "ADD-ON"
    source = "Steam Workshop" if kind == "steam" else "GameMaps"
    embed = discord.Embed(
        title=title[:250],
        description=(info.get("description") or "Left 4 Dead 2 community content. Buka sumber asal untuk maklumat lanjut.")[:900],
        color=0xE67E22 if is_map else 0x5865F2, url=url,
    )
    embed.set_author(name=f"KIRIN • LEFT 4 DEAD 2 • {source.upper()}")
    embed.add_field(name="CONTENT TYPE", value=category, inline=True)
    embed.add_field(name="SOURCE", value=source, inline=True)
    embed.set_footer(text="Kirin Bots • Left 4 Dead 2 Community")
    image = safe_http_url(info.get("image"))
    if image:
        embed.set_image(url=image)
    return embed, "View Map" if is_map else "Open Add-on"


class AutoLinkPublisher:
    """One safe auto-card per qualifying message, restricted to the known host list."""

    def __init__(self, logger: logging.Logger, *, discord_module: Any) -> None:
        self.logger = logger
        self.discord = discord_module

    async def _preview(self, url: str, hosts: tuple[str, ...]) -> dict[str, str]:
        return await asyncio.to_thread(fetch_page_info, url, hosts)

    async def on_message(self, message: Any) -> bool:
        guild = getattr(message, "guild", None)
        author = getattr(message, "author", None)
        if guild is None or getattr(author, "bot", False):
            return False
        urls = extract_urls(getattr(message, "content", ""))
        if not urls:
            return False
        channel = getattr(message, "channel", None)
        for raw_url in urls:
            url = safe_http_url(raw_url)
            if not url:
                continue
            adult_kind = classify_adult_url(url)
            if adult_kind and _can_post(channel, guild, adult=True):
                info = await self._preview(url, ADULT_PREVIEW_HOSTS)
                embed, label = _adult_card(self.discord, adult_kind, info, url)
                view = self.discord.ui.View(timeout=180)
                view.add_item(self.discord.ui.Button(label=label, style=self.discord.ButtonStyle.link, url=url))
                await channel.send(embed=embed, view=view, allowed_mentions=self.discord.AllowedMentions.none())
                return True

            l4d2_kind = classify_l4d2_url(url)
            if l4d2_kind and is_l4d2_channel_name(getattr(channel, "name", "")) and _can_post(channel, guild, adult=False):
                info = await self._preview(url, L4D2_HOSTS)
                embed, label = _l4d2_card(self.discord, l4d2_kind, info, url)
                view = self.discord.ui.View(timeout=180)
                view.add_item(self.discord.ui.Button(label=label, style=self.discord.ButtonStyle.link, url=url))
                await channel.send(embed=embed, view=view, allowed_mentions=self.discord.AllowedMentions.none())
                return True
        return False


__all__ = ["AutoLinkPublisher"]
