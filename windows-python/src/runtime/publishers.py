"""Manual L4D2 and age-restricted Adult Discord publishers."""
from __future__ import annotations

import asyncio
import logging
from collections.abc import Iterable
from typing import Any

from core.publisher_policy import ADULT_PREVIEW_HOSTS, fetch_page_info, safe_http_url


def _clean(value: object, limit: int = 1000) -> str:
    return " ".join(str(value or "").replace("\x00", "").split())[:limit]


def _url(value: object, label: str, *, required: bool = True) -> str | None:
    normalized = safe_http_url(value)
    if not normalized:
        if required:
            raise ValueError(f"{label} mesti URL http atau https yang sah.")
        return None
    return normalized


def _image_attachment(attachment: Any) -> str | None:
    if attachment is None:
        return None
    content_type = str(getattr(attachment, "content_type", "") or "").lower()
    if not content_type.startswith("image/"):
        raise ValueError("Preview mesti fail gambar PNG, JPG, WEBP atau format imej yang sah.")
    return _url(getattr(attachment, "url", None), "Preview image")


def _details(items: Iterable[tuple[str, object]]) -> str:
    rows = [f"**{label}**\n{_clean(value, 150)}" for label, value in items if value not in (None, "")]
    return "\n\n".join(rows)[:1024]


def _link_view(discord: Any, url: str | None, label: str) -> Any:
    if not url:
        return None
    view = discord.ui.View(timeout=180)
    view.add_item(discord.ui.Button(label=label[:80], style=discord.ButtonStyle.link, url=url))
    return view


def _bot_permissions(channel: Any, guild: Any) -> bool:
    if channel is None or not callable(getattr(channel, "send", None)):
        return False
    member = getattr(guild, "me", None)
    if member is None:
        bot_user = getattr(getattr(guild, "_state", None), "user", None)
        getter = getattr(guild, "get_member", None)
        member = getter(getattr(bot_user, "id", 0)) if callable(getter) and bot_user else None
    if member is None:
        return False
    permissions = channel.permissions_for(member)
    return all(bool(getattr(permissions, name, False)) for name in ("view_channel", "send_messages", "embed_links"))


def _has_manage_guild(ctx: Any) -> bool:
    return bool(getattr(getattr(getattr(ctx, "author", None), "guild_permissions", None), "manage_guild", False))


def _target_channel(ctx: Any, selected: Any, *, adult: bool = False) -> Any:
    channel = selected or getattr(ctx, "channel", None)
    guild = getattr(ctx, "guild", None)
    if guild is None or channel is None or not callable(getattr(channel, "send", None)):
        raise ValueError("Publisher hanya tersedia dalam text channel server.")
    is_text = getattr(channel, "is_text_based", None)
    if callable(is_text) and not is_text():
        raise ValueError("Pilih text channel Discord.")
    if adult and not bool(getattr(channel, "nsfw", False)):
        raise ValueError("Adult publisher hanya dibenarkan dalam channel Age-Restricted (18+).")
    if not _bot_permissions(channel, guild):
        raise ValueError("Bot perlukan View Channel, Send Messages dan Embed Links pada channel tujuan.")
    return channel


async def _reply(ctx: Any, content: str, *, ephemeral: bool = True) -> None:
    kwargs = {"content": content}
    if bool(getattr(ctx, "is_app", False)):
        kwargs["ephemeral"] = ephemeral
    await ctx.respond(**kwargs)


async def _defer(ctx: Any, *, ephemeral: bool = True) -> None:
    if not bool(getattr(ctx, "is_app", False)):
        return
    defer = getattr(ctx, "defer", None)
    if callable(defer):
        await defer(ephemeral=ephemeral)


async def _publish(
    ctx: Any,
    discord: Any,
    channel: Any,
    embed: Any,
    url: str | None,
    button_label: str,
    label: str,
) -> None:
    message = await channel.send(
        embed=embed,
        view=_link_view(discord, url, button_label),
        allowed_mentions=discord.AllowedMentions.none(),
    )
    await _reply(ctx, f"✅ {label} berjaya dipost dalam {channel.mention}.\n{message.jump_url}")


def _map_embed(discord: Any, data: dict[str, Any]) -> Any:
    embed = discord.Embed(title=data["name"], description=data["description"], color=0xE67E22, url=data.get("link"))
    embed.set_author(name="KIRIN • LEFT 4 DEAD 2 MAP")
    details = _details([
        ("Campaign", data.get("campaign")), ("Map ID", data.get("map_code")),
        ("Map Count", f'{data["map_count"]} map(s)' if data.get("map_count") else None),
        ("Creator", data.get("creator")),
    ])
    if details:
        embed.add_field(name="MAP INFORMATION", value=details, inline=False)
    if data.get("image"):
        embed.set_image(url=data["image"])
    embed.set_footer(text="Kirin Bots • Community Map Post")
    return embed


def _addon_embed(discord: Any, data: dict[str, Any]) -> Any:
    embed = discord.Embed(title=data["name"], description=data["description"], color=0x5865F2, url=data["link"])
    embed.set_author(name="KIRIN • LEFT 4 DEAD 2 ADD-ON")
    details = _details([
        ("Category", data.get("category")), ("Creator", data.get("author")),
        ("Version", data.get("version")), ("Last Updated", data.get("updated")),
    ])
    if details:
        embed.add_field(name="ADD-ON INFORMATION", value=details, inline=False)
    if data.get("image"):
        embed.set_image(url=data["image"])
    embed.set_footer(text="Kirin Bots • Community Add-on Post")
    return embed


def _adult_embed(discord: Any, kind: str, data: dict[str, Any], preview: dict[str, str]) -> Any:
    config = {
        "cosplay": ("COSPLAY", 0xD66BA0, [
            ("Character", data.get("character")), ("Cosplayer", data.get("cosplayer")),
            ("Source / Credit", data.get("source")),
        ]),
        "manga": ("MANGA", 0x9B7AE6, [
            ("Author", data.get("author")), ("Artist", data.get("artist")),
            ("Genre", data.get("genre")), ("Chapter / Volume", data.get("chapter")),
        ]),
        "video": ("VIDEO", 0x4D8DCC, [
            ("Creator", data.get("creator")), ("Category", data.get("category")),
            ("Duration", data.get("duration")),
        ]),
    }
    label, color, items = config[kind]
    title = data.get("title") or data.get("name")
    description = data.get("description") or preview.get("description") or "Sumber asal dibuka melalui pautan di bawah."
    embed = discord.Embed(title=_clean(title, 256), description=_clean(description, 1800), color=color, url=data["link"])
    embed.set_author(name=f"KIRIN • ADULT COLLECTION • 18+ • {label}")
    details = _details(items)
    if details:
        embed.add_field(name="CONTENT INFORMATION", value=details, inline=False)
    image = data.get("image") or preview.get("image")
    if image:
        embed.set_image(url=image)
    embed.set_footer(text="Kirin Bots • 18+ Age-Restricted Channel")
    return embed


def register_publisher_commands(
    bot: Any,
    bridge: Any,
    logger: logging.Logger,
    *,
    discord_module: Any,
) -> None:
    """Register the original /l4d2 and /adult manual publisher surfaces."""
    discord = discord_module
    log = logger

    @bot.bridge_group(name="l4d2", description="Manual publisher map dan add-on Left 4 Dead 2", invoke_without_command=True)
    async def l4d2(ctx: Any) -> None:
        await _reply(ctx, "Gunakan /l4d2 map atau /l4d2 addon untuk menerbitkan kad komuniti L4D2.")

    @l4d2.command(name="map", description="Post map L4D2 dengan kad Kirin")
    @bridge.bridge_option("name", str, description="Nama map", max_length=100)
    @bridge.bridge_option("description", str, description="Penerangan map", max_length=1800)
    @bridge.bridge_option("campaign", str, description="Nama campaign", required=False, max_length=100)
    @bridge.bridge_option("map_code", str, description="Map ID, contoh c1m1_hotel", required=False, max_length=100)
    @bridge.bridge_option("map_count", int, description="Bilangan map dalam campaign / pack", required=False, min_value=1, max_value=100)
    @bridge.bridge_option("creator", str, description="Nama pembuat map", required=False, max_length=100)
    @bridge.bridge_option("link", str, description="Link Workshop / sumber map", required=False, max_length=500)
    @bridge.bridge_option("image", discord.Attachment, description="Gambar preview / cover", required=False)
    @bridge.bridge_option("channel", discord.TextChannel, description="Channel tujuan; kosong = channel semasa", required=False)
    async def l4d2_map(
        ctx: Any, name: str, description: str, campaign: str | None = None,
        map_code: str | None = None, map_count: int | None = None,
        creator: str | None = None, link: str | None = None,
        image: Any = None, channel: Any = None,
    ) -> None:
        try:
            if not _has_manage_guild(ctx):
                raise ValueError("Command ini memerlukan permission Manage Server.")
            target = _target_channel(ctx, channel)
            data = {
                "name": _clean(name, 100), "description": _clean(description, 1800),
                "campaign": _clean(campaign, 100), "map_code": _clean(map_code, 100),
                "map_count": map_count, "creator": _clean(creator, 100),
                "link": _url(link, "Map link", required=False), "image": _image_attachment(image),
            }
            if not data["name"] or not data["description"]:
                raise ValueError("Nama map dan penerangan wajib diisi.")
            await _publish(ctx, discord, target, _map_embed(discord, data), data["link"], "View Map / Workshop", "Map")
        except Exception as error:
            log.exception("[Publisher] L4D2 map post gagal.")
            await _reply(ctx, f"❌ {_clean(error, 220)}")

    @l4d2.command(name="addon", description="Post add-on L4D2 dengan kad Kirin")
    @bridge.bridge_option("name", str, description="Nama add-on", max_length=100)
    @bridge.bridge_option("description", str, description="Penerangan add-on", max_length=1800)
    @bridge.bridge_option("link", str, description="Link Workshop / download", max_length=500)
    @bridge.bridge_option("category", str, description="Jenis add-on", required=False, max_length=100)
    @bridge.bridge_option("author", str, description="Nama creator", required=False, max_length=100)
    @bridge.bridge_option("version", str, description="Versi add-on", required=False, max_length=50)
    @bridge.bridge_option("updated", str, description="Tarikh kemas kini", required=False, max_length=50)
    @bridge.bridge_option("image", discord.Attachment, description="Gambar preview / cover", required=False)
    @bridge.bridge_option("channel", discord.TextChannel, description="Channel tujuan; kosong = channel semasa", required=False)
    async def l4d2_addon(
        ctx: Any, name: str, description: str, link: str, category: str | None = None,
        author: str | None = None, version: str | None = None,
        updated: str | None = None, image: Any = None, channel: Any = None,
    ) -> None:
        try:
            if not _has_manage_guild(ctx):
                raise ValueError("Command ini memerlukan permission Manage Server.")
            target = _target_channel(ctx, channel)
            data = {
                "name": _clean(name, 100), "description": _clean(description, 1800),
                "link": _url(link, "Addon link"), "category": _clean(category, 100),
                "author": _clean(author, 100), "version": _clean(version, 50),
                "updated": _clean(updated, 50), "image": _image_attachment(image),
            }
            if not data["name"] or not data["description"]:
                raise ValueError("Nama add-on dan penerangan wajib diisi.")
            await _publish(ctx, discord, target, _addon_embed(discord, data), data["link"], "Open Add-on / Workshop", "Add-on")
        except Exception as error:
            log.exception("[Publisher] L4D2 add-on post gagal.")
            await _reply(ctx, f"❌ {_clean(error, 220)}")

    @bot.bridge_group(name="adult", description="Manual publisher untuk koleksi 18+", invoke_without_command=True)
    async def adult(ctx: Any) -> None:
        await _reply(ctx, "Gunakan /adult cosplay, /adult manga atau /adult video di channel Age-Restricted (18+).")

    async def _adult_publish(ctx: Any, kind: str, data: dict[str, Any], button_label: str) -> None:
        if not _has_manage_guild(ctx):
            raise ValueError("Command ini memerlukan permission Manage Server.")
        target = _target_channel(ctx, None, adult=True)
        await _defer(ctx, ephemeral=True)
        preview = await asyncio.to_thread(fetch_page_info, data["link"], ADULT_PREVIEW_HOSTS)
        if not data.get("image") and preview.get("image"):
            data["image"] = preview["image"]
        embed = _adult_embed(discord, kind, data, preview)
        await _publish(ctx, discord, target, embed, data["link"], f"Open {button_label} Source", button_label)

    @adult.command(name="cosplay", description="Post kad koleksi cosplay 18+")
    @bridge.bridge_option("name", str, description="Nama post / tajuk cosplay", max_length=200)
    @bridge.bridge_option("description", str, description="Penerangan post", max_length=1800)
    @bridge.bridge_option("link", str, description="Link sumber asal", max_length=500)
    @bridge.bridge_option("character", str, description="Nama karakter", required=False, max_length=100)
    @bridge.bridge_option("cosplayer", str, description="Nama cosplayer", required=False, max_length=100)
    @bridge.bridge_option("source", str, description="Credit / sumber gambar", required=False, max_length=150)
    @bridge.bridge_option("image", discord.Attachment, description="Gambar manual", required=False)
    async def adult_cosplay(
        ctx: Any, name: str, description: str, link: str,
        character: str | None = None, cosplayer: str | None = None,
        source: str | None = None, image: Any = None,
    ) -> None:
        try:
            data = {
                "name": _clean(name, 200), "description": _clean(description, 1800),
                "link": _url(link, "Cosplay link"), "character": _clean(character, 100),
                "cosplayer": _clean(cosplayer, 100), "source": _clean(source, 150),
                "image": _image_attachment(image),
            }
            await _adult_publish(ctx, "cosplay", data, "Cosplay")
        except Exception as error:
            log.exception("[Publisher] Adult cosplay post gagal.")
            await _reply(ctx, f"❌ {_clean(error, 220)}")

    @adult.command(name="manga", description="Post kad manga 18+")
    @bridge.bridge_option("title", str, description="Tajuk manga", max_length=200)
    @bridge.bridge_option("description", str, description="Sinopsis / penerangan", max_length=1800)
    @bridge.bridge_option("link", str, description="Link sumber manga", max_length=500)
    @bridge.bridge_option("author", str, description="Nama author", required=False, max_length=100)
    @bridge.bridge_option("artist", str, description="Nama artist", required=False, max_length=100)
    @bridge.bridge_option("genre", str, description="Genre manga", required=False, max_length=100)
    @bridge.bridge_option("chapter", str, description="Chapter / volume", required=False, max_length=100)
    @bridge.bridge_option("image", discord.Attachment, description="Gambar manual", required=False)
    async def adult_manga(
        ctx: Any, title: str, description: str, link: str,
        author: str | None = None, artist: str | None = None,
        genre: str | None = None, chapter: str | None = None, image: Any = None,
    ) -> None:
        try:
            data = {
                "title": _clean(title, 200), "description": _clean(description, 1800),
                "link": _url(link, "Manga link"), "author": _clean(author, 100),
                "artist": _clean(artist, 100), "genre": _clean(genre, 100),
                "chapter": _clean(chapter, 100), "image": _image_attachment(image),
            }
            await _adult_publish(ctx, "manga", data, "Manga")
        except Exception as error:
            log.exception("[Publisher] Adult manga post gagal.")
            await _reply(ctx, f"❌ {_clean(error, 220)}")

    @adult.command(name="video", description="Post kad video 18+")
    @bridge.bridge_option("title", str, description="Tajuk video", max_length=200)
    @bridge.bridge_option("description", str, description="Penerangan video", max_length=1800)
    @bridge.bridge_option("link", str, description="Link video", max_length=500)
    @bridge.bridge_option("creator", str, description="Nama creator", required=False, max_length=100)
    @bridge.bridge_option("category", str, description="Kategori video", required=False, max_length=100)
    @bridge.bridge_option("duration", str, description="Durasi video", required=False, max_length=50)
    @bridge.bridge_option("image", discord.Attachment, description="Gambar manual", required=False)
    async def adult_video(
        ctx: Any, title: str, description: str, link: str,
        creator: str | None = None, category: str | None = None,
        duration: str | None = None, image: Any = None,
    ) -> None:
        try:
            data = {
                "title": _clean(title, 200), "description": _clean(description, 1800),
                "link": _url(link, "Video link"), "creator": _clean(creator, 100),
                "category": _clean(category, 100), "duration": _clean(duration, 50),
                "image": _image_attachment(image),
            }
            await _adult_publish(ctx, "video", data, "Video")
        except Exception as error:
            log.exception("[Publisher] Adult video post gagal.")
            await _reply(ctx, f"❌ {_clean(error, 220)}")


__all__ = ["register_publisher_commands"]
