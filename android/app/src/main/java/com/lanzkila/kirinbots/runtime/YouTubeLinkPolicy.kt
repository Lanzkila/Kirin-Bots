package com.lanzkila.kirinbots.runtime

import java.net.URI
import java.util.Locale

internal data class ParsedYouTubeLink(
    val videoId: String,
    val canonicalUrl: String,
    val isLivePath: Boolean
)

internal object YouTubeLinkPolicy {
    private val videoIdPattern = Regex("^[A-Za-z0-9_-]{11}$")
    private val allowedHosts = setOf("youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com", "youtu.be")

    fun parse(input: String): ParsedYouTubeLink {
        require(input.length in 1..2048) { "Masukkan pautan video YouTube yang sah." }
        val uri = runCatching { URI(input.trim()) }.getOrNull()
            ?: throw IllegalArgumentException("Masukkan pautan video YouTube yang sah.")
        val host = uri.host?.lowercase(Locale.ROOT)
            ?: throw IllegalArgumentException("URL YouTube tidak mempunyai host yang sah.")
        require(uri.scheme.equals("https", true) && host in allowedHosts &&
            uri.rawUserInfo == null && uri.port == -1) {
            "Command /yt hanya menerima pautan HTTPS YouTube."
        }

        val segments = uri.path.orEmpty().split('/').filter(String::isNotEmpty)
        val videoId = when {
            host == "youtu.be" -> segments.firstOrNull().orEmpty()
            uri.path == "/watch" || uri.path == "/watch/" ->
                uri.rawQuery.orEmpty().split('&').firstNotNullOfOrNull { entry ->
                    if (entry.substringBefore('=') == "v") entry.substringAfter('=', "") else null
                }.orEmpty()
            segments.firstOrNull() in setOf("live", "shorts", "embed", "v") ->
                segments.getOrNull(1).orEmpty()
            else -> ""
        }
        require(videoIdPattern.matches(videoId)) {
            "Pautan mesti menuju kepada satu video, bukan channel atau playlist."
        }
        return ParsedYouTubeLink(
            videoId = videoId,
            canonicalUrl = "https://www.youtube.com/watch?v=" + videoId,
            isLivePath = host != "youtu.be" && segments.firstOrNull() == "live"
        )
    }
}
