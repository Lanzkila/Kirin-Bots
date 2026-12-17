package com.lanzkila.kirinbots.media

import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class YtDlpAutoUpdaterTest {
    @Test
    fun comparesDateBasedYtDlpVersionsNumerically() {
        assertTrue(isNewerYtDlpVersion("2026.12.12", "2026.10.26"))
        assertFalse(isNewerYtDlpVersion("2026.10.26", "2026.12.12"))
        assertFalse(isNewerYtDlpVersion("2026.12.12", "2026.12.12"))
        assertFalse(isNewerYtDlpVersion("nightly", "2026.10.26"))
    }

    @Test
    fun acceptsOnlyTheUniversalWheelForTheReleaseVersion() {
        val release = JSONObject(
            """
            {
              "info": {"version": "2026.12.12", "requires_python": ">=3.10"},
              "urls": [
                {
                  "filename": "yt_dlp-2026.12.12-cp311-cp311-android_aarch64.whl",
                  "url": "https://files.pythonhosted.org/packages/cp311.whl",
                  "yanked": false,
                  "size": 1000,
                  "digests": {"sha256": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"}
                },
                {
                  "filename": "yt_dlp-2026.12.12-py3-none-any.whl",
                  "url": "https://files.pythonhosted.org/packages/yt_dlp.whl",
                  "yanked": false,
                  "requires_python": ">=3.10",
                  "size": 3200000,
                  "digests": {"sha256": "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"}
                }
              ]
            }
            """.trimIndent()
        )

        val wheel = selectYtDlpWheel(release, "3.11.11")

        assertEquals("2026.12.12", wheel.version)
        assertEquals("yt_dlp-2026.12.12-py3-none-any.whl", wheel.filename)
        assertEquals("b".repeat(64), wheel.sha256)
        assertEquals(3_200_000L, wheel.sizeBytes)
    }

    @Test
    fun rejectsYankedOrUntrustedWheels() {
        val yanked = releaseJson(yanked = true, url = "https://files.pythonhosted.org/yt_dlp.whl")
        assertFalse(runCatching { selectYtDlpWheel(yanked, "3.11.11") }.isSuccess)

        val untrusted = releaseJson(yanked = false, url = "https://example.com/yt_dlp.whl")
        assertFalse(runCatching { selectYtDlpWheel(untrusted, "3.11.11") }.isSuccess)
    }

    @Test
    fun enforcesWheelPythonCompatibility() {
        assertTrue(isPythonRequirementCompatible("3.11.11", ">=3.10,<4"))
        assertFalse(isPythonRequirementCompatible("3.9.18", ">=3.10"))
        assertFalse(isPythonRequirementCompatible("3.11.11", ">=3.12"))
        assertFalse(isPythonRequirementCompatible("unknown", ">=3.10"))
    }

    @Test
    fun parsesVersionFromActualFfmpegCommandOutput() {
        val output = """
            ffmpeg version n8.1.9 Copyright (c) FFmpeg developers
            built with Android clang
        """.trimIndent()

        assertEquals("n8.1.9", parseFfmpegVersionOutput(output))
        assertEquals(null, parseFfmpegVersionOutput("FFmpeg runtime unavailable"))
    }

    private fun releaseJson(yanked: Boolean, url: String): JSONObject =
        JSONObject(
            """
            {
              "info": {"version": "2026.12.12", "requires_python": ">=3.10"},
              "urls": [{
                "filename": "yt_dlp-2026.12.12-py3-none-any.whl",
                "url": "$url",
                "yanked": $yanked,
                "requires_python": ">=3.10",
                "size": 3200000,
                "digests": {"sha256": "cccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccc"}
              }]
            }
            """.trimIndent()
        )
}
