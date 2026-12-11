package com.lanzkila.kirinbots.runtime

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class MusicVoiceReconnectPolicyTest {
    @Test
    fun retriesUseBoundedIncreasingDelays() {
        assertEquals(6, MusicVoiceReconnectPolicy.maxAttempts)
        assertEquals(1_000L, MusicVoiceReconnectPolicy.delayBeforeAttempt(1))
        assertEquals(2_000L, MusicVoiceReconnectPolicy.delayBeforeAttempt(2))
        assertEquals(4_000L, MusicVoiceReconnectPolicy.delayBeforeAttempt(3))
        assertEquals(8_000L, MusicVoiceReconnectPolicy.delayBeforeAttempt(4))
        assertEquals(12_000L, MusicVoiceReconnectPolicy.delayBeforeAttempt(5))
        assertEquals(20_000L, MusicVoiceReconnectPolicy.delayBeforeAttempt(6))
        assertNull(MusicVoiceReconnectPolicy.delayBeforeAttempt(0))
        assertNull(MusicVoiceReconnectPolicy.delayBeforeAttempt(7))
    }

    @Test
    fun resumePositionIncludesTheLastAcceptedOpusFrames() {
        assertEquals(
            42L,
            MusicVoiceReconnectPolicy.resumePositionSeconds(
                positionOffsetSeconds = 40L,
                deliveredFrames = 100L
            )
        )
    }

    @Test
    fun resumePositionClampsNegativeInputsAndPreservesSubsecondProgress() {
        assertEquals(
            7L,
            MusicVoiceReconnectPolicy.resumePositionSeconds(
                positionOffsetSeconds = 7L,
                deliveredFrames = -10L
            )
        )
        assertEquals(
            12L,
            MusicVoiceReconnectPolicy.resumePositionSeconds(
                positionOffsetSeconds = 10L,
                deliveredFrames = 125L
            )
        )
    }

    @Test
    fun resumePositionDoesNotOverflowForLargeOffsetsAndFrameCounts() {
        assertEquals(
            Long.MAX_VALUE,
            MusicVoiceReconnectPolicy.resumePositionSeconds(
                positionOffsetSeconds = Long.MAX_VALUE - 1L,
                deliveredFrames = 100L
            )
        )
        assertEquals(
            Long.MAX_VALUE / 50L,
            MusicVoiceReconnectPolicy.resumePositionSeconds(
                positionOffsetSeconds = 0L,
                deliveredFrames = Long.MAX_VALUE
            )
        )
        assertEquals(
            Long.MAX_VALUE,
            MusicVoiceReconnectPolicy.resumePositionSeconds(
                positionOffsetSeconds = 0L,
                deliveredFrames = Long.MAX_VALUE,
                frameDurationMillis = Long.MAX_VALUE
            )
        )
        assertTrue(MusicVoiceReconnectPolicy.maxAttempts < 10)
    }
}
