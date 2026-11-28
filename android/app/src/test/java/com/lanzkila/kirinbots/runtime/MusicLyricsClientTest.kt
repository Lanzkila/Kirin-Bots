package com.lanzkila.kirinbots.runtime

import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class MusicLyricsClientTest {
    @Test
    fun prefersSyncedLyricsAndKeepsTimestampLines() {
        val record = MusicLyricsRecord(
            id = 1L,
            trackName = "Song",
            artistName = "Artist",
            albumName = "Album",
            durationSeconds = 180.0,
            instrumental = false,
            plainLyrics = "Plain verse",
            syncedLyrics = "[00:12.00]Synced verse\n[00:18.00]Next line"
        )
        assertEquals(
            listOf("[00:12.00]Synced verse\n[00:18.00]Next line"),
            MusicLyricsFormatter.pages(record)
        )
    }

    @Test
    fun fallsBackToPlainLyricsAndReturnsNoPagesForInstrumentals() {
        val plain = MusicLyricsRecord(
            null, "Song", "Artist", "", 180.0, false, "Verse one\nVerse two", null
        )
        assertEquals(listOf("Verse one\nVerse two"), MusicLyricsFormatter.pages(plain))

        val instrumental = plain.copy(instrumental = true)
        assertTrue(MusicLyricsFormatter.pages(instrumental).isEmpty())
    }

    @Test
    fun splitsLongLyricsAcrossPagesWithoutExceedingLimit() {
        val source = (1..40).joinToString("\n") { "Line $it • " + "lyrics ".repeat(5) }
        val pages = MusicLyricsFormatter.splitPages(source, maxChars = 180)
        assertTrue(pages.size > 1)
        assertTrue(pages.all { it.length <= 180 })
        assertEquals(source, pages.joinToString("\n"))
    }

    @Test
    fun selectsOnlyCandidatesWithMatchingTrackAndArtist() {
        val track = MusicTrack(
            id = "track",
            url = "https://example.test/song",
            title = "Song Title",
            durationSeconds = 180.0,
            author = "Artist Name"
        )
        val results = JSONArray()
            .put(JSONObject().put("trackName", "Song Title").put("artistName", "Wrong Artist").put("duration", 180))
            .put(JSONObject().put("trackName", "Song Title").put("artistName", "Artist Name").put("duration", 181))

        val selected = MusicLyricsFormatter.bestMatch(results, track)
        assertEquals("Artist Name", selected?.optString("artistName"))
        assertNull(
            MusicLyricsFormatter.bestMatch(
                JSONArray().put(JSONObject().put("trackName", "Song Title").put("artistName", "Wrong Artist")),
                track
            )
        )
    }

    @Test
    fun scoresExactMetadataAboveNearMatches() {
        assertEquals(1.0, MusicLyricsFormatter.similarity("YOASOBI", "YOASOBI"), 0.0)
        assertTrue(MusicLyricsFormatter.similarity("Song Title", "Song Title (Album Version)") > 0.5)
        assertFalse(MusicLyricsFormatter.similarity("Song Title", "Different Track") > 0.72)
    }
}
