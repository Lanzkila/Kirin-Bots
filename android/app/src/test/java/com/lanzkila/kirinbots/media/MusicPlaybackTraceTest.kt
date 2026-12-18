package com.lanzkila.kirinbots.media

import org.junit.Assert.assertEquals
// import org.junit.Assert.assertFalse // Retained for the previous assertion below.
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class MusicPlaybackTraceTest {
    @Test
    fun recordsStageDurationsAndEmitsSteadyStateAfterFiftyKoeFrames() {
        val start = 5_000_000_000L
        val trace = MusicPlaybackTrace(generation = 7L, startedAtNanos = start)

        trace.mark(MusicPlaybackStage.RESOLVER_STARTED, start + 50_000_000L)
        trace.mark(MusicPlaybackStage.RESOLVER_COMPLETED, start + 250_000_000L)
        trace.mark(MusicPlaybackStage.FFMPEG_SESSION_STARTED, start + 300_000_000L)
        trace.mark(MusicPlaybackStage.FIRST_OGG_PAGE, start + 500_000_000L)
        trace.mark(MusicPlaybackStage.FIRST_OPUS_PACKET_QUEUED, start + 520_000_000L)

        repeat(49) { index ->
            assertNull(
                trace.recordKoeFrameAccepted(
                    start + 600_000_000L + index * 20_000_000L
                )
            )
        }

        val summary = trace.recordKoeFrameAccepted(start + 1_600_000_000L)

        assertNotNull(summary)
        assertTrue(trace.isComplete)
        assertTrue(summary!!.contains("gen=7"))
        assertTrue(summary.contains("outcome=steady"))
        assertTrue(summary.contains("accepted_frames=50"))
        assertTrue(summary.contains("selected_to_first_koe_ms=600"))
        assertTrue(summary.contains("resolve_ms=200"))
        assertTrue(summary.contains("selected_to_resolve_ms=250"))
        assertTrue(summary.contains("resolve_to_ffmpeg_ms=50"))
        assertTrue(summary.contains("ffmpeg_to_first_ogg_ms=200"))
        assertTrue(summary.contains("first_ogg_to_packet_ms=20"))
        assertTrue(summary.contains("packet_to_koe_ms=80"))
        assertTrue(summary.contains("selected_to_50_frames_ms=1600"))
        // Previous check retained: assertFalse(summary.contains("fallback_download=incomplete"))
        assertTrue(summary.contains("fallback_download=not-used"))
    }

    @Test
    fun recordsFallbackDownloadDurationInPartialSummary() {
        val start = 1_000_000_000L
        val trace = MusicPlaybackTrace(generation = 3L, startedAtNanos = start)

        trace.mark(MusicPlaybackStage.RESOLVER_STARTED, start + 10_000_000L)
        trace.mark(MusicPlaybackStage.RESOLVER_COMPLETED, start + 110_000_000L)
        trace.mark(MusicPlaybackStage.FALLBACK_DOWNLOAD_STARTED, start + 120_000_000L)
        trace.mark(MusicPlaybackStage.FALLBACK_DOWNLOAD_COMPLETED, start + 820_000_000L)
        trace.recordKoeFrameAccepted(start + 900_000_000L)

        val summary = trace.finish("playback-complete")

        assertNotNull(summary)
        assertTrue(summary!!.contains("outcome=playback-complete"))
        assertTrue(summary.contains("accepted_frames=1"))
        assertTrue(summary.contains("fallback_download=700ms"))
        assertTrue(summary.contains("selected_to_first_koe_ms=900"))
    }

    @Test
    fun keepsFirstTimestampAndEmitsSummaryOnlyOnce() {
        val start = 2_000_000_000L
        val trace = MusicPlaybackTrace(generation = 1L, startedAtNanos = start)

        trace.mark(MusicPlaybackStage.RESOLVER_STARTED, start + 10_000_000L)
        trace.mark(MusicPlaybackStage.RESOLVER_STARTED, start + 90_000_000L)
        trace.recordKoeFrameAccepted(start + 500_000_000L)

        val summary = trace.finish("short-track")

        assertNotNull(summary)
        assertTrue(summary!!.contains("resolve_ms=n/a"))
        assertTrue(summary.contains("selected_to_first_koe_ms=500"))
        assertTrue(trace.isComplete)
        assertNull(trace.finish("duplicate-finish"))
        assertNull(trace.recordKoeFrameAccepted(start + 600_000_000L))
        assertTrue(summary.contains("fallback_download=not-used"))
        assertEquals(1L, trace.generation)
    }
}
