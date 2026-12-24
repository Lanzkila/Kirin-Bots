"""Typed, secret-safe application settings for the Python runtime."""
from __future__ import annotations

import os
import re
import shutil
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path, PureWindowsPath

_ENV_KEY = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_LOG_LEVELS = frozenset({"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"})
_MEDIA_TOOL_LAYOUTS = {
    "ffmpeg": ("ffmpeg.exe", "bin/ffmpeg.exe", "ffmpeg/bin/ffmpeg.exe"),
    "yt-dlp": ("yt-dlp.exe", "bin/yt-dlp.exe", "yt-dlp/yt-dlp.exe"),
}


class ConfigurationError(ValueError):
    """Raised when application configuration is invalid."""


def resolve_media_executable(
    name: str,
    override: object = None,
    *,
    windows: bool | None = None,
) -> str:
    """Resolve media tools, preferring D:\\MPCHC on Windows, then PATH.

    Explicit FFMPEG_PATH / YTDLP_PATH values always take precedence. The
    MPCHC lookup supports a flat folder and common bin subfolders.
    """
    configured = str(override or "").strip()
    if configured:
        return configured

    is_windows = os.name == "nt" if windows is None else windows
    if is_windows and name in _MEDIA_TOOL_LAYOUTS:
        root = PureWindowsPath("D:/MPCHC")
        for relative in _MEDIA_TOOL_LAYOUTS[name]:
            candidate = root.joinpath(*relative.split("/"))
            candidate_path = Path(str(candidate))
            if candidate_path.is_file():
                return str(candidate)

    return shutil.which(name) or name


def _parse_env_file(path: Path) -> dict[str, str]:
    """Parse a restricted dotenv subset; never evaluate shell expressions."""
    try:
        lines = path.read_text(encoding="utf-8-sig").splitlines()
    except FileNotFoundError:
        return {}
    except OSError as error:
        raise ConfigurationError(f"Tidak dapat membaca fail environment: {path}") from error

    values: dict[str, str] = {}
    for line_number, raw_line in enumerate(lines, 1):
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[7:].lstrip()
        key, separator, raw_value = line.partition("=")
        key = key.strip()
        if not separator or not _ENV_KEY.fullmatch(key):
            raise ConfigurationError(f"Sintaks .env tidak sah pada baris {line_number}.")

        value = raw_value.strip()
        if value.startswith(("'", '"')):
            quote = value[0]
            closing = -1
            for index in range(1, len(value)):
                if value[index] != quote:
                    continue
                backslashes = 0
                cursor = index - 1
                while cursor >= 0 and value[cursor] == "\\":
                    backslashes += 1
                    cursor -= 1
                if quote == "'" or backslashes % 2 == 0:
                    closing = index
                    break
            if closing < 0:
                raise ConfigurationError(f"Petikan .env tidak ditutup pada baris {line_number}.")
            trailing = value[closing + 1 :].strip()
            if trailing and not trailing.startswith("#"):
                raise ConfigurationError(f"Teks selepas nilai .env tidak sah pada baris {line_number}.")
            value = value[1:closing]
            if quote == '"':
                value = value.replace("\\n", "\n").replace("\\r", "\r").replace('\\"', '"').replace("\\\\", "\\")
        else:
            comment = re.search(r"\s+#", value)
            if comment:
                value = value[: comment.start()]
            value = value.strip()
        if "\x00" in value:
            raise ConfigurationError(f"Nilai .env mengandungi aksara NUL pada baris {line_number}.")
        values[key] = value
    return values


@dataclass(frozen=True, slots=True)
class Settings:
    """Immutable application settings; the token is excluded from repr."""
    discord_token: str = field(repr=False)
    data_dir: Path
    ffmpeg_path: str = "ffmpeg"
    yt_dlp_path: str = "yt-dlp"
    log_level: str = "INFO"
    bot_owner_id: str = ""
    gemini_api_key: str = field(default="", repr=False)
    bot_timezone: str = "Asia/Kuala_Lumpur"
    twitch_client_id: str = field(default="", repr=False)
    twitch_client_secret: str = field(default="", repr=False)
    telegram_bot_token: str = field(default="", repr=False)
    youtube_max_upload_bytes: int = 19_000_000
    youtube_max_source_bytes: int = 256 * 1024 * 1024

    @classmethod
    def from_environment(
        cls,
        environ: Mapping[str, str] | None = None,
        *,
        env_file: Path | str | None = None,
        require_token: bool = True,
        windows: bool | None = None,
    ) -> "Settings":
        project_root = Path(__file__).resolve().parents[1]
        dotenv_path = Path(env_file).expanduser() if env_file is not None else project_root / ".env"
        values = _parse_env_file(dotenv_path)
        values.update(dict(os.environ if environ is None else environ))

        token = str(values.get("DISCORD_TOKEN", "")).strip()
        if require_token and not token:
            raise ConfigurationError("DISCORD_TOKEN belum ditetapkan dalam environment atau fail .env.")

        raw_data_dir = str(values.get("KIRIN_DATA_DIR", "")).strip()
        data_dir = Path(raw_data_dir).expanduser() if raw_data_dir else project_root / "data"
        data_dir = data_dir.resolve()
        if data_dir.exists() and not data_dir.is_dir():
            raise ConfigurationError("KIRIN_DATA_DIR mesti menunjuk kepada folder.")

        ffmpeg_path = resolve_media_executable("ffmpeg", values.get("FFMPEG_PATH"), windows=windows)
        yt_dlp_path = resolve_media_executable("yt-dlp", values.get("YTDLP_PATH"), windows=windows)
        log_level = str(values.get("LOG_LEVEL", "INFO")).strip().upper() or "INFO"
        if log_level not in _LOG_LEVELS:
            raise ConfigurationError("LOG_LEVEL mesti DEBUG, INFO, WARNING, ERROR atau CRITICAL.")
        bot_owner_id = str(values.get("BOT_OWNER_ID", "")).strip()
        gemini_api_key = str(values.get("GEMINI_API_KEY", "")).strip()
        bot_timezone = str(values.get("BOT_TIMEZONE", "Asia/Kuala_Lumpur")).strip() or "Asia/Kuala_Lumpur"
        twitch_client_id = str(values.get("TWITCH_CLIENT_ID", "")).strip()
        twitch_client_secret = str(values.get("TWITCH_CLIENT_SECRET", "")).strip()
        telegram_bot_token = str(values.get("TELEGRAM_BOT_TOKEN", "")).strip()
        try:
            from core.youtube import parse_source_limit, parse_upload_limit
            youtube_max_upload_bytes = parse_upload_limit(values.get("KIRIN_YOUTUBE_MAX_UPLOAD_BYTES"))
            youtube_max_source_bytes = parse_source_limit(values.get("KIRIN_YOUTUBE_MAX_SOURCE_BYTES"))
        except ValueError as error:
            raise ConfigurationError(str(error)) from error
        try:
            from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
            ZoneInfo(bot_timezone)
        except (ZoneInfoNotFoundError, ValueError) as error:
            raise ConfigurationError("BOT_TIMEZONE mesti nama IANA yang sah, contohnya Asia/Kuala_Lumpur.") from error
        return cls(
            token, data_dir, ffmpeg_path, yt_dlp_path, log_level, bot_owner_id,
            gemini_api_key, bot_timezone, twitch_client_id, twitch_client_secret, telegram_bot_token,
            youtube_max_upload_bytes, youtube_max_source_bytes,
        )
