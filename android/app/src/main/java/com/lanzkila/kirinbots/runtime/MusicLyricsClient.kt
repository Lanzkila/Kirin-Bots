package com.lanzkila.kirinbots.runtime

import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.withContext
import org.json.JSONArray
import org.json.JSONObject
import java.io.IOException
import java.net.HttpURLConnection
import java.net.URL
import java.net.URLEncoder
import java.text.Normalizer
import java.util.Locale
import java.util.concurrent.ConcurrentHashMap

internal data class MusicLyricsRecord(
    val id: Long?,
    val trackName: String,
    val artistName: String,
    val albumName: String,
    val durationSeconds: Double,
    val instrumental: Boolean,
    val plainLyrics: String?,
    val syncedLyrics: String?
)

internal object MusicLyricsFormatter {
    fun pages(record: MusicLyricsRecord, maxChars: Int = 3_500): List<String> {
        if (record.instrumental) return emptyList()
        val source = record.syncedLyrics?.takeIf { it.isNotBlank() }
            ?: record.plainLyrics?.takeIf { it.isNotBlank() }
            ?: return emptyList()
        return splitPages(source, maxChars)
    }

    fun splitPages(value: String, maxChars: Int = 3_500): List<String> {
        require(maxChars > 0)
        val source = value.replace("\r\n", "\n").trim()
        if (source.isEmpty()) return emptyList()
        val pages = mutableListOf<String>()
        var current = StringBuilder()

        fun flush() {
            if (current.isNotEmpty()) {
                pages += current.toString()
                current = StringBuilder()
            }
        }

        source.split('\n').forEach { line ->
            if (line.length > maxChars) {
                flush()
                var remaining = line
                while (remaining.length > maxChars) {
                    var cut = remaining.lastIndexOf(' ', maxChars).takeIf { it >= maxChars / 2 } ?: maxChars
                    pages += remaining.substring(0, cut)
                    remaining = remaining.substring(cut).trimStart()
                }
                if (remaining.isNotEmpty()) current.append(remaining)
            } else {
                val candidate = if (current.isEmpty()) line else current.toString() + "\n" + line
                if (candidate.length > maxChars) {
                    flush()
                    current.append(line)
                } else {
                    if (current.isNotEmpty()) current.append('\n')
                    current.append(line)
                }
            }
        }
        flush()
        return pages
    }

    fun bestMatch(results: JSONArray, track: MusicTrack): JSONObject? {
        val title = track.title.trim()
        val artist = track.author.trim()
        if (title.isEmpty() || artist.isEmpty() || artist.equals("Unknown", true)) return null
        var best: JSONObject? = null
        var bestScore = Double.NEGATIVE_INFINITY
        var bestTitleScore = 0.0
        var bestArtistScore = 0.0

        for (index in 0 until results.length()) {
            val item = results.optJSONObject(index) ?: continue
            val titleScore = similarity(title, item.optString("trackName", item.optString("name")))
            val artistScore = similarity(artist, item.optString("artistName"))
            val expectedDuration = track.durationSeconds
            val candidateDuration = item.optDouble("duration", 0.0)
            val durationScore = if (expectedDuration > 0 && candidateDuration > 0) {
                (1.0 - kotlin.math.abs(expectedDuration - candidateDuration) / 90.0).coerceAtLeast(0.0)
            } else 0.5
            val score = titleScore * 0.68 + artistScore * 0.27 + durationScore * 0.05
            if (score > bestScore) {
                best = item
                bestScore = score
                bestTitleScore = titleScore
                bestArtistScore = artistScore
            }
        }
        return best?.takeIf { bestTitleScore >= 0.72 && bestArtistScore >= 0.55 }
    }

    fun similarity(left: String, right: String): Double {
        val a = normalize(left)
        val b = normalize(right)
        if (a.isEmpty() || b.isEmpty()) return 0.0
        if (a == b) return 1.0
        val aa = a.split(' ').filter { it.isNotBlank() }.toSet()
        val bb = b.split(' ').filter { it.isNotBlank() }.toSet()
        if (aa.isEmpty() || bb.isEmpty()) return 0.0
        val smaller = if (aa.size <= bb.size) aa else bb
        val larger = if (smaller === aa) bb else aa
        if (smaller.all { it in larger }) {
            return 0.72 + smaller.size.toDouble() / larger.size * 0.25
        }
        return 2.0 * aa.intersect(bb).size / (aa.size + bb.size)
    }

    private fun normalize(value: String): String {
        val decomposed = Normalizer.normalize(value, Normalizer.Form.NFKD)
        return decomposed
            .replace(Regex("\\p{M}+"), "")
            .lowercase(Locale.ROOT)
            .replace("&", " and ")
            .replace(Regex("[^a-z0-9]+"), " ")
            .trim()
            .replace(Regex("\\s+"), " ")
    }
}

/** LRCLIB client. The response cache avoids repeated lookups for the same current song. */
internal class MusicLyricsClient {
    private data class CacheEntry(
        val record: MusicLyricsRecord?,
        val expiresAt: Long
    )

    private val cache = ConcurrentHashMap<String, CacheEntry>()

    suspend fun lookup(track: MusicTrack): MusicLyricsRecord? = withContext(Dispatchers.IO) {
        val title = track.title.trim()
        val artist = track.author.trim()
        if (title.isEmpty() || artist.isEmpty() || artist.equals("Unknown", true)) return@withContext null

        val key = listOf(
            normalizeKey(title),
            normalizeKey(artist),
            normalizeKey(track.album.orEmpty())
        ).joinToString("|")
        val now = System.currentTimeMillis()
        cache[key]?.takeIf { it.expiresAt > now }?.let { return@withContext it.record }
        cache.remove(key)

        val album = track.album?.trim().orEmpty()
        val duration = track.durationSeconds.toInt()
        val hasExactSignature = album.isNotEmpty() && duration in 1..3600
        var raw: JSONObject? = null

        // LRCLIB's exact-signature endpoint requires title, artist, album and duration.
        if (hasExactSignature) {
            val exactParams = listOf(
                "track_name=" + encode(title),
                "artist_name=" + encode(artist),
                "album_name=" + encode(album),
                "duration=" + duration
            )
            raw = requestObject(BASE_URL + "/api/get?" + exactParams.joinToString("&"))
        }
        if (raw == null) {
            // Search by title and artist if the exact album signature is unavailable or unmatched.
            if (hasExactSignature) delay(300)
            val searchUrl = BASE_URL + "/api/search?track_name=" + encode(title) +
                "&artist_name=" + encode(artist)
            val results = requestArray(searchUrl)
            raw = MusicLyricsFormatter.bestMatch(results, track)
        }

        val record = raw?.let(::toRecord)
        cache[key] = CacheEntry(
            record = record,
            expiresAt = System.currentTimeMillis() + if (record != null) CACHE_TTL_MS else MISS_TTL_MS
        )
        record
    }

    private fun requestObject(url: String): JSONObject? {
        val body = requestBody(url) ?: return null
        return runCatching { JSONObject(body) }
            .getOrElse { throw IOException("Respons LRCLIB bukan JSON yang sah.", it) }
    }

    private fun requestArray(url: String): JSONArray {
        val body = requestBody(url) ?: return JSONArray()
        return runCatching { JSONArray(body) }
            .getOrElse { throw IOException("Senarai carian LRCLIB tidak sah.", it) }
    }

    private fun requestBody(url: String): String? {
        val connection = (URL(url).openConnection() as HttpURLConnection).apply {
            requestMethod = "GET"
            connectTimeout = CONNECT_TIMEOUT_MS
            readTimeout = READ_TIMEOUT_MS
            setRequestProperty("User-Agent", USER_AGENT)
            setRequestProperty("Accept", "application/json")
        }
        try {
            val status = connection.responseCode
            if (status == HttpURLConnection.HTTP_NOT_FOUND) return null
            if (status == 429 || status == 503) {
                val retryAfter = connection.getHeaderField("Retry-After")
                val retryText = retryAfter?.let { " Cuba semula selepas $it saat." } ?: " Cuba semula kemudian."
                throw IOException("LRCLIB sedang mengehadkan permintaan ($status).$retryText")
            }
            if (status !in 200..299) throw IOException("LRCLIB memberi respons HTTP $status.")
            return connection.inputStream.bufferedReader(Charsets.UTF_8).use { it.readText() }
        } finally {
            connection.disconnect()
        }
    }

    private fun toRecord(raw: JSONObject): MusicLyricsRecord? {
        val title = raw.optString("trackName", raw.optString("name")).trim()
        val artist = raw.optString("artistName").trim()
        if (title.isEmpty() || artist.isEmpty()) return null
        return MusicLyricsRecord(
            id = raw.optLong("id").takeIf { raw.has("id") && !raw.isNull("id") },
            trackName = title,
            artistName = artist,
            albumName = raw.optString("albumName"),
            durationSeconds = raw.optDouble("duration", 0.0),
            instrumental = raw.optBoolean("instrumental", false),
            plainLyrics = raw.optString("plainLyrics").takeIf { it.isNotBlank() && it != "null" },
            syncedLyrics = raw.optString("syncedLyrics").takeIf { it.isNotBlank() && it != "null" }
        )
    }

    private fun encode(value: String): String = URLEncoder.encode(value, Charsets.UTF_8.name())

    private fun normalizeKey(value: String): String =
        Normalizer.normalize(value, Normalizer.Form.NFKD)
            .lowercase(Locale.ROOT)
            .replace(Regex("\\p{M}+"), "")
            .replace(Regex("[^a-z0-9]+"), " ")
            .trim()
            .replace(Regex("\\s+"), " ")

    private companion object {
        const val BASE_URL = "https://lrclib.net"
        const val USER_AGENT = "Kirin-Bots Android/0.1.0 (https://github.com/Lanzkila/Kirin-Bots)"
        const val CONNECT_TIMEOUT_MS = 7_000
        const val READ_TIMEOUT_MS = 10_000
        const val CACHE_TTL_MS = 10 * 60 * 1000L
        const val MISS_TTL_MS = 90 * 1000L
    }
}
