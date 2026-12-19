"""Per-guild Pycord voice controller backed by the queue and yt-dlp services."""
from __future__ import annotations

import asyncio
import logging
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

    async def connect(self, guild: Any, channel: Any) -> Any:
        """Connect to or move the guild's existing Pycord VoiceClient."""
        if guild is None or channel is None:
            raise ValueError("Guild dan voice channel diperlukan.")
        gid = str(guild.id)
        self._guild_refs[gid] = guild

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
        return voice

    async def enqueue_tracks(self, context: Any, tracks: Sequence[object]) -> list[dict[str, Any]]:
        guild = getattr(context, "guild", None)
        member = getattr(context, "author", None) or getattr(context, "user", None)
        voice_state = getattr(member, "voice", None)
        channel = getattr(voice_state, "channel", None)
        if guild is None or channel is None:
            raise ValueError("Masuk voice channel dahulu.")

        await self.connect(guild, channel)
        queued = await self._queue.enqueue_tracks(
            guild.id,
            getattr(member, "id", None),
            tracks,
            voice_channel_id=channel.id,
            text_channel_id=getattr(getattr(context, "channel", None), "id", None),
        )
        await self.start_current(guild)
        return queued

    async def resolve_request(self, query: str, requester_id: object) -> dict[str, Any]:
        """Resolve a playlist, direct URL or ranked search without joining voice."""
        from core.youtube_playlist import is_playlist_url

        text = str(query or "").strip()
        if not text:
            raise ValueError("Masukkan pautan atau nama lagu.")
        if is_playlist_url(text):
            tracks = await self._ytdlp.fetch_playlist_tracks(text, requester_id)
            if not tracks:
                raise ValueError("Playlist ini tiada lagu yang boleh dimainkan.")
            return {"kind": "playlist", "tracks": tracks}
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
        return {
            "kind": "played",
            "track": queued[0],
            "playlist": {"count": len(queued)} if resolved["kind"] == "playlist" else None,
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

        for _attempt in range(101):
            async with slot.lock:
                snapshot = await self._queue.snapshot(gid)
                track = snapshot["current"]
                voice = getattr(guild, "voice_client", None)
                if track is None:
                    return False
                if not self._connected(voice):
                    return False
                if slot.preparing or slot.source is not None or self._playing(voice) or self._paused(voice):
                    return False
                slot.generation += 1
                token = slot.generation
                slot.preparing = True
                position = snapshot["position"] if seek_seconds is None else max(0.0, float(seek_seconds))

            source = None
            try:
                await self._queue.mark_buffering(gid)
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
            skipped = token in slot.skip_tokens
            slot.skip_tokens.discard(token)
            slot.preparing = False

        if restart_position is not None:
            await self.start_current(guild, seek_seconds=restart_position)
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
        await self.start_current(guild)

    async def pause(self, guild: Any) -> bool:
        gid = str(guild.id)
        voice = getattr(guild, "voice_client", None)
        if not self._connected(voice) or not self._playing(voice):
            return False
        voice.pause()
        try:
            return await self._queue.pause(gid)
        except Exception:
            voice.resume()
            raise

    async def resume(self, guild: Any) -> bool:
        gid = str(guild.id)
        voice = getattr(guild, "voice_client", None)
        if not self._connected(voice) or not self._paused(voice):
            return False
        voice.resume()
        try:
            return await self._queue.resume(gid)
        except Exception:
            voice.pause()
            raise

    async def skip(self, guild: Any) -> bool:
        gid, slot = self._slot(guild.id)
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
            return True
        return False

    async def set_volume(self, guild: Any, value: object) -> int:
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
                await self._queue.mark_buffering(gid)
                voice.stop()
                return volume
            else:
                restart_now = True

        if restart_now:
            await self.start_current(guild, seek_seconds=before["position"])
        return volume

    async def stop(self, guild: Any, *, disconnect: bool = False) -> bool:
        gid, slot = self._slot(guild.id)
        voice = getattr(guild, "voice_client", None)
        async with slot.lock:
            snapshot = await self._queue.snapshot(gid)
            if snapshot["current"] is None and not snapshot["queue"]:
                has_audio = slot.source is not None or slot.preparing
                if not has_audio and not disconnect:
                    return False
            slot.generation += 1
            slot.preparing = False
            slot.source = None
            slot.skip_tokens.clear()
            slot.restart_positions.clear()
            if self._connected(voice) and (self._playing(voice) or self._paused(voice)):
                voice.stop()

        await self._queue.clear_queue(gid)
        snapshot = await self._queue.snapshot(gid)
        if snapshot["current"] is not None:
            await self._queue.finish_current(gid, skipped=True)
        if disconnect and self._connected(voice):
            await voice.disconnect(force=True)
        return True

    async def shutdown(self) -> None:
        for guild_id, guild in tuple(self._guild_refs.items()):
            try:
                await self.stop(guild, disconnect=True)
            except Exception:
                self._logger.exception("[Music] Shutdown cleanup failed for guild %s.", guild_id)
        pending = tuple(self._background_tasks)
        if pending:
            await asyncio.gather(*pending, return_exceptions=True)
