package com.lanzkila.kirinbots.runtime

import org.junit.Assert.assertEquals
import org.junit.Assert.assertThrows
import org.junit.Test

class PresencePolicyTest {
    @Test
    fun normalizesWhitespaceWithoutChangingValidText() {
        assertEquals(
            "Kirin Bots Presence",
            PresencePolicy.normalizeText("  Kirin   Bots\nPresence  ")
        )
    }

    @Test
    fun rejectsBlankAndControlCharacterText() {
        assertThrows(IllegalArgumentException::class.java) {
            PresencePolicy.normalizeText(" \n\t ")
        }
        assertThrows(IllegalArgumentException::class.java) {
            PresencePolicy.normalizeText("Kirin\u0000Bots")
        }
    }

    @Test
    fun validatesActivityLengthByUnicodeCodePoint() {
        val accepted = "😀".repeat(PresencePolicy.MAX_ACTIVITY_LENGTH)
        assertEquals(accepted, PresencePolicy.normalizeText(accepted))

        val rejected = "😀".repeat(PresencePolicy.MAX_ACTIVITY_LENGTH + 1)
        assertThrows(IllegalArgumentException::class.java) {
            PresencePolicy.normalizeText(rejected)
        }
    }

    @Test
    fun validatesAutoIntervalBounds() {
        assertEquals(30, PresencePolicy.normalizeInterval(30))
        assertEquals(45, PresencePolicy.normalizeInterval(45))
        assertEquals(3_600, PresencePolicy.normalizeInterval(3_600))

        assertThrows(IllegalArgumentException::class.java) {
            PresencePolicy.normalizeInterval(29)
        }
        assertThrows(IllegalArgumentException::class.java) {
            PresencePolicy.normalizeInterval(3_601)
        }
    }

    @Test
    fun manualModeAlwaysUsesTheSavedManualActivity() {
        val manual = PresenceActivity(PresenceActivityType.COMPETING, "Kirin Bots")
        val result = PresencePolicy.resolve(
            config = PresenceConfig(mode = PresenceMode.MANUAL, manual = manual),
            music = MusicPresenceSnapshot(MusicPresenceState.RECONNECTING, "Ignored"),
            rotationIndex = 2
        )

        assertEquals(manual, result.activity)
        assertEquals("manual", result.source)
        assertEquals(MusicPresenceState.IDLE, result.runtimeState)
    }

    @Test
    fun autoModeMapsAllMusicAndVoiceRuntimeOverrides() {
        val config = PresenceConfig(mode = PresenceMode.AUTO)

        val playing = PresencePolicy.resolve(
            config,
            MusicPresenceSnapshot(MusicPresenceState.PLAYING, "A track"),
            0
        )
        assertEquals(PresenceActivity(PresenceActivityType.LISTENING, "A track"), playing.activity)
        assertEquals("runtime", playing.source)

        val paused = PresencePolicy.resolve(
            config,
            MusicPresenceSnapshot(MusicPresenceState.PAUSED),
            0
        )
        assertEquals(PresenceActivity(PresenceActivityType.PLAYING, "Music • Paused"), paused.activity)

        val buffering = PresencePolicy.resolve(
            config,
            MusicPresenceSnapshot(MusicPresenceState.BUFFERING),
            0
        )
        assertEquals(PresenceActivity(PresenceActivityType.PLAYING, "Music • Loading"), buffering.activity)

        val reconnecting = PresencePolicy.resolve(
            config,
            MusicPresenceSnapshot(MusicPresenceState.RECONNECTING),
            0
        )
        assertEquals(PresenceActivity(PresenceActivityType.WATCHING, "Voice Connection"), reconnecting.activity)
    }

    @Test
    fun idleAutoModeRotatesThroughTheReferenceActivityList() {
        val config = PresenceConfig(mode = PresenceMode.AUTO)
        PresencePolicy.AUTO_ACTIVITIES.forEachIndexed { index, expected ->
            val result = PresencePolicy.resolve(
                config,
                MusicPresenceSnapshot(MusicPresenceState.IDLE),
                index
            )
            assertEquals(expected, result.activity)
            assertEquals("auto", result.source)
        }

        assertEquals(
            PresencePolicy.AUTO_ACTIVITIES.first(),
            PresencePolicy.resolve(
                config,
                MusicPresenceSnapshot(MusicPresenceState.IDLE),
                PresencePolicy.AUTO_ACTIVITIES.size
            ).activity
        )
    }
}
