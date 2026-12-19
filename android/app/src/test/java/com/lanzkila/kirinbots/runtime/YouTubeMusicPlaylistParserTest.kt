package com.lanzkila.kirinbots.runtime

import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertThrows
import org.junit.Assert.assertTrue
import org.junit.Test

class YouTubeMusicPlaylistParserTest {
    @Test
    fun detectsSupportedYoutubePlaylistUrlsAndRejectsRadioMixes() {
        assertTrue(YouTubeMusicPlaylistParser.isPlaylistUrl(
            "https://www.youtube.com/watch?v=abc12345678&list=PL123456789"
        ))
        assertTrue(YouTubeMusicPlaylistParser.isPlaylistUrl(
            "https://music.youtube.com/playlist?list=PL123456789"
        ))
        assertTrue(YouTubeMusicPlaylistParser.isPlaylistUrl(
            "https://youtu.be/abc12345678?list=PL123456789"
        ))
        assertFalse(YouTubeMusicPlaylistParser.isPlaylistUrl(
            "https://www.youtube.com/watch?v=abc12345678"
        ))
        assertFalse(YouTubeMusicPlaylistParser.isPlaylistUrl(
            "https://www.youtube.com/watch?v=abc12345678&list=RDMMabc12345678"
        ))
        assertFalse(YouTubeMusicPlaylistParser.isPlaylistUrl(
            "https://youtube.com.evil.example/playlist?list=PL123456789"
        ))
        assertFalse(YouTubeMusicPlaylistParser.isPlaylistUrl(
            "file:///music/playlist?list=PL123456789"
        ))
    }

    @Test
    fun mapsTracksInPlaylistOrderAndPreservesDuplicates() {
        val metadata = JSONObject()
            .put("title", "Kirin playlist")
            .put("url", "https://www.youtube.com/playlist?list=PL123456789")
            .put(
                "entries",
                JSONArray()
                    .put(
                        JSONObject()
                            .put("id", "abc12345678")
                            .put("title", "Track A")
                            .put("uploader", "Artist A")
                            .put("duration", 123)
                            .put("thumbnail", "https://i.ytimg.com/vi/abc12345678/hqdefault.jpg")
                            .put("album", "Album")
                            .put("release_year", 2024)
                            .put("abr", 192)
                    )
                    .put(
                        JSONObject()
                            .put("id", "def12345678")
                            .put("title", "Track B")
                            .put("artist", "Artist B")
                    )
                    .put(
                        JSONObject()
                            .put("id", "abc12345678")
                            .put("title", "Track A")
                            .put("uploader", "Artist A")
                    )
            )

        val result = YouTubeMusicPlaylistParser.parse(
            metadata,
            "https://www.youtube.com/playlist?list=PL123456789",
            "requester-1"
        )

        assertEquals("Kirin playlist", result.title)
        assertEquals(3, result.tracks.size)
        assertEquals(listOf("Track A", "Track B", "Track A"), result.tracks.map { it.title })
        assertEquals("https://www.youtube.com/watch?v=abc12345678", result.tracks.first().url)
        assertEquals("Artist A", result.tracks.first().author)
        assertEquals(123.0, result.tracks.first().durationSeconds, 0.0)
        assertEquals("Album", result.tracks.first().album)
        assertEquals("2024", result.tracks.first().year)
        assertEquals(192, result.tracks.first().bitrate)
        assertEquals("requester-1", result.tracks.first().requesterId)
        assertEquals("YouTube Playlist", result.tracks.first().source)
    }

    @Test
    fun skipsPrivateDeletedNullAndUnresolvableEntries() {
        val entries = JSONArray()
            .put(JSONObject.NULL)
            .put(JSONObject().put("id", "private1").put("title", "Hidden").put("availability", "private"))
            .put(JSONObject().put("id", "deleted1").put("title", "Deleted video"))
            .put(JSONObject().put("id", "blank01").put("title", "   "))
            .put(JSONObject().put("id", "not!valid").put("title", "External").put("url", "https://example.com/watch?v=bad"))
            .put(JSONObject().put("id", "good123456").put("title", "Available"))

        val result = YouTubeMusicPlaylistParser.parse(
            JSONObject().put("title", "Mixed").put("entries", entries),
            "https://www.youtube.com/playlist?list=PL123456789",
            "user-2"
        )
        assertEquals(listOf("Available"), result.tracks.map { it.title })
    }

    @Test
    fun rejectsPlaylistsLargerThanAndroidQueueLimit() {
        val entries = JSONArray()
        repeat(YouTubeMusicPlaylistParser.MAX_TRACKS + 1) { index ->
            entries.put(JSONObject().put("id", "track_$index").put("title", "Track $index"))
        }
        assertThrows(IllegalArgumentException::class.java) {
            YouTubeMusicPlaylistParser.parse(
                JSONObject().put("entries", entries),
                "https://www.youtube.com/playlist?list=PL123456789",
                "user-3"
            )
        }
    }

    @Test
    fun rejectsPlaylistsWithNoPlayableEntries() {
        assertThrows(IllegalStateException::class.java) {
            YouTubeMusicPlaylistParser.parse(
                JSONObject().put("entries", JSONArray().put(JSONObject.NULL)),
                "https://www.youtube.com/playlist?list=PL123456789",
                "user-4"
            )
        }
    }
}
