package com.lanzkila.kirinbots.runtime

import org.json.JSONArray
import org.json.JSONObject
import java.net.URI
import java.net.URLDecoder
import java.nio.charset.StandardCharsets
import java.util.Locale

data class YouTubeMusicPlaylist(
    val title: String,
    val url: String,
    val thumbnail: String?,
    val tracks: List<MusicTrack>
)

/**
 * Validates and maps flat yt-dlp playlist metadata. It intentionally preserves
 * playlist order and duplicate video entries.
 */
internal object YouTubeMusicPlaylistParser {
    const val MAX_TRACKS = 100
    private val videoIdPattern = Regex("^[A-Za-z0-9_-]{6,}$")
    private val radioListPattern = Regex("^RD[A-Za-z0-9_-]*$", RegexOption.IGNORE_CASE)

    fun isPlaylistUrl(value: String): Boolean {
        val uri = parseHttpUri(value) ?: return false
        if (!isYouTubeHost(uri.host.orEmpty())) return false
        val listId = queryParameters(uri.rawQuery).firstOrNull { it.first == "list" }?.second
            ?.trim()
            .orEmpty()
        return listId.isNotEmpty() && !radioListPattern.matches(listId)
    }

    fun parse(
        metadata: JSONObject,
        requestedUrl: String,
        requesterId: String
    ): YouTubeMusicPlaylist {
        val entries = metadata.optJSONArray("entries")
            ?: throw IllegalStateException("yt-dlp tidak mengembalikan senarai lagu playlist.")
        require(entries.length() <= MAX_TRACKS) {
            "Playlist melebihi had Android ($MAX_TRACKS lagu). Bahagikan playlist kepada senarai yang lebih kecil."
        }

        val tracks = buildList {
            for (index in 0 until entries.length()) {
                val entry = entries.optJSONObject(index) ?: continue
                val availability = entry.optString("availability").lowercase(Locale.ROOT)
                if (availability == "private" || entry.optBoolean("is_private")) continue

                val title = entry.optString("track").ifBlank {
                    entry.optString("title")
                }.trim()
                if (title.isEmpty() ||
                    title.equals("Private video", ignoreCase = true) ||
                    title.equals("Deleted video", ignoreCase = true)
                ) continue

                val videoUrl = resolveVideoUrl(entry) ?: continue
                val rawDuration = entry.optDouble("duration", 0.0)
                val duration = if (rawDuration.isFinite()) rawDuration.coerceAtLeast(0.0) else 0.0
                val thumbnail = entry.optString("thumbnail").takeIf(::isHttpUrl)
                    ?: lastThumbnail(entry.optJSONArray("thumbnails"))
                val author = sequenceOf(
                    entry.optString("artist"),
                    entry.optString("creator"),
                    entry.optString("uploader"),
                    entry.optString("channel")
                ).firstOrNull { it.isNotBlank() } ?: "Unknown"
                val year = entry.optString("release_year").takeIf { it.isNotBlank() && it != "null" }
                    ?: entry.optString("release_date").take(4).takeIf { it.length == 4 && it.all(Char::isDigit) }
                    ?: entry.optString("upload_date").take(4).takeIf { it.length == 4 && it.all(Char::isDigit) }
                val bitrateValue = entry.optDouble("abr", 0.0)

                add(
                    MusicTrack(
                        id = entry.optString("id").takeIf(videoIdPattern::matches)
                            ?: videoUrl.hashCode().toString(),
                        url = videoUrl,
                        title = title,
                        durationSeconds = duration,
                        thumbnail = thumbnail,
                        author = author,
                        source = "YouTube Playlist",
                        album = entry.optString("album").takeIf { it.isNotBlank() && it != "null" },
                        year = year,
                        bitrate = bitrateValue.takeIf { it.isFinite() && it > 0.0 }?.toInt(),
                        requesterId = requesterId,
                        requestId = null
                    )
                )
            }
        }

        if (tracks.isEmpty()) {
            throw IllegalStateException("Playlist ini tiada lagu yang boleh dimainkan atau semua entry tidak tersedia.")
        }

        return YouTubeMusicPlaylist(
            title = metadata.optString("title").ifBlank {
                metadata.optString("playlist_title").ifBlank { "YouTube Playlist" }
            }.take(240),
            url = metadata.optString("url").takeIf(::isHttpUrl) ?: requestedUrl,
            thumbnail = metadata.optString("thumbnail").takeIf(::isHttpUrl),
            tracks = tracks
        )
    }

    private fun resolveVideoUrl(entry: JSONObject): String? {
        val id = entry.optString("id").trim()
        if (videoIdPattern.matches(id)) {
            return "https://www.youtube.com/watch?v=$id"
        }

        val candidates = listOf(
            entry.optString("webpage_url"),
            entry.optString("original_url"),
            entry.optString("url")
        )
        for (candidate in candidates) {
            val uri = parseHttpUri(candidate) ?: continue
            if (!isYouTubeHost(uri.host.orEmpty())) continue

            val host = uri.host.orEmpty()
            val videoId = when {
                host.equals("youtu.be", ignoreCase = true) ||
                    host.endsWith(".youtu.be", ignoreCase = true) ->
                    uri.path.trim('/').substringBefore('/').takeIf(videoIdPattern::matches)
                else -> queryParameters(uri.rawQuery).firstOrNull { it.first == "v" }?.second
                    ?.takeIf(videoIdPattern::matches)
                    ?: uri.path.split('/').filter(String::isNotBlank)
                        .lastOrNull()?.takeIf(videoIdPattern::matches)
            }
            if (videoId != null) return "https://www.youtube.com/watch?v=$videoId"
        }
        return null
    }

    private fun lastThumbnail(thumbnails: JSONArray?): String? {
        if (thumbnails == null) return null
        for (index in thumbnails.length() - 1 downTo 0) {
            val url = thumbnails.optJSONObject(index)?.optString("url").orEmpty()
            if (isHttpUrl(url)) return url
        }
        return null
    }

    private fun parseHttpUri(value: String): URI? = runCatching {
        val uri = URI(value.trim())
        uri.takeIf {
            (it.scheme.equals("https", true) || it.scheme.equals("http", true)) &&
                !it.host.isNullOrBlank() && it.userInfo == null
        }
    }.getOrNull()

    private fun isHttpUrl(value: String): Boolean = parseHttpUri(value) != null

    private fun isYouTubeHost(host: String): Boolean {
        val normalized = host.lowercase(Locale.ROOT).trimEnd('.')
        return normalized == "youtube.com" || normalized.endsWith(".youtube.com") ||
            normalized == "youtu.be" || normalized.endsWith(".youtu.be")
    }

    private fun queryParameters(rawQuery: String?): List<Pair<String, String>> =
        rawQuery.orEmpty().split('&').mapNotNull { part ->
            if (part.isBlank()) return@mapNotNull null
            val key = part.substringBefore('=')
            val value = part.substringAfter('=', "")
            runCatching {
                URLDecoder.decode(key, StandardCharsets.UTF_8.name()).lowercase(Locale.ROOT) to
                    URLDecoder.decode(value, StandardCharsets.UTF_8.name())
            }.getOrNull()
        }
}
