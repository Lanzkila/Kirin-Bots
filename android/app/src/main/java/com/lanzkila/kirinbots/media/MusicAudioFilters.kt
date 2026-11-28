package com.lanzkila.kirinbots.media

import java.util.Locale

/**
 * Shared allow-list and value formatter for the filters used by music playback.
 * Keeping validation here prevents the progressive and file-based Opus paths
 * from accepting different filter syntax.
 */
internal object MusicAudioFilters {
    private val allowed = setOf(
        "bass=g=8:f=110:w=0.6",
        "asetrate=48000*1.15,aresample=48000,atempo=0.869565",
        "asetrate=48000*0.85,aresample=48000,atempo=1.17647",
        "pan=stereo|c0=c0-c1|c1=c1-c0"
    )
    private val equalizerPattern =
        Regex("""^equalizer=f=(100|1000|10000):t=o:w=2:g=-?(?:[1-9]|1[0-2])$""")
    private val volumePattern =
        Regex("""^volume=(?:0\.[1-9]|1(?:\.[0-5])?)$""")

    fun volumeFilter(percent: Int): String {
        require(percent in 10..150) { "Music volume must be between 10 and 150 percent." }
        return "volume=" + String.format(Locale.US, "%.1f", percent / 100.0)
    }

    fun isSupported(filter: String): Boolean =
        filter in allowed || equalizerPattern.matches(filter) || volumePattern.matches(filter)

    fun requireSupported(filters: List<String>) {
        require(filters.all(::isSupported)) { "Unsupported music audio filter." }
    }
}
