"""Music search candidate filtering and ranking shared by the Android yt-dlp bridge.

Keep the scoring rules aligned with windows/src/music.js in Kirin-Bots.
"""

import re


_VIDEO_LIKE = re.compile(
    r"\b(lyrics?|lyric video|music video|official video|mv|m v|live|concert|performance|"
    r"cover|karaoke|reaction|amv|visualizer|teaser|trailer|shorts?|dance practice|"
    r"behind the scenes|making of|sped up|slowed|reverb|nightcore)\b",
    re.IGNORECASE,
)
_AUDIO_LABEL = re.compile(r"\b(official\s+audio|audio\s+only|audio)\b", re.IGNORECASE)


def normalize_search_text(value):
    text = str(value or "").lower()
    text = re.sub(r"[\[\](){}]", " ", text)
    text = re.sub(r"[^a-z0-9\u00c0-\u024f\u3040-\u30ff\u3400-\u9fff]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def is_topic_upload(item):
    channel = str(
        (item or {}).get("uploader")
        or (item or {}).get("channel")
        or (item or {}).get("channel_url")
        or ""
    ).strip()
    return bool(re.search(r"\s-\sTopic$", channel, re.IGNORECASE) or re.search(r"\bTopic$", channel, re.IGNORECASE))


def is_video_like(item):
    combined = normalize_search_text(
        str((item or {}).get("title") or "") + " " + str((item or {}).get("description") or "")
    )
    return bool(combined and _VIDEO_LIKE.search(combined))


def is_audio_only_candidate(item):
    if not item or is_video_like(item):
        return False
    if is_topic_upload(item):
        return True

    title = str(item.get("title") or "")
    has_track_metadata = bool(item.get("track") and item.get("artist"))
    says_audio = bool(_AUDIO_LABEL.search(title))
    return has_track_metadata or says_audio


def search_score(item, query):
    item = item or {}
    score = 0
    if is_topic_upload(item):
        score += 1000
    if item.get("track") and item.get("artist"):
        score += 500

    title = str(item.get("title") or "")
    if re.search(r"\bofficial\s+audio\b", title, re.IGNORECASE):
        score += 300
    elif _AUDIO_LABEL.search(title):
        score += 150

    wanted = {
        word for word in normalize_search_text(query).split()
        if len(word) > 1
    }
    searchable = normalize_search_text(
        " ".join((
            str(item.get("title") or ""),
            str(item.get("artist") or ""),
            str(item.get("uploader") or ""),
        ))
    )
    got = set(searchable.split())
    score += 10 * sum(1 for word in wanted if word in got)

    try:
        duration = float(item.get("duration") or 0)
    except (TypeError, ValueError):
        duration = 0
    if duration > 0 and duration < 30:
        score -= 25
    if duration > 60 * 20:
        score -= 50
    return score


def rank_music_entries(entries, query, limit=5):
    """Return (score, item) pairs in descending Windows-compatible score order."""
    candidates = [item for item in (entries or []) if is_audio_only_candidate(item)]
    candidates.sort(key=lambda item: search_score(item, query), reverse=True)
    return [(search_score(item, query), item) for item in candidates[:max(1, min(int(limit or 5), 5))]]
