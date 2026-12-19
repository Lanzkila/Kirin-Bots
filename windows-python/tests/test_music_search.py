from __future__ import annotations

import unittest

from core.music_search import (
    audio_only_candidate,
    search_candidates_from_metadata,
    search_score,
    single_track_from_metadata,
    topic_upload,
    track_from_metadata,
)


class MusicSearchTests(unittest.TestCase):
    def test_filters_live_cover_and_video_results_but_keeps_audio_and_topic(self):
        live = {"title": "Artist - Song Live", "url": "https://youtube.com/watch?v=live_01"}
        cover = {"title": "Artist - Song Cover", "url": "https://youtube.com/watch?v=cover01"}
        video = {"title": "Official Music Video", "url": "https://youtube.com/watch?v=video01"}
        audio = {"title": "Artist - Song (Official Audio)", "url": "https://youtube.com/watch?v=audio01"}
        topic = {"title": "Artist - Song", "uploader": "Artist - Topic", "url": "https://youtube.com/watch?v=topic01"}

        self.assertFalse(audio_only_candidate(live))
        self.assertFalse(audio_only_candidate(cover))
        self.assertFalse(audio_only_candidate(video))
        self.assertTrue(audio_only_candidate(audio))
        self.assertTrue(audio_only_candidate(topic))
        self.assertTrue(topic_upload(topic))

    def test_search_ranking_prioritizes_topic_then_audio_metadata_and_query_tokens(self):
        topic = {
            "title": "Song",
            "uploader": "Artist - Topic",
            "url": "https://youtube.com/watch?v=topic01",
            "duration": 200,
        }
        official = {
            "title": "Song (Official Audio)",
            "artist": "Artist",
            "track": "Song",
            "url": "https://youtube.com/watch?v=audio01",
            "duration": 200,
        }
        live = {
            "title": "Song Live",
            "url": "https://youtube.com/watch?v=live_01",
            "duration": 200,
        }
        self.assertGreater(search_score(topic, "Artist Song"), search_score(official, "Artist Song"))
        rows = search_candidates_from_metadata(
            {"entries": [live, official, topic]}, "Artist Song", "requester", 5
        )
        self.assertEqual([row["url"] for row in rows], [topic["url"], official["url"]])

    def test_track_mapping_preserves_legacy_fields_and_metadata(self):
        row = track_from_metadata({
            "webpage_url": "https://youtube.com/watch?v=audio01",
            "track": "Song",
            "artist": "Artist",
            "duration": 123.5,
            "thumbnails": [{"url": "https://img.test/low.jpg"}, {"url": "https://img.test/high.jpg"}],
            "album": "Album",
            "release_date": "20251231",
            "abr": 160.4,
        }, "42")
        self.assertEqual(row, {
            "url": "https://youtube.com/watch?v=audio01",
            "title": "Song",
            "duration": 123.5,
            "thumbnail": "https://img.test/high.jpg",
            "author": "Artist",
            "source": "Audio Only",
            "album": "Album",
            "year": "2025",
            "bitrate": 160,
            "requester": "42",
        })

    def test_direct_track_supports_non_youtube_https_source_and_rejects_unsafe_scheme(self):
        good = single_track_from_metadata({
            "url": "https://media.example.test/song.mp3",
            "title": "External Song",
            "uploader": "Uploader",
        }, "u")
        bad = single_track_from_metadata({
            "url": "file:///etc/passwd",
            "title": "Unsafe",
        }, "u")
        self.assertEqual(good["source"], "Direct Link")
        self.assertIsNone(bad)

    def test_search_limit_and_missing_entries_are_handled(self):
        self.assertEqual(search_candidates_from_metadata({}, "query", "u"), [])
        with self.assertRaises(ValueError):
            search_candidates_from_metadata({"entries": []}, "q", "u", 0)


if __name__ == "__main__":
    unittest.main()
