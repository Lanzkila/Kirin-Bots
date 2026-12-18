package com.lanzkila.kirinbots.media

import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class ServerMusicPlaybackSupportTest {
    @Test
    fun detectsLibopusEncoderFromFfmpegEncoderTable() {
        val output = """
            Encoders:
             A..... aac                  AAC
             A..... libopus              libopus Opus
        """.trimIndent()

        assertTrue(hasFfmpegEncoder(output, "libopus"))
        assertTrue(hasFfmpegEncoder(output, "AAC"))
        assertFalse(hasFfmpegEncoder(output, "libvorbis"))
    }

    @Test
    fun rejectsBlankOrInvalidEncoderNames() {
        assertFalse(hasFfmpegEncoder("", "libopus"))
        assertFalse(hasFfmpegEncoder(" A..... libopus Opus", ""))
    }

    @Test
    fun detectsHttpAndHttpsAsExactProtocolEntries() {
        val output = """
            Input:
            http
            https
            httpproxy
            Output:
            file
        """.trimIndent()

        assertTrue(hasFfmpegProtocol(output, "http"))
        assertTrue(hasFfmpegProtocol(output, "https"))
        assertFalse(hasFfmpegProtocol(output, "ftp"))
        assertFalse(hasFfmpegProtocol(output, "http-proxy"))
    }

    @Test
    fun doesNotTreatProtocolNamesAsSubstrings() {
        val output = "httpproxy\nhttps"
        assertFalse(hasFfmpegProtocol(output, "http"))
        assertTrue(hasFfmpegProtocol(output, "https"))
    }
}
