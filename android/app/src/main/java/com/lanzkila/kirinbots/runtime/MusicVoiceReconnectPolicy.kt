package com.lanzkila.kirinbots.runtime

/**
 * Bounded retry policy for transient Discord Voice Gateway and DNS failures.
 *
 * Delays are deliberately finite: one failed voice socket must not leave an
 * unbounded reconnect coroutine alive in the Android foreground service.
 */
internal object MusicVoiceReconnectPolicy {
    private val retryDelaysMillis = longArrayOf(
        1_000L,
        2_000L,
        4_000L,
        8_000L,
        12_000L,
        20_000L
    )

    val maxAttempts: Int
        get() = retryDelaysMillis.size

    fun delayBeforeAttempt(attempt: Int): Long? =
        retryDelaysMillis.getOrNull(attempt - 1)

    fun resumePositionSeconds(
        positionOffsetSeconds: Long,
        deliveredFrames: Long,
        frameDurationMillis: Long = 20L
    ): Long {
        val offset = positionOffsetSeconds.coerceAtLeast(0L)
        val frames = deliveredFrames.coerceAtLeast(0L)
        val frameDuration = frameDurationMillis.coerceAtLeast(0L)
        if (frames == 0L || frameDuration == 0L) return offset

        // Calculate floor(frames * frameDurationMillis / 1,000) without
        // overflowing the intermediate millisecond multiplication.
        val wholeFrameGroups = frames / 1_000L
        val remainingFrames = frames % 1_000L
        val wholeProgressSeconds = if (
            wholeFrameGroups > Long.MAX_VALUE / frameDuration
        ) {
            Long.MAX_VALUE
        } else {
            wholeFrameGroups * frameDuration
        }

        if (wholeProgressSeconds == Long.MAX_VALUE) return Long.MAX_VALUE

        // remainingFrames is below 1,000, so split frameDuration to keep
        // both products bounded while preserving the exact integer result.
        val fractionalProgressSeconds =
            remainingFrames * (frameDuration / 1_000L) +
                (remainingFrames * (frameDuration % 1_000L)) / 1_000L

        if (Long.MAX_VALUE - wholeProgressSeconds < fractionalProgressSeconds) {
            return Long.MAX_VALUE
        }
        val progressSeconds = wholeProgressSeconds + fractionalProgressSeconds

        return if (Long.MAX_VALUE - offset < progressSeconds) {
            Long.MAX_VALUE
        } else {
            offset + progressSeconds
        }
    }
}
