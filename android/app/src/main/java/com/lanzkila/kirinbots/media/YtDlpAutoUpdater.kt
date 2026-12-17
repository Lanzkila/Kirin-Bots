package com.lanzkila.kirinbots.media

import android.content.Context
import java.net.URI
import android.util.AtomicFile
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import kotlinx.coroutines.withContext
import okhttp3.OkHttpClient
import okhttp3.Request
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.io.FileOutputStream
import java.security.MessageDigest
import java.util.Locale
import java.util.concurrent.TimeUnit

internal data class YtDlpWheelAsset(
    val version: String,
    val filename: String,
    val url: String,
    val sha256: String,
    val sizeBytes: Long,
    val requiresPython: String
)

data class YtDlpAutoUpdateResult(
    val installedVersion: String,
    val latestVersion: String?,
    val updated: Boolean,
    val message: String,
    val error: String? = null
)

/**
 * Installs only the official universal pure-Python yt-dlp wheel from PyPI.
 * The wheel is kept in app-private storage and activated through zipimport;
 * the Chaquopy-bundled package remains available as the offline fallback.
 */
class YtDlpAutoUpdater(context: Context) {
    private val appContext = context.applicationContext
    private val engine = YtDlpEngine(appContext)
    private val updateDirectory = File(appContext.filesDir, UPDATE_DIRECTORY)
    private val markerFile = File(updateDirectory, ACTIVE_MARKER)

    suspend fun checkAndInstallIfDue(): YtDlpAutoUpdateResult = updateMutex.withLock {
        withContext(Dispatchers.IO) {
            val current = engine.installedVersion()
            val preferences = appContext.getSharedPreferences(PREFERENCES, Context.MODE_PRIVATE)
            val lastChecked = preferences.getLong(KEY_LAST_SUCCESSFUL_CHECK, 0L)
            val now = System.currentTimeMillis()
            if (lastChecked > 0L && now >= lastChecked && now - lastChecked < CHECK_INTERVAL_MILLIS) {
                return@withContext YtDlpAutoUpdateResult(
                    installedVersion = current,
                    latestVersion = preferences.getString(KEY_LATEST_VERSION, null),
                    updated = false,
                    message = "Automatic update check is not due yet."
                )
            }
            checkAndInstall(current, preferences)
        }
    }

    suspend fun checkAndInstallNow(): YtDlpAutoUpdateResult = updateMutex.withLock {
        withContext(Dispatchers.IO) {
            checkAndInstall(
                engine.installedVersion(),
                appContext.getSharedPreferences(PREFERENCES, Context.MODE_PRIVATE)
            )
        }
    }

    private suspend fun checkAndInstall(
        installedVersion: String,
        preferences: android.content.SharedPreferences
    ): YtDlpAutoUpdateResult {
        var latestVersion: String? = null
        return try {
            val pythonVersion = engine.pythonVersion()
            val release = fetchPyPiMetadata()
            latestVersion = release.getJSONObject("info").getString("version")
            val asset = selectYtDlpWheel(release, pythonVersion)

            if (!isNewerYtDlpVersion(latestVersion, installedVersion)) {
                preferences.edit()
                    .putLong(KEY_LAST_SUCCESSFUL_CHECK, System.currentTimeMillis())
                    .putString(KEY_LATEST_VERSION, latestVersion)
                    .remove(KEY_LAST_ERROR)
                    .apply()
                return YtDlpAutoUpdateResult(
                    installedVersion = installedVersion,
                    latestVersion = latestVersion,
                    updated = false,
                    message = "yt-dlp is already up to date."
                )
            }

            ensureUpdateDirectory()
            val wheelFile = File(updateDirectory, asset.filename)
            if (wheelFile.isFile && !sha256(wheelFile).equals(asset.sha256, ignoreCase = true)) {
                check(wheelFile.delete()) { "Could not remove an invalid cached yt-dlp wheel." }
            }
            if (!wheelFile.isFile) downloadWheel(asset, wheelFile)

            val oldMarker = markerFile.takeIf { it.isFile }?.readBytes()
            val marker = JSONObject()
                .put("version", asset.version)
                .put("filename", asset.filename)
                .put("path", wheelFile.canonicalPath)
                .put("sha256", asset.sha256)
            writeAtomic(markerFile, marker.toString().toByteArray(Charsets.UTF_8))

            try {
                val activeVersion = engine.activateExternalWheel(
                    wheelFile.canonicalPath,
                    asset.version,
                    asset.sha256
                )
                check(activeVersion == asset.version) {
                    "yt-dlp activated version " + activeVersion + " instead of " + asset.version + "."
                }
            } catch (error: Exception) {
                restoreMarker(oldMarker)
                wheelFile.delete()
                throw error
            }

            preferences.edit()
                .putLong(KEY_LAST_SUCCESSFUL_CHECK, System.currentTimeMillis())
                .putString(KEY_LATEST_VERSION, asset.version)
                .remove(KEY_LAST_ERROR)
                .apply()
            pruneOldWheels(wheelFile)

            YtDlpAutoUpdateResult(
                installedVersion = asset.version,
                latestVersion = asset.version,
                updated = true,
                message = "yt-dlp was updated successfully to " + asset.version + "."
            )
        } catch (cancelled: kotlinx.coroutines.CancellationException) {
            throw cancelled
        } catch (error: Exception) {
            val message = error.message?.take(500) ?: "Unknown yt-dlp update error."
            preferences.edit().putString(KEY_LAST_ERROR, message).apply()
            YtDlpAutoUpdateResult(
                installedVersion = installedVersion,
                latestVersion = latestVersion,
                updated = false,
                message = "yt-dlp update failed; the bundled version remains active.",
                error = message
            )
        }
    }

    private fun fetchPyPiMetadata(): JSONObject {
        val request = Request.Builder()
            .url(PYPI_JSON_URL)
            .header("Accept", "application/vnd.pypi.v1+json")
            .header("User-Agent", "KirinBots-Android-yt-dlp-Updater")
            .get()
            .build()
        httpClient.newCall(request).execute().use { response ->
            check(response.isSuccessful) { "PyPI request failed (HTTP " + response.code + ")." }
            val body = response.body ?: error("PyPI returned an empty response.")
            val contentLength = body.contentLength()
            check(contentLength == -1L || contentLength in 1L..MAX_METADATA_BYTES) {
                "PyPI metadata exceeds the safety limit."
            }
            val text = body.string()
            check(text.length <= MAX_METADATA_BYTES) { "PyPI metadata exceeds the safety limit." }
            return JSONObject(text)
        }
    }

    private fun downloadWheel(asset: YtDlpWheelAsset, destination: File) {
        val partial = File(destination.parentFile, destination.name + ".part")
        partial.delete()
        val request = Request.Builder()
            .url(asset.url)
            .header("Accept", "application/octet-stream")
            .header("User-Agent", "KirinBots-Android-yt-dlp-Updater")
            .get()
            .build()

        try {
            httpClient.newCall(request).execute().use { response ->
                check(response.isSuccessful) { "yt-dlp wheel download failed (HTTP " + response.code + ")." }
                check(
                    response.request.url.isHttps &&
                        response.request.url.host.equals(PYPI_FILE_HOST, ignoreCase = true)
                ) { "yt-dlp wheel was redirected to an untrusted host." }
                val body = response.body ?: error("PyPI did not return the yt-dlp wheel.")
                val contentLength = body.contentLength()
                check(contentLength == -1L || contentLength == asset.sizeBytes) {
                    "yt-dlp wheel size does not match PyPI metadata."
                }

                val digest = MessageDigest.getInstance("SHA-256")
                var total = 0L
                body.byteStream().use { input ->
                    FileOutputStream(partial).use { output ->
                        val buffer = ByteArray(DEFAULT_BUFFER_SIZE * 8)
                        while (true) {
                            val count = input.read(buffer)
                            if (count < 0) break
                            total += count
                            check(total <= MAX_WHEEL_BYTES && total <= asset.sizeBytes) {
                                "yt-dlp wheel exceeds its declared size."
                            }
                            digest.update(buffer, 0, count)
                            output.write(buffer, 0, count)
                        }
                        output.fd.sync()
                    }
                }
                check(total == asset.sizeBytes) { "yt-dlp wheel download is incomplete." }
                check(digest.digest().toHex().equals(asset.sha256, ignoreCase = true)) {
                    "yt-dlp wheel SHA-256 verification failed."
                }
            }

            if (destination.exists()) {
                check(destination.delete()) { "Could not replace the cached yt-dlp wheel." }
            }
            check(partial.renameTo(destination)) { "Could not commit the verified yt-dlp wheel." }
        } catch (error: Exception) {
            partial.delete()
            throw error
        }
    }

    private fun ensureUpdateDirectory() {
        check(updateDirectory.isDirectory || updateDirectory.mkdirs()) {
            "Could not create the private yt-dlp update directory."
        }
    }

    private fun writeAtomic(file: File, bytes: ByteArray) {
        val atomic = AtomicFile(file)
        var stream: FileOutputStream? = null
        try {
            stream = atomic.startWrite()
            stream.write(bytes)
            stream.fd.sync()
            atomic.finishWrite(stream)
        } catch (error: Exception) {
            if (stream != null) atomic.failWrite(stream)
            throw error
        }
    }

    private fun restoreMarker(previous: ByteArray?) {
        if (previous == null) {
            AtomicFile(markerFile).delete()
        } else {
            writeAtomic(markerFile, previous)
        }
    }

    private fun pruneOldWheels(activeWheel: File) {
        updateDirectory.listFiles()
            .orEmpty()
            .filter { it.isFile && it.name.startsWith("yt_dlp-") && it.name.endsWith(".whl") && it != activeWheel }
            .sortedByDescending { it.lastModified() }
            .drop(1)
            .forEach { it.delete() }
    }

    private fun sha256(file: File): String {
        val digest = MessageDigest.getInstance("SHA-256")
        file.inputStream().buffered().use { input ->
            val buffer = ByteArray(DEFAULT_BUFFER_SIZE * 8)
            while (true) {
                val count = input.read(buffer)
                if (count < 0) break
                digest.update(buffer, 0, count)
            }
        }
        return digest.digest().toHex()
    }

    private fun ByteArray.toHex(): String =
        joinToString("") { "%02x".format(Locale.ROOT, it.toInt() and 0xff) }

    private companion object {
        const val PREFERENCES = "yt_dlp_auto_update"
        const val UPDATE_DIRECTORY = "yt-dlp-updates"
        const val ACTIVE_MARKER = "active.json"
        const val KEY_LAST_SUCCESSFUL_CHECK = "last_successful_check"
        const val KEY_LATEST_VERSION = "latest_version"
        const val KEY_LAST_ERROR = "last_error"
        const val PYPI_JSON_URL = "https://pypi.org/pypi/yt-dlp/json"
        const val PYPI_FILE_HOST = "files.pythonhosted.org"
        const val CHECK_INTERVAL_MILLIS = 6L * 60L * 60L * 1000L
        const val MAX_METADATA_BYTES = 2L * 1024L * 1024L
        const val MAX_WHEEL_BYTES = 20L * 1024L * 1024L

        val updateMutex = Mutex()
        val httpClient = OkHttpClient.Builder()
            .connectTimeout(15, TimeUnit.SECONDS)
            .readTimeout(45, TimeUnit.SECONDS)
            .callTimeout(60, TimeUnit.SECONDS)
            .followRedirects(true)
            .build()
    }
}

internal fun isNewerYtDlpVersion(latest: String, installed: String): Boolean {
    val latestParts = parseYtDlpVersion(latest) ?: return false
    val installedParts = parseYtDlpVersion(installed) ?: return false
    for (index in 0 until maxOf(latestParts.size, installedParts.size)) {
        val left = latestParts.getOrElse(index) { 0L }
        val right = installedParts.getOrElse(index) { 0L }
        if (left != right) return left > right
    }
    return false
}

private fun parseYtDlpVersion(value: String): List<Long>? {
    val normalized = value.trim()
    if (!normalized.matches(Regex("^\\d+(?:\\.\\d+){1,3}$"))) return null
    return normalized.split('.').map { it.toLongOrNull() ?: return null }
}

internal fun selectYtDlpWheel(release: JSONObject, pythonVersion: String): YtDlpWheelAsset {
    val info = release.getJSONObject("info")
    val version = info.getString("version")
    require(parseYtDlpVersion(version) != null) { "PyPI returned an invalid stable yt-dlp version." }
    val expectedFilename = "yt_dlp-" + version + "-py3-none-any.whl"
    val urls = release.optJSONArray("urls") ?: JSONArray()
    for (index in 0 until urls.length()) {
        val item = urls.optJSONObject(index) ?: continue
        if (item.optString("filename") != expectedFilename || item.optBoolean("yanked", false)) continue

        val url = item.optString("url")
        val parsed = URI(url)
        require(parsed.scheme.equals("https", ignoreCase = true) &&
            parsed.host.equals("files.pythonhosted.org", ignoreCase = true)
        ) {
            "PyPI returned an untrusted yt-dlp wheel URL."
        }
        val sha256 = item.getJSONObject("digests").optString("sha256").lowercase(Locale.ROOT)
        require(sha256.matches(Regex("^[a-f0-9]{64}$"))) { "PyPI returned an invalid wheel checksum." }
        val size = item.optLong("size", 0L)
        require(size in 1L..(20L * 1024L * 1024L)) { "yt-dlp wheel has an invalid or excessive size." }
        val requiresPython = item.optString("requires_python").ifBlank {
            info.optString("requires_python")
        }
        require(isPythonRequirementCompatible(pythonVersion, requiresPython)) {
            "yt-dlp " + version + " does not support this Python runtime (" +
                pythonVersion + "; requires " + requiresPython + ")."
        }
        return YtDlpWheelAsset(version, expectedFilename, url, sha256, size, requiresPython)
    }
    throw IllegalStateException("PyPI did not publish a compatible universal yt-dlp wheel.")
}

internal fun isPythonRequirementCompatible(pythonVersion: String, requirement: String): Boolean {
    val current = Regex("(\\d+)\\.(\\d+)(?:\\.(\\d+))?")
        .find(pythonVersion)?.groupValues?.drop(1)?.map { it.ifBlank { "0" }.toInt() }
        ?: return false
    val currentParts = listOf(current[0], current[1], current.getOrElse(2) { 0 })
    if (requirement.isBlank()) return true

    val clauses = requirement.split(',').map { it.trim() }.filter { it.isNotEmpty() }
    if (clauses.isEmpty()) return false
    for (clause in clauses) {
        val match = Regex("^(>=|<=|==|!=|>|<|~=)\\s*(\\d+(?:\\.\\d+){0,2})$").matchEntire(clause)
            ?: return false
        val target = match.groupValues[2].split('.').map { it.toInt() }
        val normalizedTarget = listOf(target.getOrElse(0) { 0 }, target.getOrElse(1) { 0 }, target.getOrElse(2) { 0 })
        val comparison = comparePythonVersions(currentParts, normalizedTarget)
        val accepted = when (match.groupValues[1]) {
            ">=" -> comparison >= 0
            "<=" -> comparison <= 0
            ">" -> comparison > 0
            "<" -> comparison < 0
            "==" -> comparison == 0
            "!=" -> comparison != 0
            "~=" -> comparison >= 0 && currentParts[0] == normalizedTarget[0] &&
                (target.size < 2 || currentParts[1] >= normalizedTarget[1])
            else -> false
        }
        if (!accepted) return false
    }
    return true
}

private fun comparePythonVersions(left: List<Int>, right: List<Int>): Int {
    for (index in 0..2) {
        val comparison = left[index].compareTo(right[index])
        if (comparison != 0) return comparison
    }
    return 0
}

internal fun parseFfmpegVersionOutput(output: String): String? =
    Regex("(?im)^\\s*ffmpeg\\s+version\\s+([^\\s]+)")
        .find(output)?.groupValues?.get(1)
