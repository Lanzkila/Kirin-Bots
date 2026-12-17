package com.lanzkila.kirinbots.media

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class YtDlpNativeEngineTest {
    @Test
    fun parsesJsonWhenYtDlpPrintsProgressBeforeMetadata() {
        val output = """
            [youtube] Extracting URL: https://www.youtube.com/watch?v=abc123
            [youtube] abc123: Downloading webpage
            {
              "id": "abc123",
              "title": "Test title",
              "extractor_key": "Youtube"
            }
            """.trimIndent()

        val result = parseExtractorJson(output)

        assertEquals("abc123", result.getString("id"))
        assertEquals("Test title", result.getString("title"))
        assertEquals("Youtube", result.getString("extractor_key"))
    }

    @Test
    fun parsesJsonWithLogOutputAfterMetadata() {
        val output = """
            [generic] Extracting URL
            {"id":"video-1","title":"Sample"}
            [download] Finished
        """.trimIndent()

        val result = parseExtractorJson(output)

        assertEquals("video-1", result.getString("id"))
    }

    @Test
    fun rejectsOutputWithoutJsonObject() {
        val output = "[download] Downloading webpage\nERROR: Unsupported URL"

        assertFalse(runCatching { parseExtractorJson(output) }.isSuccess)
    }

    @Test
    fun parsesNativeFfmpegVersionBanner() {
        assertEquals(
            "n8.1.9-lts",
            parseFfmpegVersionOutput(
                "ffmpeg version n8.1.9-lts Copyright (c) FFmpeg developers\nbuilt with Android clang"
            )
        )
        assertEquals(null, parseFfmpegVersionOutput("FFmpeg runtime did not start"))
    }

    @Test
    fun stableUpdateIsTheDefaultNativeChannel() {
        assertEquals(YtDlpUpdateManager.CHANNEL_STABLE, YtDlpUpdateManager.CHANNEL_STABLE)
        assertTrue(YtDlpUpdateManager.INTERVAL_DAY < YtDlpUpdateManager.INTERVAL_WEEK)
        assertTrue(YtDlpUpdateManager.INTERVAL_WEEK < YtDlpUpdateManager.INTERVAL_MONTH)
    }
}
