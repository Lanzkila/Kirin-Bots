"""Per-guild Pycord voice controller backed by the queue and yt-dlp services."""
from __future__ import annotations

import asyncio
import inspect
import logging
import math
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from runtime.audio_source import create_ffmpeg_opus_source
from runtime.music_queue import MusicQueueManager
from services.yt_dlp import YtDlpClient

SettingsProvider = Callable[[str], Mapping[str, Any]]


@dataclass(slots=True)
class _PlaybackSlot:
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    generation: int = 0
    preparing: bool = False
    source: Any = None
    skip_tokens: set[int] = field(default_factory=set)
    restart_positions: dict[int, float] = field(default_factory=dict)
    restart_paused: set[int] = field(default_factory=set)


def _resume_position(track: Mapping[str, Any], position: object) -> float:
    """Match Node.js resumePosition: live, unknown and completed media restart at zero."""
    try:
        duration = float(track.get("duration") or 0)
        offset = float(position or 0)
    except (TypeError, ValueError, OverflowError):
        return 0.0
    if (
        not math.isfinite(duration)
        or duration <= 0
        or not math.isfinite(offset)
        or offset < 0
        or offset >= duration - 1
    ):
        return 0.0
    return float(math.floor(offset))


class DiscordMusicPlayer:
    """Own voice connections and audio-source lifecycle; queue state stays separate."""

    def __init__(
        self,
        queue: MusicQueueManager,
        ytdlp: YtDlpClient,
        *,
        ffmpeg_path: str = "ffmpeg",
        settings_provider: SettingsProvider | None = None,
        source_factory: Callable[..., Any] = create_ffmpeg_opus_source,
        logger: logging.Logger | None = None,
        connect_timeout: float = 20.0,
    ) -> None:
        if isinstance(connect_timeout, bool):
            raise ValueError("Connect timeout tidak sah.")
        try:
            timeout = float(connect_timeout)
        except (TypeError, ValueError, OverflowError) as error:
            raise ValueError("Connect timeout tidak sah.") from error
        if not 5.0 <= timeout <= 60.0:
            raise ValueError("Connect timeout mesti antara 5 hingga 60 saat.")
        self._queue = queue
        self._ytdlp = ytdlp
        self._ffmpeg_path = str(ffmpeg_path)
        self._settings_provider = settings_provider or (lambda _guild_id: {})
        self._source_factory = source_factory
        self._logger = logger or logging.getLogger(__name__)
        self._connect_timeout = timeout
        self._slots: dict[str, _PlaybackSlot] = {}
        self._guild_refs: dict[str, Any] = {}
        self._background_tasks: set[asyncio.Task[None]] = set()
        self._recovery_tasks: dict[str, asyncio.Task[bool]] = {}
        self._idle_tasks: dict[str, asyncio.Task[None]] = {}
        self._idle_reasons: dict[str, str] = {}
        self._voice_empty: dict[str, bool] = {}
        self._votes: dict[str, set[str]] = {}
        self._vote_track_ids: dict[str, str] = {}
        self._vote_locks: dict[str, asyncio.Lock] = {}
        self._panel_manager: Any = None
        self._presence_listener: Callable[[], Any] | None = None
        self._checkpoint_task: asyncio.Task[None] | None = None
        self._shutting_down = False
        self._external_audio_guard: Callable[[str], bool] | None = None

    def set_panel_manager(self, manager: Any) -> None:
        self._panel_manager = manager

    def set_external_audio_guard(self, guard: Callable[[str], bool] | None) -> None:
        """Block Music Player audio actions while another runtime owns guild audio."""
        if guard is not None and not callable(guard):
            raise TypeError("External audio guard mesti boleh dipanggil.")
        self._external_audio_guard = guard

    def _ensure_audio_available(self, guild_id: object) -> None:
        guard = self._external_audio_guard
        if guard is not None and guard(str(guild_id)):
            raise RuntimeError("Kirin Radio sedang aktif. Hentikan Radio dahulu sebelum menggunakan Music Player.")

    def set_presence_listener(self, listener: Callable[[], Any] | None) -> None:
        """Register the callback used to refresh Discord Presence on player state changes."""
        if listener is not None and not callable(listener):
            raise TypeError("Presence listener mesti boleh dipanggil.")
        self._presence_listener = listener

    async def _refresh_presence(self, listener: Callable[[], Any]) -> None:
        try:
            result = listener()
            if inspect.isawaitable(result):
                await result
        except asyncio.CancelledError:
            raise
        except Exception:
            self._logger.exception("[Music] Presence refresh gagal.")

    def _schedule_presence_refresh(self) -> None:
        listener = self._presence_listener
        if listener is None or self._shutting_down:
            return
        try:
            task = asyncio.create_task(
                self._refresh_presence(listener),
                name="kirin-music-presence-refresh",
            )
        except RuntimeError:
            return
        self._background_tasks.add(task)
        task.add_done_callback(self._background_tasks.discard)
        task.add_done_callback(self._report_background_failure)

    def _settings(self, guild_id: object) -> Mapping[str, Any]:
        try:
            value = self._settings_provider(str(guild_id))
        except Exception:
            self._logger.exception("[Music] Gagal membaca tetapan guild %s.", guild_id)
            return {}
        return value if isinstance(value, Mapping) else {}

    def _cancel_idle(self, guild_id: object) -> None:
        gid = str(guild_id)
        task = self._idle_tasks.pop(gid, None)
        self._idle_reasons.pop(gid, None)
        if task is not None and task is not asyncio.current_task() and not task.done():
            task.cancel()

    async def _schedule_idle_if_empty(self, guild: Any) -> bool:
        if guild is None:
            return False
        snapshot = await self._queue.snapshot(guild.id)
        if snapshot.get("current") is not None or snapshot.get("queue"):
            return False
        reason = "voice" if self._voice_empty.get(str(guild.id), False) else "queue"
        self._schedule_idle_disconnect(guild, reason=reason)
        return True

    def _schedule_idle_disconnect(self, guild: Any, *, reason: str) -> None:
        if guild is None or self._shutting_down:
            return
        gid = str(guild.id)
        self._cancel_idle(gid)
        settings = self._settings(gid)
        if settings.get("twentyFourSeven") is True:
            return
        raw_minutes = settings.get("idleMinutes", 5)
        if isinstance(raw_minutes, bool):
            raw_minutes = 5
        try:
            minutes = int(raw_minutes)
        except (TypeError, ValueError, OverflowError):
            minutes = 5
        minutes = max(0, min(30, minutes))
        if minutes == 0:
            return
        voice = getattr(guild, "voice_client", None)
        if not self._connected(voice):
            return
        self._guild_refs[gid] = guild

        async def expire() -> None:
            try:
                await asyncio.sleep(minutes * 60)
                latest_settings = self._settings(gid)
                if latest_settings.get("twentyFourSeven") is True:
                    return
                latest = await self._queue.snapshot(gid)
                latest_voice = getattr(guild, "voice_client", None)
                if not self._connected(latest_voice):
                    return
                if reason == "queue" and (latest.get("current") or latest.get("queue")):
                    return
                if reason == "voice":
                    if not self._voice_empty.get(gid, False):
                        return
                    channel = getattr(latest_voice, "channel", None)
                    members = getattr(channel, "members", None)
                    if members is not None and any(
                        not getattr(getattr(member, "user", member), "bot", False)
                        for member in members
                    ):
                        self._voice_empty[gid] = False
                        return
                self._logger.info(
                    "[Music] Idle disconnect guild %s selepas %s minit (%s).",
                    gid, minutes, reason,
                )
                await self.stop(guild, disconnect=True)
            except asyncio.CancelledError:
                raise
            except Exception:
                self._logger.exception("[Music] Idle disconnect gagal untuk guild %s.", gid)
            finally:
                current = self._idle_tasks.get(gid)
                if current is asyncio.current_task():
                    self._idle_tasks.pop(gid, None)
                    self._idle_reasons.pop(gid, None)

        task = asyncio.create_task(expire(), name=f"kirin-music-idle-{gid}")
        self._idle_tasks[gid] = task
        self._idle_reasons[gid] = reason

    async def on_settings_changed(self, guild: Any) -> None:
        """Apply timer-affecting settings without interrupting the current track."""
        if guild is None:
            return
        gid = str(guild.id)
        self._ensure_audio_available(gid)
        settings = self._settings(gid)
        snapshot = await self._queue.snapshot(gid)
        raw_idle = settings.get("idleMinutes", 5)
        try:
            idle_minutes = int(raw_idle) if not isinstance(raw_idle, bool) else 5
        except (TypeError, ValueError, OverflowError):
            idle_minutes = 5
        if settings.get("twentyFourSeven") is True or idle_minutes == 0:
            self._cancel_idle(gid)
        elif snapshot.get("current") is None and not snapshot.get("queue"):
            reason = "voice" if self._voice_empty.get(gid, False) else "queue"
            self._schedule_idle_disconnect(guild, reason=reason)
        self._schedule_panel_refresh(gid)

    async def vote_skip(self, guild: Any, member: Any) -> dict[str, Any]:
        """Register a unique vote for the active track; privileged members bypass voting."""
        if guild is None or member is None:
            raise ValueError("Server dan ahli Discord diperlukan.")
        gid = str(guild.id)
        self._ensure_audio_available(gid)
        lock = self._vote_locks.setdefault(gid, asyncio.Lock())
        async with lock:
            settings = self._settings(gid)
            if settings.get("voteSkip") is not True:
                return {"enabled": False, "skipped": False, "votes": 0, "needed": 0}
            snapshot = await self._queue.snapshot(gid)
            current = snapshot.get("current")
            if not isinstance(current, Mapping):
                raise ValueError("Tiada lagu sedang dimainkan.")
            voice = getattr(guild, "voice_client", None)
            bot_channel = getattr(voice, "channel", None)
            member_channel = getattr(getattr(member, "voice", None), "channel", None)
            expected_id = str(snapshot.get("voiceChannelId") or getattr(bot_channel, "id", ""))
            if not expected_id or str(getattr(member_channel, "id", "")) != expected_id:
                raise ValueError("Masuk voice channel yang sama dengan bot untuk vote skip.")
            if not self._connected(voice) or str(getattr(bot_channel, "id", "")) != expected_id:
                raise ValueError("Bot tidak berada dalam voice channel sesi muzik.")

            if self._privileged_member(member, settings):
                skipped = await self.skip(guild)
                return {"enabled": True, "skipped": skipped, "votes": 1, "needed": 1, "bypassed": True}

            track_id = str(current.get("requestId") or current.get("url") or "")
            if not track_id:
                raise RuntimeError("ID lagu semasa tidak sah untuk Vote Skip.")
            if self._vote_track_ids.get(gid) != track_id:
                self._vote_track_ids[gid] = track_id
                self._votes[gid] = set()

            members = getattr(bot_channel, "members", None)
            humans = [
                item for item in (members or ())
                if not getattr(getattr(item, "user", item), "bot", False)
            ]
            needed = max(1, math.ceil(max(1, len(humans)) * 0.5))
            user_id = str(getattr(member, "id", "") or "")
            if not user_id:
                raise ValueError("ID ahli Discord tidak sah.")
            votes = self._votes.setdefault(gid, set())
            votes.add(user_id)
            count = len(votes)
            if count >= needed:
                self._votes.pop(gid, None)
                self._vote_track_ids.pop(gid, None)
                skipped = await self.skip(guild)
                self._schedule_panel_refresh(gid)
                return {"enabled": True, "skipped": skipped, "votes": count, "needed": needed}
            self._schedule_panel_refresh(gid)
            return {"enabled": True, "skipped": False, "votes": count, "needed": needed}


    def _ensure_checkpoint_task(self) -> None:
        if self._shutting_down:
            return
        if self._checkpoint_task is not None and not self._checkpoint_task.done():
            return
        self._checkpoint_task = asyncio.create_task(
            self._checkpoint_sessions(),
            name="kirin-music-session-checkpoint",
        )
        self._checkpoint_task.add_done_callback(self._report_background_failure)

    async def _checkpoint_sessions(self) -> None:
        while True:
            await asyncio.sleep(30.0)
            for guild_id in tuple(self._guild_refs):
                try:
                    await self._queue.checkpoint(guild_id)
                except asyncio.CancelledError:
                    raise
                except Exception:
                    self._logger.exception(
                        "[Music] Session checkpoint gagal untuk guild %s.", guild_id
                    )

    def _schedule_panel_refresh(self, guild_id: object) -> None:
        self._schedule_presence_refresh()
        manager = self._panel_manager
        if manager is None:
            return
        try:
            task = asyncio.create_task(
                manager.refresh(guild_id),
                name=f"kirin-music-panel-{guild_id}",
            )
        except RuntimeError:
            return
        self._background_tasks.add(task)
        task.add_done_callback(self._background_tasks.discard)
        task.add_done_callback(self._report_background_failure)

    def _slot(self, guild_id: object) -> tuple[str, _PlaybackSlot]:
        gid = str(guild_id).strip()
        if not gid:
            raise ValueError("Guild ID tidak boleh kosong.")
        slot = self._slots.get(gid)
        if slot is None:
            slot = _PlaybackSlot()
            self._slots[gid] = slot
        return gid, slot

    @staticmethod
    def _connected(voice: Any) -> bool:
        if voice is None:
            return False
        method = getattr(voice, "is_connected", None)
        return bool(method()) if callable(method) else True

    @staticmethod
    def _playing(voice: Any) -> bool:
        method = getattr(voice, "is_playing", None)
        return bool(method()) if callable(method) else False

    @staticmethod
    def _paused(voice: Any) -> bool:
        method = getattr(voice, "is_paused", None)
        return bool(method()) if callable(method) else False

    @staticmethod
    def _privileged_member(member: Any, settings: Mapping[str, Any]) -> bool:
        permissions = getattr(member, "guild_permissions", None)
        if any(getattr(permissions, name, False) for name in ("manage_guild", "manage_messages")):
            return True
        role_id = str(settings.get("djRoleId") or "").strip()
        roles = getattr(member, "roles", ()) or ()
        return bool(role_id and any(str(getattr(role, "id", role)) == role_id for role in roles))

    async def restore_last_session(
        self,
        guild: Any,
        *,
        member: Any = None,
        text_channel_id: object = None,
        automatic: bool = False,
    ) -> dict[str, Any]:
        """Restore a saved track, queue, playback position and modes into a voice session."""
        if guild is None:
            raise ValueError("Server tidak dijumpai.")
        gid = str(guild.id)
        self._ensure_audio_available(gid)
        active = await self._queue.snapshot(gid)
        if active.get("current") is not None or active.get("queue"):
            raise RuntimeError("Sesi muzik sedang aktif. Hentikan sesi semasa dahulu.")

        saved = await self._queue.last_session(gid)
        if not isinstance(saved, Mapping) or not str(saved.get("voiceChannelId") or "").strip():
            raise ValueError("Tiada sesi muzik lama untuk dipulihkan.")
        settings = self._settings_provider(gid)
        if not isinstance(settings, Mapping):
            settings = {}
        if automatic and settings.get("twentyFourSeven") is not True:
            raise PermissionError("Auto-restore memerlukan mod 24/7 aktif.")
        if not automatic:
            request_channel_id = str(settings.get("requestChannelId") or "").strip()
            current_text_channel_id = str(text_channel_id or "").strip()
            if request_channel_id and current_text_channel_id != request_channel_id:
                raise PermissionError(
                    f"Pemulihan sesi hanya dibenarkan dalam saluran <#{request_channel_id}>."
                )

        voice_id = str(saved.get("voiceChannelId") or "").strip()
        getter = getattr(guild, "get_channel", None)
        channel = getter(int(voice_id)) if callable(getter) and voice_id.isdigit() else None
        if channel is None:
            channels = getattr(guild, "channels", ()) or ()
            channel = next(
                (item for item in channels if str(getattr(item, "id", "")) == voice_id),
                None,
            )
        if channel is None:
            raise ValueError("Voice channel sesi lama sudah tidak wujud.")

        if not automatic:
            member_channel = getattr(getattr(member, "voice", None), "channel", None)
            privileged = self._privileged_member(member, settings)
            if not privileged and str(getattr(member_channel, "id", "")) != voice_id:
                raise PermissionError(
                    f"Masuk voice channel {getattr(channel, 'mention', 'sesi lama')} dahulu untuk pulihkan sesi."
                )
            if settings.get("djMode") is True and not privileged:
                raise PermissionError("DJ Mode aktif. Hanya DJ atau moderator boleh pulihkan sesi.")

        self._cancel_idle(gid)
        await self.connect(guild, channel)
        restored = await self._queue.restore_last_session(
            gid,
            text_channel_id=text_channel_id,
        )
        self._ensure_checkpoint_task()
        position = max(0.0, float(restored.get("position") or 0.0))
        started = await self.start_current(guild, seek_seconds=position)
        if not started:
            snapshot = await self._queue.snapshot(gid)
            if snapshot.get("current") is None:
                raise RuntimeError("Sesi dipulihkan tetapi audio tidak dapat dimulakan.")
        if restored.get("paused") is True:
            voice = getattr(guild, "voice_client", None)
            if self._connected(voice) and self._playing(voice):
                voice.pause()
                await self._queue.pause(gid)
        self._schedule_panel_refresh(gid)
        return await self._queue.snapshot(gid)

    async def recover_voice(self, guild: Any, *, attempts: int = 2) -> bool:
        """Reconnect an interrupted active session with bounded retries and position restore."""
        if guild is None or isinstance(attempts, bool) or not 1 <= int(attempts) <= 3:
            return False
        gid, slot = self._slot(guild.id)
        self._ensure_audio_available(gid)
        snapshot = await self._queue.snapshot(gid)
        if snapshot.get("current") is None:
            return False
        was_paused = snapshot.get("paused") is True
        voice_id = str(snapshot.get("voiceChannelId") or "").strip()
        getter = getattr(guild, "get_channel", None)
        channel = getter(int(voice_id)) if callable(getter) and voice_id.isdigit() else None
        if channel is None:
            channels = getattr(guild, "channels", ()) or ()
            channel = next(
                (item for item in channels if str(getattr(item, "id", "")) == voice_id),
                None,
            )
        if channel is None:
            self._logger.warning("[Music] Voice channel %s hilang untuk guild %s.", voice_id, gid)
            self._schedule_panel_refresh(gid)
            return False

        async with slot.lock:
            old_token = slot.generation
            slot.generation += 1
            slot.preparing = False
            source = slot.source
            slot.source = None
            slot.skip_tokens.discard(old_token)
            slot.restart_positions.pop(old_token, None)
            slot.restart_paused.discard(old_token)
            voice = getattr(guild, "voice_client", None)
            if self._connected(voice) and (self._playing(voice) or self._paused(voice)):
                voice.stop()
            self._cleanup_source(source)
        await self._queue.mark_reconnecting(gid, True)
        checkpoint = await self._queue.snapshot(gid)
        position = max(0.0, float(checkpoint.get("position") or 0.0))

        recovered = False
        for attempt in range(int(attempts)):
            try:
                await self.connect(guild, channel)
                recovered = True
                break
            except (RuntimeError, OSError, PermissionError, TimeoutError) as error:
                self._logger.warning(
                    "[Music] Reconnect guild %s gagal (%d/%d): %s",
                    gid, attempt + 1, attempts, error,
                )
                if attempt + 1 < attempts:
                    await asyncio.sleep(1.0 * (attempt + 1))
        if not recovered:
            self._schedule_panel_refresh(gid)
            return False

        started = await self.start_current(guild, seek_seconds=position)
        if not started:
            self._logger.warning("[Music] Reconnect guild %s berjaya tetapi audio tidak dapat dimulakan.", gid)
            self._schedule_panel_refresh(gid)
            return False
        if was_paused:
            voice = getattr(guild, "voice_client", None)
            if self._connected(voice) and self._playing(voice):
                voice.pause()
                await self._queue.pause(gid)
        self._schedule_panel_refresh(gid)
        return True

    def _schedule_recovery(self, guild: Any) -> None:
        if self._shutting_down:
            return
        gid = str(getattr(guild, "id", "") or "")
        if not gid:
            return
        existing = self._recovery_tasks.get(gid)
        if existing is not None and not existing.done():
            return
        task = asyncio.create_task(
            self.recover_voice(guild),
            name=f"kirin-music-recovery-{gid}",
        )
        self._recovery_tasks[gid] = task

        def finished(done: asyncio.Task[bool]) -> None:
            if self._recovery_tasks.get(gid) is done:
                self._recovery_tasks.pop(gid, None)
            self._background_tasks.discard(done)  # type: ignore[arg-type]
            self._report_background_failure(done)  # type: ignore[arg-type]

        self._background_tasks.add(task)  # type: ignore[arg-type]
        task.add_done_callback(finished)

    async def on_voice_state_update(self, member: Any, before: Any, after: Any) -> None:
        if self._shutting_down:
            return
        guild = getattr(member, "guild", None)
        bot_member = getattr(guild, "me", None)
        if guild is None or bot_member is None:
            return
        gid = str(guild.id)
        if str(getattr(member, "id", "")) != str(getattr(bot_member, "id", "")):
            snapshot = await self._queue.snapshot(gid)
            expected = str(snapshot.get("voiceChannelId") or "")
            before_channel = getattr(before, "channel", None)
            after_channel = getattr(after, "channel", None)
            if not expected or expected not in {
                str(getattr(before_channel, "id", "")),
                str(getattr(after_channel, "id", "")),
            }:
                return
            voice = getattr(guild, "voice_client", None)
            channel = getattr(voice, "channel", None)
            if str(getattr(channel, "id", "")) != expected:
                getter = getattr(guild, "get_channel", None)
                channel = getter(int(expected)) if callable(getter) and expected.isdigit() else channel
            members = getattr(channel, "members", None)
            if members is None:
                return
            humans = [
                item for item in members
                if not getattr(getattr(item, "user", item), "bot", False)
            ]
            if humans:
                self._voice_empty[gid] = False
                if snapshot.get("current") is None and not snapshot.get("queue"):
                    # Node resets the queue-idle timer when a human returns to an empty player.
                    self._schedule_idle_disconnect(guild, reason="queue")
                else:
                    self._cancel_idle(gid)
            else:
                self._voice_empty[gid] = True
                self._schedule_idle_disconnect(guild, reason="voice")
            return

        snapshot = await self._queue.snapshot(gid)
        if snapshot.get("current") is None:
            return
        expected = str(snapshot.get("voiceChannelId") or "")
        actual_channel = getattr(after, "channel", None)
        actual = str(getattr(actual_channel, "id", "")) if actual_channel is not None else ""
        if actual and actual != expected:
            await self._queue.set_voice_context(gid, actual)
            self._cancel_idle(gid)
            self._voice_empty[gid] = False
            self._schedule_panel_refresh(gid)
        elif not actual and snapshot.get("current") is not None:
            await self._queue.mark_reconnecting(gid, True)
            self._schedule_recovery(guild)
        elif actual:
            self._cancel_idle(gid)
            self._voice_empty[gid] = False
        else:
            self._cancel_idle(gid)
            await self._queue.set_voice_context(gid, None)

    async def on_gateway_resumed(self) -> None:
        for guild in tuple(self._guild_refs.values()):
            voice = getattr(guild, "voice_client", None)
            if not self._connected(voice):
                self._schedule_recovery(guild)

    async def connect(
        self, guild: Any, channel: Any, *, text_channel_id: object = None
    ) -> Any:
        """Connect to or move the guild's existing Pycord VoiceClient."""
        if guild is None or channel is None:
            raise ValueError("Guild dan voice channel diperlukan.")
        gid = str(guild.id)
        self._ensure_audio_available(gid)
        self._guild_refs[gid] = guild
        self._cancel_idle(gid)

        permissions_for = getattr(channel, "permissions_for", None)
        if callable(permissions_for):
            permissions = permissions_for(getattr(guild, "me", None))
            if permissions is not None:
                if not getattr(permissions, "connect", False):
                    raise PermissionError("Bot perlukan permission Connect dalam voice channel.")
                if not getattr(permissions, "speak", False):
                    raise PermissionError("Bot perlukan permission Speak dalam voice channel.")

        voice = getattr(guild, "voice_client", None)
        if self._connected(voice):
            current_channel = getattr(voice, "channel", None)
            if str(getattr(current_channel, "id", "")) != str(channel.id):
                await voice.move_to(channel)
        else:
            if voice is not None:
                await voice.disconnect(force=True)
            voice = await channel.connect(
                timeout=self._connect_timeout,
                reconnect=True,
            )

        if not self._connected(voice):
            raise RuntimeError("Sambungan voice Discord tidak berjaya.")
        # Pycord's VoiceChannel.connect() only accepts timeout/reconnect/cls.
        # Self-deafen is a separate Guild voice-state operation.
        await guild.change_voice_state(channel=channel, self_deaf=True)
        await self._queue.set_voice_context(
            gid, channel.id, text_channel_id=text_channel_id
        )
        return voice

    async def enqueue_tracks(self, context: Any, tracks: Sequence[object]) -> list[dict[str, Any]]:
        guild = getattr(context, "guild", None)
        member = getattr(context, "author", None) or getattr(context, "user", None)
        voice_state = getattr(member, "voice", None)
        channel = getattr(voice_state, "channel", None)
        if guild is None or channel is None:
            raise ValueError("Masuk voice channel dahulu.")

        self._ensure_audio_available(guild.id)
        self._cancel_idle(guild.id)
        await self.connect(
            guild, channel,
            text_channel_id=getattr(getattr(context, "channel", None), "id", None),
        )
        queued = await self._queue.enqueue_tracks(
            guild.id,
            getattr(member, "id", None),
            tracks,
            voice_channel_id=channel.id,
            text_channel_id=getattr(getattr(context, "channel", None), "id", None),
        )
        started = await self.start_current(guild)
        if not started:
            await self._schedule_idle_if_empty(guild)
        self._schedule_panel_refresh(guild.id)
        return queued

    async def resolve_request(self, query: str, requester_id: object) -> dict[str, Any]:
        """Resolve a playlist, direct URL or ranked search without joining voice."""
        from core.youtube_playlist import is_playlist_url

        text = str(query or "").strip()
        if not text:
            raise ValueError("Masukkan pautan atau nama lagu.")
        if is_playlist_url(text):
            playlist = await self._ytdlp.fetch_playlist(text, requester_id)
            tracks = playlist.get("tracks") if isinstance(playlist, Mapping) else None
            if not isinstance(tracks, list) or not tracks:
                raise ValueError("Playlist ini tiada lagu yang boleh dimainkan.")
            metadata = {
                "title": str(playlist.get("title") or "YouTube Music Playlist")[:256],
                "url": str(playlist.get("url") or text)[:2048],
                "thumbnail": playlist.get("thumbnail"),
            }
            return {"kind": "playlist", "tracks": tracks, "playlist": metadata}
        if text.lower().startswith(("http://", "https://")):
            track = await self._ytdlp.fetch_track(text, requester_id)
            return {"kind": "single", "tracks": [track]}
        tracks = await self._ytdlp.search_candidates(text, requester_id, 5)
        if not tracks:
            raise ValueError("Lagu music-only tidak dijumpai.")
        return {"kind": "search", "tracks": tracks}

    async def request(self, context: Any, query: str) -> dict[str, Any]:
        member = getattr(context, "author", None) or getattr(context, "user", None)
        resolved = await self.resolve_request(query, getattr(member, "id", None))
        tracks = resolved["tracks"]
        if resolved["kind"] == "search" and len(tracks) > 1:
            return {"kind": "select", "tracks": tracks}
        queued = await self.enqueue_tracks(context, tracks)
        playlist = resolved.get("playlist")
        if resolved["kind"] == "playlist":
            playlist = dict(playlist) if isinstance(playlist, Mapping) else {}
            playlist["count"] = len(queued)
        return {
            "kind": "played",
            "track": queued[0],
            "playlist": playlist if resolved["kind"] == "playlist" else None,
        }

    async def start_current(
        self,
        guild: Any,
        *,
        seek_seconds: float | None = None,
    ) -> bool:
        """Prepare a source outside the lock, then commit only if its token is current."""
        gid, slot = self._slot(guild.id)
        self._guild_refs[gid] = guild
        self._ensure_checkpoint_task()

        for _attempt in range(101):
            async with slot.lock:
                snapshot = await self._queue.snapshot(gid)
                track = snapshot["current"]
                voice = getattr(guild, "voice_client", None)
                if track is None:
                    return False
                self._ensure_audio_available(gid)
                if not self._connected(voice):
                    return False
                if slot.preparing or slot.source is not None or self._playing(voice) or self._paused(voice):
                    return False
                slot.generation += 1
                token = slot.generation
                slot.preparing = True
                raw_position = snapshot["position"] if seek_seconds is None else seek_seconds
                position = _resume_position(track, raw_position)

            source = None
            try:
                await self._queue.mark_buffering(gid, position_seconds=position)
                media_url = await self._ytdlp.fetch_audio_url(track["url"])
                settings = self._settings_provider(gid)
                if not isinstance(settings, Mapping):
                    settings = {}
                source = self._source_factory(
                    media_url,
                    ffmpeg_path=self._ffmpeg_path,
                    volume=snapshot["volume"],
                    filter_name=settings.get("filter", "off"),
                    equalizer=settings.get("equalizer"),
                    karaoke_mode=settings.get("karaokeMode", False),
                    seek_seconds=position,
                )
            except Exception as error:
                self._logger.warning(
                    "[Music] Gagal menyediakan audio guild %s (%s): %s",
                    gid, track.get("title", "Unknown"), error,
                )
                async with slot.lock:
                    if token != slot.generation:
                        return False
                    slot.preparing = False
                next_track = await self._queue.finish_current(gid, skipped=True)
                if next_track is None:
                    return False
                seek_seconds = None
                continue

            play_error: Exception | None = None
            async with slot.lock:
                if token != slot.generation or not slot.preparing:
                    self._cleanup_source(source)
                    return False
                voice = getattr(guild, "voice_client", None)
                if not self._connected(voice):
                    slot.preparing = False
                    self._cleanup_source(source)
                    await self._queue.mark_reconnecting(gid, True)
                    return False

                loop = asyncio.get_running_loop()

                def after(error: Exception | None) -> None:
                    try:
                        loop.call_soon_threadsafe(self._dispatch_after, gid, token, error)
                    except RuntimeError:
                        self._cleanup_source(source)

                slot.source = source
                slot.preparing = False
                try:
                    voice.play(source, after=after, signal_type="music")
                    await self._queue.mark_playing(gid)
                    self._schedule_panel_refresh(gid)
                    return True
                except Exception as error:
                    play_error = error
                    slot.generation += 1
                    slot.source = None
                    self._cleanup_source(source)
                    if self._playing(voice) or self._paused(voice):
                        voice.stop()
            if play_error is not None:
                self._logger.warning("[Music] VoiceClient.play gagal untuk guild %s: %s", gid, play_error)
                await self._queue.finish_current(gid, skipped=True)
                seek_seconds = None

        self._logger.error("[Music] Hentikan auto-advance selepas had 100 percubaan guild %s.", gid)
        return False

    async def _pause_restarted_playback(self, guild: Any, guild_id: str) -> None:
        """Restore a paused state after FFmpeg had to be rebuilt for a setting change."""
        voice = getattr(guild, "voice_client", None)
        if not self._connected(voice) or not self._playing(voice):
            return
        voice.pause()
        await self._queue.pause(guild_id)
        self._schedule_panel_refresh(guild_id)

    @staticmethod
    def _cleanup_source(source: Any) -> None:
        cleanup = getattr(source, "cleanup", None)
        if callable(cleanup):
            try:
                cleanup()
            except Exception:
                logging.getLogger(__name__).debug("AudioSource cleanup failed.", exc_info=True)

    def _dispatch_after(self, guild_id: str, token: int, error: Exception | None) -> None:
        task = asyncio.create_task(
            self._handle_after(guild_id, token, error),
            name=f"kirin-music-after-{guild_id}-{token}",
        )
        self._background_tasks.add(task)
        task.add_done_callback(self._background_tasks.discard)
        task.add_done_callback(self._report_background_failure)

    def _report_background_failure(self, task: asyncio.Task[None]) -> None:
        if task.cancelled():
            return
        error = task.exception()
        if error is not None:
            self._logger.error(
                "[Music] Playback callback task failed.",
                exc_info=(type(error), error, error.__traceback__),
            )

    async def _try_autoplay(self, guild: Any, ended: Mapping[str, Any]) -> bool:
        """Find one fresh audio-only result without overriding a new manual queue."""
        guild_id = str(guild.id)
        snapshot = await self._queue.snapshot(guild_id)
        if (
            snapshot.get("autoplay") is not True
            or snapshot.get("current") is not None
            or snapshot.get("queue")
        ):
            return False

        title = " ".join(str(ended.get("title") or "").split())
        author = " ".join(str(ended.get("author") or "").split())
        if not title:
            return False
        query = f"{title} {author} audio".strip()[:512]
        requester_id = ended.get("requester")

        try:
            candidates = await self._ytdlp.search_candidates(query, requester_id, 5)
        except Exception as error:
            self._logger.info("[Music] Autoplay search failed for guild %s: %s", guild_id, error)
            return False

        if not isinstance(candidates, Sequence) or isinstance(candidates, (str, bytes)):
            return False

        def signature(item: object) -> tuple[str, str]:
            if not isinstance(item, Mapping):
                return ("", "")
            item_title = " ".join(str(item.get("title") or "").casefold().split())
            item_author = " ".join(str(item.get("author") or "").casefold().split())
            return item_title, item_author

        recent = [ended, *(snapshot.get("history") or [])[-10:]]
        recent_urls = {
            str(item.get("url") or "").strip()
            for item in recent
            if isinstance(item, Mapping) and item.get("url")
        }
        recent_signatures = {
            value for item in recent
            if (value := signature(item)) != ("", "")
        }

        for candidate in candidates[:5]:
            if not isinstance(candidate, Mapping):
                continue
            url = str(candidate.get("url") or "").strip()
            candidate_signature = signature(candidate)
            if not url or url in recent_urls:
                continue
            if candidate_signature != ("", "") and candidate_signature in recent_signatures:
                continue

            queued = await self._queue.enqueue_autoplay_track(
                guild_id,
                candidate,
                requester_id=requester_id,
            )
            if queued is None:
                # A manual request may have arrived while yt-dlp was searching.
                return False
            self._logger.info(
                "[Music] Autoplay queued '%s' for guild %s.",
                queued.get("title", "Unknown"),
                guild_id,
            )
            return True

        self._logger.debug("[Music] Autoplay found no fresh candidate for guild %s.", guild_id)
        return False

    async def _handle_after(self, guild_id: str, token: int, error: Exception | None) -> None:
        slot = self._slots.get(guild_id)
        guild = self._guild_refs.get(guild_id)
        if slot is None or guild is None:
            return

        async with slot.lock:
            if token != slot.generation:
                return
            slot.source = None
            restart_position = slot.restart_positions.pop(token, None)
            restart_paused = token in slot.restart_paused
            slot.restart_paused.discard(token)
            skipped = token in slot.skip_tokens
            slot.skip_tokens.discard(token)
            slot.preparing = False

        if restart_position is not None and not skipped:
            restarted = await self.start_current(guild, seek_seconds=restart_position)
            if restarted and restart_paused:
                await self._pause_restarted_playback(guild, guild_id)
            return

        if error is not None:
            self._logger.warning("[Music] Audio playback ended with error in guild %s: %s", guild_id, error)
        snapshot = await self._queue.snapshot(guild_id)
        current = snapshot["current"]
        elapsed = snapshot["position"]
        duration = float(current.get("duration") or 0) if current else 0.0
        if duration > 0:
            elapsed = min(duration, elapsed)
        next_track = await self._queue.finish_current(
            guild_id,
            elapsed_seconds=elapsed,
            skipped=skipped or error is not None,
        )
        if next_track is None and current is not None and error is None:
            await self._try_autoplay(guild, current)
        started = await self.start_current(guild)
        if not started:
            await self._schedule_idle_if_empty(guild)
        self._schedule_panel_refresh(guild_id)

    async def pause(self, guild: Any) -> bool:
        gid = str(guild.id)
        self._ensure_audio_available(gid)
        voice = getattr(guild, "voice_client", None)
        if not self._connected(voice) or not self._playing(voice):
            return False
        voice.pause()
        try:
            changed = await self._queue.pause(gid)
            self._schedule_panel_refresh(gid)
            return changed
        except Exception:
            voice.resume()
            raise

    async def resume(self, guild: Any) -> bool:
        gid = str(guild.id)
        self._ensure_audio_available(gid)
        voice = getattr(guild, "voice_client", None)
        if not self._connected(voice) or not self._paused(voice):
            return False
        voice.resume()
        try:
            changed = await self._queue.resume(gid)
            self._schedule_panel_refresh(gid)
            return changed
        except Exception:
            voice.pause()
            raise

    async def skip(self, guild: Any) -> bool:
        self._ensure_audio_available(guild.id)
        gid, slot = self._slot(guild.id)
        self._votes.pop(gid, None)
        self._vote_track_ids.pop(gid, None)
        self._cancel_idle(gid)
        voice = getattr(guild, "voice_client", None)
        async with slot.lock:
            snapshot = await self._queue.snapshot(gid)
            if snapshot["current"] is None:
                return False
            token = slot.generation
            if slot.preparing:
                slot.generation += 1
                slot.preparing = False
                slot.restart_positions.pop(token, None)
                slot.restart_paused.discard(token)
                restart_now = True
            elif slot.source is not None and self._connected(voice):
                slot.skip_tokens.add(token)
                voice.stop()
                return True
            else:
                slot.generation += 1
                restart_now = True

        if restart_now:
            next_track = await self._queue.finish_current(gid, skipped=True)
            if next_track is not None:
                await self.start_current(guild)
            else:
                await self._schedule_idle_if_empty(guild)
            return True
        return False

    async def cancel_request(self, guild: Any, request_id: object) -> dict[str, Any] | None:
        """Cancel a specific current or queued request without recording it as played."""
        if guild is None:
            raise ValueError("Server Discord diperlukan.")
        self._ensure_audio_available(guild.id)
        wanted = str(request_id or "").strip()
        if not wanted:
            raise ValueError("ID request tidak sah.")
        gid, slot = self._slot(guild.id)
        self._votes.pop(gid, None)
        self._vote_track_ids.pop(gid, None)
        self._cancel_idle(gid)
        voice = getattr(guild, "voice_client", None)
        restart_now = False

        async with slot.lock:
            snapshot = await self._queue.snapshot(gid)
            current = snapshot.get("current")
            if isinstance(current, Mapping) and str(current.get("requestId") or "") == wanted:
                token = slot.generation
                if slot.preparing:
                    slot.generation += 1
                    slot.preparing = False
                    slot.restart_positions.pop(token, None)
                    slot.restart_paused.discard(token)
                    restart_now = True
                elif slot.source is not None and self._connected(voice):
                    slot.skip_tokens.add(token)
                    voice.stop()
                    return {"current": True, "track": dict(current)}
                else:
                    slot.generation += 1
                    restart_now = True
                cancelled = dict(current)
            else:
                removed = await self._queue.remove_queued(gid, wanted)
                if removed is None:
                    return None
                self._schedule_panel_refresh(gid)
                return {"current": False, "track": removed}

        if restart_now:
            next_track = await self._queue.finish_current(gid, skipped=True)
            if next_track is not None:
                await self.start_current(guild)
            else:
                await self._schedule_idle_if_empty(guild)
            self._schedule_panel_refresh(gid)
            return {"current": True, "track": cancelled}
        return None

    async def previous(self, guild: Any) -> bool:
        """Replay the latest completed track and retain the active track as next."""
        self._ensure_audio_available(guild.id)
        gid, slot = self._slot(guild.id)
        voice = getattr(guild, "voice_client", None)
        async with slot.lock:
            snapshot = await self._queue.snapshot(gid)
            if not snapshot.get("current") or not snapshot.get("history"):
                return False
            previous = await self._queue.rewind_history(gid)
            if previous is None:
                return False
            token = slot.generation
            if slot.preparing:
                slot.generation += 1
                slot.preparing = False
                slot.restart_positions.pop(token, None)
                restart_now = True
            elif slot.source is not None and self._connected(voice) and (
                self._playing(voice) or self._paused(voice)
            ):
                slot.restart_positions[token] = 0.0
                voice.stop()
                self._schedule_panel_refresh(gid)
                return True
            else:
                slot.generation += 1
                restart_now = True

        if restart_now:
            await self.start_current(guild, seek_seconds=0.0)
        self._schedule_panel_refresh(gid)
        return True

    async def set_volume(self, guild: Any, value: object) -> int:
        self._ensure_audio_available(guild.id)
        gid, slot = self._slot(guild.id)
        before = await self._queue.snapshot(gid)
        volume = await self._queue.set_volume(gid, value)
        if before["current"] is None:
            return volume

        voice = getattr(guild, "voice_client", None)
        async with slot.lock:
            token = slot.generation
            if slot.preparing:
                slot.generation += 1
                slot.preparing = False
                restart_now = True
            elif slot.source is not None and self._connected(voice) and (
                self._playing(voice) or self._paused(voice)
            ):
                slot.restart_positions[token] = before["position"]
                if before.get("paused") is True:
                    slot.restart_paused.add(token)
                else:
                    slot.restart_paused.discard(token)
                await self._queue.mark_buffering(gid)
                voice.stop()
                return volume
            else:
                restart_now = True

        if restart_now:
            restarted = await self.start_current(guild, seek_seconds=before["position"])
            if restarted and before.get("paused") is True:
                await self._pause_restarted_playback(guild, gid)
        self._schedule_panel_refresh(gid)
        return volume

    async def stop(self, guild: Any, *, disconnect: bool = False) -> bool:
        self._ensure_audio_available(guild.id)
        gid, slot = self._slot(guild.id)
        self._cancel_idle(gid)
        self._votes.pop(gid, None)
        self._vote_track_ids.pop(gid, None)
        voice = getattr(guild, "voice_client", None)
        preserve_session: dict[str, Any] | None = None
        async with slot.lock:
            snapshot = await self._queue.snapshot(gid)
            if snapshot["current"] is None and not snapshot["queue"]:
                has_audio = slot.source is not None or slot.preparing
                if not has_audio and not disconnect and not self._connected(voice):
                    return False
            preserve_session = await self._queue.session_snapshot(gid)
            slot.generation += 1
            slot.preparing = False
            slot.source = None
            slot.skip_tokens.clear()
            slot.restart_positions.clear()
            slot.restart_paused.clear()
            if self._connected(voice) and (self._playing(voice) or self._paused(voice)):
                voice.stop()

        await self._queue.clear_queue(gid)
        snapshot = await self._queue.snapshot(gid)
        if snapshot["current"] is not None:
            await self._queue.finish_current(gid, skipped=True)
        await self._queue.reset_after_stop(
            gid,
            preserve_session=preserve_session,
        )
        if disconnect:
            if self._connected(voice):
                await voice.disconnect(force=True)
            await self._queue.set_voice_context(gid, None)
        self._schedule_panel_refresh(gid)
        return True

    async def shutdown(self) -> None:
        """Checkpoint active sessions, then disconnect without deleting their queue."""
        self._shutting_down = True
        for task in tuple(self._recovery_tasks.values()):
            task.cancel()
        if self._recovery_tasks:
            await asyncio.gather(*self._recovery_tasks.values(), return_exceptions=True)
        self._recovery_tasks.clear()
        if self._checkpoint_task is not None:
            self._checkpoint_task.cancel()
            await asyncio.gather(self._checkpoint_task, return_exceptions=True)
            self._checkpoint_task = None

        for task in tuple(self._idle_tasks.values()):
            task.cancel()
        if self._idle_tasks:
            await asyncio.gather(*self._idle_tasks.values(), return_exceptions=True)
        self._idle_tasks.clear()
        self._idle_reasons.clear()
        for guild_id, guild in tuple(self._guild_refs.items()):
            slot = self._slots.get(guild_id)
            if slot is None:
                continue
            try:
                snapshot = await self._queue.snapshot(guild_id)
                if snapshot.get("current") is not None:
                    # Persist the current offset before VoiceClient.stop() invokes its callback.
                    await self._queue.mark_reconnecting(guild_id, True)
                async with slot.lock:
                    old_token = slot.generation
                    slot.generation += 1
                    slot.preparing = False
                    source = slot.source
                    slot.source = None
                    slot.skip_tokens.discard(old_token)
                    slot.restart_positions.pop(old_token, None)
                    voice = getattr(guild, "voice_client", None)
                    if self._connected(voice):
                        if self._playing(voice) or self._paused(voice):
                            voice.stop()
                        await voice.disconnect(force=True)
                    self._cleanup_source(source)
            except Exception:
                self._logger.exception("[Music] Shutdown checkpoint gagal untuk guild %s.", guild_id)

        pending = tuple(self._background_tasks)
        if pending:
            await asyncio.gather(*pending, return_exceptions=True)
