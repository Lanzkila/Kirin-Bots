"""Safe Pycord FFmpeg/Opus source construction and music filter normalization."""
from __future__ import annotations

import math
import shlex
from collections.abc import Mapping
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

MIN_VOLUME = 10
MAX_VOLUME = 150
MIN_EQUALIZER_DB = -12
MAX_EQUALIZER_DB = 12
AUDIO_FILTERS: dict[str, str | None] = {
    "off": None,
    "bass": "bass=g=8:f=110:w=0.6",
    "nightcore": "asetrate=48000*1.15,aresample=48000,atempo=0.869565",
    "vaporwave": "asetrate=48000*0.85,aresample=48000,atempo=1.17647",
    "karaoke": "pan=stereo|c0=c0-c1|c1=c1-c0",
}
_EQUALIZER_FREQUENCIES = {"bass": 100, "mid": 1000, "treble": 10000}


def _finite_number(value: object, label: str) -> float:
    if isinstance(value, bool):
        raise ValueError(f"{label} mesti berupa nombor yang sah.")
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError) as error:
        raise ValueError(f"{label} mesti berupa nombor yang sah.") from error
    if not math.isfinite(number):
        raise ValueError(f"{label} mesti berupa nombor terhingga.")
    return number


def normalize_volume(value: object) -> int:
    number = _finite_number(value, "Volume")
    return max(MIN_VOLUME, min(MAX_VOLUME, math.floor(number + 0.5)))


def normalize_equalizer(value: object) -> dict[str, int]:
    raw = value if isinstance(value, Mapping) else {}
    result: dict[str, int] = {}
    for band in _EQUALIZER_FREQUENCIES:
        number = _finite_number(raw.get(band, 0), f"Equalizer {band}")
        result[band] = max(MIN_EQUALIZER_DB, min(MAX_EQUALIZER_DB, math.floor(number + 0.5)))
    return result


def build_filter_chain(
    *, volume: object = 70, filter_name: object = "off", equalizer: object = None,
    karaoke_mode: object = False,
) -> str:
    percent = normalize_volume(volume)
    mode = str(filter_name or "off").strip().lower()
    if mode not in AUDIO_FILTERS:
        raise ValueError("Audio filter tidak disokong.")
    filters = [f"volume={percent / 100:.2f}"]
    selected = AUDIO_FILTERS[mode]
    if selected and mode != "karaoke":
        filters.append(selected)
    levels = normalize_equalizer(equalizer)
    for band, frequency in _EQUALIZER_FREQUENCIES.items():
        gain = levels[band]
        if gain:
            filters.append(f"equalizer=f={frequency}:t=o:w=2:g={gain}")
    if bool(karaoke_mode) or mode == "karaoke":
        filters.append(AUDIO_FILTERS["karaoke"] or "")
    return ",".join(item for item in filters if item)


def _validate_media_url(value: object) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError("URL media mesti berupa URL HTTP atau HTTPS.")
    url = value.strip()
    if any(ord(character) < 32 for character in url):
        raise ValueError("URL media mengandungi aksara kawalan.")
    try:
        parsed = urlsplit(url)
        if parsed.scheme.lower() not in {"http", "https"} or not parsed.hostname:
            raise ValueError
        _ = parsed.port
    except ValueError as error:
        raise ValueError("URL media mesti berupa URL HTTP atau HTTPS yang sah.") from error
    return url


def build_before_options(seek_seconds: object = 0) -> str:
    seek = _finite_number(seek_seconds, "Seek")
    if seek < 0 or seek > 7 * 24 * 60 * 60:
        raise ValueError("Seek mesti antara 0 hingga 7 hari.")
    args = [
        "-reconnect", "1", "-reconnect_streamed", "1",
        "-reconnect_delay_max", "5", "-rw_timeout", "15000000",
    ]
    if seek > 0:
        args.extend(["-ss", f"{seek:.3f}"])
    return " ".join(args)


def create_ffmpeg_opus_source(
    media_url: str,
    *,
    ffmpeg_path: str | Path = "ffmpeg",
    volume: object = 70,
    filter_name: object = "off",
    equalizer: object = None,
    karaoke_mode: object = False,
    seek_seconds: object = 0,
    discord_module: Any = None,
) -> Any:
    """Build a Pycord AudioSource; Pycord owns its FFmpeg process and cleanup."""
    url = _validate_media_url(media_url)
    executable = str(ffmpeg_path).strip()
    if not executable or any(ord(character) < 32 for character in executable):
        raise ValueError("FFmpeg path tidak sah.")
    if discord_module is None:
        try:
            import discord as discord_module
        except ImportError as error:
            raise RuntimeError(
                'Pycord belum dipasang. Pasang dengan python -m pip install -e ".[voice]".'
            ) from error
    source_type = getattr(discord_module, "FFmpegOpusAudio", None)
    if not callable(source_type):
        raise RuntimeError("Pycord tidak menyediakan FFmpegOpusAudio.")
    filters = build_filter_chain(
        volume=volume, filter_name=filter_name, equalizer=equalizer,
        karaoke_mode=karaoke_mode,
    )
    return source_type(
        url,
        executable=executable,
        bitrate=128,
        # Pycord 2.8.1 maps an explicit "libopus" value to stream-copy internally.
        # Leave codec unset so its default selects the libopus encoder for filtered audio.
        before_options=build_before_options(seek_seconds),
        options=f"-vn -af {shlex.quote(filters)}",
    )
