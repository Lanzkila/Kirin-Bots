package com.lanzkila.kirinbots.runtime

/** Shared Radio panel presentation rules kept in parity with the Node.js and Python panels. */
internal object RadioPanelPresentation {
    val controlActions: List<String> = listOf(
        "pause",
        "volume_down",
        "volume_up",
        "mute",
        "stop"
    )

    fun statusText(status: String, stopped: Boolean): String =
        if (stopped) "SESSION ENDED" else status.uppercase()

    fun currentTrackText(metadata: RadioPanelMetadata?, stopped: Boolean): String {
        val track = metadata?.currentTrack
        if (track != null) {
            if (track.artist.isNotBlank() && track.title.isNotBlank()) {
                return track.artist + " — " + track.title
            }
            if (track.streamTitle.isNotBlank()) return track.streamTitle
        }
        if (stopped) return "Tiada metadata lagu direkodkan."
        return when (metadata?.status) {
            "checking" -> "Mencari metadata ICY…"
            "listening" -> "Menunggu tajuk lagu…"
            "unsupported" -> "Stesen tidak menyediakan metadata ICY."
            else -> "Metadata belum tersedia."
        }
    }

    fun endedDescription(stationName: String, voiceChannelId: String): String {
        val channel = voiceChannelId.takeIf { it.matches(Regex("^[0-9]{17,20}$")) }
            ?.let { "<#$it>" }
            ?: "voice channel tidak diketahui"
        return "**" + stationName + "**\n\n" +
            "### Sesi radio tamat\n" +
            "Radio dihentikan dan sesi audio ditutup.\n\n" +
            "🔈 Terputus dari " + channel
    }

    fun artworkUrl(metadata: RadioPanelMetadata?): String? =
        metadata?.artwork?.url?.takeIf(RadioArtworkPolicy::isTrustedArtworkUrl)
}
