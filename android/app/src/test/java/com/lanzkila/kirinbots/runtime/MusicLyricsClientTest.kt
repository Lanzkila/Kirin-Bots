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
    fun extractsYoutubeVideoIdFromSupportedTrackUrls() {
        assertEquals(
            "abcdefghijk",
            MusicLyricsFormatter.youtubeVideoId("https://www.youtube.com/watch?v=abcdefghijk")
        )
        assertEquals(
            "abcdefghijk",
            MusicLyricsFormatter.youtubeVideoId("https://youtu.be/abcdefghijk?t=30")
        )
        assertNull(MusicLyricsFormatter.youtubeVideoId("https://example.com/watch?v=abcdefghijk"))
    }

    @Test
    fun prioritizesJapanesePetitLyricsAndUsesLrcTimestamps() {
        val japanese = MusicTrack(
            id = "jp-track",
            url = "https://www.youtube.com/watch?v=abcdefghi",
            title = "アイドル",
            durationSeconds = 210.0,
            author = "YOASOBI"
        )
        assertTrue(MusicLyricsFormatter.containsJapaneseScript(japanese.title))
        assertEquals("petitlyrics", MusicLyricsFormatter.liriQoProviderOrder(japanese).first())
        assertEquals("ytm_line", MusicLyricsFormatter.liriQoProviderOrder(
            japanese.copy(title = "Pulang", author = "Insomniacks")
        ).first())
        assertEquals("[00:12.34]", MusicLyricsFormatter.formatLrcTimestamp(12_345.0))
    }

    @Test
    fun choosesPetitLyricsForJapaneseTracksAndKeepsProviderAttribution() {
        val track = MusicTrack(
            id = "jp-track",
            url = "https://www.youtube.com/watch?v=abcdefghi",
            title = "アイドル",
            durationSeconds = 210.0,
            author = "YOASOBI"
        )
        val data = JSONObject()
            .put("metadata", JSONObject()
                .put("title", "アイドル")
                .put("artist", "YOASOBI")
                .put("album", "THE BOOK 3")
                .put("duration", 210))
            .put("primary", JSONObject()
                .put("provider", "ytm_line")
                .put("upstreamProvider", "LyricFind")
                .put("plain", "YouTube Music line"))
            .put("tracks", JSONArray()
                .put(JSONObject()
                    .put("provider", "ytm_line")
                    .put("upstreamProvider", "LyricFind")
                    .put("plain", "YouTube Music line"))
                .put(JSONObject()
                    .put("provider", "petitlyrics")
                    .put("upstreamProvider", "PetitLyrics")
                    .put("timed", JSONArray().put(JSONObject()
                        .put("start", 12_345)
                        .put("end", 15_000)
                        .put("text", "Japanese line")))))

        val record = MusicLyricsFormatter.toLiriQoRecord(data, track)
        assertEquals("petitlyrics", record?.providerId)
        assertEquals("PetitLyrics (LiriQo)", record?.providerName)
        assertEquals("[00:12.34]Japanese line", record?.syncedLyrics)
        assertEquals("Japanese line", record?.plainLyrics)
        assertEquals("THE BOOK 3", record?.albumName)
    }

    @Test
    fun rejectsLiriQoMetadataThatDoesNotMatchRequestedTrack() {
        val track = MusicTrack(
            id = "jp-track",
            url = "https://www.youtube.com/watch?v=abcdefghi",
            title = "アイドル",
            durationSeconds = 210.0,
            author = "YOASOBI"
        )
        val wrong = JSONObject()
            .put("metadata", JSONObject().put("title", "Different Song").put("artist", "Wrong Artist"))
            .put("primary", JSONObject().put("provider", "petitlyrics").put("plain", "Wrong lyrics"))
        assertNull(MusicLyricsFormatter.toLiriQoRecord(wrong, track))
    }


    @Test
    fun acceptsRomanizedMetadataForJapaneseScriptQueries() {
        val track = MusicTrack(
            id = "jp-track",
            url = "https://www.youtube.com/watch?v=abcdefghi",
            title = "アイドル",
            durationSeconds = 210.0,
            author = "YOASOBI"
        )
        val response = JSONObject()
            .put("metadata", JSONObject().put("title", "Idol").put("artist", "YOASOBI"))
            .put("primary", JSONObject().put("provider", "ytm_line").put("plain", "Matched line"))
        val record = MusicLyricsFormatter.toLiriQoRecord(response, track)
        assertEquals("Idol", record?.trackName)
        assertEquals("ytm_line", record?.providerId)
    }

    @Test
    fun scoresExactMetadataAboveNearMatches() {
        assertEquals(1.0, MusicLyricsFormatter.similarity("YOASOBI", "YOASOBI"), 0.0)
        assertTrue(MusicLyricsFormatter.similarity("Song Title", "Song Title (Album Version)") > 0.5)
        assertFalse(MusicLyricsFormatter.similarity("Song Title", "Different Track") > 0.72)
    }
}
