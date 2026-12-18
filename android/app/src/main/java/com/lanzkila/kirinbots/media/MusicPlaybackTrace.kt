package com.lanzkila.kirinbots.media

internal enum class MusicPlaybackStage {
    RESOLVER_STARTED,
    RESOLVER_COMPLETED,
    FFMPEG_SESSION_STARTED,
    FIRST_OGG_PAGE,
    FIRST_OPUS_PACKET_QUEUED,
    FIRST_KOE_FRAME_ACCEPTED,
    STEADY_STATE_50_FRAMES,
    FALLBACK_DOWNLOAD_STARTED,
    FALLBACK_DOWNLOAD_COMPLETED
}

/**
 * Bounded, per-track startup timing. Uses the monotonic nanoTime clock and stores
 * only stage timestamps and a frame count; it never stores source URLs or headers.
 */
internal class MusicPlaybackTrace(
    internal val generation: Long,
    private val startedAtNanos: Long = System.nanoTime(),
    private val steadyStateFrameTarget: Long = DEFAULT_STEADY_STATE_FRAME_TARGET
) {
    private val stageTimesNanos = mutableMapOf<MusicPlaybackStage, Long>()
    private var acceptedFrameCount = 0L
    @Volatile private var summaryEmitted = false

    val isComplete: Boolean
        get() = summaryEmitted

    init {
        require(steadyStateFrameTarget > 0L) {
            "Steady-state frame target must be positive."
        }
    }

    @Synchronized
    fun mark(stage: MusicPlaybackStage, atNanos: Long = System.nanoTime()) {
        stageTimesNanos.putIfAbsent(stage, atNanos)
    }

    /**
     * Returns one summary when the first 50 raw Opus frames have been accepted
     * by Koe. Fifty frames represent approximately one second at 20 ms/frame.
     */
    @Synchronized
    fun recordKoeFrameAccepted(atNanos: Long = System.nanoTime()): String? {
        if (summaryEmitted) return null
        acceptedFrameCount += 1L
        stageTimesNanos.putIfAbsent(MusicPlaybackStage.FIRST_KOE_FRAME_ACCEPTED, atNanos)

        if (acceptedFrameCount < steadyStateFrameTarget) return null

        stageTimesNanos.putIfAbsent(MusicPlaybackStage.STEADY_STATE_50_FRAMES, atNanos)
        if (summaryEmitted) return null

        summaryEmitted = true
        return formatSummary("steady")
    }

    /**
     * Emits a partial summary for short tracks or streams that end/fail before
     * reaching the steady-state frame target. A trace is reported at most once.
     */
    @Synchronized
    fun finish(outcome: String): String? {
        if (summaryEmitted) return null
        summaryEmitted = true
        return formatSummary(outcome.take(32))
    }

    private fun formatSummary(outcome: String): String {
        val resolverStart = stageTimesNanos[MusicPlaybackStage.RESOLVER_STARTED]
        val resolverEnd = stageTimesNanos[MusicPlaybackStage.RESOLVER_COMPLETED]
        val ffmpegStart = stageTimesNanos[MusicPlaybackStage.FFMPEG_SESSION_STARTED]
        val firstPage = stageTimesNanos[MusicPlaybackStage.FIRST_OGG_PAGE]
        val firstPacket = stageTimesNanos[MusicPlaybackStage.FIRST_OPUS_PACKET_QUEUED]
        val firstKoeFrame = stageTimesNanos[MusicPlaybackStage.FIRST_KOE_FRAME_ACCEPTED]
        val steadyState = stageTimesNanos[MusicPlaybackStage.STEADY_STATE_50_FRAMES]
        val fallbackStart = stageTimesNanos[MusicPlaybackStage.FALLBACK_DOWNLOAD_STARTED]
        val fallbackEnd = stageTimesNanos[MusicPlaybackStage.FALLBACK_DOWNLOAD_COMPLETED]

        val fallback = when {
            fallbackStart == null -> "not-used"
            fallbackEnd == null -> "incomplete"
            else -> duration(fallbackStart, fallbackEnd) + "ms"
        }

        return buildString {
            append("gen=").append(generation)
            append(" outcome=").append(outcome)
            append(" accepted_frames=").append(acceptedFrameCount)
            append(" selected_to_first_koe_ms=")
                .append(duration(startedAtNanos, firstKoeFrame))
            append(" resolve_ms=").append(duration(resolverStart, resolverEnd))
            append(" selected_to_resolve_ms=").append(duration(startedAtNanos, resolverEnd))
            append(" resolve_to_ffmpeg_ms=").append(duration(resolverEnd, ffmpegStart))
            append(" ffmpeg_to_first_ogg_ms=").append(duration(ffmpegStart, firstPage))
            append(" first_ogg_to_packet_ms=").append(duration(firstPage, firstPacket))
            append(" packet_to_koe_ms=").append(duration(firstPacket, firstKoeFrame))
            append(" selected_to_50_frames_ms=").append(duration(startedAtNanos, steadyState))
            append(" fallback_download=").append(fallback)
        }
    }

    private fun duration(startNanos: Long?, endNanos: Long?): String {
        if (startNanos == null || endNanos == null) return "n/a"
        return ((endNanos - startNanos).coerceAtLeast(0L) / NANOS_PER_MILLI).toString()
    }

    private companion object {
        const val NANOS_PER_MILLI = 1_000_000L
        const val DEFAULT_STEADY_STATE_FRAME_TARGET = 50L
    }
}
