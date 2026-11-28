package com.lanzkila.kirinbots.runtime

/**
 * Kirin-Bots allows a direct URL to resolve to a LIVE audio source, but normal
 * music-only search must continue to exclude ongoing broadcasts.
 */
internal object MusicLiveTrackPolicy {
    fun shouldInclude(isLive: Boolean, directUrlRequest: Boolean): Boolean =
        directUrlRequest || !isLive
}
