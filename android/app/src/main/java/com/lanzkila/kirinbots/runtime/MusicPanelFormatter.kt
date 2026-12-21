package com.lanzkila.kirinbots.runtime

/**
 * Formats Discord Music Panel metadata with the same linked icons and spacing
 * used by the Windows Node.js and Python runtimes.
 */
internal object MusicPanelFormatter {
    private const val DURATION_ICON_URL =
        "https://discord.com/assets/741452e67010d534.svg"
    private const val VOLUME_ICON_URL =
        "https://discord.com/assets/6446faea65f88f9b.svg"
    private const val QUEUE_ICON_URL =
        "https://discord.com/assets/9b50a2e1be3cd515.svg"
    private const val VOICE_ICON_URL =
        "https://discord.com/assets/3da910354aae5c93.svg"

    fun trackMetadata(
        duration: String,
        volumePercent: Int,
        queueCount: Int,
        source: String
    ): String {
        val durationText = duration.trim().ifBlank { "LIVE" }
        val sourceText = source.trim().ifBlank { "Music" }.take(40)
        val safeQueueCount = queueCount.coerceAtLeast(0)

        return "-# [🕒]($DURATION_ICON_URL) Tempoh lagu: **$durationText** • " +
            "[🔊]($VOLUME_ICON_URL) $volumePercent% • " +
            "[📜]($QUEUE_ICON_URL) $safeQueueCount lagu • $sourceText"
    }

    fun voiceStatus(channelMention: String, status: String): String {
        val channelText = channelMention.trim().ifBlank { "Voice channel" }
        val statusText = status.trim().ifBlank { "Terputus" }

        return "[🔈]($VOICE_ICON_URL) **$channelText** • $statusText"
    }
}
