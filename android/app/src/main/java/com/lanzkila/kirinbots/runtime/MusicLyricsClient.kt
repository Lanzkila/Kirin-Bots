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

internal data class LyricsSearchCandidate(
    val index: Int,
    val title: String,
    val artist: String,
    val durationSeconds: Double
)

internal data class LiriQoMetadata(
    val title: String,
    val artist: String,
    val album: String = "",
    val durationSeconds: Double = 0.0
)

internal data class LiriQoTimedLine(
    val startMs: Double,
    val text: String
)

internal data class LiriQoCandidate(
    val provider: String,
    val upstreamProvider: String = "",
    val plain: String? = null,
    val lrc: String? = null,
    val timed: List<LiriQoTimedLine> = emptyList(),
    val id: Long? = null,
    val instrumental: Boolean = false
) {
    fun hasLyrics(): Boolean =
        !plain.isNullOrBlank() || !lrc.isNullOrBlank() || timed.any { it.text.isNotBlank() }
}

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

    private fun normalizeTitleForMatch(value: String): String {
        val suffixes = listOf(
            "slowed and reverb", "official audio", "music video", "lyric video",
            "album version", "radio edit", "acoustic version", "live version",
            "sped up", "visualizer", "karaoke", "remastered", "remaster",
            "lyrics", "lyric", "audio"
        )
        var cleaned = value.trim()
        var changed = true
        while (changed) {
            changed = false
            val candidate = cleaned.lowercase(Locale.ROOT)
                .trimEnd(')', ']', ' ', '-', '–', '—', ':', '|')
            val suffix = suffixes.firstOrNull { candidate.endsWith(it) }
            if (suffix != null && candidate.length > suffix.length) {
                cleaned = candidate.dropLast(suffix.length).trimEnd().trimEnd('(', '[').trim()
                changed = true
            }
        }
        return normalize(cleaned)
    }

    private fun normalizeArtistForMatch(value: String): String =
        normalize(value.replace(Regex("""\s+(?:feat(?:uring)?|ft)\.?\s+.+$""", RegexOption.IGNORE_CASE), ""))

    fun titleSimilarity(left: String, right: String): Double =
        similarity(normalizeTitleForMatch(left), normalizeTitleForMatch(right))

    fun artistSimilarity(left: String, right: String): Double =
        similarity(normalizeArtistForMatch(left), normalizeArtistForMatch(right))

    fun liriQoProviderOrder(track: MusicTrack): List<String> =
        if (containsJapaneseScript(track.title) || containsJapaneseScript(track.author)) {
            listOf("petitlyrics", "apple_music_liriqo", "ytm_line", "netease",
                "qq_portato", "kuwo", "migu", "kugou_legato", "unison_community", "lrclib")
        } else {
            listOf("ytm_line", "apple_music_liriqo", "unison_community", "netease",
                "lrclib", "qq_portato", "kuwo", "migu", "kugou_legato", "petitlyrics")
        }

    fun youtubeVideoId(value: String?): String? {
        val uri = runCatching { java.net.URI(value.orEmpty()) }.getOrNull() ?: return null
        val host = uri.host?.lowercase(Locale.ROOT).orEmpty()
        var id: String? = null
        if (host == "youtu.be") {
            id = uri.rawPath.orEmpty().split('/').filter { it.isNotBlank() }.firstOrNull()
        } else if (host in setOf(
                "youtube.com", "www.youtube.com", "music.youtube.com", "m.youtube.com",
                "youtube-nocookie.com", "www.youtube-nocookie.com"
            )
        ) {
            id = uri.rawQuery.orEmpty().split('&').firstNotNullOfOrNull { pair ->
                val parts = pair.split('=', limit = 2)
                if (parts.firstOrNull() == "v") parts.getOrNull(1) else null
            }
            if (id.isNullOrBlank()) {
                val parts = uri.rawPath.orEmpty().split('/').filter { it.isNotBlank() }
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

    fun chooseLiriQoCandidate(
        candidates: List<LiriQoCandidate>,
        metadata: LiriQoMetadata?,
        track: MusicTrack
    ): LiriQoCandidate? {
        val available = candidates
            .filter { it.hasLyrics() }
            .distinctBy { it.provider + "|" + it.upstreamProvider }
        if (available.isEmpty()) return null

        val videoIdAvailable = youtubeVideoId(track.url) != null
        val title = metadata?.title.orEmpty().trim()
        val artist = metadata?.artist.orEmpty().trim()
        if (title.isNotEmpty() && titleSimilarity(track.title, title) < 0.72) {
            val crossScript = containsJapaneseScript(track.title) != containsJapaneseScript(title)
            if (!crossScript || !videoIdAvailable) return null
        }
        if (artist.isNotEmpty() && artistSimilarity(track.author, artist) < 0.72) {
            val crossScript = containsJapaneseScript(track.author) != containsJapaneseScript(artist)
            if (!crossScript || !videoIdAvailable) return null
        }

        // LiriQo returns its selected primary first and the remaining tracks ranked.
        // Do not override that match with a local fixed provider preference.
        return available.firstOrNull()
    }

    fun toMusicLyricsRecord(
        metadata: LiriQoMetadata?,
        candidate: LiriQoCandidate,
        track: MusicTrack
    ): MusicLyricsRecord? {
        val timed = candidate.timed.filter { it.text.isNotBlank() }
        val timedPlain = timed.joinToString("\n") { it.text.trim() }
        val timedLrc = timed.filter { it.startMs.isFinite() }
            .joinToString("\n") { formatLrcTimestamp(it.startMs) + it.text.trim() }
        val plain = candidate.plain?.takeIf { it.isNotBlank() } ?: timedPlain.takeIf { it.isNotBlank() }
        val synced = candidate.lrc?.takeIf { it.isNotBlank() } ?: timedLrc.takeIf { it.isNotBlank() }
        if (plain.isNullOrBlank() && synced.isNullOrBlank()) return null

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
        val displayProvider = providerNames[candidate.provider] ?: candidate.provider
        val upstream = candidate.upstreamProvider.trim()
        val providerName = if (upstream.isNotBlank() &&
            !upstream.equals(displayProvider, ignoreCase = true)
        ) "$displayProvider / $upstream (LiriQo)" else "$displayProvider (LiriQo)"

        return MusicLyricsRecord(
            id = candidate.id,
            trackName = metadata?.title?.takeIf { it.isNotBlank() } ?: track.title,
            artistName = metadata?.artist?.takeIf { it.isNotBlank() } ?: track.author,
            albumName = metadata?.album?.takeIf { it.isNotBlank() } ?: track.album.orEmpty(),
            durationSeconds = metadata?.durationSeconds?.takeIf { it > 0 } ?: track.durationSeconds,
            instrumental = candidate.instrumental,
            plainLyrics = plain,
            syncedLyrics = synced,
            providerId = candidate.provider,
            providerName = providerName,
            sourceUrl = "https://github.com/AlFarrizi-Studio/LiriQo"
        )
    }

    fun toLiriQoRecord(data: JSONObject, track: MusicTrack): MusicLyricsRecord? {
        val metadataJson = data.optJSONObject("metadata")
        val metadata = metadataJson?.let {
            LiriQoMetadata(
                title = it.optString("title", it.optString("trackName")),
                artist = it.optString("artist", it.optString("artistName")),
                album = it.optString("album", it.optString("albumName")),
                durationSeconds = it.optDouble("duration", 0.0)
            )
        }

        fun parseCandidate(raw: JSONObject?): LiriQoCandidate? {
            raw ?: return null
            val timed = raw.optJSONArray("timed")
            val timedLines = buildList {
                if (timed != null) {
                    for (index in 0 until timed.length()) {
                        val line = timed.optJSONObject(index) ?: continue
                        val text = line.optString("text").trim()
                        if (text.isBlank()) continue
                        add(LiriQoTimedLine(line.optDouble("start", Double.NaN), text))
                    }
                }
            }
            return LiriQoCandidate(
                provider = raw.optString("provider", "LiriQo"),
                upstreamProvider = raw.optString("upstreamProvider", raw.optString("lyricsSource")),
                plain = raw.optString("plain").takeIf { it.isNotBlank() && it != "null" },
                lrc = raw.optString("lrc").takeIf { it.isNotBlank() && it != "null" },
                timed = timedLines,
                id = raw.optLong("id").takeIf { raw.has("id") && !raw.isNull("id") },
                instrumental = raw.optBoolean("isInstrumental", raw.optBoolean("instrumental", false))
            )
        }

        val candidates = mutableListOf<LiriQoCandidate>()
        // \`primary\` is the result selected by LiriQo; the tracks array is already ranked.
        parseCandidate(data.optJSONObject("primary"))?.let(candidates::add)
        data.optJSONArray("tracks")?.let { tracks ->
            for (index in 0 until tracks.length()) {
                parseCandidate(tracks.optJSONObject(index))?.let(candidates::add)
            }
        }
        val selected = chooseLiriQoCandidate(candidates, metadata, track) ?: return null
        return toMusicLyricsRecord(metadata, selected, track)
    }

    fun bestMatchIndex(results: List<LyricsSearchCandidate>, track: MusicTrack): Int? {
        val title = track.title.trim()
        val artist = track.author.trim()
        if (title.isEmpty() || artist.isEmpty() || artist.equals("Unknown", true)) return null
        var best: LyricsSearchCandidate? = null
        var bestScore = Double.NEGATIVE_INFINITY
        var bestTitleScore = 0.0
        var bestArtistScore = 0.0
        for (candidate in results) {
            val titleScore = titleSimilarity(title, candidate.title)
            val artistScore = artistSimilarity(artist, candidate.artist)
            val durationScore = if (track.durationSeconds > 0 && candidate.durationSeconds > 0) {
                (1.0 - kotlin.math.abs(track.durationSeconds - candidate.durationSeconds) / 90.0).coerceAtLeast(0.0)
            } else 0.5
            val score = titleScore * 0.68 + artistScore * 0.27 + durationScore * 0.05
            if (score > bestScore) {
                best = candidate
                bestScore = score
                bestTitleScore = titleScore
                bestArtistScore = artistScore
            }
        }
        return best?.index?.takeIf { bestTitleScore >= 0.72 && bestArtistScore >= 0.72 }
    }

    fun bestMatch(results: JSONArray, track: MusicTrack): JSONObject? {
        val candidates = buildList {
            for (index in 0 until results.length()) {
                val item = results.optJSONObject(index) ?: continue
                add(
                    LyricsSearchCandidate(
                        index = index,
                        title = item.optString("trackName", item.optString("name")),
                        artist = item.optString("artistName"),
                        durationSeconds = item.optDouble("duration", 0.0)
                    )
                )
            }
        }
        val index = bestMatchIndex(candidates, track) ?: return null
        return results.optJSONObject(index)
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
            normalizeKey(track.album.orEmpty()),
            track.durationSeconds.toInt().toString(),
            MusicLyricsFormatter.youtubeVideoId(track.url).orEmpty()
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
        if (raw != null && (
                MusicLyricsFormatter.titleSimilarity(
                    title, raw.optString("trackName", raw.optString("name"))
                ) < 0.72 ||
                MusicLyricsFormatter.artistSimilarity(artist, raw.optString("artistName")) < 0.72
            )
        ) {
            raw = null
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
