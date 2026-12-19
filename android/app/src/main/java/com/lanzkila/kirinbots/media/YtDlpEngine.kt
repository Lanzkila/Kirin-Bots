package com.lanzkila.kirinbots.media

import android.content.Context
import com.chaquo.python.Python
import com.chaquo.python.android.AndroidPlatform
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import org.json.JSONObject
import java.io.File

/**
 * Calls the bundled yt-dlp Python package. Extraction and downloads run away from the UI thread.
 */
class YtDlpEngine(context: Context) {
    private val appContext = context.applicationContext

    suspend fun inspect(url: String): JSONObject = withContext(Dispatchers.IO) {
        val json = JSONObject(module().callAttr("inspect", url).toString())
        if (json.has("error")) {
            throw IllegalStateException(json.optString("error", "yt-dlp could not inspect this link."))
        }
        json
    }


    suspend fun inspectPlaylist(url: String, maxEntries: Int = 101): JSONObject = withContext(Dispatchers.IO) {
        require(maxEntries in 1..101) { "Had pembacaan playlist tidak sah." }
        val json = JSONObject(module().callAttr("inspect_playlist", url, maxEntries).toString())
        if (json.has("error")) {
            throw IllegalStateException(json.optString("error", "yt-dlp could not inspect this playlist."))
        }
        json
    }

    suspend fun download(url: String, audioOnly: Boolean = false): List<File> {
        if (!audioOnly) return listOf(downloadAdaptive(url))
        return withContext(Dispatchers.IO) {
            val outputDir = File(appContext.filesDir, "media/downloads").apply { mkdirs() }
            val json = JSONObject(
                module().callAttr("download", url, outputDir.absolutePath, true).toString()
            )
            if (json.has("error")) {
                throw IllegalStateException(json.optString("error", "yt-dlp download failed."))
            }
            val paths = json.optJSONArray("files")
                ?: throw IllegalStateException("yt-dlp returned no output list.")
            buildList {
                for (index in 0 until paths.length()) {
                    val file = File(paths.getString(index)).canonicalFile
                    require(file.toPath().startsWith(outputDir.canonicalFile.toPath())) {
                        "yt-dlp returned a file outside the app download directory."
                    }
                    if (file.isFile && file.length() > 0L) add(file)
                }
            }.also {
                if (it.isEmpty()) {
                    throw IllegalStateException("yt-dlp did not produce a downloadable audio file.")
                }
            }
        }
    }

    /** Download the best stream up to [maxHeight] and mux separate audio/video with Android FFmpeg. */
    suspend fun downloadAdaptive(url: String, maxHeight: Int = 2160): File = withContext(Dispatchers.IO) {
        require(maxHeight in 144..4320) { "Maximum video height must be between 144p and 4320p." }
        val outputDir = File(appContext.filesDir, "media/downloads").apply { mkdirs() }
        val workDir = File(appContext.cacheDir, "yt-dlp-adaptive-" + java.util.UUID.randomUUID())
        check(workDir.mkdirs()) { "Could not create a temporary media directory." }

        try {
            val result = JSONObject(
                module().callAttr("download_adaptive_streams", url, workDir.absolutePath, maxHeight).toString()
            )
            if (result.has("error")) {
                throw IllegalStateException(result.optString("error", "Adaptive yt-dlp download failed."))
            }

            val mediaId = result.optString("id")
                .replace(Regex("[^A-Za-z0-9_-]"), "_")
                .take(80)
                .ifBlank { "video" }
            val outputPrefix = mediaId + "-" + java.util.UUID.randomUUID()
            when (result.optString("mode")) {
                "muxed" -> {
                    val source = checkedWorkFile(result.optString("file"), workDir)
                    val extension = source.extension
                        .takeIf { it.matches(Regex("^[A-Za-z0-9]{1,8}$")) }
                        ?.lowercase(java.util.Locale.ROOT) ?: "mp4"
                    val target = File(outputDir, "$outputPrefix.$extension")
                    source.copyTo(target, overwrite = false)
                    check(target.isFile && target.length() > 0L) {
                        "yt-dlp muxed output was empty."
                    }
                    target
                }
                "separate" -> {
                    val video = checkedWorkFile(result.optString("video_file"), workDir)
                    val audio = checkedWorkFile(result.optString("audio_file"), workDir)
                    val target = File(outputDir, "$outputPrefix.mp4")
                    FfmpegEngine().mergeVideoAudio(video, audio, target)
                }
                else -> throw IllegalStateException("yt-dlp returned an unknown adaptive download mode.")
            }
        } finally {
            workDir.deleteRecursively()
        }
    }

    private fun checkedWorkFile(path: String, workDir: File): File {
        require(path.isNotBlank()) { "yt-dlp did not return a stream file." }
        val file = File(path).canonicalFile
        require(file.toPath().startsWith(workDir.canonicalFile.toPath())) {
            "yt-dlp returned a stream outside the temporary media directory."
        }
        check(file.isFile && file.length() > 0L) { "yt-dlp stream file is missing or empty." }
        return file
    }


    suspend fun searchMusic(query: String, limit: Int = 5): List<JSONObject> = withContext(Dispatchers.IO) {
        require(query.trim().length in 2..180) { "Nama lagu mesti antara 2 hingga 180 aksara." }
        val result = JSONObject(module().callAttr("search_music", query.trim(), limit.coerceIn(1, 5)).toString())
        if (result.has("error")) {
            throw IllegalStateException(result.optString("error", "Carian music gagal."))
        }
        val tracks = result.optJSONArray("tracks") ?: return@withContext emptyList()
        buildList {
            for (index in 0 until tracks.length()) {
                val item = tracks.optJSONObject(index) ?: continue
                if (item.optString("url").startsWith("https://") && item.optString("title").isNotBlank()) {
                    add(item)
                }
            }
        }
    }

    /** Resolve a direct audio-only HTTP(S) stream and the extractor's required request headers. */
    suspend fun resolveAudioStream(url: String): JSONObject = withContext(Dispatchers.IO) {
        val result = JSONObject(module().callAttr("resolve_audio_stream", url).toString())
        if (result.has("error")) {
            throw IllegalStateException(result.optString("error", "Direct audio stream resolution failed."))
        }
        val streamUrl = result.optString("url")
        val parsed = android.net.Uri.parse(streamUrl)
        require(parsed.scheme in setOf("https", "http") && !parsed.host.isNullOrBlank()) {
            "yt-dlp did not return a valid HTTP audio stream."
        }
        result
    }

    suspend fun downloadMusic(url: String): File = withContext(Dispatchers.IO) {
        val outputDir = File(appContext.filesDir, "media/music-cache").apply { mkdirs() }
        val result = JSONObject(module().callAttr("download_music", url, outputDir.absolutePath).toString())
        if (result.has("error")) {
            throw IllegalStateException(result.optString("error", "Muat turun audio gagal."))
        }
        val file = File(result.optString("file")).canonicalFile
        require(file.toPath().startsWith(outputDir.canonicalFile.toPath())) {
            "yt-dlp returned a music file outside the app cache directory."
        }
        check(file.isFile && file.length() > 0L) { "yt-dlp did not produce a music file." }
        file
    }

    /** Return the version of the yt-dlp package actually bundled in the running Python runtime. */
    suspend fun installedVersion(): String = withContext(Dispatchers.IO) {
        module().callAttr("get_version").toString()
    }

    private fun module() = python().getModule("ytdlp_bridge")

    private fun python(): Python = synchronized(PYTHON_LOCK) {
        if (!Python.isStarted()) {
            Python.start(AndroidPlatform(appContext))
        }
        Python.getInstance()
    }

    private companion object {
        val PYTHON_LOCK = Any()
    }
}

internal fun parseExtractorJson(output: String): JSONObject {
    val start = output.indexOf('{')
    val end = output.lastIndexOf('}')
    require(start >= 0 && end > start) {
        "yt-dlp did not return a JSON metadata object."
    }
    return JSONObject(output.substring(start, end + 1))
}

// Disabled native youtubedl-android implementation retained for rollback/reference:
// package com.lanzkila.kirinbots.media
// 
// import android.content.Context
// import android.net.Uri
// import com.yausername.youtubedl_android.YoutubeDLRequest
// import kotlinx.coroutines.Dispatchers
// import kotlinx.coroutines.withContext
// import org.json.JSONArray
// import org.json.JSONObject
// import java.io.File
// import java.util.Locale
// import java.util.UUID
// 
// /**
//  * Native yt-dlp engine backed by the same youtubedl-android runtime that the
//  * KirinDL updater manages. FFmpegKit remains responsible for live Opus and
//  * post-processing features; the youtubedl-android FFmpeg runtime handles yt-dlp muxing.
//  */
// class YtDlpEngine(context: Context) {
//     private val appContext = context.applicationContext
// 
//     suspend fun inspect(url: String): JSONObject = withContext(Dispatchers.IO) {
//         val target = validateUrl(url)
//         val request = baseRequest(target).apply {
//             addOption("--dump-single-json")
//             addOption("--skip-download")
//         }
//         val info = parseExtractorJson(YtDlpRuntime.execute(appContext, request).out)
//         if (info.has("entries")) {
//             firstEntry(info) ?: throw IllegalStateException("yt-dlp did not return video metadata.")
//         } else {
//             info
//         }.also { result ->
//             if (!result.has("url") || result.optString("url").isBlank()) {
//                 result.put("url", target)
//             }
//             if (!result.has("extractor")) {
//                 result.put(
//                     "extractor",
//                     result.optString("extractor_key").ifBlank { "Unknown" }
//                 )
//             }
//         }
//     }
// 
//     suspend fun download(url: String, audioOnly: Boolean = false): List<File> {
//         if (!audioOnly) return listOf(downloadAdaptive(url))
//         val outputDirectory = File(appContext.filesDir, "media/downloads")
//         return listOf(
//             downloadToDirectory(
//                 url = url,
//                 outputDirectory = outputDirectory,
//                 audioOnly = true,
//                 maxHeight = null
//             )
//         )
//     }
// 
//     /**
//      * yt-dlp selects the best video/audio pair up to the requested height and uses
//      * the bundled youtubedl-android FFmpeg runtime to mux the result.
//      */
//     suspend fun downloadAdaptive(url: String, maxHeight: Int = 2160): File {
//         require(maxHeight in 144..4320) {
//             "Maximum video height must be between 144p and 4320p."
//         }
//         return downloadToDirectory(
//             url = url,
//             outputDirectory = File(appContext.filesDir, "media/downloads"),
//             audioOnly = false,
//             maxHeight = maxHeight
//         )
//     }
// 
//     suspend fun searchMusic(query: String, limit: Int = 5): List<JSONObject> = withContext(Dispatchers.IO) {
//         val text = query.trim()
//         require(text.length in 2..180) { "Nama lagu mesti antara 2 hingga 180 aksara." }
//         val safeLimit = limit.coerceIn(1, 5)
//         val request = baseRequest("ytsearch15:$text").apply {
//             addOption("--dump-single-json")
//             addOption("--skip-download")
//         }
//         val result = parseExtractorJson(YtDlpRuntime.execute(appContext, request).out)
//         val entries = result.optJSONArray("entries") ?: return@withContext emptyList()
//         rankMusicEntries(entries, text, safeLimit)
//     }
// 
//     /** Resolve a direct audio-only HTTP(S) stream plus the request headers yt-dlp requires. */
//     suspend fun resolveAudioStream(url: String): JSONObject = withContext(Dispatchers.IO) {
//         val target = validateUrl(url)
//         val request = baseRequest(target).apply {
//             addOption("-f", "bestaudio[protocol^=http]/bestaudio/best")
//             addOption("--dump-single-json")
//             addOption("--skip-download")
//         }
//         val raw = parseExtractorJson(YtDlpRuntime.execute(appContext, request).out)
//         val info = if (raw.has("entries")) {
//             firstEntry(raw) ?: throw IllegalStateException("Maklumat audio tidak dijumpai.")
//         } else {
//             raw
//         }
// 
//         val streamUrl = info.optString("url").trim()
//         val parsed = Uri.parse(streamUrl)
//         require(parsed.scheme in setOf("http", "https") && !parsed.host.isNullOrBlank()) {
//             "yt-dlp tidak menghasilkan direct HTTP audio stream."
//         }
// 
//         val headers = JSONObject()
//         val sourceHeaders = info.optJSONObject("http_headers")
//         if (sourceHeaders != null) {
//             val keys = sourceHeaders.keys()
//             while (keys.hasNext()) {
//                 val key = keys.next().trim()
//                 val value = sourceHeaders.optString(key).trim()
//                 if (
//                     key.isNotBlank() &&
//                     value.isNotBlank() &&
//                     key.length <= 80 &&
//                     value.length <= 4096 &&
//                     !key.contains('\r') &&
//                     !key.contains('\n') &&
//                     !value.contains('\r') &&
//                     !value.contains('\n')
//                 ) {
//                     headers.put(key, value)
//                 }
//             }
//         }
// 
//         JSONObject()
//             .put("id", info.optString("id"))
//             .put("url", streamUrl)
//             .put("headers", headers)
//             .put("protocol", info.optString("protocol"))
//             .put("ext", info.optString("ext"))
//             .put("is_live", info.optBoolean("is_live") || info.optString("live_status") == "is_live")
//     }
// 
//     suspend fun downloadMusic(url: String): File {
//         val target = validateUrl(url)
//         val info = inspect(target)
//         check(!info.optBoolean("is_live")) {
//             "Strim LIVE tidak disokong oleh music player lagi."
//         }
// 
//         return downloadToDirectory(
//             url = target,
//             outputDirectory = File(appContext.filesDir, "media/music-cache"),
//             audioOnly = true,
//             maxHeight = null,
//             fileNamePrefix = info.optString("id").takeIf { it.isNotBlank() }
//         )
//     }
// 
//     suspend fun installedVersion(): String = YtDlpRuntime.installedVersion(appContext)
// 
//     private suspend fun downloadToDirectory(
//         url: String,
//         outputDirectory: File,
//         audioOnly: Boolean,
//         maxHeight: Int?,
//         fileNamePrefix: String? = null
//     ): File = withContext(Dispatchers.IO) {
//         val target = validateUrl(url)
//         check(outputDirectory.isDirectory || outputDirectory.mkdirs()) {
//             "Could not create the app-private yt-dlp output directory."
//         }
// 
//         val workDirectory = File(
//             appContext.cacheDir,
//             "yt-dlp-" + UUID.randomUUID().toString()
//         )
//         check(workDirectory.mkdirs()) { "Could not create a temporary yt-dlp directory." }
// 
//         try {
//             val request = baseRequest(target).apply {
//                 if (audioOnly) {
//                     addOption("-f", "bestaudio[protocol^=http]/bestaudio/best")
//                 } else {
//                     val height = maxHeight ?: 2160
//                     addOption(
//                         "-f",
//                         "bestvideo[height<=$height]+bestaudio/best[height<=$height]/best"
//                     )
//                     addOption("--merge-output-format", "mp4")
//                 }
//                 addOption("-o", File(workDirectory, "%(id)s.%(ext)s").absolutePath)
//                 addOption("--no-overwrites")
//                 addOption("--no-progress")
//                 addOption("--print", "after_move:filepath")
//             }
// 
//             val response = YtDlpRuntime.execute(appContext, request)
//             val source = resolveOutputFile(response.out, workDirectory)
//             val extension = source.extension
//                 .takeIf { it.matches(Regex("^[A-Za-z0-9]{1,8}$")) }
//                 ?.lowercase(Locale.ROOT)
//                 ?: "bin"
//             val prefix = fileNamePrefix
//                 ?.replace(Regex("[^A-Za-z0-9_-]"), "_")
//                 ?.take(60)
//                 ?.takeIf { it.isNotBlank() }
//                 ?: "media"
//             val destination = File(
//                 outputDirectory,
//                 prefix + "-" + UUID.randomUUID().toString() + "." + extension
//             )
//             check(source.copyTo(destination, overwrite = false).length() > 0L) {
//                 "yt-dlp produced an empty output file."
//             }
//             destination
//         } finally {
//             workDirectory.deleteRecursively()
//         }
//     }
// 
//     private fun resolveOutputFile(output: String, directory: File): File {
//         val root = directory.canonicalFile
//         val printedPath = output.lineSequence()
//             .map { it.trim().trim('"') }
//             .lastOrNull { line ->
//                 line.isNotBlank() && runCatching {
//                     File(line).canonicalFile.toPath().startsWith(root.toPath())
//                 }.getOrDefault(false)
//             }
// 
//         val printedFile = printedPath?.let { File(it).canonicalFile }
//         if (printedFile != null && printedFile.isFile && printedFile.length() > 0L) {
//             return printedFile
//         }
// 
//         val candidates = directory.listFiles()
//             .orEmpty()
//             .filter { file ->
//                 file.isFile &&
//                     file.length() > 0L &&
//                     !file.name.endsWith(".part", ignoreCase = true) &&
//                     !file.name.endsWith(".ytdl", ignoreCase = true) &&
//                     file.extension.lowercase(Locale.ROOT) !in OUTPUT_SIDECAR_EXTENSIONS
//             }
//             .sortedByDescending { it.lastModified() }
// 
//         return candidates.firstOrNull()
//             ?: throw IllegalStateException("yt-dlp did not produce a downloadable media file.")
//     }
// 
//     private fun baseRequest(url: String): YoutubeDLRequest =
//         YoutubeDLRequest(url).apply {
//             addOption("--ignore-config")
//             addOption("--no-warnings")
//             addOption("--no-playlist")
//             addOption("--socket-timeout", "25")
//             addOption("--retries", "2")
//             addOption("--fragment-retries", "2")
//         }
// 
//     private fun validateUrl(value: String): String {
//         val trimmed = value.trim()
//         require(trimmed.length in 1..2048) { "Pautan tidak sah atau terlalu panjang." }
//         val parsed = Uri.parse(trimmed)
//         require(parsed.scheme in setOf("http", "https") && !parsed.host.isNullOrBlank()) {
//             "Hanya pautan HTTP/HTTPS yang disokong."
//         }
//         require(parsed.userInfo.isNullOrBlank()) {
//             "Pautan dengan username/password tidak dibenarkan."
//         }
//         return trimmed
//     }
// 
//     private fun firstEntry(info: JSONObject): JSONObject? {
//         val entries = info.optJSONArray("entries") ?: return null
//         for (index in 0 until entries.length()) {
//             val entry = entries.optJSONObject(index)
//             if (entry != null) return entry
//         }
//         return null
//     }
// 
//     private fun rankMusicEntries(
//         entries: JSONArray,
//         query: String,
//         limit: Int
//     ): List<JSONObject> {
//         val candidates = mutableListOf<Pair<Int, JSONObject>>()
//         for (index in 0 until entries.length()) {
//             val item = entries.optJSONObject(index) ?: continue
//             if (item.optBoolean("is_live") || item.optString("live_status") == "is_live") continue
//             if (!isAudioOnlyCandidate(item)) continue
//             val url = item.optString("webpage_url")
//                 .ifBlank { item.optString("original_url") }
//                 .ifBlank { item.optString("url") }
//                 .let { normalizeSearchResultUrl(it, item) }
//                 ?: continue
//             item.put("resolved_webpage_url", url)
//             candidates += searchScore(item, query) to item
//         }
// 
//         return candidates
//             .sortedByDescending { it.first }
//             .take(limit)
//             .map { (score, item) ->
//                 val uploader = item.optString("uploader").ifBlank { item.optString("channel") }
//                 val artist = item.optString("artist").ifBlank { uploader }
//                 JSONObject()
//                     .put("id", item.optString("id"))
//                     .put("url", item.optString("resolved_webpage_url"))
//                     .put("title", item.optString("track").ifBlank { item.optString("title") }.take(240))
//                     .put("author", artist.take(160).ifBlank { "Unknown" })
//                     .put("duration", item.optLong("duration", 0L))
//                     .put("thumbnail", item.optString("thumbnail"))
//                     .put("album", item.optString("album"))
//                     .put("year", item.optString("release_year").ifBlank {
//                         item.optString("release_date").take(4)
//                     })
//                     .put("bitrate", item.optDouble("abr", 0.0))
//                     .put("source", if (isTopicUpload(item)) "YouTube Topic" else "Audio Only")
//                     .put("score", score)
//             }
//     }
// 
//     private fun normalizeSearchResultUrl(value: String, item: JSONObject): String? {
//         if (value.startsWith("https://") || value.startsWith("http://")) return value
//         val id = item.optString("id").takeIf { it.matches(Regex("^[A-Za-z0-9_-]{6,32}$")) }
//             ?: value.takeIf { it.matches(Regex("^[A-Za-z0-9_-]{6,32}$")) }
//             ?: return null
//         val extractor = item.optString("extractor_key") + " " + item.optString("extractor")
//         return if (extractor.contains("youtube", ignoreCase = true)) {
//             "https://www.youtube.com/watch?v=" + id
//         } else {
//             null
//         }
//     }
// 
//     private fun isAudioOnlyCandidate(item: JSONObject): Boolean {
//         if (isVideoLike(item)) return false
//         if (isTopicUpload(item)) return true
//         val hasTrackMetadata = item.optString("track").isNotBlank() &&
//             item.optString("artist").isNotBlank()
//         val title = item.optString("title")
//         return hasTrackMetadata || AUDIO_LABEL.containsMatchIn(title)
//     }
// 
//     private fun isTopicUpload(item: JSONObject): Boolean {
//         val channel = item.optString("uploader")
//             .ifBlank { item.optString("channel") }
//             .ifBlank { item.optString("channel_url") }
//         return channel.endsWith("Topic", ignoreCase = true)
//     }
// 
//     private fun isVideoLike(item: JSONObject): Boolean {
//         val text = normalizeSearchText(
//             item.optString("title") + " " + item.optString("description")
//         )
//         return VIDEO_LIKE.containsMatchIn(text)
//     }
// 
//     private fun searchScore(item: JSONObject, query: String): Int {
//         var score = 0
//         if (isTopicUpload(item)) score += 1000
//         if (item.optString("track").isNotBlank() && item.optString("artist").isNotBlank()) {
//             score += 500
//         }
//         val title = item.optString("title")
//         when {
//             OFFICIAL_AUDIO.containsMatchIn(title) -> score += 300
//             AUDIO_LABEL.containsMatchIn(title) -> score += 150
//         }
//         val wanted = normalizeSearchText(query).split(' ').filter { it.length > 1 }.toSet()
//         val searchable = normalizeSearchText(
//             item.optString("title") + " " +
//                 item.optString("artist") + " " +
//                 item.optString("uploader")
//         ).split(' ').toSet()
//         score += 10 * wanted.count { it in searchable }
// 
//         val duration = item.optDouble("duration", 0.0)
//         if (duration > 0 && duration < 30) score -= 25
//         if (duration > 60 * 20) score -= 50
//         return score
//     }
// 
//     private fun normalizeSearchText(value: String): String =
//         value.lowercase(Locale.ROOT)
//             .replace(Regex("[\\[\\](){}]"), " ")
//             .replace(Regex("[^a-z0-9\\u00c0-\\u024f\\u3040-\\u30ff\\u3400-\\u9fff]+"), " ")
//             .replace(Regex("\\s+"), " ")
//             .trim()
// 
//     private companion object {
//         val VIDEO_LIKE = Regex(
//             "\\b(lyrics?|lyric video|music video|official video|mv|m v|live|concert|performance|" +
//                 "cover|karaoke|reaction|amv|visualizer|teaser|trailer|shorts?|dance practice|" +
//                 "behind the scenes|making of|sped up|slowed|reverb|nightcore)\\b",
//             RegexOption.IGNORE_CASE
//         )
//         val AUDIO_LABEL = Regex(
//             "\\b(official\\s+audio|audio\\s+only|audio)\\b",
//             RegexOption.IGNORE_CASE
//         )
//         val OFFICIAL_AUDIO = Regex("\\bofficial\\s+audio\\b", RegexOption.IGNORE_CASE)
//         val OUTPUT_SIDECAR_EXTENSIONS = setOf(
//             "jpg", "jpeg", "png", "webp", "json", "description", "txt",
//             "vtt", "srt", "ass", "lrc", "part", "ytdl"
//         )
//     }
// }
// 
// internal fun parseExtractorJson(output: String): JSONObject {
//     val start = output.indexOf('{')
//     val end = output.lastIndexOf('}')
//     require(start >= 0 && end > start) {
//         "yt-dlp did not return a JSON metadata object."
//     }
//     return JSONObject(output.substring(start, end + 1))
// }
// 
