package com.lanzkila.kirinbots.runtime

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class MusicQueueTitlePolicyTest {
    @Test
    fun shortTitlesRemainUnchangedWithoutRevealAction() {
        val title = "Lagu pendek"

        assertEquals(title, MusicQueueTitlePolicy.preview(title))
        assertFalse(MusicQueueTitlePolicy.needsReveal(title))
    }

    @Test
    fun longTitlesAreLimitedToFiftySixCodePoints() {
        val title = "A".repeat(120)
        val preview = MusicQueueTitlePolicy.preview(title)

        assertEquals(56, preview.codePointCount(0, preview.length))
        assertTrue(preview.endsWith("…"))
        assertTrue(MusicQueueTitlePolicy.needsReveal(title))
    }

    @Test
    fun previewDoesNotSplitSurrogatePairs() {
        val title = "😀".repeat(60)
        val preview = MusicQueueTitlePolicy.preview(title)

        assertEquals("😀".repeat(55) + "…", preview)
        assertEquals(56, preview.codePointCount(0, preview.length))
    }

    @Test
    fun fingerprintIsStableAndChangesWhenQueueIdentityChanges() {
        val track = MusicTrack(
            id = "yt-123",
            url = "https://www.youtube.com/watch?v=123",
            title = "Tajuk lagu yang panjang",
            durationSeconds = 240.0,
            requesterId = "123456789012345678",
            requestId = "request-1"
        )

        assertEquals(
            MusicQueueTitlePolicy.fingerprint(track),
            MusicQueueTitlePolicy.fingerprint(track.copy())
        )
        assertNotEquals(
            MusicQueueTitlePolicy.fingerprint(track),
            MusicQueueTitlePolicy.fingerprint(track.copy(title = "Tajuk lain"))
        )
        assertNotEquals(
            MusicQueueTitlePolicy.fingerprint(track),
            MusicQueueTitlePolicy.fingerprint(track.copy(requestId = "request-2"))
        )
    }

    @Test
    fun markdownEscapingPreventsMentionsAndFormattingFromLeakingIntoQueueText() {
        assertEquals(
            "@\u200Beveryone \\*tajuk\\*",
            MusicQueueTitlePolicy.escapeMarkdown("@everyone *tajuk*")
        )
        assertEquals("tajuk seterusnya", MusicQueueTitlePolicy.escapeMarkdown("tajuk\nseterusnya"))
    }
}
