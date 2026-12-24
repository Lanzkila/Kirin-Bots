package com.lanzkila.kirinbots.runtime

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class MusicPrefixCommandsTest {
    @Test
    fun parsesTheOriginalShortAndLongTextAliases() {
        val expected = mapOf(
            "p song name" to "playdirect",
            "ps song name" to "playselect",
            "j" to "join",
            "u" to "pause",
            "r" to "resume",
            "k" to "skip",
            "s" to "stop",
            "q" to "queue",
            "l" to "loop",
            "n" to "nowplaying",
            "b" to "back",
            "v 125" to "volume",
            "hist" to "history",
            "fav" to "favorites",
            "mstats" to "musicstats",
            "eq vocal" to "equalizer",
            "karaoke on" to "karaoke",
            "filter nightcore" to "filter",
            "247 on" to "247",
            "lyrics" to "lyrics",
            "lyric" to "lyrics",
            "lirik" to "lyrics",
            "yt https://youtu.be/abcdefghijk" to "youtube"
        )
        expected.forEach { (input, command) ->
            assertEquals(command, MusicPrefixCommands.parse("~$input", "~")?.name)
        }
    }

    @Test
    fun parsesCustomPrefixAndArguments() {
        assertEquals(
            ParsedMusicPrefixCommand("playdirect", "song title"),
            MusicPrefixCommands.parse("!!p song title", "!!")
        )
    }

    @Test
    fun detectsAndValidatesPrefixChangeSyntax() {
        assertEquals("!!", MusicPrefixCommands.prefixChange("~ ke !!", "~"))
        assertNull(MusicPrefixCommands.prefixChange("~ ke abc", "~"))
        assertNull(MusicPrefixCommands.prefixChange("~ ke /", "~"))
        assertTrue(MusicPrefixCommands.isValidPrefix("="))
    }

    @Test
    fun parsesEqualsWhenItIsTheSavedGuildPrefix() {
        assertEquals(
            ParsedMusicPrefixCommand("playdirect", "song title"),
            MusicPrefixCommands.parse("=p song title", "=")
        )
        assertEquals("=", MusicPrefixCommands.prefixChange("~ ke =", "~"))
        assertNull(MusicPrefixCommands.parse("~p song title", "="))
    }

    @Test
    fun nonLiveFallbackIsAllowedOnlyBeforeAnyAudioFrame() {
        assertTrue(MusicStreamingFallbackPolicy.canUseDownloadFallback(isLive = false, emittedFrames = 0L))
        assertFalse(MusicStreamingFallbackPolicy.canUseDownloadFallback(isLive = false, emittedFrames = 1L))
        assertFalse(MusicStreamingFallbackPolicy.canUseDownloadFallback(isLive = true, emittedFrames = 0L))
    }

    @Test
    fun ignoresMessagesThatDoNotUseTheGuildPrefix() {
        assertNull(MusicPrefixCommands.parse("hello", "~"))
        assertNull(MusicPrefixCommands.parse("~unknown command", "~"))
    }
}
