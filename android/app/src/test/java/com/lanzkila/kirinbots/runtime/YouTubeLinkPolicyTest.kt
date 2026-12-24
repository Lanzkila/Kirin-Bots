package com.lanzkila.kirinbots.runtime

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Assert.assertThrows
import org.junit.Test

class YouTubeLinkPolicyTest {
    @Test
    fun normalizesStandardAndMusicWatchUrls() {
        val expected = "https://www.youtube.com/watch?v=abcdefghijk"
        assertEquals(expected, YouTubeLinkPolicy.parse(expected).canonicalUrl)
        assertEquals(expected, YouTubeLinkPolicy.parse("https://music.youtube.com/watch?v=abcdefghijk").canonicalUrl)
    }

    @Test
    fun acceptsShortsLiveEmbedAndShortDomainLinks() {
        assertEquals("abcdefghijk", YouTubeLinkPolicy.parse("https://youtu.be/abcdefghijk?t=30").videoId)
        assertEquals("abcdefghijk", YouTubeLinkPolicy.parse("https://www.youtube.com/shorts/abcdefghijk").videoId)
        assertTrue(YouTubeLinkPolicy.parse("https://www.youtube.com/live/abcdefghijk").isLivePath)
        assertEquals("abcdefghijk", YouTubeLinkPolicy.parse("https://www.youtube.com/embed/abcdefghijk").videoId)
    }

    @Test
    fun rejectsNonHttpsUnknownHostsCredentialsAndPorts() {
        listOf(
            "http://www.youtube.com/watch?v=abcdefghijk",
            "https://youtube.com.evil.test/watch?v=abcdefghijk",
            "https://user:pass@youtube.com/watch?v=abcdefghijk",
            "https://youtube.com:443/watch?v=abcdefghijk"
        ).forEach { input ->
            assertThrows(IllegalArgumentException::class.java) { YouTubeLinkPolicy.parse(input) }
        }
    }

    @Test
    fun rejectsChannelPlaylistAndMalformedVideoIds() {
        listOf(
            "https://www.youtube.com/@channel",
            "https://www.youtube.com/playlist?list=PL123",
            "https://www.youtube.com/watch?v=too-short"
        ).forEach { input ->
            assertThrows(IllegalArgumentException::class.java) { YouTubeLinkPolicy.parse(input) }
        }
        assertFalse(YouTubeLinkPolicy.parse("https://www.youtube.com/watch?v=abcdefghijk").isLivePath)
    }
}
