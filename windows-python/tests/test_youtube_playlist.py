import unittest

from kirin_bot.core.youtube_playlist import is_playlist_url, playlist_tracks_from_metadata


class PlaylistUrlTests(unittest.TestCase):
    def test_detects_youtube_and_youtube_music_playlists(self):
        self.assertTrue(is_playlist_url("https://music.youtube.com/playlist?list=PLabc123"))
        self.assertTrue(is_playlist_url("https://www.youtube.com/playlist?list=OLAK5uy_test"))
        self.assertTrue(is_playlist_url("https://www.youtube.com/watch?v=video123&list=PLabc123"))

    def test_rejects_single_videos_unrelated_hosts_and_mix_streams(self):
        self.assertFalse(is_playlist_url("https://music.youtube.com/watch?v=video123"))
        self.assertFalse(is_playlist_url("https://example.com/playlist?list=PLabc123"))
        self.assertFalse(is_playlist_url("https://music.youtube.com/playlist?list=RDCLAK5uy_test"))
        self.assertFalse(is_playlist_url("https://youtube.com.evil.test/playlist?list=PLabc123"))
        self.assertFalse(is_playlist_url("not a url"))


class PlaylistMetadataTests(unittest.TestCase):
    def test_preserves_order_duplicates_and_track_fields(self):
        tracks = playlist_tracks_from_metadata(
            {
                "entries": [
                    {"id": "video_A123", "title": "First Song", "artist": "Artist A", "duration": 125, "album": "Album A"},
                    {"id": "video_B456", "title": "Second Song", "uploader": "Artist B", "duration": 90},
                    {"id": "video_A123", "title": "First Song", "artist": "Artist A", "duration": 125},
                ]
            },
            "user-1",
        )
        self.assertEqual([track["title"] for track in tracks], ["First Song", "Second Song", "First Song"])
        self.assertEqual(
            [track["url"] for track in tracks],
            [
                "https://www.youtube.com/watch?v=video_A123",
                "https://www.youtube.com/watch?v=video_B456",
                "https://www.youtube.com/watch?v=video_A123",
            ],
        )
        self.assertEqual(tracks[0]["requester"], "user-1")
        self.assertEqual(tracks[0]["source"], "YouTube Playlist")
        self.assertEqual(tracks[0]["album"], "Album A")

    def test_skips_unavailable_malformed_and_non_youtube_entries(self):
        tracks = playlist_tracks_from_metadata(
            {
                "entries": [
                    {"id": "video_111", "title": "One Song"},
                    {"id": "deleted_222", "title": "Deleted video"},
                    {"id": "private_333", "title": "Private video"},
                    {"title": "Missing video ID", "webpage_url": "https://example.com/watch?v=nope"},
                    None,
                    {"id": "video_444", "title": "Four Song", "availability": "private"},
                    {"id": "video_555", "title": "Five Song"},
                ]
            },
            "user-2",
        )
        self.assertEqual([track["title"] for track in tracks], ["One Song", "Five Song"])

    def test_extracts_youtu_be_urls_and_thumbnail_fallback(self):
        tracks = playlist_tracks_from_metadata(
            {
                "entries": [
                    {
                        "title": "Short URL",
                        "webpage_url": "https://youtu.be/shortID123",
                        "thumbnails": [{"url": "https://img.test/old"}, {"url": "https://img.test/new"}],
                        "upload_date": "20241231",
                        "abr": 127.6,
                    }
                ]
            },
            "user-3",
        )
        self.assertEqual(tracks[0]["url"], "https://www.youtube.com/watch?v=shortID123")
        self.assertEqual(tracks[0]["thumbnail"], "https://img.test/new")
        self.assertEqual(tracks[0]["year"], "2024")
        self.assertEqual(tracks[0]["bitrate"], 128)

    def test_missing_entries_returns_empty(self):
        self.assertEqual(playlist_tracks_from_metadata({"title": "Empty"}, "user-4"), [])


if __name__ == "__main__":
    unittest.main()
