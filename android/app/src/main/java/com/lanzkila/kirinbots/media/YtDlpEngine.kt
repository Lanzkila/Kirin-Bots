package com.lanzkila.kirinbots.media

import android.content.Context
import android.util.AtomicFile
import com.lanzkila.kirinbots.BuildConfig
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

    /** Return the version of the yt-dlp package active in the running Python runtime. */
    suspend fun installedVersion(): String = withContext(Dispatchers.IO) {
        module().callAttr("get_version").toString()
    }

    suspend fun pythonVersion(): String = withContext(Dispatchers.IO) {
        module().callAttr("get_python_version").toString()
    }

    suspend fun activateExternalWheel(path: String, version: String, sha256: String): String =
        withContext(Dispatchers.IO) {
            require(path.endsWith(".whl", ignoreCase = true)) { "Invalid yt-dlp wheel path." }
            require(version.matches(Regex("^\\d+(?:\\.\\d+){1,3}$"))) {
                "Invalid yt-dlp wheel version."
            }
            require(isNewerYtDlpVersion(version, BuildConfig.BUNDLED_YTDLP_VERSION)) {
                "External yt-dlp wheel must be newer than the APK-bundled fallback."
            }
            require(sha256.matches(Regex("^[a-fA-F0-9]{64}$"))) { "Invalid yt-dlp wheel checksum." }
            val response = JSONObject(
                module().callAttr("activate_wheel", path, version, sha256.lowercase()).toString()
            )
            if (response.has("error")) {
                throw IllegalStateException(response.optString("error", "Could not activate yt-dlp wheel."))
            }
            response.optString("version").also { active ->
                check(active == version) { "Activated yt-dlp version does not match the requested release." }
            }
        }

    private fun module() = python().getModule("ytdlp_bridge")

    private fun python(): Python = synchronized(PYTHON_LOCK) {
        if (!Python.isStarted()) {
            Python.start(AndroidPlatform(appContext))
        }
        val instance = Python.getInstance()
        if (!PERSISTED_WHEEL_CHECKED) {
            PERSISTED_WHEEL_CHECKED = true
            activatePersistedWheel(instance)
        }
        instance
    }

    private fun activatePersistedWheel(instance: Python) {
        val marker = File(appContext.filesDir, "yt-dlp-updates/active.json")
        if (!marker.isFile) return
        try {
            val markerBytes = AtomicFile(marker).openRead().use { it.readBytes() }
            val metadata = JSONObject(markerBytes.toString(Charsets.UTF_8))
            val version = metadata.getString("version")
            if (!isNewerYtDlpVersion(version, BuildConfig.BUNDLED_YTDLP_VERSION)) {
                marker.delete()
                return
            }
            val expectedName = "yt_dlp-" + version + "-py3-none-any.whl"
            require(metadata.optString("filename") == expectedName) {
                "Persisted yt-dlp wheel filename does not match its version."
            }
            val updateDirectory = File(appContext.filesDir, "yt-dlp-updates").canonicalFile
            val wheel = File(metadata.getString("path")).canonicalFile
            require(wheel.toPath().startsWith(updateDirectory.toPath()) && wheel.isFile) {
                "Persisted yt-dlp wheel is outside the private update directory or missing."
            }
            val checksum = metadata.getString("sha256")
            require(checksum.matches(Regex("^[a-fA-F0-9]{64}$"))) {
                "Persisted yt-dlp wheel checksum is invalid."
            }
            val result = JSONObject(
                instance.getModule("ytdlp_bridge")
                    .callAttr("activate_wheel", wheel.absolutePath, version, checksum.lowercase())
                    .toString()
            )
            if (result.has("error") || result.optString("version") != version) {
                throw IllegalStateException(result.optString("error", "Persisted yt-dlp wheel activation failed."))
            }
        } catch (_: Exception) {
            // Keep the APK-bundled yt-dlp available when a cached update is damaged.
            AtomicFile(marker).delete()
        }
    }

    private companion object {
        val PYTHON_LOCK = Any()
        var PERSISTED_WHEEL_CHECKED = false
    }
}
