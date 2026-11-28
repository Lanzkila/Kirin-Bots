package com.lanzkila.kirinbots.runtime

import android.util.Log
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
    val syncedLyrics: String?,
    val providerId: String = "lrclib",
    val providerName: String = "LRCLIB",
    val sourceUrl: String = "https://lrclib.net"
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

    fun containsJapaneseScript(value: String?): Boolean =
        Regex("[\\u3040-\\u30FF\\u3400-\\u9FFF]").containsMatchIn(value.orEmpty())

    fun liriQoProviderOrder(track: MusicTrack): List<String> =
        if (containsJapaneseScript(track.title) || containsJapaneseScript(track.author)) {
            listOf("petitlyrics", "apple_music_liriqo", "ytm_line", "netease",
                "qq_portato", "kuwo", "migu", "unison_community", "lrclib")
        } else {
            listOf("ytm_line", "apple_music_liriqo", "unison_community", "netease",
                "lrclib", "qq_portato", "kuwo", "migu", "kugou_legato", "petitlyrics")
        }

    fun youtubeVideoId(value: String?): String? {
        val uri = android.net.Uri.parse(value.orEmpty())
        val host = uri.host?.lowercase(Locale.ROOT).orEmpty()
        var id: String? = null
        if (host == "youtu.be") {
            id = uri.pathSegments.firstOrNull()
        } else if (host in setOf(
                "youtube.com", "www.youtube.com", "music.youtube.com", "m.youtube.com",
                "youtube-nocookie.com", "www.youtube-nocookie.com"
            )
        ) {
            id = uri.getQueryParameter("v")
            if (id.isNullOrBlank()) {
                val parts = uri.pathSegments
                if (parts.firstOrNull() in setOf("embed", "shorts", "live", "v")) {
                    id = parts.getOrNull(1)
                }
            }
        }
        return id?.takeIf { it.matches(Regex("^[A-Za-z0-9_-]{11}$")) }
    }

    fun formatLrcTimestamp(milliseconds: Double): String {
        val centiseconds = (milliseconds.coerceAtLeast(0.0) / 10.0).toLong()
        val minutes = centiseconds / 6_000L
        val seconds = (centiseconds % 6_000L) / 100L
        val fraction = centiseconds % 100L
        return "[%02d:%02d.%02d]".format(Locale.ROOT, minutes, seconds, fraction)
    }

    private fun hasLiriQoLyrics(candidate: JSONObject): Boolean {
        val timed = candidate.optJSONArray("timed")
        return candidate.optString("plain").isNotBlank() ||
            candidate.optString("lrc").isNotBlank() ||
            (timed != null && (0 until timed.length()).any {
                timed.optJSONObject(it)?.optString("text").orEmpty().isNotBlank()
            })
    }

    fun chooseLiriQoCandidate(data: JSONObject, track: MusicTrack): JSONObject? {
        val candidates = mutableListOf<JSONObject>()
        val seen = mutableSetOf<String>()
        fun add(candidate: JSONObject?) {
            if (candidate == null || !hasLiriQoLyrics(candidate)) return
            val key = candidate.optString("provider") + "|" +
                candidate.optString("upstreamProvider", candidate.optString("lyricsSource"))
            if (seen.add(key)) candidates += candidate
        }
        data.optJSONArray("tracks")?.let { tracks ->
            for (index in 0 until tracks.length()) add(tracks.optJSONObject(index))
        }
        add(data.optJSONObject("primary"))
        if (candidates.isEmpty()) return null

        val metadata = data.optJSONObject("metadata") ?: JSONObject()
        val title = metadata.optString("title", metadata.optString("trackName")).trim()
        val artist = metadata.optString("artist", metadata.optString("artistName")).trim()
        if (title.isNotEmpty() && similarity(track.title, title) < 0.35 &&
            containsJapaneseScript(track.title) == containsJapaneseScript(title)
        ) return null
        if (artist.isNotEmpty() && similarity(track.author, artist) < 0.35 &&
            containsJapaneseScript(track.author) == containsJapaneseScript(artist)
        ) return null

        val order = liriQoProviderOrder(track)
        return candidates.sortedBy { candidate ->
            val index = order.indexOf(candidate.optString("provider"))
            if (index < 0) order.size else index
        }.firstOrNull()
    }

    fun toLiriQoRecord(data: JSONObject, track: MusicTrack): MusicLyricsRecord? {
        val raw = chooseLiriQoCandidate(data, track) ?: return null
        val metadata = data.optJSONObject("metadata") ?: JSONObject()
        val timed = raw.optJSONArray("timed")
        val timedLines = buildList {
            if (timed != null) {
                for (index in 0 until timed.length()) {
                    val line = timed.optJSONObject(index) ?: continue
                    val text = line.optString("text").trim()
                    if (text.isBlank()) continue
                    val start = line.optDouble("start", Double.NaN)
                    if (!start.isNaN()) add(formatLrcTimestamp(start) + text)
                }
            }
        }
        val plain = raw.optString("plain").takeIf { it.isNotBlank() && it != "null" }
            ?: timed?.let { array ->
                (0 until array.length()).mapNotNull {
                    array.optJSONObject(it)?.optString("text")?.takeIf(String::isNotBlank)
                }.joinToString("\\n").takeIf(String::isNotBlank)
            }
        val synced = raw.optString("lrc").takeIf { it.isNotBlank() && it != "null" }
            ?: timedLines.joinToString("\\n").takeIf(String::isNotBlank)
        if (plain.isNullOrBlank() && synced.isNullOrBlank()) return null

        val provider = raw.optString("provider", "LiriQo")
        val upstream = raw.optString("upstreamProvider", raw.optString("lyricsSource")).trim()
        val providerNames = mapOf(
            "apple_music_liriqo" to "Apple Music",
            "unison_community" to "Unison",
            "netease" to "NetEase Cloud Music",
            "petitlyrics" to "PetitLyrics",
            "kugou_legato" to "KuGou",
            "kuwo" to "Kuwo",
            "migu" to "Migu",
            "qq_portato" to "QQ Music",
            "lrclib" to "LRCLIB",
            "ytm_line" to "YouTube Music",
            "musixmatch" to "Musixmatch"
        )
        val displayProvider = providerNames[provider] ?: provider
        val providerName = if (upstream.isNotBlank() &&
            !upstream.equals(displayProvider, ignoreCase = true)
        ) "$displayProvider / $upstream (LiriQo)" else "$displayProvider (LiriQo)"
        return MusicLyricsRecord(
            id = raw.optLong("id").takeIf { raw.has("id") && !raw.isNull("id") },
            trackName = metadata.optString("title", metadata.optString("trackName", track.title)),
            artistName = metadata.optString("artist", metadata.optString("artistName", track.author)),
            albumName = metadata.optString("album", metadata.optString("albumName", track.album.orEmpty())),
            durationSeconds = metadata.optDouble("duration", track.durationSeconds),
            instrumental = raw.optBoolean("isInstrumental", raw.optBoolean("instrumental", false)),
            plainLyrics = plain,
            syncedLyrics = synced,
            providerId = provider,
            providerName = providerName,
            sourceUrl = "https://github.com/AlFarrizi-Studio/LiriQo"
        )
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
        if (containsJapaneseScript(a) || containsJapaneseScript(b)) {
            val charsA = a.replace(" ", "").toList()
            val charsB = b.replace(" ", "").toList()
            if (charsA.size < 2 || charsB.size < 2) return 0.0
            val gramsA = charsA.zipWithNext().map { it.first.toString() + it.second }.toSet()
            val gramsB = charsB.zipWithNext().map { it.first.toString() + it.second }.toSet()
            return 2.0 * gramsA.intersect(gramsB).size / (gramsA.size + gramsB.size)
        }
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

    private fun normalize(value: String): String =
        Normalizer.normalize(value, Normalizer.Form.NFKC)
            .lowercase(Locale.ROOT)
            .replace("&", " and ")
            .replace(Regex("[^\\p{L}\\p{N}]+"), " ")
            .trim()
            .replace(Regex("\\s+"), " ")
}

/** Multi-provider lyrics lookup (LiriQo) with LRCLIB as an independent fallback. */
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

        var liriQoError: Exception? = null
        try {
            val enriched = lookupLiriQo(track)
            if (enriched != null) {
                cache[key] = CacheEntry(enriched, System.currentTimeMillis() + CACHE_TTL_MS)
                return@withContext enriched
            }
        } catch (error: Exception) {
            liriQoError = error
        }

        val album = track.album?.trim().orEmpty()
        val duration = track.durationSeconds.toInt()
        val hasExactSignature = album.isNotEmpty() && duration in 1..3600
        var raw: JSONObject? = null

        // LRCLIB is the independent fallback after the multilingual provider gateway.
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
            if (hasExactSignature) delay(300)
            val searchUrl = BASE_URL + "/api/search?track_name=" + encode(title) +
                "&artist_name=" + encode(artist)
            val results = requestArray(searchUrl)
            raw = MusicLyricsFormatter.bestMatch(results, track)
        }

        val lrclibRecord = raw?.let(::toRecord)
        val record = lrclibRecord?.copy(providerId = "lrclib", providerName = "LRCLIB", sourceUrl = BASE_URL)
        cache[key] = CacheEntry(
            record = record,
            expiresAt = System.currentTimeMillis() + if (record != null) CACHE_TTL_MS else MISS_TTL_MS
        )
        if (record == null && liriQoError != null) {
            Log.w("KirinBotsLyrics", "LiriQo lookup failed; LRCLIB fallback returned no match.", liriQoError)
        }
        record
    }

    private fun lookupLiriQo(track: MusicTrack): MusicLyricsRecord? {
        val params = mutableListOf(
            "title=" + encode(track.title.trim()),
            "artist=" + encode(track.author.trim()),
            "full=1"
        )
        MusicLyricsFormatter.youtubeVideoId(track.url)?.let {
            params += "v=" + encode(it)
        }
        val duration = track.durationSeconds.toInt()
        if (duration in 1..3600) params += "duration=$duration"
        track.album?.trim()?.takeIf { it.isNotEmpty() }?.let {
            params += "album=" + encode(it)
        }
        val body = requestBody(
            LIRIQO_BASE_URL + "/lyrics?" + params.joinToString("&"),
            connectTimeout = LIRIQO_CONNECT_TIMEOUT_MS,
            readTimeout = LIRIQO_READ_TIMEOUT_MS
        ) ?: return null
        val data = runCatching { JSONObject(body) }
            .getOrElse { throw IOException("Respons LiriQo bukan JSON yang sah.", it) }
        if (data.has("error") && !data.isNull("error")) {
            throw IOException(data.optString("error", "LiriQo gagal mencari lirik."))
        }
        return MusicLyricsFormatter.toLiriQoRecord(data, track)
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

    private fun requestBody(
        url: String,
        connectTimeout: Int = CONNECT_TIMEOUT_MS,
        readTimeout: Int = READ_TIMEOUT_MS
    ): String? {
        val connection = (URL(url).openConnection() as HttpURLConnection).apply {
            requestMethod = "GET"
            this.connectTimeout = connectTimeout
            this.readTimeout = readTimeout
            setRequestProperty("User-Agent", USER_AGENT)
            setRequestProperty("Accept", "application/json")
        }
        try {
            val status = connection.responseCode
            if (status == HttpURLConnection.HTTP_NOT_FOUND) return null
            if (status == 429 || status == 503) {
                val retryAfter = connection.getHeaderField("Retry-After")
                val retryText = retryAfter?.let { " Cuba semula selepas $it saat." } ?: " Cuba semula kemudian."
                throw IOException("Provider lirik sedang mengehadkan permintaan ($status).$retryText")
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
            syncedLyrics = raw.optString("syncedLyrics").takeIf { it.isNotBlank() && it != "null" },
            providerId = "lrclib",
            providerName = "LRCLIB",
            sourceUrl = BASE_URL
        )
    }

    private fun encode(value: String): String = URLEncoder.encode(value, Charsets.UTF_8.name())

    private fun normalizeKey(value: String): String =
        Normalizer.normalize(value, Normalizer.Form.NFKC)
            .lowercase(Locale.ROOT)
            .replace(Regex("[^\\p{L}\\p{N}]+"), " ")
            .trim()
            .replace(Regex("\\s+"), " ")

    private companion object {
        const val BASE_URL = "https://lrclib.net"
        const val LIRIQO_BASE_URL = "https://api.liriqo-alfarrizi.my.id/v1"
        const val LIRIQO_CONNECT_TIMEOUT_MS = 8_000
        const val LIRIQO_READ_TIMEOUT_MS = 20_000
        const val USER_AGENT = "Kirin-Bots Android/0.1.0 (https://github.com/Lanzkila/Kirin-Bots)"
        const val CONNECT_TIMEOUT_MS = 7_000
        const val READ_TIMEOUT_MS = 10_000
        const val CACHE_TTL_MS = 10 * 60 * 1000L
        const val MISS_TTL_MS = 90 * 1000L
    }
}
