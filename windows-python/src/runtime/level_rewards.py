"""Discord runtime for automatic highest-tier level reward roles."""
from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Mapping
from typing import Any

from core.level_rewards import LEGACY_NAMES, PAGE_COUNT, TIERS, level_from_xp, tier_for_xp, tiers_for_page

RETRY_SECONDS = 300
RECHECK_SECONDS = 6 * 60 * 60
SWEEP_LIMIT = 10


def _id(value: object) -> str:
    return str(getattr(value, "id", value) or "")


def _safe(value: object, limit: int = 240) -> str:
    text = " ".join(str(value or "").replace("@", "@\u200b").split())
    return text if len(text) <= limit else text[: max(0, limit - 1)].rstrip() + "…"


def _is_bot(member: Any) -> bool:
    return bool(getattr(member, "bot", False) or getattr(getattr(member, "user", None), "bot", False))


class LevelRewardRuntime:
    """Create, assign and recover the single highest earned reward role."""

    def __init__(self, store: Any, logger: logging.Logger, *, discord_module: Any) -> None:
        self.store, self.logger, self.discord = store, logger, discord_module
        self.bot: Any = None
        self._locks: dict[str, dict[str, Any]] = {}
        self._installing: set[str] = set()
        self._sweeping: set[str] = set()
        self._cursors: dict[str, int] = {}

    async def _call(self, method: str, *args: Any, **kwargs: Any) -> Any:
        return await asyncio.to_thread(getattr(self.store, method), *args, **kwargs)

    async def _config(self, guild_id: object) -> dict[str, Any]:
        guild = await self._call("guild", guild_id)
        raw = guild.get("levelRewards")
        result = dict(raw) if isinstance(raw, Mapping) else {}
        roles = result.get("roles")
        result["roles"] = dict(roles) if isinstance(roles, Mapping) else {}
        retired = result.get("retiredRoleIds")
        result["retiredRoleIds"] = [str(item) for item in retired] if isinstance(retired, list) else []
        return result

    async def _save_config(self, guild_id: object, config: Mapping[str, Any]) -> None:
        await self._call("update_guild_fields", guild_id, {"levelRewards": dict(config)})

    async def _user(self, guild_id: object, user_id: object) -> dict[str, Any]:
        result = await self._call("user", guild_id, user_id)
        return result if isinstance(result, dict) else {}

    async def _save_state(self, guild_id: object, user_id: object, state: Mapping[str, Any]) -> None:
        await self._call("update_user_fields", guild_id, user_id, {"levelReward": dict(state)})

    async def _bot_member(self, guild: Any) -> Any:
        member = getattr(guild, "me", None)
        if member is None and self.bot is not None:
            bot_user = getattr(self.bot, "user", None)
            getter = getattr(guild, "get_member", None)
            if bot_user is not None and callable(getter):
                member = getter(bot_user.id)
            if member is None and bot_user is not None:
                fetcher = getattr(guild, "fetch_member", None)
                if callable(fetcher):
                    member = await fetcher(int(bot_user.id))
        if member is None or not bool(getattr(getattr(member, "guild_permissions", None), "manage_roles", False)):
            raise RuntimeError("Bot memerlukan permission Manage Roles.")
        return member

    @staticmethod
    def _check_role(role: Any, guild: Any, bot_member: Any) -> None:
        if role is None or bool(getattr(role, "managed", False)) or _id(role) == _id(guild):
            raise RuntimeError("Role ganjaran tidak sah atau dikawal integrasi.")
        highest = getattr(bot_member, "top_role", None)
        try:
            if highest is None or int(highest.position) <= int(role.position):
                raise RuntimeError("Letakkan role bot di atas semua role ganjaran, kemudian cuba setup semula.")
        except (TypeError, ValueError, AttributeError) as error:
            raise RuntimeError("Kedudukan role bot tidak dapat disahkan.") from error

    @staticmethod
    def _permission_value(role: Any) -> int:
        try:
            return int(getattr(getattr(role, "permissions", None), "value", 0))
        except (TypeError, ValueError, OverflowError):
            return 0

    def _role(self, guild: Any, role_id: object) -> Any:
        target = _id(role_id)
        if not target:
            return None
        getter = getattr(guild, "get_role", None)
        if callable(getter):
            try:
                found = getter(int(target))
            except (TypeError, ValueError, OverflowError):
                found = None
            if found is not None:
                return found
        return next((role for role in (getattr(guild, "roles", ()) or ()) if _id(role) == target), None)

    @staticmethod
    def _role_ids(member: Any) -> set[str]:
        return {_id(role) for role in (getattr(member, "roles", ()) or ()) if _id(role)}

    async def _fetch_member(self, member: Any) -> Any:
        fetcher = getattr(member.guild, "fetch_member", None)
        return await fetcher(int(member.id)) if callable(fetcher) else member

    async def _notification_channel(self, guild: Any, value: Any) -> Any:
        channel = value if callable(getattr(value, "send", None)) else None
        if channel is None:
            target = _id(value)
            if not target.isdigit():
                raise ValueError("Pilih channel teks yang sah untuk notis ganjaran.")
            getter = getattr(guild, "get_channel", None)
            channel = getter(int(target)) if callable(getter) else None
            if channel is None:
                fetcher = getattr(guild, "fetch_channel", None)
                if callable(fetcher):
                    channel = await fetcher(int(target))
        if channel is None or not callable(getattr(channel, "send", None)):
            raise ValueError("Channel notis tidak dijumpai atau bukan channel teks.")
        permissions_for = getattr(channel, "permissions_for", None)
        permissions = permissions_for(await self._bot_member(guild)) if callable(permissions_for) else None
        if any(not bool(getattr(permissions, key, False)) for key in ("view_channel", "send_messages", "embed_links")):
            raise PermissionError("Channel notis memerlukan View Channel, Send Messages dan Embed Links untuk bot.")
        return channel

    async def setup(self, guild: Any, channel: Any = None) -> dict[str, Any]:
        guild_id = str(guild.id)
        if guild_id in self._installing:
            raise RuntimeError("Setup sedang berjalan. Tunggu sebentar.")
        self._installing.add(guild_id)
        config = await self._config(guild_id)
        try:
            bot_member = await self._bot_member(guild)
            fetch_roles = getattr(guild, "fetch_roles", None)
            roles = list(await fetch_roles()) if callable(fetch_roles) else list(getattr(guild, "roles", ()) or ())
            by_id = {_id(role): role for role in roles}
            if not config.get("channelId") and channel is not None:
                config["channelId"] = str((await self._notification_channel(guild, channel)).id)
            config["enabled"] = False
            await self._save_config(guild_id, config)

            role_ids = dict(config.get("roles") or {})
            retired = list(dict.fromkeys(str(item) for item in config.get("retiredRoleIds", [])))
            for tier in TIERS:
                key = str(tier.level)
                bound_id = str(role_ids.get(key) or "")
                bound = by_id.get(bound_id)
                role = bound
                if tier.reuse_existing and (bound is None or int(config.get("schemaVersion") or 0) < 2):
                    matches = [item for item in roles if getattr(item, "name", None) == tier.name]
                    if len(matches) > 1:
                        raise RuntimeError(f"Nama {tier.name} berganda. Namakan semula role pendua dahulu.")
                    role = matches[0] if matches else bound
                if role is not None:
                    self._check_role(role, guild, bot_member)
                    if _id(role) != bound_id and self._permission_value(role) != 0:
                        raise RuntimeError(f"{tier.name} sedia ada mempunyai permissions. Kosongkan permissions khas role itu dahulu.")
                if role is None:
                    creator = getattr(guild, "create_role", None)
                    if not callable(creator):
                        raise RuntimeError("Discord adapter tidak menyokong penciptaan role.")
                    role = await creator(
                        name=tier.name,
                        permissions=self.discord.Permissions.none(),
                        colour=0xF1C75B if tier.level == 10000 else 0xA78BFA,
                        mentionable=False,
                        hoist=False,
                        reason="Kirin: setup 20 tier ganjaran level",
                    )
                    roles.append(role)
                    by_id[_id(role)] = role
                legacy_name = LEGACY_NAMES.get(tier.level)
                if legacy_name and getattr(role, "name", None) == legacy_name and self._permission_value(role) == 0:
                    editor = getattr(role, "edit", None)
                    if callable(editor):
                        role = await editor(name=tier.name, reason="Kirin: gunakan nama rank huruf")
                self._check_role(role, guild, bot_member)
                if bound_id and bound_id != _id(role):
                    retired.append(bound_id)
                role_ids[key] = _id(role)
                active_ids = set(role_ids.values())
                retired = [item for item in dict.fromkeys(retired) if item != _id(guild) and item not in active_ids]
                config["roles"], config["retiredRoleIds"] = dict(role_ids), retired
                await self._save_config(guild_id, config)

            await self._call("prime_level_reward_states", guild_id)
            config.update(initialized=True, schemaVersion=2, enabled=True)
            config.pop("lastError", None)
            await self._save_config(guild_id, config)
            return config
        except Exception as error:
            config["lastError"] = _safe(error, 350)
            await self._save_config(guild_id, config)
            raise
        finally:
            self._installing.discard(guild_id)

    async def _persist_failure(self, guild_id: str, user_id: str, config: dict[str, Any], state: dict[str, Any], error: BaseException) -> dict[str, Any]:
        state["error"] = _safe(error, 350)
        state["retryAt"] = int(time.time() * 1000) + RETRY_SECONDS * 1000
        config["lastError"] = state["error"]
        await self._save_state(guild_id, user_id, state)
        await self._save_config(guild_id, config)
        return {"ok": False, "error": state["error"]}

    async def _announce(self, member: Any, tier: Any, state: dict[str, Any], *, notify: bool, config: dict[str, Any]) -> None:
        if int(state.get("notifiedLevel") or 0) >= tier.level:
            return
        state["notifiedLevel"] = tier.level
        await self._save_state(member.guild.id, member.id, state)
        channel_id = str(config.get("channelId") or "")
        if not notify or not channel_id:
            return
        try:
            channel = await self._notification_channel(member.guild, channel_id)
            description = f"<@{member.id}> membuka ganjaran **Level {tier.level:,}**!\nGanjaran: **{tier.name}**"
            if tier.level == 10000:
                description += "\n👑 Tier terakhir dicapai. Level terus naik selepas ini."
            embed = self.discord.Embed(title="🏆 Ganjaran Level", description=description, color=0xB294FF)
            await channel.send(embed=embed, allowed_mentions=self.discord.AllowedMentions.none())
            state.pop("noticeError", None)
        except Exception as error:
            state["noticeError"] = _safe(error, 350)
            config["lastError"] = f"Notis: {state['noticeError']}"
        await self._save_state(member.guild.id, member.id, state)
        await self._save_config(member.guild.id, config)

    async def _sync_locked(self, member: Any, *, notify: bool, force: bool) -> dict[str, Any]:
        guild = member.guild
        guild_id, user_id = str(guild.id), str(member.id)
        config = await self._config(guild_id)
        if not config.get("enabled") or guild_id in self._installing:
            return {"ok": True, "skipped": True}
        user = await self._user(guild_id, user_id)
        raw = user.get("levelReward")
        state = dict(raw) if isinstance(raw, Mapping) else {}
        if not force and int(state.get("retryAt") or 0) > int(time.time() * 1000):
            return {"ok": False, "retry": True}

        tier = tier_for_xp(user.get("xp"))
        roles = config.get("roles") if isinstance(config.get("roles"), Mapping) else {}
        target_id = str(roles.get(str(tier.level)) or "") if tier else ""
        if tier is not None and not target_id:
            return await self._persist_failure(guild_id, user_id, config, state, RuntimeError(f"Role {tier.name} belum disediakan. Jalankan setup ganjaran level."))

        reward_ids = {str(value) for value in roles.values() if str(value)}
        reward_ids.update(str(value) for value in config.get("retiredRoleIds", []) if str(value))
        current_ids = self._role_ids(member)
        needs_change = (bool(target_id) and target_id not in current_ids) or any(
            role_id in reward_ids and role_id != target_id for role_id in current_ids
        )
        if needs_change:
            bot_member = await self._bot_member(guild)
            member = await self._fetch_member(member)
            current_ids = self._role_ids(member)
            if target_id and target_id not in current_ids:
                role = self._role(guild, target_id)
                if role is None:
                    raise RuntimeError(f"Role ganjaran {tier.name} telah dipadam. Jalankan setup semula.")
                self._check_role(role, guild, bot_member)
                await member.add_roles(role, reason=f"Kirin ganjaran Level {tier.level}")
                current_ids.add(target_id)
            for old_id in list(current_ids):
                if old_id not in reward_ids or old_id == target_id:
                    continue
                role = self._role(guild, old_id)
                if role is not None:
                    self._check_role(role, guild, bot_member)
                    await member.remove_roles(role, reason="Kirin: kekalkan tier ganjaran tertinggi sahaja")

        state.update(assignedLevel=tier.level if tier else 0, roleId=target_id or None, checkedAt=int(time.time() * 1000))
        for key in ("retryAt", "error", "absent"):
            state.pop(key, None)
        await self._save_state(guild_id, user_id, state)
        if tier is not None:
            await self._announce(member, tier, state, notify=notify, config=config)
        return {"ok": True, "level": state["assignedLevel"], "roleId": state["roleId"]}

    async def sync(self, member: Any, *, notify: bool = True, force: bool = False) -> dict[str, Any]:
        guild = getattr(member, "guild", None)
        if guild is None or _is_bot(member):
            return {"ok": True, "skipped": True}
        key = f"{guild.id}:{member.id}"
        entry = self._locks.get(key)
        if entry is None:
            entry = {"lock": asyncio.Lock(), "refs": 0}
            self._locks[key] = entry
        entry["refs"] += 1
        try:
            await entry["lock"].acquire()
            try:
                try:
                    return await self._sync_locked(member, notify=notify, force=force)
                except asyncio.CancelledError:
                    raise
                except Exception as error:
                    config = await self._config(guild.id)
                    user = await self._user(guild.id, member.id)
                    raw = user.get("levelReward")
                    state = dict(raw) if isinstance(raw, Mapping) else {}
                    return await self._persist_failure(str(guild.id), str(member.id), config, state, error)
            finally:
                entry["lock"].release()
        finally:
            entry["refs"] -= 1
            if entry["refs"] == 0 and not entry["lock"].locked() and self._locks.get(key) is entry:
                self._locks.pop(key, None)

    async def sweep(self, bot: Any = None, *, notify: bool = True) -> None:
        client = bot or self.bot
        if client is None:
            return
        for guild in list(getattr(client, "guilds", ()) or ()):
            gid = str(guild.id)
            if gid in self._sweeping:
                continue
            config = await self._config(gid)
            if not config.get("enabled"):
                continue
            self._sweeping.add(gid)
            try:
                guild_data = await self._call("guild", guild.id)
                users = guild_data.get("users") if isinstance(guild_data.get("users"), Mapping) else {}
                eligible = []
                for uid, user in users.items():
                    if not isinstance(user, Mapping):
                        continue
                    raw = user.get("levelReward")
                    state = dict(raw) if isinstance(raw, Mapping) else {}
                    if tier_for_xp(user.get("xp")) is not None or state.get("roleId"):
                        eligible.append((str(uid), dict(user), state))
                if not eligible:
                    continue
                cursor = self._cursors.get(gid, 0) % len(eligible)
                scanned = fetched = 0
                while scanned < len(eligible) and fetched < SWEEP_LIMIT:
                    uid, user, state = eligible[cursor]
                    cursor = (cursor + 1) % len(eligible)
                    scanned += 1
                    if int(state.get("retryAt") or 0) > int(time.time() * 1000):
                        continue
                    tier = tier_for_xp(user.get("xp"))
                    roles = config.get("roles") if isinstance(config.get("roles"), Mapping) else {}
                    target = str(roles.get(str(tier.level)) or "") if tier else ""
                    recent = (
                        not state.get("error")
                        and int(time.time() * 1000) - int(state.get("checkedAt") or 0) < RECHECK_SECONDS * 1000
                        and (bool(state.get("absent")) or (
                            str(state.get("roleId") or "") == target
                            and int(state.get("notifiedLevel") or 0) >= (tier.level if tier else 0)
                        ))
                    )
                    if recent:
                        continue
                    fetched += 1
                    try:
                        member = await guild.fetch_member(int(uid))
                    except Exception as error:
                        if int(getattr(error, "code", 0) or 0) == 10007:
                            state.update(absent=True, checkedAt=int(time.time() * 1000))
                            await self._save_state(gid, uid, state)
                        else:
                            await self._persist_failure(gid, uid, config, state, error)
                        continue
                    await self.sync(member, notify=notify)
                self._cursors[gid] = cursor
            except asyncio.CancelledError:
                raise
            except Exception:
                self.logger.exception("[Level Rewards] Sweep server %s gagal.", gid)
            finally:
                self._sweeping.discard(gid)

    async def set_channel(self, guild: Any, channel: Any) -> None:
        resolved = await self._notification_channel(guild, channel)
        config = await self._config(guild.id)
        config["channelId"] = str(resolved.id)
        await self._save_config(guild.id, config)

    async def silence(self, guild_id: object) -> None:
        config = await self._config(guild_id)
        config["channelId"] = None
        await self._save_config(guild_id, config)

    async def pause(self, guild_id: object) -> None:
        config = await self._config(guild_id)
        config["enabled"] = False
        await self._save_config(guild_id, config)


    @staticmethod
    def _is_components_v2(view: Any) -> bool:
        checker = getattr(view, "is_components_v2", None)
        if callable(checker):
            return bool(checker())
        return bool(getattr(view, "components_v2", False))

    @staticmethod
    def _can_manage(member: Any) -> bool:
        permissions = getattr(member, "guild_permissions", None)
        return bool(getattr(permissions, "manage_guild", False) and getattr(permissions, "manage_roles", False))

    def _designer_panel(self, embed: Any, legacy_view: Any, *, note: str = "") -> Any:
        ui = getattr(self.discord, "ui", None)
        designer = getattr(ui, "DesignerView", None)
        container_type = getattr(ui, "Container", None)
        text_type = getattr(ui, "TextDisplay", None)
        row_type = getattr(ui, "ActionRow", None)
        if not all(callable(value) for value in (designer, container_type, text_type, row_type)):
            return legacy_view
        title = str(getattr(embed, "title", "") or "Ganjaran Level")
        blocks = [f"### {title}", str(getattr(embed, "description", "") or "")]
        for field in getattr(embed, "fields", []) or []:
            blocks.append(f"**{field.name}**\n{field.value}")
        footer = getattr(embed, "footer", None)
        footer_text = getattr(footer, "text", None)
        if footer_text: blocks.append(f"-# {footer_text}")
        if note: blocks.append(f"\n{_safe(note, 500)}")
        body = "\n\n".join(part for part in blocks if part).strip()[:3900]
        class RewardsDesignerView(designer):
            def __init__(self) -> None:
                super().__init__(timeout=300)
                container = container_type(color=0xA78BFA)
                container.add_text(body)
                children = list(getattr(legacy_view, "children", []) or [])
                if children: container.add_item(row_type(*children))
                self.add_item(container)
                self.components_v2 = True
        try: return RewardsDesignerView()
        except (AttributeError, TypeError, ValueError):
            self.logger.exception("[Level Rewards] Components V2 builder gagal; embed fallback digunakan.")
            return legacy_view

    async def user_panel(self, guild: Any, user: Any, member: Any, owner_id: object, page: object = 0) -> tuple[Any, Any]:
        embed = await self.user_embed(guild, user, member, page)
        controls = self.user_view(guild, user, member, owner_id, page)
        return embed, self._designer_panel(embed, controls)

    async def admin_panel(self, guild: Any, owner_id: object, *, note: str = "") -> tuple[Any, Any]:
        embed = await self.status_embed(guild)
        controls = self.admin_view(guild, owner_id)
        return embed, self._designer_panel(embed, controls, note=note)
    def user_view(self, guild: Any, user: Any, member: Any, owner_id: object, page: object = 0) -> Any:
        """Requester-scoped tier pagination matching the Node.js rewards panel."""
        ui = getattr(self.discord, "ui", None)
        view_type = getattr(ui, "View", None)
        button_type = getattr(ui, "Button", None)
        styles = getattr(self.discord, "ButtonStyle", None)
        if not callable(view_type) or not callable(button_type) or styles is None:
            return None
        index = min(max(0, int(page)), PAGE_COUNT - 1)
        view = view_type(timeout=300)
        previous = button_type(
            label="Sebelum", emoji="◀️", style=styles.secondary,
            custom_id=f"rank_panel:rewards:{owner_id}:{user.id}:{max(0, index - 1)}",
            disabled=index == 0,
        )
        following = button_type(
            label="Seterusnya", emoji="▶️", style=styles.secondary,
            custom_id=f"rank_panel:rewards:{owner_id}:{user.id}:{min(PAGE_COUNT - 1, index + 1)}",
            disabled=index >= PAGE_COUNT - 1,
        )

        async def move(interaction: Any, delta: int) -> None:
            if str(getattr(getattr(interaction, "user", None), "id", "")) != str(owner_id):
                await interaction.response.send_message("❌ Panel Ganjaran Level ini milik pengguna yang membukanya.", ephemeral=True)
                return
            next_page = min(PAGE_COUNT - 1, max(0, index + delta))
            embed, panel = await self.user_panel(guild, user, member, owner_id, next_page)
            if self._is_components_v2(panel):
                await interaction.response.edit_message(view=panel)
            else:
                await interaction.response.edit_message(embed=embed, view=panel)

        previous.callback = lambda interaction: move(interaction, -1)
        following.callback = lambda interaction: move(interaction, 1)
        view.add_item(previous)
        view.add_item(following)
        return view

    def admin_view(self, guild: Any, owner_id: object) -> Any:
        """Admin action row for setup, notice routing, silence and pause."""
        ui = getattr(self.discord, "ui", None)
        view_type = getattr(ui, "View", None)
        button_type = getattr(ui, "Button", None)
        styles = getattr(self.discord, "ButtonStyle", None)
        if not callable(view_type) or not callable(button_type) or styles is None:
            return None
        view = view_type(timeout=300)
        actions = (
            ("setup", "Sediakan & aktifkan", getattr(styles, "success", styles.primary)),
            ("channel", "Notis di sini", styles.secondary),
            ("silent", "Senyapkan notis", styles.secondary),
            ("pause", "Jeda ganjaran", getattr(styles, "danger", styles.secondary)),
        )
        for action, label, style in actions:
            button = button_type(
                label=label, style=style,
                custom_id=f"rank_panel:reward_admin:{owner_id}:{action}",
            )

            async def apply(interaction: Any, selected: str = action) -> None:
                if str(getattr(getattr(interaction, "user", None), "id", "")) != str(owner_id):
                    await interaction.response.send_message("❌ Menu tetapan ini milik pengguna yang membukanya.", ephemeral=True)
                    return
                if not self._can_manage(getattr(interaction, "user", None)):
                    await interaction.response.send_message("❌ Perlukan Manage Server dan Manage Roles.", ephemeral=True)
                    return
                await interaction.response.defer()
                try:
                    if selected == "setup":
                        await self.setup(guild, getattr(interaction, "channel", None))
                        result = "✅ Ganjaran aktif. Penyelarasan ahli akan berjalan berperingkat."
                    elif selected == "channel":
                        channel = getattr(interaction, "channel", None)
                        if channel is None:
                            raise ValueError("Channel semasa tidak tersedia.")
                        await self.set_channel(guild, channel)
                        result = "✅ Channel notis ganjaran dikemas kini."
                    elif selected == "silent":
                        await self.silence(guild.id)
                        result = "✅ Notis disenyapkan. Role ganjaran masih berjalan."
                    else:
                        await self.pause(guild.id)
                        result = "⏸️ Ganjaran dijeda. XP dan role sedia ada dikekalkan."
                except Exception as error:
                    self.logger.exception("[Level Rewards] Panel admin action %s gagal.", selected)
                    result = "❌ " + _safe(error, 220)
                embed, panel = await self.admin_panel(guild, owner_id, note=result)
                if self._is_components_v2(panel):
                    await interaction.edit_original_response(view=panel)
                else:
                    await interaction.edit_original_response(content=result, embed=embed, view=panel)

            button.callback = apply
            view.add_item(button)
        return view
    async def status_embed(self, guild: Any) -> Any:
        config = await self._config(guild.id)
        roles = config.get("roles") if isinstance(config.get("roles"), Mapping) else {}
        channel_id = str(config.get("channelId") or "")
        notice = f"<#{channel_id}>" if channel_id else "Disenyapkan"
        embed = self.discord.Embed(
            title="⚙️ Tetapan ganjaran level",
            description=(
                f"Status: **{'Aktif' if config.get('enabled') else 'Dijeda / belum disediakan'}**\n"
                f"Role dipautkan: **{len(roles)}/20**\nNotis tier baharu: **{notice}**"
            ),
            color=0xA78BFA,
        )
        if config.get("lastError"):
            embed.add_field(name="Ralat terakhir", value=_safe(config["lastError"], 900), inline=False)
        embed.set_footer(text="Perlu Manage Server + Manage Roles untuk setup, ubah channel atau jeda.")
        return embed

    async def user_embed(self, guild: Any, user: Any, member: Any, page: object = 0) -> Any:
        data = await self._user(guild.id, user.id)
        config = await self._config(guild.id)
        try:
            index = min(max(0, int(page)), PAGE_COUNT - 1)
        except (TypeError, ValueError, OverflowError):
            index = 0
        roles = config.get("roles") if isinstance(config.get("roles"), Mapping) else {}
        member_ids = self._role_ids(member) if member is not None else set()
        active = next((tier for tier in reversed(TIERS) if str(roles.get(str(tier.level)) or "") in member_ids), None)
        xp = max(0, int(float(data.get("xp") or 0)))
        level = level_from_xp(xp)
        next_tier = next((tier for tier in TIERS if tier.level > level), None)
        active_role = self._role(guild, roles.get(str(active.level))) if active else None
        lines = [
            "### 🏆 Ganjaran Level",
            f"**{_safe(getattr(member, 'display_name', None) or getattr(user, 'name', 'User'))}** · Level **{level:,}**",
            f"Role aktif: **{_safe(getattr(active_role, 'name', None) or 'Belum ada')}**",
            "Satu role ganjaran tertinggi pada satu masa." if config.get("enabled") else "⏸️ Ganjaran belum diaktifkan. Admin perlu menjalankan setup.",
            "",
        ]
        for tier in tiers_for_page(index):
            role = self._role(guild, roles.get(str(tier.level)))
            status = "Role aktif" if active == tier else "Dicapai" if level >= tier.level else "Seterusnya" if tier == next_tier else "Terkunci"
            lines.append(f"**Lv.{tier.level:,} · {_safe(getattr(role, 'name', None) or tier.name)}** — {status}")
        if next_tier:
            lines.append(f"\n🎯 **{next_tier.name}** · baki **{max(0, next_tier.level * next_tier.level * 100 - xp):,} XP**")
        else:
            lines.append("\n👑 Tier terakhir. XP dan level tetap meningkat selepas Level 10,000.")
        embed = self.discord.Embed(title="Ganjaran level", description="\n".join(lines)[:4000], color=0xA78BFA)
        embed.set_footer(text=f"{len(TIERS)} tier · Halaman {index + 1}/{PAGE_COUNT}")
        return embed
