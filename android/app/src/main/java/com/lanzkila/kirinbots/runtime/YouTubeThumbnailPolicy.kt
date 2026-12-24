package com.lanzkila.kirinbots.runtime

import org.json.JSONObject
import java.net.URI
import java.util.Locale

internal object YouTubeThumbnailPolicy {
    fun select(metadata: JSONObject, videoId: String): String {
        require(videoId.matches(Regex("^[A-Za-z0-9_-]{11}$"))) {
            "YouTube video ID tidak sah."
        }
        val candidates = mutableListOf<Pair<String, Long>>()
        val thumbnails = metadata.optJSONArray("thumbnails")
        if (thumbnails != null) {
            for (index in 0 until thumbnails.length()) {
                val item = thumbnails.optJSONObject(index)
                val url = if (item == null) {
                    thumbnails.optString(index)
                } else {
                    item.optString("url")
                }
                val width = item?.optLong("width", 0L) ?: 0L
                val height = item?.optLong("height", 0L) ?: 0L
                candidates += url to qualityScore(url, width, height)
            }
        }
        val thumbnail = metadata.optString("thumbnail")
        if (thumbnail.isNotBlank()) {
            candidates += thumbnail to qualityScore(
                thumbnail,
                metadata.optLong("thumbnail_width", 0L),
                metadata.optLong("thumbnail_height", 0L)
            )
        }
        return candidates
            .sortedByDescending { it.second }
            .firstNotNullOfOrNull { validate(it.first) }
            ?: "https://i.ytimg.com/vi/" + videoId + "/maxresdefault.jpg"
    }

    private fun qualityScore(url: String, width: Long, height: Long): Long {
        val declaredArea = if (width in 1L..8192L && height in 1L..8192L) {
            width * height
        } else {
            0L
        }
        val presetArea = when {
            MAX_RES_PATTERN.containsMatchIn(url) -> 1280L * 720L
            SD_PATTERN.containsMatchIn(url) -> 640L * 480L
            HQ_PATTERN.containsMatchIn(url) -> 480L * 360L
            MQ_PATTERN.containsMatchIn(url) -> 320L * 180L
            DEFAULT_PATTERN.containsMatchIn(url) -> 120L * 90L
            else -> 0L
        }
        return maxOf(declaredArea, presetArea)
    }

    private fun validate(rawUrl: String): String? {
        if (rawUrl.isBlank() || rawUrl.length > MAX_URL_LENGTH) return null
        val uri = runCatching { URI(rawUrl) }.getOrNull() ?: return null
        val host = uri.host?.lowercase(Locale.ROOT) ?: return null
        if (!uri.scheme.equals("https", ignoreCase = true) ||
            host !in TRUSTED_HOSTS ||
            uri.rawUserInfo != null ||
            uri.port != -1
        ) return null
        return uri.toASCIIString()
    }

    private val TRUSTED_HOSTS = setOf("i.ytimg.com", "img.youtube.com")
    private val MAX_URL_LENGTH = 2048
    private val MAX_RES_PATTERN = Regex("/maxresdefault(?:_live)?\\.", RegexOption.IGNORE_CASE)
    private val SD_PATTERN = Regex("/sddefault\\.", RegexOption.IGNORE_CASE)
    private val HQ_PATTERN = Regex("/hqdefault\\.", RegexOption.IGNORE_CASE)
    private val MQ_PATTERN = Regex("/mqdefault\\.", RegexOption.IGNORE_CASE)
    private val DEFAULT_PATTERN = Regex("/default\\.", RegexOption.IGNORE_CASE)
}
