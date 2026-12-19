"""Android yt-dlp bridge.

Kotlin calls inspect() and download(). Output is restricted to the app-private
directory supplied by the app; this module never runs a shell command.
"""

import json
import os
from urllib.parse import urlparse

from yt_dlp import YoutubeDL

from music_search import is_topic_upload, rank_music_entries


def get_version():
    """Return the yt-dlp package version bundled in the Chaquopy environment."""
    from yt_dlp.version import __version__
    return __version__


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


def inspect_playlist(url, max_entries=101):
    """Read a bounded, flat YouTube playlist without downloading any media."""
    try:
        target = _validate_url(url)
        max_entries = max(1, min(int(max_entries or 101), 101))
        options = _base_options()
        options.update({
            "skip_download": True,
            "noplaylist": False,
            "extract_flat": "in_playlist",
            "ignoreerrors": True,
            "playlistend": max_entries,
            "socket_timeout": 15,
            "retries": 1,
            "fragment_retries": 1,
        })
        with YoutubeDL(options) as downloader:
            info = downloader.extract_info(target, download=False)

        if not isinstance(info, dict) or (not info.get("entries") and info.get("_type") not in ("playlist", "multi_video")):
            raise RuntimeError("Pautan itu bukan playlist YouTube yang boleh dibaca.")

        raw_entries = info.get("entries")
        if raw_entries is None:
            raise RuntimeError("Playlist tidak mengandungi senarai lagu.")

        entries = []
        for index, item in enumerate(raw_entries):
            if index >= max_entries:
                break
            if not isinstance(item, dict):
                entries.append(None)
                continue

            thumbnails = item.get("thumbnails") or []
            thumbnail = item.get("thumbnail")
            if not thumbnail and isinstance(thumbnails, list):
                for candidate in reversed(thumbnails):
                    if isinstance(candidate, dict) and candidate.get("url"):
                        thumbnail = candidate.get("url")
                        break

            entries.append({
                "id": str(item.get("id") or "")[:128],
                "url": str(item.get("url") or "")[:2048],
                "webpage_url": str(item.get("webpage_url") or "")[:2048],
                "original_url": str(item.get("original_url") or "")[:2048],
                "title": str(item.get("title") or "")[:240],
                "track": str(item.get("track") or "")[:240],
                "artist": str(item.get("artist") or "")[:160],
                "creator": str(item.get("creator") or "")[:160],
                "uploader": str(item.get("uploader") or "")[:160],
                "channel": str(item.get("channel") or "")[:160],
                "duration": item.get("duration"),
                "thumbnail": str(thumbnail or "")[:2048],
                "album": str(item.get("album") or "")[:160],
                "release_year": item.get("release_year"),
                "release_date": str(item.get("release_date") or "")[:16],
                "upload_date": str(item.get("upload_date") or "")[:16],
                "abr": item.get("abr"),
                "availability": str(item.get("availability") or "")[:32],
                "is_private": bool(item.get("is_private")),
            })

        result = {
            "title": str(info.get("title") or info.get("playlist_title") or "YouTube Playlist")[:240],
            "url": str(info.get("webpage_url") or target)[:2048],
            "thumbnail": str(info.get("thumbnail") or "")[:2048],
            "entries": entries,
        }
        encoded = json.dumps(result, ensure_ascii=False, separators=(",", ":"))
        if len(encoded.encode("utf-8")) > 4 * 1024 * 1024:
            raise RuntimeError("Metadata playlist terlalu besar untuk diproses.")
        return encoded
    except Exception as error:
        return json.dumps({"error": str(error)[:800]}, ensure_ascii=False)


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
