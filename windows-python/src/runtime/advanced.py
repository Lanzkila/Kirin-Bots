"""Advanced XP, voice-session, temporary-channel, reminder and AI runtime."""
from __future__ import annotations

import asyncio
import io
import json
import logging
import random
import re
import time
import urllib.error
import urllib.request
from types import SimpleNamespace
from datetime import datetime, timezone
from typing import Any

from config import Settings
from core.level_rewards import level_from_xp, tier_for_xp, xp_required_for_level
from .level_rewards import LevelRewardRuntime
from storage.advanced_store import AdvancedStore
from .rank_card import load_discord_image, render_leaderboard_card, render_rank_card


_SNOWFLAKE = re.compile(r"^\d{17,20}$")


def _is_bot(member: Any) -> bool:
    return bool(getattr(member, "bot", False) or getattr(getattr(member, "user", None), "bot", False))
_MENTION = re.compile(r"<@!?\d{17,20}>")


def _number(value: object) -> float:
    try:
        result = float(value or 0)
    except (TypeError, ValueError, OverflowError):
        return 0.0
    return result if result >= 0 and result < float("inf") else 0.0


def _short(value: object, limit: int = 100) -> str:
    text = " ".join(str(value or "").replace(chr(96), "'").split())
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _has(member: Any, permission: str) -> bool:
    return bool(getattr(getattr(member, "guild_permissions", None), permission, False))


def _is_components_v2(view: Any) -> bool:
    checker = getattr(view, "is_components_v2", None)
    if callable(checker):
        return bool(checker())
    return bool(getattr(view, "components_v2", False))


async def _respond(ctx: Any, content: str, *, ephemeral: bool = True, embed: Any = None, view: Any = None, file: Any = None) -> None:
    callback = getattr(ctx, "respond", None)
    if callable(callback):
        kwargs: dict[str, Any] = {"ephemeral": bool(ephemeral and getattr(ctx, "is_app", False))}
        if embed is not None:
            kwargs["embed"] = embed
        if view is not None:
            kwargs["view"] = view
        if file is not None:
            kwargs["file"] = file
        if view is not None and _is_components_v2(view):
            await callback(None, **kwargs)
        else:
            await callback(content, **kwargs)
        return
    callback = getattr(ctx, "send", None)
    if not callable(callback):
        raise RuntimeError("Context Discord tidak menyediakan kaedah menghantar mesej.")
    kwargs = {}
    if embed is not None:
        kwargs["embed"] = embed
    if view is not None:
        kwargs["view"] = view
    if file is not None:
        kwargs["file"] = file
    if view is not None and _is_components_v2(view):
        await callback(None, **kwargs)
    else:
        await callback(content, **kwargs)


class AdvancedRuntime:
    """Gateway adapter; all persistent mutations go through AdvancedStore."""

    def __init__(
        self,
        store: AdvancedStore,
        settings: Settings,
        logger: logging.Logger,
        *,
        discord_module: Any,
    ) -> None:
        self.store = store
        self.settings = settings
        self.logger = logger
        self.discord = discord_module
        self.bot: Any = None
        self._poll_task: asyncio.Task[None] | None = None
        self._restored = False
        self._ai_semaphore = asyncio.Semaphore(2)
        self._ai_cooldowns: dict[str, float] = {}
        self._voice_locks: dict[str, asyncio.Lock] = {}
        self.level_rewards = LevelRewardRuntime(store, logger, discord_module=discord_module)

    async def _store(self, method: str, *args: Any, **kwargs: Any) -> Any:
        return await asyncio.to_thread(getattr(self.store, method), *args, **kwargs)

    async def on_message(self, message: Any) -> None:
        guild = getattr(message, "guild", None)
        author = getattr(message, "author", None)
        if guild is None or author is None or getattr(author, "bot", False):
            return
        try:
            existing = await self._store("user", guild.id, author.id)
            now_ms = int(time.time() * 1000)
            if now_ms - int(_number(existing.get("lastChat"))) > 60_000:
                amount = random.randint(15, 25)
                award = await self._store("award_chat_xp", guild.id, author.id, amount, now=now_ms)
                if award.get("awarded"):
                    await self.level_rewards.sync(author, notify=True)
        except Exception:
            self.logger.exception("[Advanced] Chat XP gagal disimpan.")

        try:
            guild_data = await self._store("guild", guild.id)
            ai_channel_id = str(guild_data.get("aiChannelId") or "")
            bot_id = str(getattr(getattr(self.bot, "user", None), "id", ""))
            mentioned = bool(
                bot_id
                and any(str(getattr(user, "id", "")) == bot_id for user in (getattr(message, "mentions", []) or []))
            )
            in_ai_channel = ai_channel_id and str(getattr(message.channel, "id", "")) == ai_channel_id
            if not (mentioned or in_ai_channel):
                return
            prompt = _MENTION.sub("", str(getattr(message, "content", "") or "")).strip()
            if not prompt:
                return
            user_id = str(author.id)
            now = time.monotonic()
            last = self._ai_cooldowns.get(user_id, 0.0)
            if now - last < 8:
                return
            self._ai_cooldowns[user_id] = now
            if len(self._ai_cooldowns) > 5000:
                self._ai_cooldowns = {
                    key: value for key, value in self._ai_cooldowns.items()
                    if now - value < 3600
                }
            async with self._ai_semaphore:
                async with message.channel.typing():
                    response = await self.ask_ai(prompt, str(author))
            await message.reply(
                response,
                mention_author=False,
                allowed_mentions=self.discord.AllowedMentions.none(),
            )
        except Exception as error:
            self.logger.exception("[Advanced] AI message handler gagal.")
            try:
                await message.reply(
                    f"❌ {_short(error, 180)}",
                    mention_author=False,
                    allowed_mentions=self.discord.AllowedMentions.none(),
                )
            except Exception:
                self.logger.debug("[Advanced] AI error reply tidak dapat dihantar.", exc_info=True)

    async def ask_ai(self, prompt: str, user_label: str) -> str:
        api_key = self.settings.gemini_api_key
        if not api_key:
            raise RuntimeError("GEMINI_API_KEY belum diisi dalam .env.")
        clean_prompt = prompt.strip()
        if not clean_prompt or len(clean_prompt) > 4000:
            raise ValueError("Soalan mesti mengandungi 1 hingga 4000 aksara.")
        body = {
            "contents": [{
                "parts": [{
                    "text": f"Jawab ringkas dan sesuai untuk Discord. Pengguna {user_label}: {clean_prompt}"
                }]
            }],
            "generationConfig": {"maxOutputTokens": 700, "temperature": 0.7},
        }
        url = (
            "https://generativelanguage.googleapis.com/v1beta/models/"
            "gemini-2.5-flash:generateContent?key="
            + api_key
        )

        def request() -> str:
            payload = json.dumps(body, ensure_ascii=False).encode("utf-8")
            req = urllib.request.Request(
                url,
                data=payload,
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            try:
                with urllib.request.urlopen(req, timeout=25) as response:
                    result = json.loads(response.read(2 * 1024 * 1024).decode("utf-8"))
            except urllib.error.HTTPError as error:
                detail = ""
                try:
                    parsed = json.loads(error.read(32 * 1024).decode("utf-8"))
                    detail = str(parsed.get("error", {}).get("message") or "")
                except Exception:
                    pass
                raise RuntimeError(f"Gemini API menolak permintaan ({error.code}): {_short(detail, 140)}") from error
            except (urllib.error.URLError, TimeoutError, OSError) as error:
                raise RuntimeError("Gemini API tidak dapat dihubungi.") from error
            candidates = result.get("candidates") or []
            parts = (candidates[0].get("content") or {}).get("parts") or [] if candidates else []
            answer = "\n".join(str(part.get("text") or "") for part in parts).strip()
            if not answer:
                raise RuntimeError("Gemini tidak memulangkan jawapan teks.")
            return answer[:1900]

        return await asyncio.to_thread(request)

    async def on_voice_state_update(self, member: Any, before: Any, after: Any) -> None:
        if _is_bot(member):
            return
        guild = getattr(member, "guild", None)
        if guild is None:
            return
        guild_id, user_id = str(guild.id), str(member.id)
        before_channel = getattr(before, "channel", None)
        after_channel = getattr(after, "channel", None)
        now = int(time.time() * 1000)
        try:
            if before_channel is None and after_channel is not None:
                await self._store("start_voice_session", guild_id, user_id, after_channel.id, now)
            elif before_channel is not None and after_channel is not None and before_channel.id != after_channel.id:
                await self._store("update_voice_session", guild_id, user_id, after_channel.id, now)
            elif before_channel is not None and after_channel is None:
                await self._store("end_voice_session", guild_id, user_id, now)
        except Exception:
            self.logger.exception("[Advanced] Voice XP session update gagal.")

        try:
            await self.level_rewards.sync(member, notify=True)
        except Exception:
            self.logger.exception("[Advanced] Level reward role sync gagal.")

        try:
            await self._sync_temporary_voice(member, before_channel, after_channel)
        except Exception:
            self.logger.exception("[Advanced] Temporary voice channel update gagal.")

    async def _sync_temporary_voice(self, member: Any, old_channel: Any, new_channel: Any) -> None:
        guild = member.guild
        guild_id = str(guild.id)
        lock = self._voice_locks.setdefault(guild_id, asyncio.Lock())
        async with lock:
            config = await self._store("guild", guild.id)
            creator_id = str(config.get("tempCreatorId") or "")
            if new_channel is not None and str(new_channel.id) == creator_id:
                overwrite = self.discord.PermissionOverwrite(
                    manage_channels=True,
                    move_members=True,
                    connect=True,
                    speak=True,
                )
                display_name = re.sub(r"[\r\n]", " ", str(getattr(member, "display_name", "Member")))
                channel = await guild.create_voice_channel(
                    name=f"🔊 {display_name}"[:100],
                    category=getattr(new_channel, "category", None),
                    overwrites={member: overwrite},
                    reason=f"Temporary voice channel for {display_name}",
                )
                ids = [str(item) for item in config.get("tempChannels", []) if str(item).isdigit()]
                ids.append(str(channel.id))
                await self._store("update_guild_fields", guild.id, {"tempChannels": list(dict.fromkeys(ids))})
                try:
                    await member.move_to(channel, reason="Kirin temporary voice channel")
                except Exception:
                    try:
                        await self._store("update_guild_fields", guild.id, {
                            "tempChannels": [value for value in ids if value != str(channel.id)]
                        })
                        await channel.delete(reason="Kirin temporary voice setup failed")
                    except Exception:
                        self.logger.exception("[Advanced] Temporary voice rollback failed.")
                    raise

            if old_channel is not None:
                latest = await self._store("guild", guild.id)
                tracked = [str(item) for item in latest.get("tempChannels", [])]
                if str(old_channel.id) in tracked and not getattr(old_channel, "members", []):
                    try:
                        await old_channel.delete(reason="Kirin temporary voice channel is empty")
                    except Exception:
                        self.logger.exception("[Advanced] Temporary voice delete failed.")
                        return
                    remaining = [value for value in tracked if value != str(old_channel.id)]
                    await self._store("update_guild_fields", guild.id, {"tempChannels": remaining})

    async def checkpoint_voice(self) -> None:
        now = int(time.time() * 1000)
        active: list[dict[str, str]] = []
        for guild in list(getattr(self.bot, "guilds", []) or []):
            for member in list(getattr(guild, "members", []) or []):
                if _is_bot(member):
                    continue
                channel = getattr(getattr(member, "voice", None), "channel", None)
                if channel is None:
                    continue
                active.append({
                    "guildId": str(guild.id),
                    "userId": str(member.id),
                    "channelId": str(channel.id),
                })
        await self._store("sync_voice_sessions", active, now)
        for guild in list(getattr(self.bot, "guilds", []) or []):
            for member in list(getattr(guild, "members", []) or []):
                if not _is_bot(member) and getattr(getattr(member, "voice", None), "channel", None) is not None:
                    await self.level_rewards.sync(member, notify=True)
        await self.level_rewards.sweep(self.bot, notify=True)

    async def restore(self) -> None:
        if self.bot is None:
            return
        active: list[dict[str, str]] = []
        for guild in list(getattr(self.bot, "guilds", []) or []):
            config = await self._store("guild", guild.id)
            temporary_ids = [str(item) for item in config.get("tempChannels", [])]
            remaining = []
            for channel_id in temporary_ids:
                channel = guild.get_channel(int(channel_id)) if channel_id.isdigit() else None
                if channel is None and channel_id.isdigit():
                    try:
                        channel = await guild.fetch_channel(int(channel_id))
                    except Exception:
                        channel = None
                if channel is None:
                    continue
                if not getattr(channel, "members", []):
                    try:
                        await channel.delete(reason="Kirin restore: empty temporary voice channel")
                    except Exception:
                        remaining.append(channel_id)
                else:
                    remaining.append(channel_id)
            if remaining != temporary_ids:
                await self._store("update_guild_fields", guild.id, {"tempChannels": remaining})

            for member in list(getattr(guild, "members", []) or []):
                if _is_bot(member):
                    continue
                channel = getattr(getattr(member, "voice", None), "channel", None)
                if channel is None:
                    continue
                active.append({
                    "guildId": str(guild.id),
                    "userId": str(member.id),
                    "channelId": str(channel.id),
                })

        # Reset checkpoints at startup: time spent offline must never generate XP.
        await self._store("sync_voice_sessions", active, int(time.time() * 1000), reset=True)
        await self.level_rewards.sweep(self.bot, notify=False)

    async def poll_reminders(self) -> None:
        due = await self._store(
            "take_due_reminders",
            int(time.time() * 1000),
            catchup_window_ms=86_400_000,
        )
        for item in due:
            guild_id = str(item.get("guildId") or "")
            channel_id = str(item.get("channelId") or "")
            user_id = str(item.get("userId") or "")
            channel = None
            if channel_id.isdigit():
                channel = self.bot.get_channel(int(channel_id))
                if channel is None:
                    try:
                        channel = await self.bot.fetch_channel(int(channel_id))
                    except Exception:
                        channel = None
            if channel is None or not callable(getattr(channel, "send", None)):
                continue
            try:
                await channel.send(
                    f"⏰ <@{user_id}> {_short(item.get('text'), 1500)}",
                    allowed_mentions=(
                        self.discord.AllowedMentions(users=[self.discord.Object(id=int(user_id))], roles=False, everyone=False)
                        if _SNOWFLAKE.fullmatch(user_id)
                        else self.discord.AllowedMentions.none()
                    ),
                )
            except Exception:
                self.logger.exception("[Advanced] Reminder delivery gagal (%s/%s).", guild_id, channel_id)

    async def on_ready(self) -> None:
        if not self._restored:
            try:
                await self.restore()
                await self.poll_reminders()
            except Exception:
                self.logger.exception("[Advanced] Restore runtime gagal.")
            self._restored = True
        if self._poll_task is None or self._poll_task.done():
            self._poll_task = asyncio.create_task(self._poll_loop(), name="kirin-advanced-poller")

    async def _poll_loop(self) -> None:
        try:
            while True:
                await asyncio.sleep(60)
                try:
                    await self.checkpoint_voice()
                except Exception:
                    self.logger.exception("[Advanced] Voice checkpoint gagal; poller diteruskan.")
                try:
                    await self.poll_reminders()
                except Exception:
                    self.logger.exception("[Advanced] Reminder polling gagal; poller diteruskan.")
        except asyncio.CancelledError:
            raise
        except Exception:
            self.logger.exception("[Advanced] Poller berhenti selepas ralat.")
            self._poll_task = None

    async def shutdown(self) -> None:
        task = self._poll_task
        self._poll_task = None
        if task is not None and not task.done():
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass
        try:
            await self.checkpoint_voice()
        except Exception:
            self.logger.exception("[Advanced] Final voice checkpoint gagal.")

    def _rank_data(self, guild_data: dict[str, Any], user_id: object) -> tuple[dict[str, Any], int | None, list[tuple[str, dict[str, Any]]]]:
        users = guild_data.get("users") if isinstance(guild_data.get("users"), dict) else {}
        entries = [
            (str(key), value if isinstance(value, dict) else {})
            for key, value in users.items()
        ]
        entries.sort(key=lambda pair: (
            -_number(pair[1].get("xp")),
            -_number(pair[1].get("voiceXp")),
            pair[0],
        ))
        rank_index = next((index for index, (key, _value) in enumerate(entries) if key == str(user_id)), None)
        selected = dict(users.get(str(user_id)) or {})
        return selected, rank_index + 1 if rank_index is not None else None, entries

    def _rank_embed(self, guild: Any, user: Any, member: Any, data: dict[str, Any], rank: int | None) -> Any:
        xp = int(_number(data.get("xp")))
        level = level_from_xp(xp)
        start_xp = xp_required_for_level(level)
        next_xp = xp_required_for_level(level + 1)
        needed = max(1, next_xp - start_xp)
        current = max(0, xp - start_xp)
        percent = max(0, min(100, int(current / needed * 100)))
        filled = max(0, min(14, round(percent / 100 * 14)))
        bar = "▰" * filled + "▱" * (14 - filled)
        tier = tier_for_xp(xp)
        tier_name = f"Kirin {tier.name}" if tier and not tier.name.startswith("Kirin ") else (tier.name if tier else "Belum ada")
        name = getattr(member, "display_name", None) or getattr(user, "global_name", None) or getattr(user, "name", "User")
        embed = self.discord.Embed(
            title=f"{_short(name, 100)} • Level {level}",
            description=(
                f"**Server Rank:** {f'#{rank}' if rank else '—'} · **{xp:,} XP**\n"
                f"**Progress ke Level {level + 1}**\n{bar} **{percent}%**\n"
                f"{current:,} / {needed:,} XP"
            ),
            color=getattr(member, "color", None) or 0x5865F2,
        )
        embed.add_field(name="💬 Chat XP", value=f"{int(_number(data.get('chatXp'))):,}", inline=True)
        embed.add_field(name="🔊 Voice XP", value=f"{int(_number(data.get('voiceXp'))):,}", inline=True)
        embed.add_field(name="🎖️ Tier", value=_short(tier_name, 80), inline=True)
        avatar = getattr(getattr(user, "display_avatar", None), "url", None)
        if avatar:
            embed.set_thumbnail(url=avatar)
        embed.set_footer(text=f"Kirin Leveling • {guild.name}")
        return embed

    async def _rank_card(self, guild: Any, user: Any, member: Any, data: dict[str, Any], rank: int | None) -> tuple[Any, Any]:
        xp = int(_number(data.get("xp")))
        level = level_from_xp(xp)
        start_xp = xp_required_for_level(level)
        next_xp = xp_required_for_level(level + 1)
        needed = max(1, next_xp - start_xp)
        current = max(0, xp - start_xp)
        percent = max(0, min(100, int(current / needed * 100)))
        tier = tier_for_xp(xp)
        reward_name = tier.name if tier else None
        display_name = getattr(member, "display_name", None) or getattr(user, "global_name", None) or getattr(user, "name", "User")
        avatar_url = getattr(getattr(user, "display_avatar", None), "url", None)
        avatar_bytes = await asyncio.to_thread(load_discord_image, avatar_url)
        card_data = {
            "guild_name": getattr(guild, "name", "Discord Server"),
            "display_name": display_name,
            "username": getattr(user, "name", "user"),
            "xp": xp,
            "chat_xp": data.get("chatXp", 0),
            "voice_xp": data.get("voiceXp", 0),
            "level": level,
            "rank": rank,
            "current": current,
            "needed": needed,
            "percent": percent,
            "next_level_xp": next_xp,
            "reward_name": reward_name,
            "avatar_bytes": avatar_bytes,
        }
        png = await asyncio.to_thread(render_rank_card, card_data)
        embed = self._rank_embed(guild, user, member, data, rank)
        embed.set_image(url="attachment://kirin-rank.png")
        return embed, self.discord.File(io.BytesIO(png), filename="kirin-rank.png")

    def _rank_controls(self, ctx: Any, user: Any, member: Any, data: dict[str, Any], rank: int | None, *, include_image: bool = False) -> Any:
        """Build owner-scoped Menu and More Info controls for the rank card."""
        ui = getattr(self.discord, "ui", None)
        view_type = getattr(ui, "View", None)
        button_type = getattr(ui, "Button", None)
        designer_type = getattr(ui, "DesignerView", None)
        container_type = getattr(ui, "Container", None)
        text_type = getattr(ui, "TextDisplay", None)
        row_type = getattr(ui, "ActionRow", None)
        modal_type = getattr(ui, "DesignerModal", None)
        styles = getattr(self.discord, "ButtonStyle", None)
        if not callable(view_type) or not callable(button_type) or styles is None:
            return None
        owner_id = str(getattr(getattr(ctx, "author", None), "id", ""))
        target_id = str(getattr(user, "id", ""))
        view = view_type(timeout=180)
        menu = button_type(
            label="Menu", emoji="📖", style=styles.secondary,
            custom_id=f"rank_panel:menu:{owner_id}:{target_id}",
        )
        more = button_type(
            label="More Info", emoji="ℹ️", style=styles.secondary,
            custom_id=f"rank_panel:info:{owner_id}:{target_id}",
        )

        async def permitted(interaction: Any) -> bool:
            if str(getattr(getattr(interaction, "user", None), "id", "")) == owner_id:
                return True
            await interaction.response.send_message(
                "❌ Menu Rank ini milik pengguna yang membuka kad tersebut.", ephemeral=True
            )
            return False

        async def show_more(interaction: Any) -> None:
            if not await permitted(interaction):
                return
            xp = int(_number(data.get("xp")))
            level = level_from_xp(xp)
            start_xp = xp_required_for_level(level)
            next_xp = xp_required_for_level(level + 1)
            needed = max(1, next_xp - start_xp)
            current = max(0, xp - start_xp)
            percent = max(0, min(100, int(current / needed * 100)))
            tier = tier_for_xp(xp)
            display_name = getattr(member, "display_name", None) or getattr(user, "global_name", None) or getattr(user, "name", "User")
            details = self.discord.Embed(
                title=f"Maklumat Rank · {_short(display_name, 100)}",
                description=f"**Level {level:,}** · **Rank {('#' + str(rank)) if rank else '—'}**\nProgress ke Level {level + 1}: **{percent}%**\n{current:,} / {needed:,} XP · Baki {max(0, next_xp - xp):,} XP",
                color=getattr(member, "color", None) or 0x9980E3,
            )
            details.add_field(name="💬 Chat XP", value=f"{int(_number(data.get('chatXp'))):,}", inline=True)
            details.add_field(name="🔊 Voice XP", value=f"{int(_number(data.get('voiceXp'))):,}", inline=True)
            details.add_field(name="⭐ Jumlah XP", value=f"{xp:,}", inline=True)
            details.add_field(name="🎖️ Tier", value=_short(tier.name if tier else "Belum ada", 100), inline=True)
            if callable(modal_type) and callable(text_type):
                display_name = _short(display_name, 100)

                class RankInfoModal(modal_type):
                    async def on_submit(self, modal_interaction: Any) -> None:
                        if str(getattr(modal_interaction.user, "id", "")) != owner_id:
                            await modal_interaction.response.send_message("❌ Paparan ini bukan untuk kamu.", ephemeral=True)
                        else:
                            await modal_interaction.response.defer()
                await interaction.response.send_modal(RankInfoModal(
                    text_type(f"### {display_name}\nLevel **{level:,}** · Rank **{('#' + str(rank)) if rank else '—'}** · Tier **{_short(tier.name if tier else 'Belum ada', 80)}**"),
                    text_type(f"**Chat XP** · {int(_number(data.get('chatXp'))):,}\n**Voice XP** · {int(_number(data.get('voiceXp'))):,}\n**Jumlah XP** · {xp:,}"),
                    text_type(f"**Menuju Level {level + 1}** · {percent}%\n{current:,} / {needed:,} XP\n**Baki** · {max(0, next_xp - xp):,} XP"),
                    title="Maklumat Rank", custom_id=f"rank_panel:close:{owner_id}", timeout=120,
                ))
                return
            await interaction.response.send_message(embed=details, ephemeral=True, allowed_mentions=self.discord.AllowedMentions.none())

        async def show_menu(interaction: Any) -> None:
            if not await permitted(interaction):
                return
            options = [
                self.discord.SelectOption(label="Leaderboard server", value="leaderboard", emoji="🏆"),
                self.discord.SelectOption(label="Rank saya", value="self", emoji="👤"),
                self.discord.SelectOption(label="Ganjaran Level", value="rewards", emoji="🎖️"),
                self.discord.SelectOption(label="Muat semula kad", value="refresh", emoji="🔄"),
            ]
            if _has(getattr(ctx, "author", None), "manage_guild") and _has(getattr(ctx, "author", None), "manage_roles"):
                options.append(self.discord.SelectOption(label="Tetapan ganjaran", value="reward_admin", emoji="⚙️"))
            selector = ui.Select(placeholder="Pilih tindakan Rank", min_values=1, max_values=1, options=options)
            menu_view = view_type(timeout=120)

            async def choose(interaction2: Any) -> None:
                if not await permitted(interaction2):
                    return
                selected = str((getattr(selector, "values", []) or [""])[0])
                await interaction2.response.defer(ephemeral=True)
                guild = interaction2.guild
                if selected == "reward_admin":
                    if not (_has(interaction2.user, "manage_guild") and _has(interaction2.user, "manage_roles")):
                        await interaction2.followup.send("❌ Perlukan Manage Server dan Manage Roles.", ephemeral=True)
                        return
                    status_embed, status_panel = await self.level_rewards.admin_panel(guild, owner_id)
                    if _is_components_v2(status_panel):
                        await interaction2.followup.send(view=status_panel, ephemeral=True)
                    else:
                        await interaction2.followup.send(embed=status_embed, view=status_panel, ephemeral=True)
                    return
                if selected == "leaderboard":
                    _chosen, _position, rows = self._rank_data(await self._store("guild", guild.id), "")
                    total_pages = max(1, (len(rows) + 9) // 10)
                    try:
                        card, file = await self._leaderboard_card(guild, rows, 0, owner_id)
                        await interaction2.followup.send(
                            embed=card, file=file, view=self._leaderboard_view(
                                SimpleNamespace(author=interaction2.user, guild=guild), rows, 0
                            ) if total_pages > 1 else None, ephemeral=True
                        )
                    except Exception:
                        self.logger.exception("[Advanced] Menu Rank leaderboard gagal dirender.")
                        await interaction2.followup.send(
                            embed=self._leaderboard_embed(guild, rows, 0),
                            view=self._leaderboard_view(SimpleNamespace(author=interaction2.user, guild=guild), rows, 0) if total_pages > 1 else None,
                            ephemeral=True
                        )
                    return
                selected_user = interaction2.user if selected == "self" else user
                selected_member = guild.get_member(selected_user.id)
                if selected_member is None:
                    try:
                        selected_member = await guild.fetch_member(selected_user.id)
                    except Exception:
                        selected_member = None
                if selected == "rewards":
                    rewards_embed, rewards_panel = await self.level_rewards.user_panel(
                        guild, selected_user, selected_member, owner_id, 0
                    )
                    if _is_components_v2(rewards_panel):
                        await interaction2.followup.send(view=rewards_panel, ephemeral=True)
                    else:
                        await interaction2.followup.send(embed=rewards_embed, view=rewards_panel, ephemeral=True)
                    return
                selected_data = await self._store("user", guild.id, selected_user.id)
                guild_data = await self._store("guild", guild.id)
                _selected, selected_rank, _rows = self._rank_data(guild_data, selected_user.id)
                try:
                    card, file = await self._rank_card(guild, selected_user, selected_member, selected_data, selected_rank)
                except Exception:
                    self.logger.exception("[Advanced] Menu Rank refresh card gagal dirender.")
                    card = self._rank_embed(guild, selected_user, selected_member, selected_data, selected_rank)
                    file = None
                new_ctx = SimpleNamespace(author=interaction2.user, guild=guild)
                controls = self._rank_controls(new_ctx, selected_user, selected_member, selected_data, selected_rank, include_image=file is not None)
                if _is_components_v2(controls):
                    await interaction2.followup.send(view=controls, file=file, ephemeral=True)
                else:
                    await interaction2.followup.send(embed=card, file=file, view=controls, ephemeral=True)

            if callable(modal_type) and callable(getattr(ui, "Label", None)):
                class RankMenuModal(modal_type):
                    async def on_submit(self, modal_interaction: Any) -> None:
                        await choose(modal_interaction)
                await interaction.response.send_modal(RankMenuModal(
                    ui.Label(label="Pilih tindakan", item=selector),
                    title="Menu Rank", custom_id=f"rank_panel:choose:{owner_id}:{target_id}", timeout=120,
                ))
            else:
                selector.callback = choose
                menu_view.add_item(selector)
                await interaction.response.send_message("**Menu Rank** · Pilih tindakan yang mahu dibuka.", view=menu_view, ephemeral=True)

        menu.callback = show_menu
        more.callback = show_more
        if callable(designer_type) and callable(container_type) and callable(text_type) and callable(row_type):
            xp = int(_number(data.get("xp")))
            level = level_from_xp(xp)
            next_xp = xp_required_for_level(level + 1)
            percent = max(0, min(100, int((xp - xp_required_for_level(level)) / max(1, next_xp - xp_required_for_level(level)) * 100)))
            display_name = getattr(member, "display_name", None) or getattr(user, "global_name", None) or getattr(user, "name", "User")
            designer_view = designer_type(timeout=180)
            container = container_type(color=0x9980E3)
            if include_image and callable(getattr(ui, "MediaGallery", None)):
                gallery = ui.MediaGallery()
                gallery.add_item("attachment://kirin-rank.png")
                container.add_item(gallery)
            else:
                container.add_text(f"### {_short(display_name, 100)}\n**Level {level:,} · Rank {('#' + str(rank)) if rank else '—'}**\n**{xp:,} XP**\n**Menuju Level {level + 1} · {percent}%**")
            container.add_item(row_type(menu, more))
            designer_view.add_item(container)
            designer_view.components_v2 = True
            return designer_view
        view.add_item(menu)
        view.add_item(more)
        return view
    async def _leaderboard_card(self, guild: Any, entries: list[tuple[str, dict[str, Any]]], page: int, requester_id: object = "") -> tuple[Any, Any]:
        start = max(0, page) * 10
        visible = entries[start : start + 10]

        async def resolve_member(user_id: str) -> tuple[str, str | None, int]:
            member = None
            try:
                member = guild.get_member(int(user_id))
            except (TypeError, ValueError, OverflowError):
                member = None
            if member is None:
                try:
                    member = await guild.fetch_member(int(user_id))
                except Exception:
                    member = None
            name = (
                getattr(member, "display_name", None)
                or getattr(getattr(member, "user", None), "global_name", None)
                or getattr(getattr(member, "user", None), "name", None)
                or f"User {str(user_id)[-4:]}"
            )
            avatar_url = getattr(getattr(member, "display_avatar", None), "url", None)
            if not avatar_url:
                avatar_url = getattr(getattr(getattr(member, "user", None), "display_avatar", None), "url", None)
            data = next((item for key, item in visible if str(key) == str(user_id)), {})
            return str(name), avatar_url, level_from_xp(data.get("xp"))

        profiles = await asyncio.gather(*(resolve_member(str(user_id)) for user_id, _data in visible))
        member_names = {str(user_id): profile[0] for (user_id, _data), profile in zip(visible, profiles)}
        member_levels = {str(user_id): profile[2] for (user_id, _data), profile in zip(visible, profiles)}

        async def fetch_image(url: str | None) -> bytes | None:
            if not url:
                return None
            return await asyncio.to_thread(load_discord_image, url)

        avatar_payloads = await asyncio.gather(*(fetch_image(profile[1]) for profile in profiles))
        avatar_bytes_by_user = {
            str(user_id): payload
            for (user_id, _data), payload in zip(visible, avatar_payloads)
            if payload
        }
        guild_icon_url = getattr(getattr(guild, "icon", None), "url", None)
        guild_icon_bytes = await fetch_image(guild_icon_url)

        png = await asyncio.to_thread(
            render_leaderboard_card,
            getattr(guild, "name", "Discord Server"),
            entries,
            page=page,
            page_size=10,
            requester_id=requester_id,
            member_names=member_names,
            member_levels=member_levels,
            avatar_bytes_by_user=avatar_bytes_by_user,
            guild_icon_bytes=guild_icon_bytes,
        )
        total_pages = max(1, (len(entries) + 9) // 10)
        embed = self.discord.Embed(
            title=f"{getattr(guild, 'name', 'Server')} • Level Leaderboard",
            description=f"Halaman {page + 1}/{total_pages} · {len(entries)} pemain",
            color=0x7657E8,
        )
        embed.set_image(url="attachment://kirin-leaderboard.png")
        return embed, self.discord.File(io.BytesIO(png), filename="kirin-leaderboard.png")

    def _leaderboard_embed(self, guild: Any, entries: list[tuple[str, dict[str, Any]]], page: int, page_size: int = 10) -> Any:
        total_pages = max(1, (len(entries) + page_size - 1) // page_size)
        start = page * page_size
        rows = []
        for index, (user_id, data) in enumerate(entries[start:start + page_size], start + 1):
            level = level_from_xp(data.get("xp"))
            medal = ("🥇", "🥈", "🥉")[index - 1] if index <= 3 else f"**{index}.**"
            rows.append(
                f"{medal} <@{user_id}> · **Lv.{level}** · **{int(_number(data.get('xp'))):,} XP**\n"
                f"╰ 💬 {int(_number(data.get('chatXp'))):,} · 🔊 {int(_number(data.get('voiceXp'))):,}"
            )
        embed = self.discord.Embed(
            title=f"{guild.name} • Level Leaderboard",
            description="\n\n".join(rows) or "Belum ada data level dalam server ini.",
            color=0xFEE75C if page == 0 else 0x5865F2,
        )
        embed.set_footer(text=f"Halaman {page + 1}/{total_pages} • {len(entries)} pemain")
        return embed

    def _leaderboard_view(self, ctx: Any, entries: list[tuple[str, dict[str, Any]]], page: int, page_size: int = 10) -> Any:
        total_pages = max(1, (len(entries) + page_size - 1) // page_size)
        holder = {"page": page}
        view = self.discord.ui.View(timeout=120)
        previous = self.discord.ui.Button(
            label="Prev", emoji="◀️", style=self.discord.ButtonStyle.secondary,
            disabled=page <= 0,
        )
        following = self.discord.ui.Button(
            label="Next", emoji="▶️", style=self.discord.ButtonStyle.secondary,
            disabled=page >= total_pages - 1,
        )

        async def move(interaction: Any, delta: int) -> None:
            if str(interaction.user.id) != str(ctx.author.id):
                await interaction.response.send_message(
                    "❌ Hanya orang yang membuka leaderboard ini boleh menukar halaman.",
                    ephemeral=True,
                )
                return
            holder["page"] = max(0, min(total_pages - 1, holder["page"] + delta))
            try:
                embed, image_file = await self._leaderboard_card(ctx.guild, entries, holder["page"], ctx.author.id)
                await interaction.response.edit_message(
                    embed=embed,
                    file=image_file,
                    attachments=[],
                    view=self._leaderboard_view(ctx, entries, holder["page"], page_size),
                )
            except Exception:
                self.logger.exception("[Advanced] Leaderboard image render gagal; paparan teks digunakan.")
                await interaction.response.edit_message(
                    embed=self._leaderboard_embed(ctx.guild, entries, holder["page"], page_size),
                    attachments=[],
                    view=self._leaderboard_view(ctx, entries, holder["page"], page_size),
                )

        page_style = getattr(self.discord.ButtonStyle, "primary", self.discord.ButtonStyle.secondary)
        page_button = self.discord.ui.Button(
            label=f"{page + 1}/{total_pages}", style=page_style, disabled=True,
            custom_id="level_lb_page",
        )
        previous.callback = lambda interaction: move(interaction, -1)
        following.callback = lambda interaction: move(interaction, 1)
        view.add_item(previous)
        view.add_item(page_button)
        view.add_item(following)
        return view

    async def _require_manage_guild(self, ctx: Any) -> bool:
        if getattr(ctx, "guild", None) is None:
            await _respond(ctx, "❌ Command ini hanya boleh digunakan dalam server.")
            return False
        if _has(getattr(ctx, "author", None), "manage_guild"):
            return True
        await _respond(ctx, "❌ Command ini memerlukan permission Manage Server.")
        return False

    def register_commands(self, bot: Any, bridge: Any) -> None:
        self.bot = bot
        self.level_rewards.bot = bot
        discord = self.discord

        @bot.bridge_command(name="rank", description="Lihat level dan XP")
        @bridge.bridge_option("user", discord.User, description="Pengguna pilihan", required=False)
        async def rank(ctx: Any, user: Any = None) -> None:
            if getattr(ctx, "guild", None) is None:
                await _respond(ctx, "❌ Command ini hanya boleh digunakan dalam server.")
                return
            target = user or ctx.author
            member = ctx.guild.get_member(target.id)
            if member is None:
                try:
                    member = await ctx.guild.fetch_member(target.id)
                except Exception:
                    member = None
            if member is not None:
                await self.level_rewards.sync(member, notify=True)
            data = await self._store("user", ctx.guild.id, target.id)
            guild_data = await self._store("guild", ctx.guild.id)
            selected, rank_position, _entries = self._rank_data(guild_data, target.id)
            profile = selected or data
            try:
                embed, image_file = await self._rank_card(ctx.guild, target, member, profile, rank_position)
                controls = self._rank_controls(ctx, target, member, profile, rank_position, include_image=True)
                if _is_components_v2(controls):
                    await _respond(ctx, "", ephemeral=False, view=controls, file=image_file)
                else:
                    await _respond(ctx, "", ephemeral=False, embed=embed, view=controls, file=image_file)
            except Exception:
                self.logger.exception("[Advanced] Rank card image render gagal; paparan teks digunakan.")
                controls = self._rank_controls(ctx, target, member, profile, rank_position, include_image=False)
                if _is_components_v2(controls):
                    await _respond(ctx, "", ephemeral=False, view=controls)
                else:
                    await _respond(ctx, "", ephemeral=False, embed=self._rank_embed(ctx.guild, target, member, profile, rank_position), view=controls)

        @bot.bridge_command(name="leaderboard", description="Top level server")
        async def leaderboard(ctx: Any) -> None:
            if getattr(ctx, "guild", None) is None:
                await _respond(ctx, "❌ Command ini hanya boleh digunakan dalam server.")
                return
            guild_data = await self._store("guild", ctx.guild.id)
            _selected, _rank, entries = self._rank_data(guild_data, "")
            total_pages = max(1, (len(entries) + 9) // 10)
            view = self._leaderboard_view(ctx, entries, 0) if total_pages > 1 else None
            try:
                embed, image_file = await self._leaderboard_card(ctx.guild, entries, 0, ctx.author.id)
                await _respond(ctx, "", ephemeral=False, embed=embed, view=view, file=image_file)
            except Exception:
                self.logger.exception("[Advanced] Leaderboard image render gagal; paparan teks digunakan.")
                await _respond(ctx, "", ephemeral=False, embed=self._leaderboard_embed(ctx.guild, entries, 0), view=view)

        @bot.bridge_command(name="levelrewards", description="Lihat dan urus role ganjaran level")
        @bridge.bridge_option("action", str, description="Tindakan ganjaran", choices=["status", "view", "setup", "channel", "silent", "pause"], required=False)
        @bridge.bridge_option("user", discord.User, description="Pengguna untuk paparan tier", required=False)
        @bridge.bridge_option("channel", discord.TextChannel, description="Channel notis", required=False)
        @bridge.bridge_option("page", int, description="Halaman tier 0–3", min_value=0, max_value=3, required=False)
        async def levelrewards(ctx: Any, action: str = "status", user: Any = None, channel: Any = None, page: int = 0) -> None:
            guild = getattr(ctx, "guild", None)
            if guild is None:
                await _respond(ctx, "❌ Command ini hanya boleh digunakan dalam server.")
                return
            selected = str(action or "status").strip().lower()
            if selected == "view":
                target = user or ctx.author
                member = guild.get_member(target.id)
                if member is None:
                    try:
                        member = await guild.fetch_member(target.id)
                    except Exception:
                        member = None
                rewards_embed, rewards_panel = await self.level_rewards.user_panel(
                    guild, target, member, ctx.author.id, page
                )
                if _is_components_v2(rewards_panel):
                    await _respond(ctx, "", ephemeral=True, view=rewards_panel)
                else:
                    await _respond(ctx, "", ephemeral=True, embed=rewards_embed, view=rewards_panel)
                return
            if selected == "status":
                if _has(ctx.author, "manage_guild") and _has(ctx.author, "manage_roles"):
                    status_embed, status_panel = await self.level_rewards.admin_panel(guild, ctx.author.id)
                    if _is_components_v2(status_panel):
                        await _respond(ctx, "", ephemeral=True, view=status_panel)
                    else:
                        await _respond(ctx, "", ephemeral=True, embed=status_embed, view=status_panel)
                else:
                    await _respond(ctx, "", ephemeral=True, embed=await self.level_rewards.status_embed(guild))
                return
            if not (_has(ctx.author, "manage_guild") and _has(ctx.author, "manage_roles")):
                await _respond(ctx, "❌ Tetapan ganjaran memerlukan Manage Server dan Manage Roles.")
                return
            try:
                if selected == "setup":
                    await self.level_rewards.setup(guild, channel or getattr(ctx, "channel", None))
                    await _respond(ctx, "✅ Setup 20 role ganjaran selesai. Role ahli akan diselaraskan berperingkat.")
                elif selected == "channel":
                    target_channel = channel or getattr(ctx, "channel", None)
                    if target_channel is None:
                        raise ValueError("Pilih channel notis.")
                    await self.level_rewards.set_channel(guild, target_channel)
                    await _respond(ctx, "✅ Channel notis ganjaran dikemas kini.")
                elif selected == "silent":
                    await self.level_rewards.silence(guild.id)
                    await _respond(ctx, "✅ Notis disenyapkan. Role ganjaran masih berjalan.")
                elif selected == "pause":
                    await self.level_rewards.pause(guild.id)
                    await _respond(ctx, "⏸️ Ganjaran dijeda. XP dan role sedia ada dikekalkan.")
                else:
                    await _respond(ctx, "❌ Pilih tindakan ganjaran yang sah.")
            except Exception as error:
                self.logger.exception("[Advanced] Level reward setup/action gagal.")
                await _respond(ctx, f"❌ {_short(error, 220)}")

        @bot.bridge_command(name="reminder", description="Buat reminder")
        @bridge.bridge_option("minutes", int, description="Minit dari sekarang", min_value=1, max_value=525600)
        @bridge.bridge_option("text", str, description="Isi reminder", min_length=1, max_length=1500)
        async def reminder(ctx: Any, minutes: int, text: str) -> None:
            if getattr(ctx, "guild", None) is None:
                await _respond(ctx, "❌ Command ini hanya boleh digunakan dalam server.")
                return
            item = {
                "guildId": str(ctx.guild.id),
                "channelId": str(ctx.channel.id),
                "userId": str(ctx.author.id),
                "text": text.strip(),
                "at": int(time.time() * 1000) + minutes * 60_000,
            }
            await self._store("add_reminder", item)
            await _respond(ctx, f"✅ Aku ingatkan dalam {minutes} minit.")

        @bot.bridge_command(name="serverstats", description="Statistik server dan aktiviti")
        async def serverstats(ctx: Any) -> None:
            if getattr(ctx, "guild", None) is None:
                await _respond(ctx, "❌ Command ini hanya boleh digunakan dalam server.")
                return
            guild_data = await self._store("guild", ctx.guild.id)
            stats = guild_data.get("stats") or {}
            embed = discord.Embed(title=f"Statistik {ctx.guild.name}", color=0x57F287)
            embed.add_field(name="Ahli", value=str(ctx.guild.member_count or 0), inline=True)
            embed.add_field(name="Mesej direkod", value=str(int(_number(stats.get("messages")))), inline=True)
            embed.add_field(name="Minit voice", value=str(int(_number(stats.get("voiceMinutes")))), inline=True)
            embed.add_field(name="Sumber notifikasi", value=str(len(guild_data.get("feeds") or [])), inline=True)
            await _respond(ctx, "", ephemeral=False, embed=embed)

        @bot.bridge_command(name="setaichannel", description="Tetapkan channel AI khas")
        @bridge.bridge_option("channel", discord.TextChannel, description="Channel AI")
        async def setaichannel(ctx: Any, channel: Any) -> None:
            if not await self._require_manage_guild(ctx):
                return
            await self._store("update_guild_fields", ctx.guild.id, {"aiChannelId": str(channel.id)})
            await _respond(ctx, f"✅ Channel AI ditetapkan ke {channel.mention}.")

        @bot.bridge_command(name="settempvoice", description="Tetapkan voice pencipta temp channel")
        @bridge.bridge_option("channel", discord.VoiceChannel, description="Voice pencipta")
        async def settempvoice(ctx: Any, channel: Any) -> None:
            if not await self._require_manage_guild(ctx):
                return
            await self._store("update_guild_fields", ctx.guild.id, {"tempCreatorId": str(channel.id)})
            await _respond(ctx, f"✅ Voice pencipta temp channel ditetapkan ke {channel.mention}.")

        @bot.bridge_command(name="ai", description="Tanya Gemini AI")
        @bridge.bridge_option("prompt", str, description="Soalan untuk AI", min_length=1, max_length=4000)
        async def ai(ctx: Any, prompt: str) -> None:
            try:
                response = await self.ask_ai(prompt, str(ctx.author))
            except Exception as error:
                await _respond(ctx, f"❌ {_short(error, 180)}")
                return
            await _respond(ctx, response, ephemeral=False)


def register_advanced_commands(
    bot: Any,
    bridge: Any,
    store: AdvancedStore,
    settings: Settings,
    logger: logging.Logger,
    *,
    discord_module: Any,
) -> AdvancedRuntime:
    runtime = AdvancedRuntime(store, settings, logger, discord_module=discord_module)
    runtime.register_commands(bot, bridge)
    return runtime
