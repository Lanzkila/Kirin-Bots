"""Community, AutoMod and moderation adapters for the Pycord runtime."""
from __future__ import annotations

import asyncio
import logging
import re
import time
from collections import deque
from collections.abc import Mapping
from datetime import datetime, timedelta, timezone
from typing import Any

from storage.feature_store import FeatureStore
from storage.settings_warning_store import SettingsWarningStore
from .bridge_helpers import grouped_bridge_command

_AUTOMOD_INVITE = re.compile(r"(?:discord\.gg|discord(?:app)?\.com/invite)/[A-Za-z0-9-]+", re.IGNORECASE)
_SNOWFLAKE = re.compile(r"^\d{17,20}$")
_AUTOMOD_KEYS = ("spam", "duplicates", "mentions", "invites", "caps")
_STATUS_COLORS = {"pending": 0xFEE75C, "accepted": 0x57F287, "rejected": 0xED4245}
_MAX_AUTOMOD_USERS = 20_000


def _text(value: object, limit: int = 100) -> str:
    result = " ".join(str(value or "").replace(chr(96), "'").split())
    return result if len(result) <= limit else result[: limit - 1] + "…"


def _id(value: object) -> str:
    raw = getattr(value, "id", value)
    return str(raw).strip() if raw is not None else ""


def _has(member: Any, permission: str) -> bool:
    return bool(getattr(getattr(member, "guild_permissions", None), permission, False))


async def _respond(ctx: Any, content: str, *, ephemeral: bool = True, embed: Any = None, view: Any = None) -> None:
    callback = getattr(ctx, "respond", None)
    if callable(callback):
        kwargs: dict[str, Any] = {"ephemeral": bool(ephemeral and getattr(ctx, "is_app", False))}
        if embed is not None:
            kwargs["embed"] = embed
        if view is not None:
            kwargs["view"] = view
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
    await callback(content, **kwargs)


async def _component_reply(interaction: Any, content: str, *, ephemeral: bool = True) -> None:
    response = interaction.response
    if getattr(response, "is_done", lambda: False)():
        await interaction.followup.send(content, ephemeral=ephemeral)
    else:
        await response.send_message(content, ephemeral=ephemeral)


def _timestamp(milliseconds: object) -> datetime:
    try:
        value = max(0.0, float(milliseconds or 0) / 1000)
    except (TypeError, ValueError, OverflowError):
        value = time.time()
    return datetime.fromtimestamp(value, tz=timezone.utc)


class CommunityRuntime:
    """Persistent Community features, moderation events and Discord component adapters."""

    def __init__(
        self,
        feature_store: FeatureStore,
        settings_store: SettingsWarningStore,
        logger: logging.Logger,
        *,
        discord_module: Any,
    ) -> None:
        self.feature_store = feature_store
        self.settings_store = settings_store
        self.logger = logger
        self.discord = discord_module
        self.bot: Any = None
        self._poll_task: asyncio.Task[None] | None = None
        self._notice_tasks: set[asyncio.Task[Any]] = set()
        self._pending_delete_tasks: dict[tuple[str, str], asyncio.Task[None]] = {}
        self._views_registered = False
        self._automod_activity: dict[str, dict[str, Any]] = {}
        self._last_cleanup = 0.0

    async def _store(self, method: str, *args: Any, **kwargs: Any) -> Any:
        return await asyncio.to_thread(getattr(self.feature_store, method), *args, **kwargs)

    async def _settings(self, guild_id: object) -> dict[str, Any]:
        return await asyncio.to_thread(self.settings_store.get_settings, guild_id)

    async def _log(self, guild: Any, title: str, fields: list[tuple[str, str]], *, color: int = 0xED4245) -> None:
        try:
            settings = await self._settings(guild.id)
            channel_id = str(settings.get("logChannelId") or "")
            channel = guild.get_channel(int(channel_id)) if channel_id.isdigit() else None
            if channel is None or not callable(getattr(channel, "send", None)):
                return
            embed = self.discord.Embed(title=title, color=color, timestamp=datetime.now(timezone.utc))
            for name, value in fields:
                embed.add_field(name=_text(name, 256), value=_text(value, 1024) or "—", inline=False)
            await channel.send(embed=embed, allowed_mentions=self.discord.AllowedMentions.none())
        except Exception:
            self.logger.exception("[Community] Gagal menghantar log moderation.")

    def _suggestion_embed(self, item: dict[str, Any]) -> Any:
        status = str(item.get("status") or "pending").lower()
        embed = self.discord.Embed(
            title=f"💡 Suggestion #{item.get('id', '?')}",
            description=_text(item.get("text"), 4000),
            color=_STATUS_COLORS.get(status, _STATUS_COLORS["pending"]),
            timestamp=_timestamp(item.get("createdAt")),
        )
        embed.add_field(name="Status", value=status.upper(), inline=True)
        embed.add_field(name="👍", value=str(len(item.get("up") or [])), inline=True)
        embed.add_field(name="👎", value=str(len(item.get("down") or [])), inline=True)
        embed.set_footer(text=f"Daripada {item.get('authorTag') or item.get('authorId') or 'Ahli'}")
        return embed

    def _suggestion_view(self, item: object) -> Any:
        data = item if isinstance(item, Mapping) else {}
        item_id = data.get("id") if data else item
        up_count = len(data.get("up") or []) if data else 0
        down_count = len(data.get("down") or []) if data else 0
        locked = str(data.get("status") or "pending").lower() != "pending" if data else False
        view = self.discord.ui.View(timeout=None)
        for direction, count, style in (
            ("up", up_count, self.discord.ButtonStyle.success),
            ("down", down_count, self.discord.ButtonStyle.danger),
        ):
            button = self.discord.ui.Button(
                label=f"{'👍' if direction == 'up' else '👎'} {count}", style=style,
                custom_id=f"suggest_vote_{direction}:{item_id}", disabled=locked,
            )

            async def callback(interaction: Any, vote_direction: str = direction) -> None:
                await self.handle_suggestion_vote(interaction, item_id, vote_direction)

            button.callback = callback
            view.add_item(button)
        return view

    def _ticket_panel_view(self) -> Any:
        view = self.discord.ui.View(timeout=None)
        button = self.discord.ui.Button(
            label="Open Ticket", emoji="🎫", style=self.discord.ButtonStyle.primary,
            custom_id="ticket_open",
        )
        button.callback = self.handle_ticket_open
        view.add_item(button)
        return view

    def _ticket_close_view(self) -> Any:
        view = self.discord.ui.View(timeout=None)
        button = self.discord.ui.Button(
            label="Close Ticket", emoji="🔒", style=self.discord.ButtonStyle.danger,
            custom_id="ticket_close",
        )
        button.callback = self.handle_ticket_close
        view.add_item(button)
        return view

    def _role_menu_view(self, guild_id: object, roles: list[str]) -> Any:
        view = self.discord.ui.View(timeout=None)
        guild = self.bot.get_guild(int(guild_id)) if self.bot and str(guild_id).isdigit() else None
        for role_id in roles[:5]:
            role = guild.get_role(int(role_id)) if guild and role_id.isdigit() else None
            button = self.discord.ui.Button(
                label=_text(getattr(role, "name", "Role"), 75),
                style=self.discord.ButtonStyle.secondary,
                custom_id=f"role_menu:{role_id}",
            )

            async def callback(interaction: Any, selected_role_id: str = role_id) -> None:
                await self.handle_role_toggle(interaction, guild_id, selected_role_id)

            button.callback = callback
            view.add_item(button)
        return view

    async def on_ready(self) -> None:
        if not self._views_registered:
            await self._register_persistent_views()
            self._views_registered = True
        await self.restore()
        if self._poll_task is None or self._poll_task.done():
            self._poll_task = asyncio.create_task(self._poll_loop(), name="kirin-community-poller")

    async def _register_persistent_views(self) -> None:
        if self.bot is None or not callable(getattr(self.bot, "add_view", None)):
            return
        self.bot.add_view(self._ticket_panel_view())
        self.bot.add_view(self._ticket_close_view())
        try:
            root = await asyncio.to_thread(self.feature_store.read)
        except Exception:
            self.logger.exception("[Community] Gagal membaca data untuk persistent views.")
            return

        for guild_id, guild_data in (root.get("guilds") or {}).items():
            guild_data = guild_data if isinstance(guild_data, dict) else {}
            suggestions = guild_data.get("suggestions") or {}
            for item in (suggestions.get("items") or {}).values():
                message_id = str(item.get("messageId") or "") if isinstance(item, dict) else ""
                if not message_id:
                    continue
                try:
                    self.bot.add_view(self._suggestion_view(item), message_id=int(message_id))
                except (TypeError, ValueError, RuntimeError):
                    self.logger.warning("[Community] Persistent suggestion view gagal didaftarkan: %s", message_id)

            for message_id, menu in (guild_data.get("roleMenus") or {}).items():
                try:
                    roles = [str(value) for value in (menu.get("roles") or [])]
                    if roles:
                        self.bot.add_view(self._role_menu_view(guild_id, roles), message_id=int(message_id))
                except (AttributeError, TypeError, ValueError, RuntimeError):
                    self.logger.warning("[Community] Persistent role menu tidak sah: %s", message_id)

    async def restore(self) -> None:
        try:
            root = await asyncio.to_thread(self.feature_store.read)
            for guild_id, data in (root.get("guilds") or {}).items():
                tickets = data.get("tickets") or {}
                for channel_id in list((tickets.get("channels") or {}).keys()):
                    guild = self.bot.get_guild(int(guild_id)) if self.bot and str(guild_id).isdigit() else None
                    if guild is None:
                        continue
                    channel_key = str(channel_id)
                    channel = guild.get_channel(int(channel_key)) if channel_key.isdigit() else None
                    if channel is None and channel_key.isdigit():
                        fetch_channel = getattr(guild, "fetch_channel", None)
                        if not callable(fetch_channel):
                            self.logger.warning(
                                "[Community] Ticket channel lookup is unavailable; retaining ticket %s.",
                                channel_key,
                            )
                            continue
                        try:
                            channel = await fetch_channel(int(channel_key))
                        except Exception as error:
                            if self._is_not_found(error):
                                channel = None
                            else:
                                self.logger.warning(
                                    "[Community] Ticket channel lookup failed; retaining ticket %s for retry.",
                                    channel_key,
                                    exc_info=True,
                                )
                                continue
                    if channel is None:
                        await self._store("close_ticket", guild_id, channel_id)

            for item in root.get("pendingDeletes", []):
                if isinstance(item, dict):
                    self._schedule_pending_delete(item)

            await self.poll()
        except Exception:
            self.logger.exception("[Community] Restore community metadata gagal.")

    async def _poll_loop(self) -> None:
        while True:
            await asyncio.sleep(30)
            try:
                await self.poll()
            except asyncio.CancelledError:
                raise
            except Exception:
                self.logger.exception("[Community] Poll cycle failed; retry akan diteruskan.")

    async def shutdown(self) -> None:
        task = self._poll_task
        self._poll_task = None
        if task is not None and not task.done():
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

        delete_tasks = list(self._pending_delete_tasks.values())
        for delete_task in delete_tasks:
            delete_task.cancel()
        if delete_tasks:
            await asyncio.gather(*delete_tasks, return_exceptions=True)
        self._pending_delete_tasks.clear()

        pending = list(self._notice_tasks)
        for notice_task in pending:
            notice_task.cancel()
        if pending:
            await asyncio.gather(*pending, return_exceptions=True)
        self._notice_tasks.clear()

    @staticmethod
    def _is_not_found(error: Exception) -> bool:
        status = getattr(error, "status", None)
        response = getattr(error, "response", None)
        response_status = getattr(response, "status", None)
        return (
            type(error).__name__ == "NotFound"
            or str(status) == "404"
            or str(response_status) == "404"
        )

    async def _expire_temp_role(self, item: dict[str, Any]) -> bool:
        guild_id = str(item.get("guildId") or "")
        user_id = str(item.get("userId") or "")
        role_id = str(item.get("roleId") or "")
        if not all(value.isdigit() for value in (guild_id, user_id, role_id)):
            return True

        guild = self.bot.get_guild(int(guild_id)) if self.bot is not None else None
        if guild is None:
            self.logger.warning(
                "[Community] Guild unavailable; retaining expired temporary role for retry: %s.",
                guild_id,
            )
            return False

        member = guild.get_member(int(user_id))
        if member is None:
            try:
                member = await guild.fetch_member(int(user_id))
            except Exception as error:
                if self._is_not_found(error):
                    return True
                self.logger.exception("[Community] Temporary role member lookup failed.")
                return False

        role = guild.get_role(int(role_id))
        if role is None or role not in getattr(member, "roles", []):
            return True

        remove_roles = getattr(member, "remove_roles", None)
        if not callable(remove_roles):
            self.logger.error("[Community] Temporary role member adapter has no remove_roles().")
            return False
        try:
            await remove_roles(role, reason="Temporary role expired")
            return True
        except Exception as error:
            if self._is_not_found(error):
                return True
            self.logger.exception("[Community] Temporary role expiry failed.")
            return False

    async def _delete_pending_channel(self, item: dict[str, Any]) -> bool:
        guild_id = str(item.get("guildId") or "")
        channel_id = str(item.get("channelId") or "")
        if not guild_id.isdigit() or not channel_id.isdigit():
            return True

        guild = self.bot.get_guild(int(guild_id)) if self.bot is not None else None
        if guild is None:
            self.logger.warning(
                "[Community] Guild unavailable; retaining pending ticket deletion for retry: %s.",
                guild_id,
            )
            return False

        channel = guild.get_channel(int(channel_id))
        if channel is None:
            fetch_channel = getattr(guild, "fetch_channel", None)
            if not callable(fetch_channel):
                return False
            try:
                channel = await fetch_channel(int(channel_id))
            except Exception as error:
                if self._is_not_found(error):
                    return True
                self.logger.exception("[Community] Pending channel lookup failed.")
                return False
        if channel is None:
            return True

        delete = getattr(channel, "delete", None)
        if not callable(delete):
            self.logger.error("[Community] Pending channel adapter has no delete().")
            return False
        try:
            await delete(reason=str(item.get("reason") or "Kirin ticket closed"))
            return True
        except Exception as error:
            if self._is_not_found(error):
                return True
            self.logger.exception("[Community] Pending channel deletion failed.")
            return False

    async def _remove_pending_delete(self, item: dict[str, Any]) -> None:
        try:
            await self._store("remove_pending_delete", item)
        except Exception:
            self.logger.exception("[Community] Gagal membersihkan pending channel delete.")

    def _schedule_pending_delete(self, item: dict[str, Any]) -> None:
        guild_id = str(item.get("guildId") or "")
        channel_id = str(item.get("channelId") or "")
        if not guild_id.isdigit() or not channel_id.isdigit():
            return

        key = (guild_id, channel_id)
        existing = self._pending_delete_tasks.get(key)
        if existing is not None and not existing.done():
            return

        try:
            due_at = int(item.get("at", 0))
        except (TypeError, ValueError, OverflowError):
            due_at = 0
        delay = max(0.0, (due_at - int(time.time() * 1000)) / 1000.0)
        # Avoid keeping a task asleep for an unbounded malformed/future timestamp.
        # The durable poller still handles records whose deadline is more than a minute away.
        if delay > 60.0:
            return

        async def run_delete() -> None:
            try:
                if delay > 0:
                    await asyncio.sleep(delay)
                if await self._delete_pending_channel(item):
                    await self._remove_pending_delete(item)
            except asyncio.CancelledError:
                raise
            except Exception:
                self.logger.exception("[Community] Scheduled ticket deletion failed.")
            finally:
                current = asyncio.current_task()
                if self._pending_delete_tasks.get(key) is current:
                    self._pending_delete_tasks.pop(key, None)

        try:
            task = asyncio.create_task(
                run_delete(),
                name=f"kirin-ticket-delete-{guild_id}-{channel_id}",
            )
        except RuntimeError:
            return
        self._pending_delete_tasks[key] = task

    async def poll(self) -> None:
        now_ms = int(time.time() * 1000)
        try:
            temp_roles = await self._store("due_temp_roles", now_ms)
        except Exception:
            self.logger.exception("[Community] Gagal membaca temporary roles.")
            temp_roles = []
        for item in temp_roles:
            if not await self._expire_temp_role(item):
                continue
            try:
                await self._store("remove_temp_role", item)
            except Exception:
                self.logger.exception("[Community] Gagal membersihkan temporary role tamat.")

        try:
            pending_deletes = await self._store("due_pending_deletes", now_ms)
        except Exception:
            self.logger.exception("[Community] Gagal membaca pending channel deletes.")
            pending_deletes = []
        for item in pending_deletes:
            if not await self._delete_pending_channel(item):
                continue
            await self._remove_pending_delete(item)

        if time.monotonic() - self._last_cleanup >= 86_400:
            try:
                await self._store("cleanup")
                self._last_cleanup = time.monotonic()
            except Exception:
                self.logger.exception("[Community] Data cleanup gagal.")

    def _automod_reason(
        self,
        guild_id: object,
        user_id: object,
        text: str,
        mention_count: int,
        config: dict[str, Any],
        now: float,
    ) -> str | None:
        key = f"{guild_id}:{user_id}"
        current = self._automod_activity.get(key)
        if current is None:
            current = {"times": deque(), "lastText": "", "dupCount": 0, "lastAt": 0.0, "touched": now}
            self._automod_activity[key] = current
        times: deque[float] = current["times"]
        while times and now - times[0] >= 6:
            times.popleft()
        times.append(now)
        normalized = " ".join(text.lower().split()).strip()
        if normalized and normalized == current["lastText"] and now - current["lastAt"] < 30:
            current["dupCount"] += 1
        else:
            current["dupCount"] = 1
        current["lastText"] = normalized
        current["lastAt"] = now
        current["touched"] = now

        if len(self._automod_activity) > _MAX_AUTOMOD_USERS:
            stale_before = now - 1800
            for stale_key, value in list(self._automod_activity.items()):
                if value["touched"] < stale_before:
                    self._automod_activity.pop(stale_key, None)
            if len(self._automod_activity) > _MAX_AUTOMOD_USERS:
                oldest = sorted(self._automod_activity.items(), key=lambda pair: pair[1]["touched"])
                for stale_key, _value in oldest[: len(self._automod_activity) - _MAX_AUTOMOD_USERS]:
                    self._automod_activity.pop(stale_key, None)

        if config.get("spam") and len(times) >= 7:
            return "spam terlalu cepat"
        if config.get("duplicates") and current["dupCount"] >= 3 and len(normalized) >= 4:
            return "mesej duplicate berulang"
        if config.get("mentions") and mention_count >= 6:
            return "terlalu banyak mention"
        if config.get("invites") and _AUTOMOD_INVITE.search(text):
            return "Discord invite tidak dibenarkan"
        if config.get("caps"):
            letters = [char for char in text if char.isascii() and char.isalpha()]
            if len(letters) >= 15 and sum(char.isupper() for char in letters) / len(letters) >= 0.8:
                return "terlalu banyak huruf besar"
        return None

    async def on_message(self, message: Any) -> bool:
        guild = getattr(message, "guild", None)
        author = getattr(message, "author", None)
        if guild is None or author is None or getattr(author, "bot", False) or _has(author, "manage_messages"):
            return False
        try:
            settings = await asyncio.to_thread(self.feature_store.settings, guild.id)
            config = settings.get("automod") or {}
            if not any(bool(config.get(key)) for key in _AUTOMOD_KEYS):
                return False
            mentions = getattr(message, "mentions", None)
            mention_count = len(getattr(mentions, "users", []) or []) + len(getattr(mentions, "roles", []) or [])
            reason = self._automod_reason(
                guild.id, author.id, str(getattr(message, "content", "") or ""),
                mention_count, config, time.monotonic(),
            )
            if not reason:
                return False
            try:
                await message.delete()
            except Exception:
                self.logger.exception("[AutoMod] Gagal memadam mesej yang melanggar polisi.")
                return False
            embed = self.discord.Embed(
                description=f"🛡️ {author.mention}, mesej dibuang: **{reason}**.",
                color=0xED4245,
            )
            try:
                notice = await message.channel.send(
                    embed=embed, allowed_mentions=self.discord.AllowedMentions.none()
                )
                task = asyncio.create_task(self._delete_notice(notice), name="kirin-automod-notice")
                self._notice_tasks.add(task)
                task.add_done_callback(self._notice_tasks.discard)
            except Exception:
                self.logger.debug("[AutoMod] Tidak dapat menghantar notis.", exc_info=True)
            await self._store(
                "record_case", guild.id,
                {
                    "type": "AUTOMOD",
                    "targetId": str(author.id),
                    "moderatorId": str(getattr(getattr(self.bot, "user", None), "id", "")),
                    "reason": reason,
                },
            )
            return True
        except Exception:
            self.logger.exception("[AutoMod] Pengendalian mesej gagal.")
            return False

    async def _delete_notice(self, message: Any) -> None:
        await asyncio.sleep(5)
        try:
            await message.delete()
        except Exception:
            pass

    async def on_member_join(self, member: Any) -> None:
        try:
            settings = await self._settings(member.guild.id)
            role_id = str(settings.get("autoRoleId") or "")
            if role_id.isdigit():
                role = member.guild.get_role(int(role_id))
                if role is not None:
                    await member.add_roles(role, reason="Kirin auto role")
            channel_id = str(settings.get("welcomeChannelId") or "")
            channel = member.guild.get_channel(int(channel_id)) if channel_id.isdigit() else None
            if channel is not None:
                embed = self.discord.Embed(
                    title="Selamat datang!",
                    description=f"Hai {member.mention}, selamat datang ke **{member.guild.name}**!",
                    color=0x57F287,
                    timestamp=datetime.now(timezone.utc),
                )
                avatar = getattr(member, "display_avatar", None)
                if avatar:
                    embed.set_thumbnail(url=avatar.url)
                embed.set_footer(text=f"Ahli ke-{member.guild.member_count}")
                await channel.send(embed=embed, allowed_mentions=self.discord.AllowedMentions.none())
        except Exception:
            self.logger.exception("[Community] Welcome/auto role gagal.")

    async def on_member_remove(self, member: Any) -> None:
        try:
            settings = await self._settings(member.guild.id)
            channel_id = str(settings.get("leaveChannelId") or "")
            channel = member.guild.get_channel(int(channel_id)) if channel_id.isdigit() else None
            if channel is not None:
                user = getattr(member, "user", member)
                embed = self.discord.Embed(
                    title="Ahli keluar",
                    description=f"**{getattr(user, 'name', 'Ahli')}** telah meninggalkan server.",
                    color=0xED4245,
                    timestamp=datetime.now(timezone.utc),
                )
                avatar = getattr(user, "display_avatar", None)
                if avatar:
                    embed.set_thumbnail(url=avatar.url)
                await channel.send(embed=embed)
        except Exception:
            self.logger.exception("[Community] Leave notification gagal.")

    async def handle_suggestion_vote(self, interaction: Any, item_id: object, direction: str) -> None:
        try:
            item = await self._store("suggestion", interaction.guild_id, item_id)
            if item is None:
                await _component_reply(interaction, "❌ Suggestion tidak dijumpai.")
                return
            if item.get("status") != "pending":
                await _component_reply(interaction, "ℹ️ Suggestion ini sudah ditutup.")
                return
            updated = await self._store("vote_suggestion", interaction.guild_id, item_id, interaction.user.id, direction)
            if updated is None:
                await _component_reply(interaction, "❌ Suggestion tidak dijumpai.")
                return
            await interaction.response.edit_message(
                embed=self._suggestion_embed(updated), view=self._suggestion_view(updated)
            )
        except Exception:
            self.logger.exception("[Community] Suggestion vote gagal.")
            await _component_reply(interaction, "❌ Vote tidak dapat disimpan.")

    async def handle_ticket_open(self, interaction: Any) -> None:
        guild = getattr(interaction, "guild", None)
        user = getattr(interaction, "user", None)
        if guild is None or user is None:
            await _component_reply(interaction, "❌ Ticket hanya boleh dibuka dalam server.")
            return
        try:
            existing = await self._store("ticket_by_user", guild.id, user.id)
            if existing:
                channel = guild.get_channel(int(existing["channelId"]))
                if channel is not None:
                    await _component_reply(interaction, f"ℹ️ Kau sudah ada ticket: {channel.mention}")
                    return
                await self._store("close_ticket", guild.id, existing["channelId"])

            settings = await asyncio.to_thread(self.feature_store.settings, guild.id)
            bot_member = getattr(guild, "me", None)
            if bot_member is None and self.bot and self.bot.user:
                bot_member = guild.get_member(self.bot.user.id)
            if bot_member is None:
                await _component_reply(interaction, "❌ Bot tidak dapat mengesahkan permission server.")
                return

            overwrites = {
                guild.default_role: self.discord.PermissionOverwrite(view_channel=False),
                user: self.discord.PermissionOverwrite(
                    view_channel=True, send_messages=True, read_message_history=True, attach_files=True
                ),
                bot_member: self.discord.PermissionOverwrite(
                    view_channel=True, send_messages=True, manage_channels=True, read_message_history=True
                ),
            }
            for role in getattr(guild, "roles", []):
                if role == guild.default_role or getattr(role, "managed", False):
                    continue
                permissions = getattr(role, "permissions", None)
                if getattr(permissions, "administrator", False) or getattr(permissions, "manage_messages", False):
                    overwrites[role] = self.discord.PermissionOverwrite(
                        view_channel=True, send_messages=True, read_message_history=True
                    )

            category_id = str(settings.get("ticketCategoryId") or "")
            category = guild.get_channel(int(category_id)) if category_id.isdigit() else None
            username = re.sub(r"[^a-z0-9-]", "-", _text(getattr(user, "name", "user"), 18).lower()).strip("-")
            channel = await guild.create_text_channel(
                name=f"ticket-{username or _id(user)}"[:90],
                category=category,
                overwrites=overwrites,
                reason=f"Ticket opened by {_text(user, 80)}",
            )
            try:
                ticket = await self._store("open_ticket", guild.id, user.id, channel.id)
                embed = self.discord.Embed(
                    title=f"Ticket #{ticket['id']}",
                    description="Terangkan masalah atau pertanyaan kau di sini. Moderator boleh menutup ticket bila selesai.",
                    color=0x57F287,
                )
                await channel.send(
                    content=user.mention, embed=embed, view=self._ticket_close_view(),
                    allowed_mentions=self.discord.AllowedMentions.none(),
                )
            except Exception:
                await channel.delete(reason="Kirin ticket setup failed")
                raise
            await interaction.response.send_message(
                f"✅ Ticket dibuat: {channel.mention}",
                ephemeral=True,
                allowed_mentions=self.discord.AllowedMentions.none(),
            )
        except Exception as error:
            self.logger.exception("[Community] Ticket creation failed.")
            await _component_reply(interaction, f"❌ Ticket gagal dibuat: {_text(error, 180)}")

    async def _close_ticket(self, guild: Any, channel: Any, actor: Any, *, from_interaction: Any = None, ctx: Any = None) -> None:
        ticket = await self._store("ticket_by_channel", guild.id, channel.id)
        if ticket is None:
            message = "❌ Channel ini bukan ticket aktif."
            if from_interaction is not None:
                await _component_reply(from_interaction, message)
            else:
                await _respond(ctx, message)
            return
        member = getattr(from_interaction, "user", None) if from_interaction is not None else getattr(ctx, "author", None)
        is_owner = _id(member) == str(ticket.get("uid"))
        is_moderator = _has(member, "manage_messages") or _has(member, "manage_channels")
        if not is_owner and not is_moderator:
            message = "❌ Hanya pemilik ticket atau moderator boleh menutup ticket."
            if from_interaction is not None:
                await _component_reply(from_interaction, message)
            else:
                await _respond(ctx, message)
            return
        pending = {
            "guildId": str(guild.id), "channelId": str(channel.id),
            "at": int(time.time() * 1000) + 3000,
            "reason": f"Ticket closed by {_text(member, 80)}",
        }
        closed = await self._store(
            "close_ticket_and_schedule_delete",
            guild.id,
            channel.id,
            pending,
        )
        if closed is None:
            message = "❌ Ticket ini sudah tidak aktif."
            if from_interaction is not None:
                await _component_reply(from_interaction, message)
            else:
                await _respond(ctx, message)
            return

        self._schedule_pending_delete(pending)
        message = "🔒 Ticket akan ditutup dalam 3 saat."
        if from_interaction is not None:
            await _component_reply(from_interaction, message)
        else:
            await _respond(ctx, message)

    async def handle_ticket_close(self, interaction: Any) -> None:
        guild = getattr(interaction, "guild", None)
        channel = getattr(interaction, "channel", None)
        if guild is None or channel is None:
            await _component_reply(interaction, "❌ Ticket hanya boleh ditutup dalam server.")
            return
        try:
            await self._close_ticket(guild, channel, None, from_interaction=interaction)
        except Exception:
            self.logger.exception("[Community] Ticket close failed.")
            await _component_reply(interaction, "❌ Ticket gagal ditutup.")

    async def handle_role_toggle(self, interaction: Any, guild_id: object, role_id: str) -> None:
        guild = getattr(interaction, "guild", None)
        member = getattr(interaction, "user", None)
        if guild is None or member is None:
            await _component_reply(interaction, "❌ Role menu hanya boleh digunakan dalam server.")
            return
        try:
            menu = await self._store("role_menu", guild_id, interaction.message.id)
            if not menu or role_id not in [str(value) for value in menu.get("roles", [])]:
                await _component_reply(interaction, "❌ Role menu ini sudah tidak aktif.")
                return
            role = guild.get_role(int(role_id))
            if role is None:
                await _component_reply(interaction, "❌ Role itu sudah tiada.")
                return
            assignable = getattr(role, "is_assignable", getattr(role, "editable", False))
            if getattr(role, "managed", False) or not assignable or role == guild.default_role:
                await _component_reply(interaction, "❌ Role bot mesti berada lebih tinggi daripada role ini.")
                return
            if role in getattr(member, "roles", []):
                await member.remove_roles(role, reason="Self role menu")
                message = f"➖ Role **{role.name}** dibuang."
            else:
                await member.add_roles(role, reason="Self role menu")
                message = f"✅ Role **{role.name}** ditambah."
            await _component_reply(interaction, message)
        except Exception:
            self.logger.exception("[Community] Self-role toggle failed.")
            await _component_reply(interaction, "❌ Role tidak dapat dikemas kini.")

    async def _require_manage_guild(self, ctx: Any) -> bool:
        if _has(getattr(ctx, "author", None), "manage_guild"):
            return True
        await _respond(ctx, "❌ Command ini memerlukan permission Manage Server.")
        return False

    async def _require_manage_messages(self, ctx: Any) -> bool:
        if _has(getattr(ctx, "author", None), "manage_messages"):
            return True
        await _respond(ctx, "❌ Command ini memerlukan permission Manage Messages.")
        return False

    async def _member_target(self, ctx: Any, user: Any) -> tuple[Any | None, str | None]:
        guild = getattr(ctx, "guild", None)
        if guild is None:
            return None, "Command ini hanya boleh digunakan dalam server."
        member = guild.get_member(user.id)
        if member is None:
            try:
                member = await guild.fetch_member(user.id)
            except Exception:
                return None, "Pengguna itu tidak berada dalam server."
        actor = getattr(ctx, "author", None)
        if _id(member) == _id(actor):
            return None, "Kau tidak boleh menjalankan tindakan ini pada diri sendiri."
        if _id(member) == str(getattr(guild, "owner_id", "")):
            return None, "Pemilik server tidak boleh dimoderasi."
        if _id(actor) != str(getattr(guild, "owner_id", "")):
            actor_role = getattr(actor, "top_role", None)
            target_role = getattr(member, "top_role", None)
            if actor_role is not None and target_role is not None and actor_role <= target_role:
                return None, "Role pengguna itu sama atau lebih tinggi daripada role kau."
        bot_member = getattr(guild, "me", None)
        bot_role = getattr(bot_member, "top_role", None)
        target_role = getattr(member, "top_role", None)
        if bot_role is not None and target_role is not None and bot_role <= target_role:
            return None, "Role bot mesti berada lebih tinggi daripada role pengguna itu."
        return member, None

    async def _record_case(self, ctx: Any, kind: str, target_id: object, reason: str, *, minutes: int | None = None) -> None:
        data = {
            "type": kind, "targetId": str(target_id),
            "moderatorId": _id(getattr(ctx, "author", None)), "reason": reason,
        }
        if minutes is not None:
            data["minutes"] = minutes
        await self._store("record_case", ctx.guild.id, data)
        await self._log(
            ctx.guild, f"Moderasi: {kind}",
            [
                ("Pengguna", str(target_id)),
                ("Moderator", _text(getattr(ctx, "author", "Moderator"), 100)),
                ("Sebab", reason),
            ],
        )

    def register_commands(self, bot: Any, bridge: Any) -> None:
        self.bot = bot
        discord = self.discord

        @bot.bridge_command(name="suggest", description="Hantar cadangan kepada server")
        @bridge.bridge_option("text", str, description="Cadangan", min_length=1, max_length=1500)
        async def suggest(ctx: Any, text: str) -> None:
            guild = getattr(ctx, "guild", None)
            if guild is None:
                await _respond(ctx, "❌ Suggestion hanya boleh dihantar dalam server.")
                return
            try:
                settings = await asyncio.to_thread(self.feature_store.settings, guild.id)
                channel_id = str(settings.get("suggestionChannelId") or "")
                channel = guild.get_channel(int(channel_id)) if channel_id.isdigit() else getattr(ctx, "channel", None)
                if channel is None or not callable(getattr(channel, "send", None)):
                    raise ValueError("Suggestion channel belum ditetapkan atau tidak sah.")
                author = getattr(ctx, "author", None)
                item = await self._store("create_suggestion", guild.id, {
                    "authorId": _id(author), "authorTag": str(author),
                    "text": text.strip(), "channelId": str(channel.id),
                })
                message = await channel.send(
                    embed=self._suggestion_embed(item),
                    view=self._suggestion_view(item),
                    allowed_mentions=discord.AllowedMentions.none(),
                )
                await self._store("update_suggestion_message", guild.id, item["id"], str(message.id))
                await _respond(ctx, f"✅ Suggestion **#{item['id']}** dihantar ke {channel.mention}.")
            except Exception as error:
                self.logger.exception("[Community] Suggestion creation failed.")
                await _respond(ctx, f"❌ Suggestion gagal dihantar: {_text(error, 180)}")

        @bot.bridge_group(name="suggestconfig", description="Tetapan sistem suggestion", invoke_without_command=True)
        async def suggestconfig(ctx: Any) -> None:
            if not await self._require_manage_guild(ctx):
                return
            settings = await asyncio.to_thread(self.feature_store.settings, ctx.guild.id)
            channel_id = settings.get("suggestionChannelId")
            await _respond(ctx, f"Suggestion channel: {f'<#{channel_id}>' if channel_id else 'Belum ditetapkan'}.")

        @suggestconfig.command(name="setchannel", description="Tetapkan channel suggestion")
        @bridge.bridge_option("channel", discord.TextChannel, description="Channel suggestion")
        async def suggestconfig_set(ctx: Any, channel: Any) -> None:
            if not await self._require_manage_guild(ctx):
                return
            await self._store("update_settings", ctx.guild.id, {"suggestionChannelId": str(channel.id)})
            await _respond(ctx, f"✅ Suggestion channel ditetapkan ke {channel.mention}.")

        @suggestconfig.command(name="removechannel", description="Buang channel suggestion")
        async def suggestconfig_remove(ctx: Any) -> None:
            if not await self._require_manage_guild(ctx):
                return
            await self._store("update_settings", ctx.guild.id, {"suggestionChannelId": None})
            await _respond(ctx, "✅ Suggestion channel dibuang.")

        @bot.bridge_command(name="suggeststatus", description="Ubah status suggestion")
        @bridge.bridge_option("id", int, description="Suggestion ID", min_value=1)
        @bridge.bridge_option("status", str, description="Status baru", choices=["pending", "accepted", "rejected"])
        async def suggeststatus(ctx: Any, id: int, status: str) -> None:
            if not await self._require_manage_messages(ctx):
                return
            item = await self._store("set_suggestion_status", ctx.guild.id, id, status)
            if item is None:
                await _respond(ctx, "❌ Suggestion ID tidak dijumpai.")
                return
            channel = ctx.guild.get_channel(int(item["channelId"])) if str(item.get("channelId", "")).isdigit() else None
            message = None
            if channel is not None:
                try:
                    message = await channel.fetch_message(int(item["messageId"]))
                except Exception:
                    message = None
            if message is not None:
                await message.edit(embed=self._suggestion_embed(item), view=self._suggestion_view(item))
            await _respond(ctx, f"✅ Suggestion **#{id}** → **{status.upper()}**.")

        @bot.bridge_group(name="ticket", description="Sistem ticket/support", invoke_without_command=True)
        async def ticket(ctx: Any) -> None:
            await _respond(ctx, "Gunakan ticket panel untuk membuat panel atau ticket close untuk menutup ticket.")

        @ticket.command(name="panel", description="Buat panel Open Ticket")
        @bridge.bridge_option("channel", discord.TextChannel, description="Channel panel", required=False)
        @bridge.bridge_option("category", discord.CategoryChannel, description="Category ticket", required=False)
        async def ticket_panel(ctx: Any, channel: Any = None, category: Any = None) -> None:
            if not await self._require_manage_guild(ctx):
                return
            target_channel = channel or ctx.channel
            if category is not None:
                await self._store("update_settings", ctx.guild.id, {"ticketCategoryId": str(category.id)})
            embed = discord.Embed(
                title="🎫 Support Ticket",
                description="Tekan Open Ticket untuk membuka channel bantuan peribadi.",
                color=0x5865F2,
            )
            await target_channel.send(embed=embed, view=self._ticket_panel_view())
            await _respond(ctx, f"✅ Ticket panel dibuat di {target_channel.mention}.")

        @ticket.command(name="close", description="Tutup ticket semasa")
        async def ticket_close(ctx: Any) -> None:
            if getattr(ctx, "guild", None) is None:
                await _respond(ctx, "❌ Ticket hanya boleh ditutup dalam server.")
                return
            await self._close_ticket(ctx.guild, ctx.channel, None, ctx=ctx)

        @bot.bridge_group(
            name="moderation",
            description="Lihat dan urus tindakan moderasi server",
            invoke_without_command=True,
        )
        @bridge.map_to("help")
        async def moderation(ctx: Any) -> None:
            await _respond(
                ctx,
                "Gunakan subcommand moderation untuk melihat case, memberi amaran, "
                "mengurus ahli dan mengawal channel.",
            )

        def moderation_command(name: str, description: str):
            return grouped_bridge_command(
                bot, moderation, name=name, description=description
            )

        @moderation_command(name="case", description="Lihat moderation case")
        @bridge.bridge_option("id", int, description="Case ID", min_value=1)
        async def case(ctx: Any, id: int) -> None:
            if not _has(ctx.author, "moderate_members"):
                await _respond(ctx, "❌ Command ini memerlukan permission Moderate Members.")
                return
            item = await self._store("get_case", ctx.guild.id, id)
            if item is None:
                await _respond(ctx, "❌ Case ID tidak dijumpai.")
                return
            embed = discord.Embed(title=f"Moderation Case #{id}", color=0xED4245)
            embed.add_field(name="Jenis", value=_text(item.get("type"), 80), inline=True)
            embed.add_field(name="Pengguna", value=str(item.get("targetId") or "—"), inline=True)
            embed.add_field(name="Moderator", value=str(item.get("moderatorId") or "—"), inline=True)
            embed.add_field(name="Sebab", value=_text(item.get("reason"), 1000) or "Tiada sebab diberikan", inline=False)
            embed.timestamp = _timestamp(item.get("at"))
            await _respond(ctx, "", embed=embed)

        @moderation_command(name="cases", description="Lihat moderation cases seorang user")
        @bridge.bridge_option("user", discord.User, description="Pengguna sasaran")
        async def cases(ctx: Any, user: Any) -> None:
            if not _has(ctx.author, "moderate_members"):
                await _respond(ctx, "❌ Command ini memerlukan permission Moderate Members.")
                return
            items = await self._store("cases_for", ctx.guild.id, user.id, 20)
            lines = [
                f"**#{item.get('id')}** · {_text(item.get('type'), 32)} · "
                f"<t:{int(float(item.get('at', 0)) / 1000)}:R> · {_text(item.get('reason'), 90)}"
                for item in items
            ]
            embed = discord.Embed(
                title=f"Cases • {_text(user, 100)}",
                description="\n".join(lines) if lines else "Tiada case.",
                color=0xED4245,
            )
            await _respond(ctx, "", embed=embed)

        @bot.bridge_group(name="caseadmin", description="Kelola moderation case", invoke_without_command=True)
        async def caseadmin(ctx: Any) -> None:
            if not await self._require_manage_guild(ctx):
                return
            await _respond(ctx, "Gunakan caseadmin delete dengan ID case.")

        @caseadmin.command(name="delete", description="Padam satu case")
        @bridge.bridge_option("id", int, description="Case ID", min_value=1)
        async def caseadmin_delete(ctx: Any, id: int) -> None:
            if not await self._require_manage_guild(ctx):
                return
            removed = await self._store("delete_case", ctx.guild.id, id)
            await _respond(ctx, "✅ Case dipadam." if removed else "❌ Case tidak dijumpai.")

        @bot.bridge_group(name="automod", description="Tetapan AutoMod Kirin", invoke_without_command=True)
        async def automod(ctx: Any) -> None:
            if not await self._require_manage_guild(ctx):
                return
            settings = await asyncio.to_thread(self.feature_store.settings, ctx.guild.id)
            config = settings.get("automod") or {}
            labels = {
                "spam": "Spam", "duplicates": "Duplicates", "mentions": "Mention Spam",
                "invites": "Discord Invites", "caps": "Excessive Caps",
            }
            embed = discord.Embed(title="🛡️ AutoMod Kirin", color=0x5865F2)
            for key, label in labels.items():
                embed.add_field(name=label, value="✅ ON" if config.get(key) else "❌ OFF", inline=True)
            await _respond(ctx, "", embed=embed)

        for key in _AUTOMOD_KEYS:
            async def toggle(ctx: Any, state: str, setting_key: str = key) -> None:
                if not await self._require_manage_guild(ctx):
                    return
                enabled = state.lower() == "on"
                await self._store("update_settings", ctx.guild.id, {"automod": {setting_key: enabled}})
                await _respond(ctx, f"✅ AutoMod **{setting_key}** {'ON' if enabled else 'OFF'}.")

            command = automod.command(name=key, description=f"Tetapkan AutoMod {key}")
            command(bridge.bridge_option("state", str, description="ON atau OFF", choices=["on", "off"])(toggle))

        @moderation_command(name="temprole", description="Beri role sementara")
        @bridge.bridge_option("user", discord.Member, description="Pengguna")
        @bridge.bridge_option("role", discord.Role, description="Role sementara")
        @bridge.bridge_option("minutes", int, description="Tempoh dalam minit", min_value=1, max_value=525600)
        async def temprole(ctx: Any, user: Any, role: Any, minutes: int) -> None:
            if not _has(ctx.author, "manage_roles"):
                await _respond(ctx, "❌ Command ini memerlukan permission Manage Roles.")
                return
            assignable = getattr(role, "is_assignable", getattr(role, "editable", False))
            if role == ctx.guild.default_role or getattr(role, "managed", False) or not assignable:
                await _respond(ctx, "❌ Role bot mesti lebih tinggi dan role tidak boleh managed/@everyone.")
                return
            if _id(user) == _id(ctx.author) or _id(user) == str(ctx.guild.owner_id):
                await _respond(ctx, "❌ Sasaran role sementara tidak sah.")
                return
            expires_at = int(time.time() * 1000) + minutes * 60_000
            try:
                await user.add_roles(role, reason=f"Temporary role by {_text(ctx.author, 80)}")
                await self._store("add_temp_role", {
                    "guildId": str(ctx.guild.id), "userId": str(user.id),
                    "roleId": str(role.id), "expiresAt": expires_at,
                })
            except Exception as error:
                self.logger.exception("[Community] Temporary role setup failed.")
                await _respond(ctx, f"❌ Role sementara gagal diberikan: {_text(error, 160)}")
                return
            await _respond(ctx, f"✅ {user.mention} mendapat **{role.name}** selama {minutes} minit.")

        @bot.bridge_group(name="rolemenu", description="Buat button role menu", invoke_without_command=True)
        async def rolemenu(ctx: Any) -> None:
            if not _has(ctx.author, "manage_roles"):
                await _respond(ctx, "❌ Command ini memerlukan permission Manage Roles.")
                return
            await _respond(ctx, "Gunakan rolemenu create untuk membuat self-role menu.")

        @rolemenu.command(name="create", description="Buat role menu di channel semasa")
        @bridge.bridge_option("title", str, description="Tajuk menu", max_length=100)
        @bridge.bridge_option("role1", discord.Role, description="Role pertama")
        @bridge.bridge_option("role2", discord.Role, description="Role kedua", required=False)
        @bridge.bridge_option("role3", discord.Role, description="Role ketiga", required=False)
        @bridge.bridge_option("role4", discord.Role, description="Role keempat", required=False)
        @bridge.bridge_option("role5", discord.Role, description="Role kelima", required=False)
        async def rolemenu_create(
            ctx: Any, title: str, role1: Any, role2: Any = None,
            role3: Any = None, role4: Any = None, role5: Any = None,
        ) -> None:
            if not _has(ctx.author, "manage_roles"):
                await _respond(ctx, "❌ Command ini memerlukan permission Manage Roles.")
                return
            roles = [role for role in (role1, role2, role3, role4, role5) if role is not None]
            if len({str(role.id) for role in roles}) != len(roles):
                await _respond(ctx, "❌ Role yang sama tidak boleh dipilih dua kali.")
                return
            if any(
                role == ctx.guild.default_role or getattr(role, "managed", False)
                or not getattr(role, "is_assignable", getattr(role, "editable", False))
                for role in roles
            ):
                await _respond(ctx, "❌ Semua role mesti boleh diurus bot dan bukan managed/@everyone.")
                return
            embed = discord.Embed(
                title=_text(title, 100),
                description="Tekan button untuk tambah/buang role sendiri.",
                color=0x5865F2,
            )
            view = self._role_menu_view(ctx.guild.id, [str(role.id) for role in roles])
            message = await ctx.channel.send(embed=embed, view=view)
            await self._store("set_role_menu", ctx.guild.id, str(message.id), [str(role.id) for role in roles])
            await _respond(ctx, "✅ Role menu dibuat.")

        self._register_moderation_commands(bot, bridge, moderation_command)

    def _register_moderation_commands(self, bot: Any, bridge: Any, moderation_command: Any) -> None:
        discord = self.discord

        @bot.bridge_command(name="setup", description="Tetapan bot untuk server ini")
        @bridge.bridge_option("welcome_channel", discord.TextChannel, description="Channel welcome", required=False)
        @bridge.bridge_option("leave_channel", discord.TextChannel, description="Channel leave", required=False)
        @bridge.bridge_option("log_channel", discord.TextChannel, description="Channel log moderation", required=False)
        @bridge.bridge_option("error_log_channel", discord.TextChannel, description="Channel error bot", required=False)
        @bridge.bridge_option("auto_role", discord.Role, description="Role automatik ahli baru", required=False)
        async def setup(
            ctx: Any, welcome_channel: Any = None, leave_channel: Any = None,
            log_channel: Any = None, error_log_channel: Any = None, auto_role: Any = None,
        ) -> None:
            if not await self._require_manage_guild(ctx):
                return
            patch = {}
            for option, key in (
                (welcome_channel, "welcomeChannelId"), (leave_channel, "leaveChannelId"),
                (log_channel, "logChannelId"), (error_log_channel, "errorLogChannelId"),
                (auto_role, "autoRoleId"),
            ):
                if option is not None:
                    patch[key] = str(option.id)
            if not patch:
                await _respond(ctx, "❌ Pilih sekurang-kurangnya satu tetapan.")
                return
            await asyncio.to_thread(self.settings_store.update_settings, ctx.guild.id, patch)
            await _respond(ctx, "✅ Tetapan server berjaya disimpan.")

        @moderation_command(name="warn", description="Beri amaran kepada ahli")
        @bridge.bridge_option("user", discord.User, description="Pengguna sasaran")
        @bridge.bridge_option("reason", str, description="Sebab tindakan", required=False)
        async def warn(ctx: Any, user: Any, reason: str = "Tiada sebab diberikan") -> None:
            if not _has(ctx.author, "moderate_members"):
                await _respond(ctx, "❌ Command ini memerlukan permission Moderate Members.")
                return
            member, error = await self._member_target(ctx, user)
            if error:
                await _respond(ctx, f"❌ {error}")
                return
            warnings = await asyncio.to_thread(
                self.settings_store.add_warning, ctx.guild.id, user.id,
                {"reason": reason, "moderatorId": str(ctx.author.id), "at": int(time.time() * 1000)},
            )
            await self._record_case(ctx, "WARN", user.id, reason)
            await _respond(ctx, f"✅ {_text(user, 100)} diberi amaran. Jumlah: {len(warnings)}.")

        @moderation_command(name="warnings", description="Lihat semua amaran ahli")
        @bridge.bridge_option("user", discord.User, description="Pengguna sasaran")
        async def warnings(ctx: Any, user: Any) -> None:
            if not _has(ctx.author, "moderate_members"):
                await _respond(ctx, "❌ Command ini memerlukan permission Moderate Members.")
                return
            items = await asyncio.to_thread(self.settings_store.get_warnings, ctx.guild.id, user.id)
            lines = [
                f"**{index}.** {_text(item.get('reason'), 300)} — <@{item.get('moderatorId')}> "
                f"<t:{int(float(item.get('at', 0)) / 1000)}:R>"
                for index, item in enumerate(items, 1) if isinstance(item, dict)
            ]
            embed = discord.Embed(
                title=f"Amaran {_text(user, 100)}",
                description="\n".join(lines)[:4000] if lines else "Tiada amaran.",
                color=0x5865F2,
            )
            await _respond(ctx, "", embed=embed)

        @moderation_command(name="clearwarnings", description="Padam semua amaran ahli")
        @bridge.bridge_option("user", discord.User, description="Pengguna sasaran")
        async def clearwarnings(ctx: Any, user: Any) -> None:
            if not _has(ctx.author, "moderate_members"):
                await _respond(ctx, "❌ Command ini memerlukan permission Moderate Members.")
                return
            await asyncio.to_thread(self.settings_store.clear_warnings, ctx.guild.id, user.id)
            await self._record_case(ctx, "CLEAR_WARNINGS", user.id, "Semua warnings dipadam")
            await _respond(ctx, f"✅ Semua amaran {_text(user, 100)} dipadam.")

        @moderation_command(name="timeout", description="Sekat ahli daripada berinteraksi sementara")
        @bridge.bridge_option("user", discord.User, description="Pengguna sasaran")
        @bridge.bridge_option("minutes", int, description="Tempoh 1–40320 minit", min_value=1, max_value=40320)
        @bridge.bridge_option("reason", str, description="Sebab tindakan", required=False)
        async def timeout(ctx: Any, user: Any, minutes: int, reason: str = "Tiada sebab diberikan") -> None:
            if not _has(ctx.author, "moderate_members"):
                await _respond(ctx, "❌ Command ini memerlukan permission Moderate Members.")
                return
            member, error = await self._member_target(ctx, user)
            if error:
                await _respond(ctx, f"❌ {error}")
                return
            if not callable(getattr(member, "timeout", None)):
                await _respond(ctx, "❌ Bot tidak dapat memberi timeout kepada pengguna itu.")
                return
            await member.timeout(timedelta(minutes=minutes), reason=reason)
            await self._record_case(ctx, "TIMEOUT", user.id, reason, minutes=minutes)
            await _respond(ctx, f"✅ {_text(user, 100)} diberi timeout selama {minutes} minit.")

        @moderation_command(name="kick", description="Keluarkan ahli daripada server")
        @bridge.bridge_option("user", discord.User, description="Pengguna sasaran")
        @bridge.bridge_option("reason", str, description="Sebab tindakan", required=False)
        async def kick(ctx: Any, user: Any, reason: str = "Tiada sebab diberikan") -> None:
            if not _has(ctx.author, "kick_members"):
                await _respond(ctx, "❌ Command ini memerlukan permission Kick Members.")
                return
            member, error = await self._member_target(ctx, user)
            if error:
                await _respond(ctx, f"❌ {error}")
                return
            if not callable(getattr(member, "kick", None)):
                await _respond(ctx, "❌ Bot tidak dapat mengeluarkan pengguna itu.")
                return
            await member.kick(reason=reason)
            await self._record_case(ctx, "KICK", user.id, reason)
            await _respond(ctx, f"✅ {_text(user, 100)} telah dikeluarkan.")

        @moderation_command(name="ban", description="Sekat ahli daripada masuk server")
        @bridge.bridge_option("user", discord.User, description="Pengguna sasaran")
        @bridge.bridge_option("reason", str, description="Sebab tindakan", required=False)
        async def ban(ctx: Any, user: Any, reason: str = "Tiada sebab diberikan") -> None:
            if not _has(ctx.author, "ban_members"):
                await _respond(ctx, "❌ Command ini memerlukan permission Ban Members.")
                return
            member, error = await self._member_target(ctx, user)
            if error:
                await _respond(ctx, f"❌ {error}")
                return
            if not callable(getattr(member, "ban", None)):
                await _respond(ctx, "❌ Bot tidak dapat ban pengguna itu.")
                return
            await member.ban(reason=reason)
            await self._record_case(ctx, "BAN", user.id, reason)
            await _respond(ctx, f"✅ {_text(user, 100)} telah diban.")

        @moderation_command(name="unban", description="Buka sekatan ahli melalui User ID")
        @bridge.bridge_option("user_id", str, description="Discord User ID")
        @bridge.bridge_option("reason", str, description="Sebab tindakan", required=False)
        async def unban(ctx: Any, user_id: str, reason: str = "Tiada sebab diberikan") -> None:
            if not _has(ctx.author, "ban_members"):
                await _respond(ctx, "❌ Command ini memerlukan permission Ban Members.")
                return
            if not _SNOWFLAKE.fullmatch(user_id):
                await _respond(ctx, "❌ User ID Discord tidak sah.")
                return
            await ctx.guild.unban(discord.Object(id=int(user_id)), reason=reason)
            await self._record_case(ctx, "UNBAN", user_id, reason)
            await _respond(ctx, f"✅ Ban untuk ID {user_id} dibuka.")

        @moderation_command(name="purge", description="Padam beberapa mesej terkini")
        @bridge.bridge_option("amount", int, description="1–100 mesej", min_value=1, max_value=100)
        async def purge(ctx: Any, amount: int) -> None:
            if not _has(ctx.author, "manage_messages"):
                await _respond(ctx, "❌ Command ini memerlukan permission Manage Messages.")
                return
            deleted = await ctx.channel.purge(limit=amount, bulk=True)
            await _respond(ctx, f"✅ {len(deleted)} mesej dipadam.")

        @moderation_command(name="lock", description="Kunci channel daripada mesej baru")
        async def lock(ctx: Any) -> None:
            if not _has(ctx.author, "manage_channels"):
                await _respond(ctx, "❌ Command ini memerlukan permission Manage Channels.")
                return
            await ctx.channel.set_permissions(ctx.guild.default_role, send_messages=False)
            await _respond(ctx, "✅ Channel dikunci.")

        @moderation_command(name="unlock", description="Buka semula channel yang dikunci")
        async def unlock(ctx: Any) -> None:
            if not _has(ctx.author, "manage_channels"):
                await _respond(ctx, "❌ Command ini memerlukan permission Manage Channels.")
                return
            await ctx.channel.set_permissions(ctx.guild.default_role, send_messages=None)
            await _respond(ctx, "✅ Channel dibuka semula.")

        @moderation_command(name="slowmode", description="Tetapkan jarak masa antara mesej")
        @bridge.bridge_option("seconds", int, description="0 untuk tutup, maksimum 21600", min_value=0, max_value=21600)
        async def slowmode(ctx: Any, seconds: int) -> None:
            if not _has(ctx.author, "manage_channels"):
                await _respond(ctx, "❌ Command ini memerlukan permission Manage Channels.")
                return
            await ctx.channel.edit(slowmode_delay=seconds, reason=f"Changed by {_text(ctx.author, 80)}")
            await _respond(ctx, f"✅ {'Slowmode dimatikan.' if seconds == 0 else f'Slowmode ditetapkan kepada {seconds} saat.'}")


def register_community_commands(
    bot: Any,
    bridge: Any,
    feature_store: FeatureStore,
    settings_store: SettingsWarningStore,
    logger: logging.Logger,
    *,
    discord_module: Any,
) -> CommunityRuntime:
    runtime = CommunityRuntime(feature_store, settings_store, logger, discord_module=discord_module)
    runtime.register_commands(bot, bridge)
    return runtime
