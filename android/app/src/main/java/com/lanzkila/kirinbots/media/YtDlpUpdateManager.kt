package com.lanzkila.kirinbots.media

import android.content.Context
import android.net.ConnectivityManager
import android.net.NetworkCapabilities
import com.yausername.youtubedl_android.YoutubeDL
import okhttp3.OkHttpClient
import okhttp3.Request
import org.json.JSONObject
import java.io.IOException
import java.util.concurrent.TimeUnit

internal fun normalizeYtDlpUpdateChannel(value: Int): Int =
    if (value == YtDlpUpdateManager.CHANNEL_NIGHTLY) {
        YtDlpUpdateManager.CHANNEL_NIGHTLY
    } else {
        YtDlpUpdateManager.CHANNEL_STABLE
    }

internal fun isSupportedYtDlpUpdateInterval(value: Long): Boolean =
    value == YtDlpUpdateManager.INTERVAL_DAY ||
        value == YtDlpUpdateManager.INTERVAL_WEEK ||
        value == YtDlpUpdateManager.INTERVAL_MONTH

internal fun normalizeYtDlpUpdateInterval(value: Long): Long = when (value) {
    YtDlpUpdateManager.INTERVAL_WEEK -> YtDlpUpdateManager.INTERVAL_WEEK
    YtDlpUpdateManager.INTERVAL_MONTH -> YtDlpUpdateManager.INTERVAL_MONTH
    else -> YtDlpUpdateManager.INTERVAL_DAY
}

data class YtDlpUpdateResult(
    val installedVersion: String,
    val status: String,
    val updated: Boolean,
    val message: String,
    val error: String? = null
)

/**
 * KirinDL-compatible yt-dlp update settings and updater.
 *
 * Stable is the default channel. Automatic checks run on app startup using a saved interval,
 * and both automatic/manual updates share YoutubeDL.updateYoutubeDL().
 */
class YtDlpUpdateManager(context: Context) {
    private val appContext = context.applicationContext
    private val preferences = appContext.getSharedPreferences(PREFERENCES, Context.MODE_PRIVATE)

    fun isAutoUpdateEnabled(): Boolean = preferences.getBoolean(KEY_AUTO_UPDATE, true)

    fun setAutoUpdateEnabled(enabled: Boolean) {
        preferences.edit().putBoolean(KEY_AUTO_UPDATE, enabled).apply()
    }

    fun updateChannel(): Int = normalizeYtDlpUpdateChannel(
        preferences.getInt(KEY_UPDATE_CHANNEL, CHANNEL_STABLE)
    )

    fun setUpdateChannel(channel: Int) {
        preferences.edit()
            .putInt(KEY_UPDATE_CHANNEL, normalizeYtDlpUpdateChannel(channel))
            .putLong(KEY_LAST_UPDATE_TIME, 0L)
            .apply()
    }

    fun updateIntervalMillis(): Long = normalizeYtDlpUpdateInterval(
        preferences.getLong(KEY_UPDATE_INTERVAL, INTERVAL_DAY)
    )

    fun setUpdateIntervalMillis(intervalMillis: Long) {
        require(isSupportedYtDlpUpdateInterval(intervalMillis)) {
            "Unsupported yt-dlp update interval."
        }
        preferences.edit()
            .putLong(KEY_UPDATE_INTERVAL, intervalMillis)
            .putLong(KEY_LAST_UPDATE_TIME, 0L)
            .apply()
    }

    fun lastUpdateTimeMillis(): Long = preferences.getLong(KEY_LAST_UPDATE_TIME, 0L)

    suspend fun installedVersion(): String = YtDlpRuntime.installedVersion(appContext)

    suspend fun checkLatestVersion(): Result<String> = kotlinx.coroutines.withContext(
        kotlinx.coroutines.Dispatchers.IO
    ) {
        try {
            val endpoint = if (updateChannel() == CHANNEL_NIGHTLY) {
                NIGHTLY_RELEASE_URL
            } else {
                STABLE_RELEASE_URL
            }
            val request = Request.Builder()
                .url(endpoint)
                .header("Accept", "application/vnd.github+json")
                .header("User-Agent", "KirinBots-Android-yt-dlp-updater")
                .get()
                .build()

            val version = httpClient.newCall(request).execute().use { response ->
                if (!response.isSuccessful) {
                    throw IOException("yt-dlp release check failed (HTTP " + response.code + ").")
                }
                val body = response.body?.string()?.takeIf { it.isNotBlank() }
                    ?: throw IOException("yt-dlp release check returned an empty response.")
                val release = JSONObject(body)
                release.optString("tag_name").takeIf { it.isNotBlank() }
                    ?: release.optString("name").takeIf { it.isNotBlank() }
                    ?: throw IOException("The yt-dlp release did not include a version tag.")
            }
            Result.success(version)
        } catch (cancelled: kotlinx.coroutines.CancellationException) {
            throw cancelled
        } catch (error: Exception) {
            Result.failure(error)
        }
    }

    suspend fun updateNow(): YtDlpUpdateResult {
        if (!YtDlpRuntime.isIdle()) {
            val version = runCatching { installedVersion() }.getOrDefault("Unavailable")
            return YtDlpUpdateResult(
                installedVersion = version,
                status = "BUSY",
                updated = false,
                message = "Finish active yt-dlp operations before updating the runtime."
            )
        }

        val channel = if (updateChannel() == CHANNEL_NIGHTLY) {
            YoutubeDL.UpdateChannel.NIGHTLY
        } else {
            YoutubeDL.UpdateChannel.STABLE
        }

        return try {
            val status = YtDlpRuntime.update(appContext, channel)
            val version = YtDlpRuntime.installedVersion(appContext)
            preferences.edit()
                .putString(KEY_INSTALLED_VERSION, version)
                .putLong(KEY_LAST_UPDATE_TIME, System.currentTimeMillis())
                .remove(KEY_LAST_ERROR)
                .apply()

            val updated = status == YoutubeDL.UpdateStatus.DONE
            YtDlpUpdateResult(
                installedVersion = version,
                status = status?.toString() ?: "UNKNOWN",
                updated = updated,
                message = if (updated) {
                    "yt-dlp was updated to " + version + "."
                } else {
                    "yt-dlp update check finished (" + status + "). Installed version: " + version + "."
                }
            )
        } catch (cancelled: kotlinx.coroutines.CancellationException) {
            throw cancelled
        } catch (error: Exception) {
            val message = error.message?.take(500) ?: "Unknown yt-dlp update error."
            preferences.edit().putString(KEY_LAST_ERROR, message).apply()
            YtDlpUpdateResult(
                installedVersion = runCatching { installedVersion() }.getOrDefault("Unavailable"),
                status = "FAILED",
                updated = false,
                message = "yt-dlp update failed.",
                error = message
            )
        }
    }

    /**
     * Called once when the app opens, like KirinDL's YtdlpUpdater composable.
     * The read/write gate in YtDlpRuntime guarantees that updates never replace a running binary.
     */
    suspend fun checkAndUpdateIfDue(): YtDlpUpdateResult? {
        if (!isAutoUpdateEnabled()) return null
        if (!isNetworkAvailable()) return null
        if (!YtDlpRuntime.isIdle()) return null

        val lastUpdate = lastUpdateTimeMillis()
        val now = System.currentTimeMillis()
        val interval = updateIntervalMillis()
        if (lastUpdate > 0L && now >= lastUpdate && now - lastUpdate < interval) return null

        return updateNow()
    }

    private fun isNetworkAvailable(): Boolean {
        val manager = appContext.getSystemService(Context.CONNECTIVITY_SERVICE) as? ConnectivityManager
            ?: return false
        val network = manager.activeNetwork ?: return false
        val capabilities = manager.getNetworkCapabilities(network) ?: return false
        return capabilities.hasCapability(NetworkCapabilities.NET_CAPABILITY_INTERNET)
    }

    companion object {
        const val CHANNEL_STABLE = 0
        const val CHANNEL_NIGHTLY = 1

        const val INTERVAL_DAY = 86_400_000L
        const val INTERVAL_WEEK = INTERVAL_DAY * 7L
        const val INTERVAL_MONTH = INTERVAL_DAY * 30L

        const val KEY_AUTO_UPDATE = "yt_dlp_auto_update"
        const val KEY_UPDATE_CHANNEL = "yt_dlp_update_channel"
        const val KEY_UPDATE_INTERVAL = "yt_dlp_update_interval"
        const val KEY_LAST_UPDATE_TIME = "yt_dlp_last_update"
        const val KEY_INSTALLED_VERSION = "yt_dlp_installed_version"
        const val KEY_LAST_ERROR = "yt_dlp_last_error"

        private const val PREFERENCES = "engine_manager"
        private const val STABLE_RELEASE_URL =
            "https://api.github.com/repos/yt-dlp/yt-dlp/releases/latest"
        private const val NIGHTLY_RELEASE_URL =
            "https://api.github.com/repos/yt-dlp/yt-dlp-nightly-builds/releases/latest"

        private val httpClient = OkHttpClient.Builder()
            .connectTimeout(15, TimeUnit.SECONDS)
            .readTimeout(30, TimeUnit.SECONDS)
            .callTimeout(40, TimeUnit.SECONDS)
            .build()
    }
}
