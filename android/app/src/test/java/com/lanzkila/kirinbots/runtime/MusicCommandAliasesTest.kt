package com.lanzkila.kirinbots.runtime

import org.junit.Assert.assertEquals
import org.junit.Test

class MusicCommandAliasesTest {
    @Test
    fun mapsEveryOriginalShortMusicSlashAlias() {
        val expected = mapOf(
            "j" to "join",
            "p" to "play",
            "u" to "pause",
            "r" to "resume",
            "k" to "skip",
            "s" to "stop",
            "q" to "queue",
            "l" to "loop",
            "n" to "nowplaying"
        )

        expected.forEach { (alias, command) ->
            assertEquals(command, MusicCommandAliases.canonical(alias))
        }
    }

    @Test
    fun keepsFullCommandNamesUnchanged() {
        listOf("join", "play", "pause", "resume", "skip", "stop", "queue", "loop", "nowplaying")
            .forEach { assertEquals(it, MusicCommandAliases.canonical(it)) }
    }

    @Test
    fun handlesAliasCaseInsensitively() {
        assertEquals("play", MusicCommandAliases.canonical("P"))
        assertEquals("join", MusicCommandAliases.canonical("J"))
    }
}
