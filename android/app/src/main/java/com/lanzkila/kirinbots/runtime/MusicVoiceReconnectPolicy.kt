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

        val wholeSeconds = frames / 1_000L * frameDuration
        val remainingMillis = frames % 1_000L * frameDuration
        val progressSeconds = wholeSeconds + remainingMillis / 1_000L
        return if (Long.MAX_VALUE - offset < progressSeconds) {
            Long.MAX_VALUE
        } else {
            offset + progressSeconds
        }
    }
}
