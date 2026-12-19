import unittest

from core.music_lyrics import (
    artist_similarity,
    best_match,
    choose_liriqo_candidate,
    contains_japanese_script,
    format_lrc_timestamp,
    lyrics_pages,
    liriqo_provider_order,
    normalize,
    similarity,
    split_pages,
    title_similarity,
    to_liriqo_record,
    to_record,
    youtube_video_id,
)


class LyricsMatchingTests(unittest.TestCase):
    def test_normalizes_text_and_supports_unicode_similarity(self):
        self.assertEqual(normalize("YOASOBI — アイドル"), "yoasobi アイドル")
        self.assertEqual(normalize("アイドル"), "アイドル")
        self.assertEqual(normalize(0), "")
        self.assertEqual(similarity("Idol", "Idol"), 1.0)
        self.assertEqual(title_similarity("The Beginning (Album Version)", "The Beginning"), 1.0)
        self.assertTrue(contains_japanese_script("アイドル"))

    def test_search_match_checks_artist_and_duration_not_title_alone(self):
        track = {"title": "Idol", "author": "YOASOBI", "duration": 210}
        found = best_match([
            {"trackName": "Idol", "artistName": "Random Artist", "duration": 210},
            {"trackName": "Idol", "artistName": "YOASOBI", "duration": 210},
        ], track)
        self.assertEqual(found["artistName"], "YOASOBI")
        self.assertIsNone(best_match([
            {"trackName": "Idol", "artistName": "Another Singer"}
        ], track))

    def test_rejects_partial_short_title_and_accepts_official_audio_suffix(self):
        self.assertIsNone(best_match([
            {"trackName": "Cinta Kita", "artistName": "Insomniacks", "duration": 210}
        ], {"title": "Cinta", "author": "Insomniacks", "duration": 210}))
        found = best_match([
            {"trackName": "Pulang (Official Audio)", "artistName": "Insomniacks", "duration": 220}
        ], {"title": "Pulang", "author": "Insomniacks", "duration": 220})
        self.assertEqual(found["trackName"], "Pulang (Official Audio)")

    def test_converts_lrclib_record_and_synced_lyrics(self):
        record = to_record({
            "id": 12,
            "trackName": "Song",
            "artistName": "Artist",
            "albumName": "Album",
            "duration": 180,
            "plainLyrics": " Plain verse ",
            "syncedLyrics": " [00:12.00]Synced verse ",
        })
        self.assertEqual(record["id"], 12)
        self.assertEqual(record["plainLyrics"], "Plain verse")
        self.assertEqual(lyrics_pages(record), ["[00:12.00]Synced verse"])

    def test_japanese_provider_priority_and_youtube_id_validation(self):
        self.assertEqual(liriqo_provider_order({"title": "アイドル", "author": "YOASOBI"})[0], "petitlyrics")
        self.assertEqual(liriqo_provider_order({"title": "Pulang", "author": "Insomniacks"})[0], "ytm_line")
        self.assertEqual(youtube_video_id("https://www.youtube.com/watch?v=abcdefghijk"), "abcdefghijk")
        self.assertEqual(youtube_video_id("https://youtu.be/abcdefghijk?t=30"), "abcdefghijk")
        self.assertEqual(youtube_video_id("https://youtube.com/shorts/abcdefghijk"), "abcdefghijk")
        self.assertIsNone(youtube_video_id("https://example.com/watch?v=abcdefghijk"))
        self.assertIsNone(youtube_video_id("https://youtube.com/watch?v=short"))

    def test_liriqo_primary_is_authoritative_and_duplicate_provider_is_ignored(self):
        track = {"title": "Pulang", "author": "Insomniacks", "album": "Single", "duration": 220}
        record = to_liriqo_record({
            "metadata": {"title": "Pulang", "artist": "Insomniacks", "album": "Single", "duration": 220},
            "primary": {"provider": "netease", "plain": "Lyrics selected by primary"},
            "tracks": [
                {"provider": "ytm_line", "plain": "Different candidate"},
                {"provider": "netease", "plain": "Duplicate candidate"},
            ],
        }, track)
        self.assertEqual(record["providerId"], "netease")
        self.assertEqual(record["plainLyrics"], "Lyrics selected by primary")

    def test_liriqo_japanese_provider_formats_timestamped_lines(self):
        track = {
            "title": "アイドル",
            "author": "YOASOBI",
            "album": "THE BOOK 3",
            "duration": 210,
            "url": "https://www.youtube.com/watch?v=abcdefghijk",
        }
        record = to_liriqo_record({
            "metadata": {"title": "アイドル", "artist": "YOASOBI", "album": "THE BOOK 3", "duration": 210},
            "primary": {
                "provider": "petitlyrics",
                "upstreamProvider": "PetitLyrics",
                "timed": [{"start": 12345, "end": 15000, "text": "Japanese line"}],
            },
            "tracks": [],
        }, track)
        self.assertEqual(record["providerId"], "petitlyrics")
        self.assertEqual(record["providerName"], "PetitLyrics (LiriQo)")
        self.assertEqual(record["syncedLyrics"], "[00:12.34]Japanese line")
        self.assertEqual(record["plainLyrics"], "Japanese line")
        self.assertEqual(format_lrc_timestamp(12345), "[00:12.34]")


    def test_accepts_romanized_liriqo_metadata_for_japanese_query_with_video_identity(self):
        track = {
            "title": "アイドル",
            "author": "YOASOBI",
            "duration": 210,
            "url": "https://www.youtube.com/watch?v=abcdefghijk",
        }
        record = to_liriqo_record({
            "metadata": {"title": "Idol", "artist": "YOASOBI", "duration": 210},
            "primary": {"provider": "ytm_line", "plain": "Matched provider line"},
        }, track)
        self.assertEqual(record["title"], "Idol")
        self.assertEqual(record["providerId"], "ytm_line")

    def test_liriqo_rejects_mismatched_metadata_without_video_identity(self):
        self.assertIsNone(choose_liriqo_candidate({
            "metadata": {"title": "Unrelated Song", "artist": "Different Artist"},
            "primary": {"provider": "ytm_line", "plain": "Lyrics"},
        }, {"title": "Pulang", "author": "Insomniacks"}))

    def test_page_splitting_respects_limits_and_preserves_text(self):
        source = "\n".join(
            (f"Line {index} - " + "lyric " * 8).rstrip() for index in range(80)
        )
        pages = split_pages(source, 500)
        self.assertGreater(len(pages), 1)
        self.assertTrue(all(len(page.encode("utf-16-le")) // 2 <= 500 for page in pages))
        self.assertEqual("\n".join(pages), source)
        self.assertEqual(split_pages(""), [])

    def test_pages_handle_surrogate_pairs_and_instrumental_tracks(self):
        pages = split_pages("😀" * 20, 10)
        self.assertTrue(all(len(page.encode("utf-16-le")) // 2 <= 10 for page in pages))
        self.assertEqual("".join(pages), "😀" * 20)
        self.assertEqual(lyrics_pages({"instrumental": True, "plainLyrics": "ignored"}), [])


if __name__ == "__main__":
    unittest.main()
