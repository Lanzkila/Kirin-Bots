package com.lanzkila.kirinbots.media

import org.junit.Assert.assertEquals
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
    fun identifiesExplicitTlsBackendConfigureFlags() {
        assertEquals("OpenSSL", detectFfmpegTlsBackends("configuration: --enable-openssl --disable-gnutls"))
        assertEquals(
            "GnuTLS, mbedTLS",
            detectFfmpegTlsBackends("configuration: --enable-gnutls --enable-mbedtls")
        )
        assertEquals(
            "No TLS backend flag reported",
            detectFfmpegTlsBackends("configuration: --disable-openssl --disable-gnutls")
        )
        assertEquals("Not reported", detectFfmpegTlsBackends(""))
    }

    @Test
    fun playbackReadinessRequiresRegisteredHttpsProtocol() {
        val base = ServerMusicPlaybackSupport(
            ytDlpVersion = "2026.12.13",
            ffmpegVersion = "n8.1.3",
            ffmpegKitApiVersion = "8.1",
            ytDlpAvailable = true,
            ffmpegExecutionAvailable = true,
            opusEncoderAvailable = true,
            httpProtocolAvailable = true,
            httpsProtocolAvailable = false,
            tlsBackendSummary = "No TLS backend flag reported"
        )
        assertFalse(base.isReady)
        assertTrue(base.copy(
            httpsProtocolAvailable = true,
            tlsBackendSummary = "GnuTLS"
        ).isReady)
    }

    @Test
    fun doesNotTreatProtocolNamesAsSubstrings() {
        val output = "httpproxy\nhttps"
        assertFalse(hasFfmpegProtocol(output, "http"))
        assertTrue(hasFfmpegProtocol(output, "https"))
    }
}
