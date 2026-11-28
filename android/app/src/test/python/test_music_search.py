import unittest

from music_search import (
    is_audio_only_candidate,
    is_topic_upload,
    is_video_like,
    normalize_search_text,
    rank_music_entries,
    search_score,
)


class MusicSearchRankingTests(unittest.TestCase):
    def test_topic_upload_is_preferred_and_recognized(self):
        topic = {
            "title": "Blue Bird",
            "uploader": "Ikimono-gakari - Topic",
            "duration": 230,
        }
        self.assertTrue(is_topic_upload(topic))
        self.assertTrue(is_audio_only_candidate(topic))
        self.assertGreaterEqual(search_score(topic, "Blue Bird"), 1000)

    def test_audio_only_metadata_is_accepted(self):
        item = {
            "title": "Track name",
            "track": "Track name",
            "artist": "Artist name",
            "uploader": "Artist channel",
            "duration": 185,
        }
        self.assertTrue(is_audio_only_candidate(item))

    def test_video_like_results_are_rejected(self):
        for title in (
            "Track Name Official Music Video",
            "Track Name Lyrics",
            "Track Name Live Concert",
            "Track Name Nightcore",
        ):
            self.assertTrue(is_video_like({"title": title}))
            self.assertFalse(is_audio_only_candidate({"title": title, "uploader": "Artist - Topic"}))

    def test_audio_label_results_are_accepted(self):
        self.assertTrue(is_audio_only_candidate({"title": "Track Name Official Audio"}))
        self.assertTrue(is_audio_only_candidate({"title": "Track Name Audio Only"}))

    def test_unqualified_video_upload_is_rejected(self):
        self.assertFalse(is_audio_only_candidate({"title": "Track Name", "uploader": "Random Channel"}))

    def test_search_text_normalizes_punctuation_and_japanese(self):
        self.assertEqual("blue bird", normalize_search_text("[Blue] (Bird)!"))
        self.assertEqual("ラブライブ song", normalize_search_text("ラブライブ — Song"))

    def test_rank_prefers_topic_and_official_audio_then_query_match(self):
        random_audio = {"title": "Other Song Audio", "uploader": "Channel", "duration": 180}
        official = {"title": "Blue Bird Official Audio", "uploader": "Channel", "duration": 220}
        topic = {"title": "Blue Bird", "uploader": "Ikimono-gakari - Topic", "duration": 230}
        results = rank_music_entries([random_audio, official, topic], "Blue Bird", 5)
        self.assertEqual(["Blue Bird", "Blue Bird Official Audio", "Other Song Audio"], [item["title"] for _, item in results])

    def test_duration_penalties_match_windows_scoring(self):
        base = {"title": "Track Audio", "uploader": "Channel"}
        self.assertEqual(search_score({**base, "duration": 20}, "Track"), search_score({**base, "duration": 120}, "Track") - 25)
        self.assertEqual(search_score({**base, "duration": 1800}, "Track"), search_score({**base, "duration": 300}, "Track") - 50)

    def test_rank_limit_is_bounded(self):
        items = [{"title": f"Track {i} Audio", "uploader": "Channel"} for i in range(8)]
        self.assertEqual(5, len(rank_music_entries(items, "Track", 99)))


if __name__ == "__main__":
    unittest.main()
