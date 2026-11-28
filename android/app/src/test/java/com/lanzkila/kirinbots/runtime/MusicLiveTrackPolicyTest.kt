package com.lanzkila.kirinbots.runtime

import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class MusicLiveTrackPolicyTest {
    @Test
    fun allowsLiveAudioOnlyWhenTheUserSuppliesADirectUrl() {
        assertTrue(MusicLiveTrackPolicy.shouldInclude(isLive = true, directUrlRequest = true))
        assertFalse(MusicLiveTrackPolicy.shouldInclude(isLive = true, directUrlRequest = false))
    }

    @Test
    fun keepsNormalRecordingsForDirectAndSearchRequests() {
        assertTrue(MusicLiveTrackPolicy.shouldInclude(isLive = false, directUrlRequest = true))
        assertTrue(MusicLiveTrackPolicy.shouldInclude(isLive = false, directUrlRequest = false))
    }
}
