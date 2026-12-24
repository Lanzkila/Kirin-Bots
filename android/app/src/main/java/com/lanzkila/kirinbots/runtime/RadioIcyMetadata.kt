package com.lanzkila.kirinbots.runtime

import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.withContext
import okhttp3.Headers
import okhttp3.HttpUrl
import okhttp3.HttpUrl.Companion.toHttpUrl
import okhttp3.OkHttpClient
import okhttp3.Request
import org.json.JSONObject
import java.text.Normalizer
import java.util.Locale
import java.util.concurrent.TimeUnit

internal data class RadioStationInfo(
    val name: String,
    val genre: String,
    val description: String,
    val bitrateKbps: Int
)

internal data class RadioTrackMetadata(
    val streamTitle: String,
    val artist: String,
    val title: String
)

internal data class RadioArtwork(
    val url: String,
    val album: String,
    val artist: String,
    val title: String
)

internal data class RadioPanelMetadata(
    val status: String = "checking",
    val stationInfo: RadioStationInfo? = null,
    val currentTrack: RadioTrackMetadata? = null,
    val history: List<RadioTrackMetadata> = emptyList(),
    val artwork: RadioArtwork? = null
)

internal object RadioIcyParser {
    const val MAX_METADATA_INTERVAL = 16 * 1024 * 1024
    private const val MAX_METADATA_BLOCK_BYTES = 255 * 16
    private val streamTitlePattern = Regex(
        """(?:^|;)\s*StreamTitle\s*=\s*(?:"((?:\\.|[^"])*)"|'((?:\\.|[^'])*)')\s*(?=;|$)""",
        RegexOption.IGNORE_CASE
    )
    private val trackSeparator = Regex("^(.+?)\\s+[-–—]\\s+(.+)$")

    fun stationInfo(headers: Headers): RadioStationInfo? {
        val name = clean(headers["icy-name"], 300)
        val genre = clean(headers["icy-genre"], 300)
        val description = clean(headers["icy-description"], 300)
        val bitrateRaw = clean(headers["icy-br"], 32)
        val bitrate = Regex("\\d{1,4}").find(bitrateRaw)?.value?.toIntOrNull()
            ?.takeIf { it in 8..10_000 } ?: 0
        if (name.isEmpty() && genre.isEmpty() && description.isEmpty() && bitrate == 0) return null
        return RadioStationInfo(name, genre, description, bitrate)
    }

    fun parseMetadataBlock(block: ByteArray): RadioTrackMetadata? {
        if (block.isEmpty() || block.size > MAX_METADATA_BLOCK_BYTES) return null
        val decoded = clean(String(block, Charsets.UTF_8), MAX_METADATA_BLOCK_BYTES)
        val match = streamTitlePattern.find(decoded) ?: return null
        val rawTitle = match.groupValues.getOrNull(1).orEmpty().ifEmpty {
            match.groupValues.getOrNull(2).orEmpty()
        }
        val streamTitle = clean(
            rawTitle.replace("\\\"", "\"").replace("\\'", "'").replace("\\\\", "\\"),
            450
        )
        if (streamTitle.isEmpty()) return null
        val parts = trackSeparator.matchEntire(streamTitle)
        return RadioTrackMetadata(
            streamTitle = streamTitle,
            artist = parts?.groupValues?.getOrNull(1)?.let { clean(it, 200) }.orEmpty(),
            title = parts?.groupValues?.getOrNull(2)?.let { clean(it, 200) }.orEmpty()
        )
    }

    fun clean(value: String?, limit: Int): String =
        value.orEmpty()
            .replace('\u0000', ' ')
            .replace(Regex("[\\u0001-\\u0008\\u000B\\u000C\\u000E-\\u001F\\u007F]"), " ")
            .replace(Regex("\\s+"), " ")
            .trim()
            .take(limit)

    fun parser(interval: Int, onMetadata: (RadioTrackMetadata?) -> Unit): IcyBlockParser =
        IcyBlockParser(interval, onMetadata)
}

internal class IcyBlockParser(
    interval: Int,
    private val onMetadata: (RadioTrackMetadata?) -> Unit
) {
    private enum class Mode { AUDIO, LENGTH, METADATA }

    private val initialInterval = interval.also {
        require(it in 1..RadioIcyParser.MAX_METADATA_INTERVAL) {
            "Nilai icy-metaint tidak sah."
        }
    }
    private var mode = Mode.AUDIO
    private var audioRemaining = initialInterval
    private var metadataRemaining = 0
    private val metadataBuffer = ByteArray(255 * 16)
    private var metadataSize = 0

    fun push(bytes: ByteArray, length: Int = bytes.size) {
        require(length in 0..bytes.size) { "Panjang buffer ICY tidak sah." }
        var offset = 0
        while (offset < length) {
            when (mode) {
                Mode.AUDIO -> {
                    val consumed = minOf(audioRemaining, length - offset)
                    audioRemaining -= consumed
                    offset += consumed
                    if (audioRemaining == 0) mode = Mode.LENGTH
                }
                Mode.LENGTH -> {
                    val units = bytes[offset++].toInt() and 0xff
                    metadataRemaining = units * 16
                    metadataSize = 0
                    if (metadataRemaining == 0) {
                        mode = Mode.AUDIO
                        audioRemaining = initialInterval
                    } else {
                        mode = Mode.METADATA
                    }
                }
                Mode.METADATA -> {
                    val count = minOf(metadataRemaining, length - offset)
                    if (metadataSize + count > metadataBuffer.size) {
                        throw IllegalStateException("Blok metadata ICY melebihi had saiz.")
                    }
                    bytes.copyInto(
                        destination = metadataBuffer,
                        destinationOffset = metadataSize,
                        startIndex = offset,
                        endIndex = offset + count
                    )
                    metadataSize += count
                    metadataRemaining -= count
                    offset += count
                    if (metadataRemaining == 0) {
                        onMetadata(RadioIcyParser.parseMetadataBlock(metadataBuffer.copyOf(metadataSize)))
                        mode = Mode.AUDIO
                        audioRemaining = initialInterval
                    }
                }
            }
        }
    }
}

internal object RadioArtworkPolicy {
    fun normalizeCatalogText(value: String): String {
        val normalized = Normalizer.normalize(RadioIcyParser.clean(value, 450), Normalizer.Form.NFKD)
        return normalized
            .filterNot { Character.getType(it) == Character.NON_SPACING_MARK.toInt() }
            .lowercase(Locale.ROOT)
            .replace(Regex("\\b(feat|ft)\\.?\\b.*$"), "")
            .filter { it.isLetterOrDigit() }
    }

    fun isTrustedArtworkUrl(value: String): Boolean {
        val url = runCatching { value.toHttpUrl() }.getOrNull() ?: return false
        return url.isHttps &&
            url.username.isEmpty() &&
            url.password.isEmpty() &&
            (url.host == "mzstatic.com" || url.host.endsWith(".mzstatic.com")) &&
            value.length <= RadioUrlPolicy.MAX_URL_LENGTH
    }

    fun fromItunesPayload(payload: String, artist: String, title: String): RadioArtwork? {
        if (payload.length > MAX_ITUNES_RESPONSE_CHARS) return null
        val expectedArtist = normalizeCatalogText(artist)
        val expectedTitle = normalizeCatalogText(title)
        if (expectedArtist.isEmpty() || expectedTitle.isEmpty()) return null
        val results = runCatching { JSONObject(payload).optJSONArray("results") }.getOrNull() ?: return null

        for (index in 0 until minOf(results.length(), MAX_ITUNES_RESULTS)) {
            val item = results.optJSONObject(index) ?: continue
            val candidateArtist = RadioIcyParser.clean(item.optString("artistName"), 200)
            val candidateTitle = RadioIcyParser.clean(item.optString("trackName"), 200)
            if (normalizeCatalogText(candidateArtist) != expectedArtist ||
                normalizeCatalogText(candidateTitle) != expectedTitle
            ) continue
            val original = item.optString("artworkUrl100")
            if (!isTrustedArtworkUrl(original)) continue
            val url = original.toHttpUrl()
            val largerPath = url.encodedPath.replace(
                Regex("/100x100bb(?=\\.|/|$)", RegexOption.IGNORE_CASE),
                "/600x600bb"
            )
            return RadioArtwork(
                url = url.newBuilder().encodedPath(largerPath).build().toString(),
                album = RadioIcyParser.clean(item.optString("collectionName"), 200),
                artist = candidateArtist,
                title = candidateTitle
            )
        }
        return null
    }

    const val MAX_ITUNES_RESULTS = 15
    const val MAX_ITUNES_RESPONSE_CHARS = 1024 * 1024
}

internal class RadioArtworkLookup {
    private val http = OkHttpClient.Builder()
        .callTimeout(7, TimeUnit.SECONDS)
        .connectTimeout(4, TimeUnit.SECONDS)
        .readTimeout(4, TimeUnit.SECONDS)
        .followRedirects(false)
        .followSslRedirects(false)
        .build()

    suspend fun lookup(artistValue: String, titleValue: String): RadioArtwork? =
        withContext(Dispatchers.IO) {
            val artist = RadioIcyParser.clean(artistValue, 200)
            val title = RadioIcyParser.clean(titleValue, 200)
            if (artist.isEmpty() || title.isEmpty()) return@withContext null
            val endpoint = HttpUrl.Builder()
                .scheme("https")
                .host("itunes.apple.com")
                .addPathSegment("search")
                .addQueryParameter("term", "$artist $title")
                .addQueryParameter("entity", "song")
                .addQueryParameter("limit", RadioArtworkPolicy.MAX_ITUNES_RESULTS.toString())
                .build()
            val request = Request.Builder()
                .url(endpoint)
                .header("Accept", "application/json")
                .header("User-Agent", "KirinRadio/1.0")
                .get()
                .build()
            try {
                http.newCall(request).execute().use { response ->
                    if (!response.isSuccessful || response.code in REDIRECT_CODES) return@withContext null
                    val body = response.body ?: return@withContext null
                    if (body.contentLength() > RadioArtworkPolicy.MAX_ITUNES_RESPONSE_CHARS) {
                        return@withContext null
                    }
                    RadioArtworkPolicy.fromItunesPayload(body.string(), artist, title)
                }
            } catch (cancelled: CancellationException) {
                throw cancelled
            } catch (_: Exception) {
                null
            }
        }

    private companion object {
        val REDIRECT_CODES = setOf(301, 302, 303, 307, 308)
    }
}

/** Reads ICY through a separate bounded HTTP response; audio playback is not modified. */
internal class RadioIcyMetadataReader {
    private val http = OkHttpClient.Builder()
        .connectTimeout(8, TimeUnit.SECONDS)
        .readTimeout(20, TimeUnit.SECONDS)
        .followRedirects(false)
        .followSslRedirects(false)
        .retryOnConnectionFailure(false)
        .build()

    suspend fun observe(
        sourceUrl: String,
        onStatus: suspend (String) -> Unit,
        onStationInfo: suspend (RadioStationInfo?) -> Unit,
        onTrack: suspend (RadioTrackMetadata?) -> Unit
    ) {
        val retryDelays = longArrayOf(5_000L, 10_000L, 20_000L, 30_000L)
        var retryIndex = 0
        while (true) {
            try {
                readOneStream(sourceUrl, onStatus, onStationInfo, onTrack)
                onStatus("unavailable")
            } catch (cancelled: CancellationException) {
                throw cancelled
            } catch (_: MetadataNotSupportedException) {
                onStatus("unsupported")
                return
            } catch (_: Exception) {
                onStatus("unavailable")
            }
            delay(retryDelays[retryIndex])
            retryIndex = (retryIndex + 1).coerceAtMost(retryDelays.lastIndex)
        }
    }

    private suspend fun readOneStream(
        sourceUrl: String,
        onStatus: suspend (String) -> Unit,
        onStationInfo: suspend (RadioStationInfo?) -> Unit,
        onTrack: suspend (RadioTrackMetadata?) -> Unit
    ) {
        var currentUrl = sourceUrl
        var activeResponse: okhttp3.Response? = null
        try {
            var redirectCount = 0
            while (true) {
                val validatedUrl = RadioUrlPolicy.validate(currentUrl)
                val request = Request.Builder()
                    .url(validatedUrl)
                    .header("Icy-MetaData", "1")
                    .header("User-Agent", "KirinRadio/1.0")
                    .header("Accept", "*/*")
                    .get()
                    .build()
                val response = withContext(Dispatchers.IO) {
                    http.newCall(request).execute()
                }
                if (response.code in REDIRECT_CODES) {
                    val location = response.header("Location")
                    val resolved = location?.let { response.request.url.resolve(it) }
                    response.close()
                    if (resolved == null || redirectCount >= MAX_REDIRECTS) {
                        throw MetadataNotSupportedException()
                    }
                    currentUrl = resolved.toString()
                    redirectCount += 1
                    continue
                }
                activeResponse = response
                break
            }

            val response = checkNotNull(activeResponse)
            if (!response.isSuccessful) {
                if (response.code in PERMANENT_UNSUPPORTED_CODES) throw MetadataNotSupportedException()
                throw IllegalStateException("Radio metadata HTTP " + response.code + ".")
            }
            val interval = response.header("icy-metaint")
                ?.toIntOrNull()
                ?.takeIf { it in 1..RadioIcyParser.MAX_METADATA_INTERVAL }
                ?: throw MetadataNotSupportedException()
            onStationInfo(RadioIcyParser.stationInfo(response.headers))
            onStatus("listening")
            val body = response.body ?: throw IllegalStateException("Radio metadata body is empty.")
            val pendingMetadata = ArrayDeque<RadioTrackMetadata>()
            val parser = RadioIcyParser.parser(interval) { metadata ->
                if (metadata != null) pendingMetadata.addLast(metadata)
            }
            val input = body.byteStream()
            val buffer = ByteArray(8192)
            while (true) {
                val read = withContext(Dispatchers.IO) { input.read(buffer) }
                if (read < 0) break
                parser.push(buffer, read)
                while (pendingMetadata.isNotEmpty()) {
                    onTrack(pendingMetadata.removeFirst())
                    onStatus("available")
                }
            }
            throw IllegalStateException("Radio metadata connection ended.")
        } finally {
            activeResponse?.close()
        }
    }

    private class MetadataNotSupportedException : IllegalStateException()

    private companion object {
        const val MAX_REDIRECTS = 5
        val REDIRECT_CODES = setOf(301, 302, 303, 307, 308)
        val PERMANENT_UNSUPPORTED_CODES = setOf(400, 401, 403, 404, 405, 406, 416)
    }
}
