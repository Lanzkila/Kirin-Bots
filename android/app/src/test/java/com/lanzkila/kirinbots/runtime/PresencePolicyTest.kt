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
    fun autoModeTemporarilyReflectsTypingMessagesAndMusicRequests() {
        val config = PresenceConfig(mode = PresenceMode.AUTO)
        val typing = PresencePolicy.chatActivity(PresenceChatKind.TYPING)!!
        val message = PresencePolicy.chatActivity(PresenceChatKind.MESSAGE)!!
        val song = PresencePolicy.chatActivity(PresenceChatKind.MUSIC_REQUEST, " YOASOBI  -  Idol ")!!

        val typingResult = PresencePolicy.resolve(config, MusicPresenceSnapshot(), 1, typing)
        assertEquals(PresenceActivity(PresenceActivityType.WATCHING, "Discord Chat"), typingResult.activity)
        assertEquals("chat", typingResult.source)

        val messageResult = PresencePolicy.resolve(config, MusicPresenceSnapshot(), 1, message)
        assertEquals(PresenceActivity(PresenceActivityType.PLAYING, "Discord Chat"), messageResult.activity)
        assertEquals("chat", messageResult.source)

        val musicRequest = PresencePolicy.resolve(config, MusicPresenceSnapshot(), 1, song)
        assertEquals(PresenceActivity(PresenceActivityType.LISTENING, "YOASOBI - Idol"), musicRequest.activity)
        assertEquals("chat", musicRequest.source)
    }

    @Test
    fun voiceReconnectAndMusicPlaybackKeepTheirPriorityOverOrdinaryChat() {
        val config = PresenceConfig(mode = PresenceMode.AUTO)
        val typing = PresencePolicy.chatActivity(PresenceChatKind.TYPING)!!
        val music = MusicPresenceSnapshot(MusicPresenceState.PLAYING, "Current Song")
        assertEquals(
            PresenceActivity(PresenceActivityType.LISTENING, "Current Song"),
            PresencePolicy.resolve(config, music, 0, typing).activity
        )
        assertEquals(
            PresenceActivity(PresenceActivityType.WATCHING, "Voice Connection"),
            PresencePolicy.resolve(
                config,
                MusicPresenceSnapshot(MusicPresenceState.RECONNECTING),
                0,
                typing
            ).activity
        )
    }

    @Test
    fun musicRequestActivityOverridesPlayingMusicButNotVoiceReconnect() {
        val config = PresenceConfig(mode = PresenceMode.AUTO)
        val request = PresencePolicy.chatActivity(
            PresenceChatKind.MUSIC_REQUEST,
            "https://www.youtube.com/playlist?list=PL123456789"
        )!!
        assertEquals(
            PresenceActivity(PresenceActivityType.LISTENING, "YouTube Playlist"),
            PresencePolicy.resolve(config, MusicPresenceSnapshot(MusicPresenceState.PLAYING, "Current Song"), 0, request).activity
        )
        assertEquals(
            PresenceActivity(PresenceActivityType.LISTENING, "YouTube Music"),
            PresencePolicy.chatActivity(PresenceChatKind.MUSIC_REQUEST, "https://youtu.be/abcdefghi")!!.activity
        )
    }

    @Test
    fun manualPresenceCannotBeOverriddenByChatActivity() {
        val manual = PresenceActivity(PresenceActivityType.COMPETING, "Kirin Tournament")
        val result = PresencePolicy.resolve(
            PresenceConfig(mode = PresenceMode.MANUAL, manual = manual),
            MusicPresenceSnapshot(MusicPresenceState.PLAYING, "Ignored"),
            0,
            PresencePolicy.chatActivity(PresenceChatKind.MESSAGE)
        )
        assertEquals(manual, result.activity)
        assertEquals("manual", result.source)
        assertEquals(8_000L, PresenceChatKind.TYPING.defaultDurationMillis)
        assertEquals(6_000L, PresenceChatKind.MESSAGE.defaultDurationMillis)
        assertEquals(15_000L, PresenceChatKind.MUSIC_REQUEST.defaultDurationMillis)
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
