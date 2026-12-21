from __future__ import annotations

import asyncio
import io
import math
import os
import tempfile
import threading
import wave
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import discord
import imageio_ffmpeg

from runtime.music_player import DiscordMusicPlayer
from runtime.music_queue import MusicQueueManager
from storage.music_store import MusicStore


class _LocalAudioResolver:
    """Resolve the smoke track to a local WAV stream; no external media site is used."""

    def __init__(self, media_url: str) -> None:
        self._media_url = media_url

    async def fetch_audio_url(self, _track_url: str) -> str:
        return self._media_url


def _make_test_wav(duration_seconds: int = 5) -> bytes:
    sample_rate = 48_000
    frame_count = sample_rate * duration_seconds
    output = io.BytesIO()
    with wave.open(output, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(sample_rate)
        frames = bytearray()
        for index in range(frame_count):
            sample = int(6_000 * math.sin(2 * math.pi * 440 * index / sample_rate))
            frames.extend(sample.to_bytes(2, byteorder="little", signed=True))
        wav.writeframes(frames)
    return output.getvalue()


class _TestAudioHandler(BaseHTTPRequestHandler):
    payload = b""

    def do_GET(self) -> None:
        if self.path != "/music-smoke.wav":
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header("Content-Type", "audio/wav")
        self.send_header("Content-Length", str(len(self.payload)))
        self.send_header("Connection", "close")
        self.end_headers()
        try:
            self.wfile.write(self.payload)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def log_message(self, _format: str, *_args: object) -> None:
        return


def _required_id(name: str) -> int:
    raw = os.environ.get(name, "").strip()
    if not raw.isdecimal():
        raise ValueError(f"{name} mesti ditetapkan sebagai Discord ID angka.")
    value = int(raw)
    if value <= 0:
        raise ValueError(f"{name} mesti lebih besar daripada sifar.")
    return value


async def _wait_until_ready(bot: discord.Bot, start_task: asyncio.Task[Any]) -> None:
    ready_task = asyncio.create_task(bot.wait_until_ready())
    done, _pending = await asyncio.wait(
        {ready_task, start_task},
        timeout=60.0,
        return_when=asyncio.FIRST_COMPLETED,
    )
    if ready_task in done:
        ready_task.result()
        return
    if start_task in done:
        if start_task.cancelled():
            raise RuntimeError("Discord Gateway task dibatalkan sebelum ready.")
        error = start_task.exception()
        if error is not None:
            raise RuntimeError("Discord Gateway gagal dimulakan.") from error
        raise RuntimeError("Bot berhenti sebelum Gateway menjadi ready.")
    ready_task.cancel()
    await asyncio.gather(ready_task, return_exceptions=True)
    raise TimeoutError("Discord Gateway tidak ready dalam 60 saat.")


async def run_smoke_test() -> None:
    token = os.environ.get("KIRIN_MUSIC_LIVE_TEST_TOKEN", "").strip()
    if not token:
        raise ValueError("GitHub Secret KIRIN_MUSIC_LIVE_TEST_TOKEN belum ditetapkan.")

    guild_id = _required_id("KIRIN_MUSIC_TEST_GUILD_ID")
    voice_channel_id = _required_id("KIRIN_MUSIC_TEST_VOICE_CHANNEL_ID")

    intents = discord.Intents.none()
    intents.guilds = True
    intents.voice_states = True
    bot = discord.Bot(intents=intents)
    start_task: asyncio.Task[Any] | None = None
    player: DiscordMusicPlayer | None = None
    temporary: tempfile.TemporaryDirectory[str] | None = None
    server: ThreadingHTTPServer | None = None
    server_thread: threading.Thread | None = None

    try:
        start_task = asyncio.create_task(bot.start(token, reconnect=True))
        await _wait_until_ready(bot, start_task)

        guild = bot.get_guild(guild_id)
        if guild is None:
            raise RuntimeError(
                "Guild tidak ditemui dalam cache bot. Pastikan bot berada dalam guild itu "
                "dan GUILD_ID input betul."
            )
        channel = guild.get_channel(voice_channel_id)
        if not isinstance(channel, discord.VoiceChannel):
            raise TypeError("VOICE_CHANNEL_ID mesti menunjuk kepada Voice Channel biasa.")

        permissions = channel.permissions_for(guild.me)
        missing = [
            name for name in ("view_channel", "connect", "speak")
            if not getattr(permissions, name, False)
        ]
        if missing:
            raise PermissionError(
                "Bot tiada permission dalam Voice Channel: " + ", ".join(missing)
            )

        _TestAudioHandler.payload = _make_test_wav()
        server = ThreadingHTTPServer(("127.0.0.1", 0), _TestAudioHandler)
        server.daemon_threads = True
        server_thread = threading.Thread(
            target=server.serve_forever,
            name="kirin-live-music-audio",
            daemon=True,
        )
        server_thread.start()
        host, port = server.server_address[:2]
        local_media_url = f"http://{host}:{port}/music-smoke.wav"

        temporary = tempfile.TemporaryDirectory(prefix="kirin-music-live-")
        store = MusicStore(Path(temporary.name) / "music.json")
        queue = MusicQueueManager(store)
        resolver = _LocalAudioResolver(local_media_url)
        player = DiscordMusicPlayer(
            queue,
            resolver,  # type: ignore[arg-type]
            ffmpeg_path=imageio_ffmpeg.get_ffmpeg_exe(),
            settings_provider=lambda _guild_id: {
                "twentyFourSeven": True,
                "idleMinutes": 5,
                "filter": "bass",
                "equalizer": {"bass": 2, "mid": 0, "treble": 1},
                "karaokeMode": False,
            },
        )

        requester = SimpleNamespace(
            id=900000000000000001,
            voice=SimpleNamespace(channel=channel),
        )
        context = SimpleNamespace(
            guild=guild,
            author=requester,
            channel=SimpleNamespace(id=900000000000000002),
        )
        track = {
            "url": "https://www.youtube.com/watch?v=kirin-live-voice-smoke",
            "title": "Kirin Music Live Voice Smoke Test",
            "author": "Kirin Test",
            "duration": 5,
            "source": "YouTube",
        }

        await player.enqueue_tracks(context, [track])
        deadline = asyncio.get_running_loop().time() + 25.0
        while asyncio.get_running_loop().time() < deadline:
            snapshot = await queue.snapshot(guild_id)
            stats = store.user_stats(guild_id, requester.id)
            if (
                snapshot["current"] is None
                and snapshot["state"] == "idle"
                and stats["played"] >= 1
            ):
                break
            await asyncio.sleep(0.2)
        else:
            snapshot = await queue.snapshot(guild_id)
            raise TimeoutError(
                "Playback sebenar tidak selesai dalam 25 saat. "
                f"State={snapshot['state']!r}, current={bool(snapshot['current'])}."
            )

        voice = guild.voice_client
        if voice is None or not voice.is_connected():
            raise RuntimeError("VoiceClient terputus sebelum ujian selesai.")
        print(
            "MUSIC LIVE VOICE SMOKE PASSED: joined, Opus playback completed, "
            "played statistic recorded, and 24/7 voice connection retained."
        )
    finally:
        try:
            if player is not None:
                await player.shutdown()
        finally:
            if temporary is not None:
                temporary.cleanup()
            if server is not None:
                server.shutdown()
                server.server_close()
            if server_thread is not None:
                server_thread.join(timeout=3.0)
                if server_thread.is_alive():
                    raise RuntimeError("Local audio HTTP server gagal berhenti.")
            if not bot.is_closed():
                await bot.close()
            if start_task is not None:
                if not start_task.done():
                    start_task.cancel()
                await asyncio.gather(start_task, return_exceptions=True)


if __name__ == "__main__":
    asyncio.run(run_smoke_test())
