"""Android yt-dlp bridge.

Kotlin calls inspect() and download(). Output is restricted to the app-private
directory supplied by the app; this module never runs a shell command.
"""

import functools
import hashlib
import importlib
import json
import os
import re
import sys
import threading
import zipfile
import zipimport
from urllib.parse import urlparse

from yt_dlp import YoutubeDL

from music_search import is_topic_upload, rank_music_entries


_ENGINE_CONDITION = threading.Condition()
_ENGINE_ACTIVE_OPERATIONS = 0
_ENGINE_UPDATING = False
_ACTIVE_WHEEL_FINDER = None
_ACTIVE_WHEEL_PATH = None
_PREVIOUS_IMPORT_STATE = None


def _engine_operation(function):
    """Prevent replacing yt-dlp modules while an extraction/download is running."""
    @functools.wraps(function)
    def wrapped(*args, **kwargs):
        global _ENGINE_ACTIVE_OPERATIONS
        with _ENGINE_CONDITION:
            while _ENGINE_UPDATING:
                _ENGINE_CONDITION.wait()
            _ENGINE_ACTIVE_OPERATIONS += 1
        try:
            return function(*args, **kwargs)
        finally:
            with _ENGINE_CONDITION:
                _ENGINE_ACTIVE_OPERATIONS -= 1
                _ENGINE_CONDITION.notify_all()
    return wrapped


class _YtDlpWheelFinder:
    """Prioritize one verified universal wheel for the yt_dlp package only."""

    def __init__(self, wheel_path):
        self._importer = zipimport.zipimporter(wheel_path)

    def find_spec(self, fullname, path=None, target=None):
        if fullname == "yt_dlp" or fullname.startswith("yt_dlp."):
            return self._importer.find_spec(fullname, target)
        return None


def _sha256_file(path):
    digest = hashlib.sha256()
    with open(path, "rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _validate_external_wheel(wheel_path, expected_version, expected_sha256):
    path = os.path.realpath(str(wheel_path))
    filename = os.path.basename(path)
    match = re.fullmatch(r"yt_dlp-(\d+(?:\.\d+){1,3})-py3-none-any\.whl", filename)
    if not match or match.group(1) != str(expected_version):
        raise ValueError("yt-dlp wheel name or version is invalid.")
    if not os.path.isfile(path):
        raise ValueError("yt-dlp wheel file is missing.")
    expected_hash = str(expected_sha256 or "").lower()
    if not re.fullmatch(r"[0-9a-f]{64}", expected_hash):
        raise ValueError("yt-dlp wheel checksum is invalid.")
    if _sha256_file(path) != expected_hash:
        raise ValueError("yt-dlp wheel SHA-256 verification failed.")

    dist_info = "yt_dlp-" + str(expected_version) + ".dist-info"
    metadata_name = dist_info + "/METADATA"
    total_uncompressed = 0
    seen_names = set()
    try:
        with zipfile.ZipFile(path, "r") as archive:
            entries = archive.infolist()
            if not entries or len(entries) > 10000:
                raise ValueError("yt-dlp wheel contains an invalid number of files.")
            for entry in entries:
                name = entry.filename
                if not name or "\\" in name or name.startswith("/"):
                    raise ValueError("yt-dlp wheel contains an unsafe path.")
                normalized = name[:-1] if name.endswith("/") else name
                parts = normalized.split("/")
                if any(part in ("", ".", "..") for part in parts):
                    raise ValueError("yt-dlp wheel contains a path traversal entry.")
                if normalized in seen_names:
                    raise ValueError("yt-dlp wheel contains duplicate paths.")
                seen_names.add(normalized)
                if not (normalized == "yt_dlp" or normalized.startswith("yt_dlp/") or
                        normalized == dist_info or normalized.startswith(dist_info + "/")):
                    raise ValueError("yt-dlp wheel contains an unexpected top-level path.")
                mode = (entry.external_attr >> 16) & 0o170000
                if mode == 0o120000:
                    raise ValueError("yt-dlp wheel contains a symbolic link.")
                if normalized.endswith((".so", ".dll", ".pyd", ".dylib", ".pth")):
                    raise ValueError("yt-dlp wheel contains a native or executable path hook.")
                total_uncompressed += entry.file_size
                if entry.file_size < 0 or total_uncompressed > 50 * 1024 * 1024:
                    raise ValueError("yt-dlp wheel exceeds the uncompressed size limit.")
            if "yt_dlp/__init__.py" not in seen_names or "yt_dlp/version.py" not in seen_names:
                raise ValueError("yt-dlp wheel is missing its Python package entry points.")
            if metadata_name not in seen_names:
                raise ValueError("yt-dlp wheel is missing package metadata.")
            corrupt_entry = archive.testzip()
            if corrupt_entry is not None:
                raise ValueError("yt-dlp wheel contains a corrupt entry.")
            metadata = archive.read(metadata_name).decode("utf-8", errors="strict")
    except (OSError, zipfile.BadZipFile, UnicodeError) as error:
        raise ValueError("Could not validate the yt-dlp wheel: " + str(error)) from error

    fields = {}
    for line in metadata.splitlines():
        if line and not line[0].isspace() and ":" in line:
            key, value = line.split(":", 1)
            fields[key.strip().lower()] = value.strip()
    if fields.get("name", "").lower().replace("_", "-") != "yt-dlp":
        raise ValueError("Wheel metadata does not identify the yt-dlp project.")
    if fields.get("version") != str(expected_version):
        raise ValueError("Wheel metadata version does not match the requested release.")
    return path


def _restore_import_state(state):
    global YoutubeDL, _ACTIVE_WHEEL_FINDER, _ACTIVE_WHEEL_PATH
    for name in list(sys.modules):
        if name == "yt_dlp" or name.startswith("yt_dlp."):
            del sys.modules[name]
    sys.modules.update(state["modules"])
    sys.path[:] = state["sys_path"]
    sys.meta_path[:] = state["meta_path"]
    YoutubeDL = state["youtube_dl"]
    _ACTIVE_WHEEL_FINDER = state["finder"]
    _ACTIVE_WHEEL_PATH = state["wheel_path"]
    importlib.invalidate_caches()


def activate_wheel(wheel_path, expected_version, expected_sha256):
    """Safely activate a verified py3-none-any wheel without running pip."""
    global YoutubeDL, _ACTIVE_WHEEL_FINDER, _ACTIVE_WHEEL_PATH, _PREVIOUS_IMPORT_STATE
    with _ENGINE_CONDITION:
        while _ENGINE_UPDATING:
            _ENGINE_CONDITION.wait()
        globals()["_ENGINE_UPDATING"] = True
        while _ENGINE_ACTIVE_OPERATIONS:
            _ENGINE_CONDITION.wait()

    state = {
        "sys_path": list(sys.path),
        "meta_path": list(sys.meta_path),
        "modules": {
            name: module for name, module in sys.modules.items()
            if name == "yt_dlp" or name.startswith("yt_dlp.")
        },
        "youtube_dl": YoutubeDL,
        "finder": _ACTIVE_WHEEL_FINDER,
        "wheel_path": _ACTIVE_WHEEL_PATH,
    }
    try:
        path = _validate_external_wheel(wheel_path, expected_version, expected_sha256)
        finder = _YtDlpWheelFinder(path)
        sys.path[:] = [item for item in sys.path if item not in (path, _ACTIVE_WHEEL_PATH)]
        sys.path.insert(0, path)
        sys.meta_path[:] = [
            item for item in sys.meta_path if not isinstance(item, _YtDlpWheelFinder)
        ]
        sys.meta_path.insert(0, finder)
        for name in list(sys.modules):
            if name == "yt_dlp" or name.startswith("yt_dlp."):
                del sys.modules[name]
        importlib.invalidate_caches()

        package = importlib.import_module("yt_dlp")
        version_module = importlib.import_module("yt_dlp.version")
        loaded_version = str(getattr(version_module, "__version__", ""))
        if loaded_version != str(expected_version):
            raise RuntimeError(
                "Activated yt-dlp version " + loaded_version +
                " does not match expected version " + str(expected_version) + "."
            )
        downloader = getattr(package, "YoutubeDL", None)
        if not callable(downloader):
            raise RuntimeError("Verified yt-dlp wheel does not expose YoutubeDL.")

        _PREVIOUS_IMPORT_STATE = state
        YoutubeDL = downloader
        _ACTIVE_WHEEL_FINDER = finder
        _ACTIVE_WHEEL_PATH = path
        return json.dumps({"version": loaded_version, "path": path})
    except Exception:
        _restore_import_state(state)
        raise
    finally:
        with _ENGINE_CONDITION:
            globals()["_ENGINE_UPDATING"] = False
            _ENGINE_CONDITION.notify_all()


def deactivate_external_wheel():
    """Restore the prior package importer; used by isolated runtime tests."""
    global _PREVIOUS_IMPORT_STATE
    with _ENGINE_CONDITION:
        while _ENGINE_UPDATING:
            _ENGINE_CONDITION.wait()
        globals()["_ENGINE_UPDATING"] = True
        while _ENGINE_ACTIVE_OPERATIONS:
            _ENGINE_CONDITION.wait()
    try:
        if _PREVIOUS_IMPORT_STATE is not None:
            _restore_import_state(_PREVIOUS_IMPORT_STATE)
            _PREVIOUS_IMPORT_STATE = None
    finally:
        with _ENGINE_CONDITION:
            globals()["_ENGINE_UPDATING"] = False
            _ENGINE_CONDITION.notify_all()


@_engine_operation
def get_version():
    """Return the version of the currently active yt-dlp package."""
    from yt_dlp.version import __version__
    return __version__


@_engine_operation
def get_python_version():
    """Return the actual Chaquopy Python runtime version."""
    return ".".join(str(part) for part in sys.version_info[:3])


def _validate_url(url):
    value = str(url or "").strip()
    parsed = urlparse(value)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise ValueError("Masukkan pautan http atau https yang sah.")
    if parsed.username or parsed.password:
        raise ValueError("Pautan dengan username/password tidak dibenarkan.")
    if len(value) > 2048:
        raise ValueError("Pautan terlalu panjang.")
    return value


def _base_options():
    return {
        "quiet": True,
        "no_warnings": True,
        "noplaylist": True,
        "socket_timeout": 25,
        "retries": 2,
        "fragment_retries": 2,
        "cachedir": False,
    }


@_engine_operation
def inspect(url):
    try:
        target = _validate_url(url)
        options = _base_options()
        options["skip_download"] = True
        with YoutubeDL(options) as downloader:
            info = downloader.extract_info(target, download=False)
        if info and info.get("entries"):
            info = next((entry for entry in info["entries"] if entry), None)
        if not info:
            raise RuntimeError("Maklumat video tidak dijumpai.")
        result = {
            "title": info.get("title") or "Untitled",
            "url": info.get("webpage_url") or target,
            "extractor": info.get("extractor_key") or info.get("extractor") or "Unknown",
            "uploader": info.get("uploader") or info.get("channel") or "Unknown",
            "duration": info.get("duration"),
            "thumbnail": info.get("thumbnail"),
            "view_count": info.get("view_count"),
            "is_live": bool(info.get("is_live")),
            "description": (info.get("description") or "")[:12000],
        }
        return json.dumps(result, ensure_ascii=False)
    except Exception as error:
        return json.dumps({"error": str(error)[:800]}, ensure_ascii=False)


@_engine_operation
def download(url, output_directory, audio_only=False):
    try:
        target = _validate_url(url)
        folder = os.path.abspath(str(output_directory))
        os.makedirs(folder, exist_ok=True)
        options = _base_options()
        options.update({
            "outtmpl": os.path.join(folder, "%(id)s.%(ext)s"),
            "overwrites": False,
            "continuedl": True,
            "restrictfilenames": True,
        })
        if audio_only:
            # Fetch one source stream. Kotlin's FFmpeg adapter can convert the result later.
            options["format"] = "bestaudio[protocol^=http]/bestaudio/best"
        else:
            # Prefer a muxed audio+video format so this stage does not need a desktop ffmpeg binary.
            options["format"] = "best[acodec!=none][vcodec!=none]/best"
        with YoutubeDL(options) as downloader:
            before = set(os.listdir(folder))
            downloader.download([target])
            after = set(os.listdir(folder))
        created = sorted(
            os.path.join(folder, name)
            for name in (after - before)
            if os.path.isfile(os.path.join(folder, name))
            and not name.endswith((".part", ".ytdl"))
        )
        if not created:
            created = sorted(
                os.path.join(folder, name)
                for name in after
                if os.path.isfile(os.path.join(folder, name))
                and not name.endswith((".part", ".ytdl"))
            )
        return json.dumps({"files": created}, ensure_ascii=False)
    except Exception as error:
        return json.dumps({"error": str(error)[:800]}, ensure_ascii=False)



def _format_height(item):
    try:
        return int(item.get("height") or 0)
    except (TypeError, ValueError):
        return 0


def _format_rate(item):
    for key in ("tbr", "abr", "vbr"):
        try:
            value = float(item.get(key) or 0)
            if value > 0:
                return value
        except (TypeError, ValueError):
            pass
    return 0.0


def _best_height_format(items, max_height):
    valid = [item for item in items if _format_height(item) > 0]
    if not valid:
        return max(items, key=_format_rate) if items else None

    within = [item for item in valid if _format_height(item) <= max_height]
    if within:
        return max(
            within,
            key=lambda item: (
                _format_height(item),
                float(item.get("fps") or 0),
                _format_rate(item),
            ),
        )

    # If every available format exceeds the requested ceiling, choose the
    # smallest resolution above it instead of unexpectedly selecting 4K/8K.
    return min(
        valid,
        key=lambda item: (
            _format_height(item),
            -float(item.get("fps") or 0),
            -_format_rate(item),
        ),
    )


def _download_one_format(target, directory, format_id):
    os.makedirs(directory, exist_ok=True)
    options = _base_options()
    options.update({
        "format": str(format_id),
        "outtmpl": os.path.join(directory, "stream.%(ext)s"),
        "overwrites": True,
        "continuedl": False,
        "restrictfilenames": True,
    })
    with YoutubeDL(options) as downloader:
        downloader.download([target])

    candidates = sorted(
        os.path.join(directory, name)
        for name in os.listdir(directory)
        if os.path.isfile(os.path.join(directory, name))
        and not name.endswith((".part", ".ytdl"))
    )
    if not candidates:
        raise RuntimeError("yt-dlp tidak menghasilkan stream " + str(format_id) + ".")
    return candidates[0]


@_engine_operation
def download_adaptive_streams(url, output_directory, max_height=2160):
    """Download muxed media or separate video/audio streams for Android FFmpegKit."""
    video_file = None
    audio_file = None
    try:
        target = _validate_url(url)
        folder = os.path.abspath(str(output_directory))
        os.makedirs(folder, exist_ok=True)
        max_height = max(144, min(int(max_height or 2160), 4320))

        inspect_options = _base_options()
        inspect_options["skip_download"] = True
        with YoutubeDL(inspect_options) as downloader:
            info = downloader.extract_info(target, download=False)
        if info and info.get("entries"):
            info = next((entry for entry in info["entries"] if entry), None)
        if not info:
            raise RuntimeError("Maklumat video tidak dijumpai.")
        if info.get("is_live") or info.get("live_status") == "is_live":
            raise ValueError("Strim LIVE tidak boleh dimuat turun.")
        media_id = str(info.get("id") or "video")
        formats = [
            item for item in (info.get("formats") or [])
            if item and item.get("format_id") is not None and not item.get("has_drm")
        ]

        video_only = [
            item for item in formats
            if item.get("vcodec") not in (None, "none")
            and item.get("acodec") in (None, "none")
        ]
        audio_only = [
            item for item in formats
            if item.get("vcodec") in (None, "none")
            and item.get("acodec") not in (None, "none")
        ]
        muxed = [
            item for item in formats
            if item.get("vcodec") not in (None, "none")
            and item.get("acodec") not in (None, "none")
        ]

        best_video = _best_height_format(video_only, max_height)
        best_audio = max(audio_only, key=_format_rate) if audio_only else None
        best_muxed = _best_height_format(muxed, max_height)

        use_separate = (
            best_video is not None
            and best_audio is not None
            and (
                best_muxed is None
                or _format_height(best_video) > _format_height(best_muxed)
            )
        )

        if use_separate:
            video_dir = os.path.join(folder, "video")
            audio_dir = os.path.join(folder, "audio")
            video_file = _download_one_format(target, video_dir, best_video["format_id"])
            try:
                audio_file = _download_one_format(target, audio_dir, best_audio["format_id"])
            except Exception:
                if video_file and os.path.isfile(video_file):
                    os.remove(video_file)
                raise
            return json.dumps({
                "mode": "separate",
                "id": media_id,
                "title": info.get("title") or "Video",
                "height": _format_height(best_video),
                "video_file": video_file,
                "audio_file": audio_file,
            }, ensure_ascii=False)

        if best_muxed is not None:
            muxed_file = _download_one_format(target, os.path.join(folder, "muxed"), best_muxed["format_id"])
            return json.dumps({
                "mode": "muxed",
                "id": media_id,
                "title": info.get("title") or "Video",
                "height": _format_height(best_muxed),
                "file": muxed_file,
            }, ensure_ascii=False)

        if best_video is not None and best_audio is not None:
            video_file = _download_one_format(target, os.path.join(folder, "video"), best_video["format_id"])
            audio_file = _download_one_format(target, os.path.join(folder, "audio"), best_audio["format_id"])
            return json.dumps({
                "mode": "separate",
                "id": media_id,
                "title": info.get("title") or "Video",
                "height": _format_height(best_video),
                "video_file": video_file,
                "audio_file": audio_file,
            }, ensure_ascii=False)

        raise RuntimeError("Sumber ini tidak menyediakan format video/audio yang boleh digabungkan.")
    except Exception as error:
        for path in (video_file, audio_file):
            if path and os.path.isfile(path):
                try:
                    os.remove(path)
                except OSError:
                    pass
        return json.dumps({"error": str(error)[:800]}, ensure_ascii=False)


def _music_text(value):
    return " ".join(str(value or "").split())


@_engine_operation
def search_music(query, limit=5):
    """Search YouTube using the same music-only candidate scoring as Kirin-Bots Windows."""
    try:
        text = _music_text(query)
        if len(text) < 2 or len(text) > 180:
            raise ValueError("Nama lagu mesti antara 2 hingga 180 aksara.")
        limit = max(1, min(int(limit or 5), 5))
        options = _base_options()
        options["skip_download"] = True
        options["extract_flat"] = False
        with YoutubeDL(options) as downloader:
            result = downloader.extract_info("ytsearch15:" + text, download=False)

        scored = rank_music_entries(result.get("entries") or [], text, limit)
        output = []
        for score, item in scored:
            if item.get("is_live") or item.get("live_status") == "is_live":
                continue
            url = item.get("webpage_url") or item.get("original_url") or item.get("url")
            if not url:
                continue
            uploader = _music_text(item.get("uploader") or item.get("channel"))
            artist = _music_text(item.get("artist") or uploader)
            output.append({
                "id": str(item.get("id") or ""),
                "url": str(url),
                "title": _music_text(item.get("track") or item.get("title"))[:240] or "Unknown",
                "author": artist[:160] or "Unknown",
                "duration": item.get("duration") or 0,
                "thumbnail": item.get("thumbnail"),
                "album": item.get("album"),
                "year": item.get("release_year") or (str(item.get("release_date") or "")[:4] or None),
                "bitrate": item.get("abr"),
                "source": "YouTube Topic" if is_topic_upload(item) else "Audio Only",
                "score": score
            })
        return json.dumps({"tracks": output}, ensure_ascii=False)
    except Exception as error:
        return json.dumps({"error": str(error)[:800]}, ensure_ascii=False)


@_engine_operation
def resolve_audio_stream(url):
    """Resolve a direct best-audio HTTP(S) stream URL for progressive FFmpeg playback."""
    try:
        target = _validate_url(url)
        options = _base_options()
        options.update({
            "skip_download": True,
            "format": "bestaudio[protocol^=http]/bestaudio/best",
        })
        with YoutubeDL(options) as downloader:
            info = downloader.extract_info(target, download=False)
        if info and info.get("entries"):
            info = next((entry for entry in info["entries"] if entry), None)
        if not info:
            raise RuntimeError("Maklumat audio tidak dijumpai.")
        # Direct LIVE audio URLs are streamed continuously by FFmpegKit.
        # Search filtering remains separate and continues to hide live broadcasts.
        stream_url = str(info.get("url") or "").strip()
        parsed = urlparse(stream_url)
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            raise ValueError("yt-dlp tidak menghasilkan direct HTTP audio stream.")
        headers = {}
        for key, value in (info.get("http_headers") or {}).items():
            name = str(key).strip()
            content = str(value).strip()
            if not name or not content or any(char in name + content for char in ("\\r", "\\n")):
                continue
            if len(name) > 80 or len(content) > 4096:
                continue
            headers[name] = content
        return json.dumps({
            "id": str(info.get("id") or ""),
            "url": stream_url,
            "headers": headers,
            "protocol": str(info.get("protocol") or ""),
            "ext": str(info.get("ext") or ""),
            "is_live": bool(info.get("is_live") or info.get("live_status") == "is_live"),
        }, ensure_ascii=False)
    except Exception as error:
        return json.dumps({"error": str(error)[:800]}, ensure_ascii=False)


@_engine_operation
def download_music(url, output_directory):
    """Download one audio stream into a dedicated app-private music cache directory."""
    try:
        target = _validate_url(url)
        folder = os.path.abspath(str(output_directory))
        os.makedirs(folder, exist_ok=True)
        inspect_options = _base_options()
        inspect_options["skip_download"] = True
        with YoutubeDL(inspect_options) as downloader:
            info = downloader.extract_info(target, download=False)
        if info and info.get("entries"):
            info = next((entry for entry in info["entries"] if entry), None)
        if not info:
            raise RuntimeError("Maklumat lagu tidak dijumpai.")
        if info.get("is_live") or info.get("live_status") == "is_live":
            raise ValueError("Strim LIVE tidak disokong oleh music player lagi.")
        media_id = str(info.get("id") or "")
        if not media_id or any(char in media_id for char in ("/", "\\", "..")):
            raise ValueError("ID audio daripada sumber tidak sah.")
        before = set(os.listdir(folder))
        options = _base_options()
        options.update({
            "outtmpl": os.path.join(folder, "%(id)s.%(ext)s"),
            "overwrites": False,
            "continuedl": True,
            "restrictfilenames": True,
            "format": "bestaudio[protocol^=http]/bestaudio/best",
        })
        with YoutubeDL(options) as downloader:
            downloader.download([target])
        candidates = sorted(
            os.path.join(folder, name)
            for name in set(os.listdir(folder)) - before
            if name.startswith(media_id + ".")
            and os.path.isfile(os.path.join(folder, name))
            and not name.endswith((".part", ".ytdl"))
        )
        if not candidates:
            candidates = sorted(
                os.path.join(folder, name)
                for name in os.listdir(folder)
                if name.startswith(media_id + ".")
                and os.path.isfile(os.path.join(folder, name))
                and not name.endswith((".part", ".ytdl"))
            )
        if not candidates:
            raise RuntimeError("yt-dlp tidak menghasilkan fail audio.")
        return json.dumps({"file": candidates[0], "id": media_id}, ensure_ascii=False)
    except Exception as error:
        return json.dumps({"error": str(error)[:800]}, ensure_ascii=False)
