from __future__ import annotations

import io
import math
import threading
import unittest
import wave
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

try:
    import discord
    import imageio_ffmpeg
except ImportError:
    discord = None
    imageio_ffmpeg = None

from runtime.audio_source import create_ffmpeg_opus_source


def _tone_wav() -> bytes:
    sample_rate = 48_000
    duration_seconds = 1
    frame_count = sample_rate * duration_seconds
    output = io.BytesIO()
    with wave.open(output, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(sample_rate)
        samples = bytearray()
        for index in range(frame_count):
            value = int(8_000 * math.sin(2 * math.pi * 440 * index / sample_rate))
            samples.extend(value.to_bytes(2, byteorder="little", signed=True))
        wav.writeframes(samples)
    return output.getvalue()


class _AudioHandler(BaseHTTPRequestHandler):
    payload = b""

    def do_GET(self) -> None:
        if self.path != "/tone.wav":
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


@unittest.skipIf(
    discord is None or imageio_ffmpeg is None,
    "Requires the optional Pycord voice and imageio-ffmpeg test dependencies.",
)
class RealFFmpegOpusIntegrationTests(unittest.TestCase):
    def test_http_audio_is_encoded_to_real_opus_frames_with_music_filters(self) -> None:
        _AudioHandler.payload = _tone_wav()
        server = ThreadingHTTPServer(("127.0.0.1", 0), _AudioHandler)
        server.daemon_threads = True
        thread = threading.Thread(target=server.serve_forever, name="kirin-test-audio-http", daemon=True)
        thread.start()

        source = None
        try:
            host, port = server.server_address[:2]
            source = create_ffmpeg_opus_source(
                f"http://{host}:{port}/tone.wav",
                ffmpeg_path=imageio_ffmpeg.get_ffmpeg_exe(),
                volume=83,
                filter_name="bass",
                equalizer={"bass": 3, "mid": -2, "treble": 1},
                karaoke_mode=False,
                discord_module=discord,
            )

            self.assertTrue(source.is_opus())
            first_frame = b""
            for _ in range(10):
                first_frame = source.read()
                if first_frame:
                    break
            self.assertTrue(first_frame, "FFmpeg mesti menghasilkan sekurang-kurangnya satu frame Opus.")
            self.assertGreater(len(first_frame), 1)
        finally:
            process = getattr(source, "_process", None) if source is not None else None
            if source is not None:
                source.cleanup()
                source = None
            if process is not None:
                self.assertIsNotNone(
                    process.poll(),
                    "Proses FFmpeg mesti tamat selepas AudioSource.cleanup().",
                )
            server.shutdown()
            server.server_close()
            thread.join(timeout=2.0)
            self.assertFalse(thread.is_alive(), "Local media HTTP thread mesti berhenti.")


if __name__ == "__main__":
    unittest.main()
