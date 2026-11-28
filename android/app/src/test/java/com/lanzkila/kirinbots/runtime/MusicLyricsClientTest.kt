package com.lanzkila.kirinbots.runtime

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class MusicLyricsClientTest {
    private fun track(
        title: String = "Song Title",
        artist: String = "Artist Name",
        url: String = "https://www.youtube.com/watch?v=abcdefghijk",
        duration: Double = 180.0,
        album: String? = "Album"
    ) = MusicTrack(
        id = "track",
        url = url,
        title = title,
        durationSeconds = duration,
        author = artist,
        album = album
    )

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
        assertTrue(MusicLyricsFormatter.pages(plain.copy(instrumental = true)).isEmpty())
    }

    @Test
    fun splitsLongLyricsAcrossPagesWithoutExceedingLimit() {
        val source = (1..40).joinToString("\n") { ("Line $it • " + "lyrics ".repeat(5)).trimEnd() }
        val pages = MusicLyricsFormatter.splitPages(source, maxChars = 180)
        assertTrue(pages.size > 1)
        assertTrue(pages.all { it.length <= 180 })
        assertEquals(source, pages.joinToString("\n"))
    }

    @Test
    fun rejectsShortMalayTitleWhenOnlyOneGenericWordOverlaps() {
        val shortTrack = track(title = "Cinta", artist = "Insomniacks")
        assertNull(
            MusicLyricsFormatter.bestMatchIndex(
                listOf(LyricsSearchCandidate(0, "Cinta Kita", "Insomniacks", 180.0)),
                shortTrack
            )
        )
    }

    @Test
    fun acceptsOfficialAudioSuffixWithoutTreatingItAsAnotherTitle() {
        val pulang = track(title = "Pulang", artist = "Insomniacks", duration = 220.0)
        assertEquals(
            0,
            MusicLyricsFormatter.bestMatchIndex(
                listOf(LyricsSearchCandidate(0, "Pulang (Official Audio)", "Insomniacks", 220.0)),
                pulang
            )
        )
    }

    @Test
    fun keepsLiriQoPrimaryAheadOfLocalProviderPreferenceForMalayTrack() {
        val pulang = track(title = "Pulang", artist = "Insomniacks", duration = 220.0, album = "Single")
        val metadata = LiriQoMetadata("Pulang", "Insomniacks", "Single", 220.0)
        val candidates = listOf(
            LiriQoCandidate(
                provider = "netease",
                plain = "Lyrics selected by LiriQo primary"
            ),
            LiriQoCandidate(
                provider = "ytm_line",
                plain = "Different provider lyrics from list"
            )
        )

        // For a Latin-script track, the old hardcoded preference ranked ytm_line first.
        assertEquals("ytm_line", MusicLyricsFormatter.liriQoProviderOrder(pulang).first())
        val chosen = MusicLyricsFormatter.chooseLiriQoCandidate(candidates, metadata, pulang)
        assertEquals("netease", chosen?.provider)
        val record = chosen?.let { MusicLyricsFormatter.toMusicLyricsRecord(metadata, it, pulang) }
        assertEquals("Lyrics selected by LiriQo primary", record?.plainLyrics)
    }

    @Test
    fun selectsOnlyCandidatesWithMatchingTrackAndArtist() {
        val selected = MusicLyricsFormatter.bestMatchIndex(
            listOf(
                LyricsSearchCandidate(0, "Song Title", "Wrong Artist", 180.0),
                LyricsSearchCandidate(1, "Song Title", "Artist Name", 181.0)
            ),
            track()
        )
        assertEquals(1, selected)
        assertNull(
            MusicLyricsFormatter.bestMatchIndex(
                listOf(LyricsSearchCandidate(0, "Song Title", "Wrong Artist", 180.0)),
                track()
            )
        )
    }

    @Test
    fun extractsYoutubeVideoIdFromSupportedTrackUrls() {
        assertEquals("abcdefghijk", MusicLyricsFormatter.youtubeVideoId(
            "https://www.youtube.com/watch?v=abcdefghijk"
        ))
        assertEquals("abcdefghijk", MusicLyricsFormatter.youtubeVideoId(
            "https://youtu.be/abcdefghijk?t=30"
        ))
        assertEquals("abcdefghijk", MusicLyricsFormatter.youtubeVideoId(
            "https://music.youtube.com/watch?v=abcdefghijk"
        ))
        assertNull(MusicLyricsFormatter.youtubeVideoId("https://example.com/watch?v=abcdefghijk"))
    }

    @Test
    fun prioritizesPetitLyricsForJapaneseAndUsesBroaderSourcesForOtherLanguages() {
        val japanese = track(title = "アイドル", artist = "YOASOBI")
        assertTrue(MusicLyricsFormatter.containsJapaneseScript(japanese.title))
        assertEquals("petitlyrics", MusicLyricsFormatter.liriQoProviderOrder(japanese).first())
        assertEquals(
            "ytm_line",
            MusicLyricsFormatter.liriQoProviderOrder(track(title = "Pulang", artist = "Insomniacks")).first()
        )
        assertEquals("[00:12.34]", MusicLyricsFormatter.formatLrcTimestamp(12_345.0))
    }

    @Test
    fun choosesPetitLyricsForJapaneseTracksAndPreservesProviderAttribution() {
        val japanese = track(title = "アイドル", artist = "YOASOBI")
        val metadata = LiriQoMetadata("アイドル", "YOASOBI", "THE BOOK 3", 210.0)
        val candidates = listOf(
            LiriQoCandidate(
                provider = "petitlyrics",
                upstreamProvider = "PetitLyrics",
                timed = listOf(LiriQoTimedLine(12_345.0, "Japanese line"))
            ),
            LiriQoCandidate(
                provider = "ytm_line",
                upstreamProvider = "LyricFind",
                plain = "YouTube Music line"
            )
        )
        val chosen = MusicLyricsFormatter.chooseLiriQoCandidate(candidates, metadata, japanese)
        assertEquals("petitlyrics", chosen?.provider)
        val record = chosen?.let { MusicLyricsFormatter.toMusicLyricsRecord(metadata, it, japanese) }
        assertEquals("PetitLyrics (LiriQo)", record?.providerName)
        assertEquals("[00:12.34]Japanese line", record?.syncedLyrics)
        assertEquals("Japanese line", record?.plainLyrics)
        assertEquals("THE BOOK 3", record?.albumName)
    }

    @Test
    fun rejectsProviderMetadataThatDoesNotMatchRequestedTrack() {
        val japanese = track(title = "アイドル", artist = "YOASOBI")
        val wrongMetadata = LiriQoMetadata("Different Song", "Wrong Artist", durationSeconds = 210.0)
        val wrongCandidate = listOf(LiriQoCandidate(provider = "petitlyrics", plain = "Wrong lyrics"))
        assertNull(MusicLyricsFormatter.chooseLiriQoCandidate(wrongCandidate, wrongMetadata, japanese))
    }

    @Test
    fun acceptsRomanizedMetadataForJapaneseYoutubeVideoMatches() {
        val japanese = track(title = "アイドル", artist = "YOASOBI")
        val romanizedMetadata = LiriQoMetadata("Idol", "YOASOBI")
        val candidate = LiriQoCandidate(provider = "ytm_line", plain = "Matched line")
        val chosen = MusicLyricsFormatter.chooseLiriQoCandidate(
            listOf(candidate), romanizedMetadata, japanese
        )
        val record = chosen?.let {
            MusicLyricsFormatter.toMusicLyricsRecord(romanizedMetadata, it, japanese)
        }
        assertEquals("Idol", record?.trackName)
        assertEquals("ytm_line", record?.providerId)
    }

    @Test
    fun doesNotRelaxCrossScriptMatchingWithoutYoutubeVideoIdentity() {
        val japaneseWithoutVideo = track(
            title = "アイドル",
            artist = "YOASOBI",
            url = "https://example.com/song"
        )
        val romanizedMetadata = LiriQoMetadata("Idol", "YOASOBI")
        assertNull(
            MusicLyricsFormatter.chooseLiriQoCandidate(
                listOf(LiriQoCandidate(provider = "ytm_line", plain = "Line")),
                romanizedMetadata,
                japaneseWithoutVideo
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
