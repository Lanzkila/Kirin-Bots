package com.lanzkila.kirinbots.runtime

import android.Manifest
import android.app.DownloadManager
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.ClipData
import android.content.Context
import android.content.Intent
import android.content.pm.PackageInfo
import android.content.pm.PackageManager
import android.net.Uri
import android.os.Build
import android.os.Environment
import android.provider.Settings
import androidx.core.app.NotificationCompat
import androidx.core.app.NotificationManagerCompat
import androidx.core.content.ContextCompat
import androidx.core.content.FileProvider
import com.lanzkila.kirinbots.BuildConfig
import kotlinx.coroutines.Dispatchers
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

enum class AppUpdateChannel(val displayName: String) {
    STABLE("Stable"),
    PRE_RELEASE("Pre-release")
}

data class AndroidAppUpdate(
    val version: String,
    val tagName: String,
    val releaseNotes: String,
    val publishedAt: String,
    val apkName: String,
    val apkUrl: String,
    val apkSizeBytes: Long,
    val sha256: String,
    val channel: AppUpdateChannel = AppUpdateChannel.STABLE
)

/**
 * Stable and Pre-release GitHub updater for sideloaded Android builds.
 *
 * The APK is downloaded in-app, SHA-256 checked against the release checksum,
 * and checked for the expected package name, higher versionCode and identical
 * signing certificate before Android's package installer is opened.
 */
object AppUpdateManager {
    private const val RELEASES_URL = "https://api.github.com/repos/Lanzkila/Kirin-Bots/releases?per_page=100"
    private const val CHECKSUM_ASSET = "SHA256SUMS-ANDROID.txt"
    private const val UPDATE_PREFERENCES = "kirinbots_app_updates"
    private const val KEY_SELECTED_CHANNEL = "selected_channel"
    private const val KEY_LAST_CHECKED_VERSION = "last_checked_version"
    private const val KEY_LAST_CHECKED_CHANNEL = "last_checked_channel"
    private const val KEY_LAST_SUCCESSFUL_CHECK = "last_successful_check_at"
    private const val KEY_LAST_INSTALLED_VERSION = "last_installed_version"
    private const val KEY_LAST_INSTALLED_CHANNEL = "last_installed_channel"
    private const val KEY_CACHED_UPDATE = "cached_available_update"
    private const val KEY_BACKGROUND_DOWNLOAD_ID = "pending_background_download_id"
    private const val KEY_BACKGROUND_UPDATE_JSON = "pending_background_update_json"
    private const val DEFAULT_CHECK_INTERVAL_MS = 24L * 60L * 60L * 1000L
    private const val FILE_PROVIDER_SUFFIX = ".fileprovider"
    private const val MAX_APK_BYTES = 500L * 1024L * 1024L
    private const val APK_MIME_TYPE = "application/vnd.android.package-archive"
    private const val APP_UPDATE_NOTIFICATION_CHANNEL = "kirinbots_app_updates"
    private const val APP_UPDATE_NOTIFICATION_ID = 32001
    // private val stableTagPattern = Regex("^v(\\d+)\\.(\\d+)\\.(\\d+)$") // Legacy stable-only checker.

    private val httpClient by lazy {
        OkHttpClient.Builder()
            .connectTimeout(15, TimeUnit.SECONDS)
            .readTimeout(45, TimeUnit.SECONDS)
            .callTimeout(90, TimeUnit.SECONDS)
            .build()
    }

    // LEGACY CHECKER — stable-only release lookup. Kept for reference; intentionally disabled.
    //     suspend fun checkForStableUpdate(context: Context): AndroidAppUpdate? = withContext(Dispatchers.IO) {
    //         val installedVersion = installedPackageInfo(context).versionName.orEmpty()
    //         require(installedVersion.isNotBlank()) { "Versi aplikasi terpasang tidak dapat dibaca." }
    //
    //         val releases = JSONArray(downloadText(RELEASES_URL))
    //         val candidates = buildList {
    //             for (index in 0 until releases.length()) {
    //                 val release = releases.optJSONObject(index) ?: continue
    //                 if (release.optBoolean("draft") || release.optBoolean("prerelease")) continue
    //
    //                 val tag = release.optString("tag_name")
    //                 val match = stableTagPattern.matchEntire(tag) ?: continue
    //                 val version = match.groupValues.drop(1).joinToString(".")
    //                 if (compareAppVersions(version, installedVersion) <= 0) continue
    //
    //                 val assets = release.optJSONArray("assets") ?: continue
    //                 val assetByName = buildMap {
    //                     for (assetIndex in 0 until assets.length()) {
    //                         val asset = assets.optJSONObject(assetIndex) ?: continue
    //                         val name = asset.optString("name")
    //                         val url = asset.optString("browser_download_url")
    //                         if (name.isNotBlank() && url.startsWith("https://")) {
    //                             put(name, asset)
    //                         }
    //                     }
    //                 }
    //
    //                 val selectedApk = Build.SUPPORTED_ABIS.firstNotNullOfOrNull { abi ->
    //                     assetByName["KirinBots-$version-$abi.apk"]
    //                 } ?: assetByName["KirinBots-$version-universal.apk"]
    //                     ?: continue
    //
    //                 val checksumAsset = assetByName[CHECKSUM_ASSET] ?: continue
    //                 val apkName = selectedApk.optString("name")
    //                 val checksumText = downloadText(checksumAsset.optString("browser_download_url"))
    //                 val expectedHash = parseReleaseChecksum(checksumText, apkName) ?: continue
    //                 val apkUrl = selectedApk.optString("browser_download_url")
    //                 if (!apkUrl.startsWith("https://")) continue
    //
    //                 add(
    //                     AndroidAppUpdate(
    //                         version = version,
    //                         tagName = tag,
    //                         releaseNotes = release.optString("body").take(8_000),
    //                         publishedAt = release.optString("published_at"),
    //                         apkName = apkName,
    //                         apkUrl = apkUrl,
    //                         apkSizeBytes = selectedApk.optLong("size", 0L),
    //                         sha256 = expectedHash
    //                     )
    //                 )
    //             }
    //         }
    //
    //         candidates.maxWithOrNull { left, right -> compareAppVersions(left.version, right.version) }
    //     }
    // End of preserved legacy stable-only checker.
    private fun installedBuildChannel(): AppUpdateChannel =
        when (BuildConfig.APP_RELEASE_CHANNEL) {
            "PRE_RELEASE" -> AppUpdateChannel.PRE_RELEASE
            else -> AppUpdateChannel.STABLE
        }

    fun getSelectedChannel(context: Context): AppUpdateChannel {
        val preferences = context.getSharedPreferences(UPDATE_PREFERENCES, Context.MODE_PRIVATE)
        val defaultChannel = installedBuildChannel()
        return runCatching {
            AppUpdateChannel.valueOf(
                preferences.getString(KEY_SELECTED_CHANNEL, defaultChannel.name)
                    ?: defaultChannel.name
            )
        }.getOrDefault(defaultChannel)
    }

    fun setSelectedChannel(context: Context, channel: AppUpdateChannel) {
        val preferences = context.getSharedPreferences(UPDATE_PREFERENCES, Context.MODE_PRIVATE)
        if (getSelectedChannel(context) == channel) return
        preferences.edit()
            .putString(KEY_SELECTED_CHANNEL, channel.name)
            .remove(KEY_LAST_CHECKED_VERSION)
            .remove(KEY_LAST_CHECKED_CHANNEL)
            .remove(KEY_LAST_SUCCESSFUL_CHECK)
            .remove(KEY_CACHED_UPDATE)
            .apply()
    }

    fun syncInstalledVersionState(context: Context): Boolean {
        val installedVersion = installedPackageInfo(context).versionName
            ?.takeIf { it.isNotBlank() }
            ?: throw IllegalStateException("Versi aplikasi terpasang tidak dapat dibaca.")
        val preferences = context.getSharedPreferences(UPDATE_PREFERENCES, Context.MODE_PRIVATE)
        val previousVersion = preferences.getString(KEY_LAST_INSTALLED_VERSION, null)
        val installedChannel = installedBuildChannel()
        val previousBuildChannel = preferences.getString(KEY_LAST_INSTALLED_CHANNEL, null)
        if (
            previousVersion == installedVersion &&
                previousBuildChannel == installedChannel.name
        ) {
            return false
        }

        val shouldSyncChannel =
            shouldSyncInstalledBuildChannel(previousBuildChannel, installedChannel) ||
                shouldSyncInstalledAppUpdateChannel(previousVersion, installedVersion)
        val editor = preferences.edit()
            .putString(KEY_LAST_INSTALLED_VERSION, installedVersion)
            .putString(KEY_LAST_INSTALLED_CHANNEL, installedChannel.name)
            .remove(KEY_LAST_CHECKED_VERSION)
            .remove(KEY_LAST_CHECKED_CHANNEL)
            .remove(KEY_LAST_SUCCESSFUL_CHECK)
            .remove(KEY_CACHED_UPDATE)
        if (shouldSyncChannel) {
            editor.putString(KEY_SELECTED_CHANNEL, installedChannel.name)
        }
        editor.apply()
        return previousVersion != null
    }

    fun shouldRunAutomaticUpdateCheck(
        context: Context,
        nowMillis: Long = System.currentTimeMillis(),
        intervalMillis: Long = DEFAULT_CHECK_INTERVAL_MS
    ): Boolean {
        val installedVersion = installedPackageInfo(context).versionName.orEmpty()
        val channel = getSelectedChannel(context)
        val preferences = context.getSharedPreferences(UPDATE_PREFERENCES, Context.MODE_PRIVATE)
        return isAutomaticUpdateCheckDue(
            currentVersion = installedVersion,
            lastCheckedVersion = preferences.getString(KEY_LAST_CHECKED_VERSION, null),
            currentChannel = channel,
            lastCheckedChannel = preferences.getString(KEY_LAST_CHECKED_CHANNEL, null),
            lastCheckedAtMillis = preferences.getLong(KEY_LAST_SUCCESSFUL_CHECK, 0L),
            nowMillis = nowMillis,
            intervalMillis = intervalMillis
        )
    }

    fun restoreCachedAvailableUpdate(context: Context): AndroidAppUpdate? {
        val preferences = context.getSharedPreferences(UPDATE_PREFERENCES, Context.MODE_PRIVATE)
        val raw = preferences.getString(KEY_CACHED_UPDATE, null) ?: return null
        val cached = runCatching { JSONObject(raw).toAndroidAppUpdate() }.getOrNull()
        val installedVersion = installedPackageInfo(context).versionName.orEmpty()
        val channel = getSelectedChannel(context)
        if (
            cached == null ||
                cached.channel != channel ||
                !isUpdateAvailableForChannel(cached.version, installedVersion, channel)
        ) {
            preferences.edit().remove(KEY_CACHED_UPDATE).apply()
            return null
        }
        return cached
    }

    /**
     * Shared release discovery for both manual and automatic checks.
     * Only a successful response updates the cooldown; failures leave the last-success time intact.
     */
    suspend fun checkForUpdate(
        context: Context,
        channel: AppUpdateChannel = getSelectedChannel(context)
    ): AndroidAppUpdate? = withContext(Dispatchers.IO) {
        val installedVersion = installedPackageInfo(context).versionName
            ?.takeIf { it.isNotBlank() }
            ?: throw IllegalStateException("Versi aplikasi terpasang tidak dapat dibaca.")
        val releases = JSONArray(downloadText(RELEASES_URL))
        val candidates = buildList<Pair<String, JSONObject>> {
            for (index in 0 until releases.length()) {
                val release = releases.optJSONObject(index) ?: continue
                val isDraft = release.optBoolean("draft", false)
                val isPreRelease = release.optBoolean("prerelease", false)
                if (!isReleaseEligibleForChannel(isDraft, isPreRelease, channel)) continue

                val tag = release.optString("tag_name").takeIf { it.isNotBlank() } ?: continue
                val version = normalizeAppReleaseVersion(tag) ?: continue
                if (!isReleaseVersionConsistentWithChannel(version, isPreRelease, channel)) continue
                if (!isUpdateAvailableForChannel(version, installedVersion, channel)) continue
                add(version to release)
            }
        }.sortedWith { left, right -> compareAppVersions(right.first, left.first) }

        var latestUpdate: AndroidAppUpdate? = null
        for ((version, release) in candidates) {
            val assets = release.optJSONArray("assets") ?: continue
            val assetByName = buildMap {
                for (assetIndex in 0 until assets.length()) {
                    val asset = assets.optJSONObject(assetIndex) ?: continue
                    val name = asset.optString("name")
                    val url = asset.optString("browser_download_url")
                    if (name.isNotBlank() && url.startsWith("https://")) put(name, asset)
                }
            }
            val selectedApk = Build.SUPPORTED_ABIS.firstNotNullOfOrNull { abi ->
                assetByName["KirinBots-$version-$abi.apk"]
            } ?: assetByName["KirinBots-$version-universal.apk"] ?: continue

            val checksumAsset = assetByName[CHECKSUM_ASSET] ?: continue
            val apkName = selectedApk.optString("name").takeIf { it.isNotBlank() } ?: continue
            val checksumUrl = checksumAsset.optString("browser_download_url")
            if (!checksumUrl.startsWith("https://")) continue
            val expectedHash = parseReleaseChecksum(downloadText(checksumUrl), apkName) ?: continue
            val apkUrl = selectedApk.optString("browser_download_url")
            if (!apkUrl.startsWith("https://")) continue
            val apkSize = selectedApk.optLong("size", 0L)
            if (apkSize !in 1L..MAX_APK_BYTES) continue

            latestUpdate = AndroidAppUpdate(
                version = version,
                tagName = release.optString("tag_name"),
                releaseNotes = release.optString("body").take(8_000),
                publishedAt = release.optString("published_at"),
                apkName = apkName,
                apkUrl = apkUrl,
                apkSizeBytes = apkSize,
                sha256 = expectedHash,
                channel = channel
            )
            break
        }
        // A channel switch or app update may happen while the network request is running.
        // Never let an older request overwrite the new channel/version's cache or cooldown.
        val currentInstalledVersion = installedPackageInfo(context).versionName.orEmpty()
        if (
            currentInstalledVersion != installedVersion ||
            getSelectedChannel(context) != channel
        ) {
            return@withContext latestUpdate
        }

        val preferences = context.getSharedPreferences(UPDATE_PREFERENCES, Context.MODE_PRIVATE)
        val editor = preferences.edit()
            .putString(KEY_LAST_CHECKED_VERSION, installedVersion)
            .putString(KEY_LAST_CHECKED_CHANNEL, channel.name)
            .putLong(KEY_LAST_SUCCESSFUL_CHECK, System.currentTimeMillis())
        if (latestUpdate == null) editor.remove(KEY_CACHED_UPDATE)
        else editor.putString(KEY_CACHED_UPDATE, latestUpdate.toJson().toString())
        editor.apply()
        latestUpdate
    }

    private fun AndroidAppUpdate.toJson(): JSONObject =
        JSONObject()
            .put("version", version)
            .put("tagName", tagName)
            .put("releaseNotes", releaseNotes)
            .put("publishedAt", publishedAt)
            .put("apkName", apkName)
            .put("apkUrl", apkUrl)
            .put("apkSizeBytes", apkSizeBytes)
            .put("sha256", sha256)
            .put("channel", channel.name)

    private fun JSONObject.toAndroidAppUpdate(): AndroidAppUpdate? {
        val version = optString("version").takeIf { isValidAppReleaseVersion(it) } ?: return null
        val tagName = optString("tagName").takeIf { it.isNotBlank() } ?: return null
        val apkName = optString("apkName").takeIf { it.endsWith(".apk", ignoreCase = true) } ?: return null
        val apkUrl = optString("apkUrl")
        val parsedUrl = Uri.parse(apkUrl)
        if (parsedUrl.scheme != "https" || !parsedUrl.host.equals("github.com", ignoreCase = true)) return null
        val apkSize = optLong("apkSizeBytes", 0L)
        if (apkSize !in 1L..MAX_APK_BYTES) return null
        val checksum = optString("sha256").lowercase(Locale.ROOT)
        if (!checksum.matches(Regex("^[a-f0-9]{64}$"))) return null
        val channel = runCatching {
            AppUpdateChannel.valueOf(optString("channel", AppUpdateChannel.STABLE.name))
        }.getOrNull() ?: return null
        return AndroidAppUpdate(
            version = version,
            tagName = tagName,
            releaseNotes = optString("releaseNotes").take(8_000),
            publishedAt = optString("publishedAt"),
            apkName = apkName,
            apkUrl = apkUrl,
            apkSizeBytes = apkSize,
            sha256 = checksum,
            channel = channel
        )
    }

    /**
     * Queue the verified release asset through Android DownloadManager.
     * DownloadManager owns the background transfer and its progress notification.
     * The completion receiver verifies the resulting APK before offering installation.
     */
    fun enqueueBackgroundAppUpdate(
        context: Context,
        update: AndroidAppUpdate
    ): Result<Long> = runCatching {
        validateUpdateMetadata(update)
        require(canShowBackgroundAppUpdateNotification(context)) {
            "Aktifkan notifikasi Kirin Bots dahulu untuk menggunakan muat turun latar belakang. Gunakan Update sekarang jika notifikasi tidak tersedia."
        }
        require(update.apkName.matches(Regex("^[A-Za-z0-9._-]+\\.apk$", RegexOption.IGNORE_CASE))) {
            "Nama APK release tidak sah."
        }

        val preferences = context.getSharedPreferences(UPDATE_PREFERENCES, Context.MODE_PRIVATE)
        val downloadManager = context.getSystemService(Context.DOWNLOAD_SERVICE) as DownloadManager
        val previousId = preferences.getLong(KEY_BACKGROUND_DOWNLOAD_ID, -1L)
        if (previousId >= 0L) {
            val previousStatus = downloadManager.query(
                DownloadManager.Query().setFilterById(previousId)
            )?.use { cursor ->
                if (!cursor.moveToFirst()) null
                else cursor.getInt(cursor.getColumnIndexOrThrow(DownloadManager.COLUMN_STATUS))
            }
            require(
                previousStatus != DownloadManager.STATUS_PENDING &&
                    previousStatus != DownloadManager.STATUS_RUNNING &&
                    previousStatus != DownloadManager.STATUS_PAUSED
            ) {
                "Muat turun kemas kini sebelumnya masih berjalan."
            }
            downloadManager.remove(previousId)
        }

        val request = DownloadManager.Request(Uri.parse(update.apkUrl))
            .setTitle("Kirin Bots ${update.version}")
            .setDescription("Memuat turun kemas kini aplikasi di latar belakang")
            .setMimeType(APK_MIME_TYPE)
            .setAllowedOverRoaming(false)
            // Do not let DownloadManager expose an unverified APK through its own
            // completion notification. Only our post-verification notification opens it.
            .setNotificationVisibility(DownloadManager.Request.VISIBILITY_VISIBLE)
            .setDestinationInExternalFilesDir(
                context,
                Environment.DIRECTORY_DOWNLOADS,
                "KirinBots/Updates/${update.apkName}"
            )

        val downloadId = downloadManager.enqueue(request)
        preferences.edit()
            .putLong(KEY_BACKGROUND_DOWNLOAD_ID, downloadId)
            .putString(KEY_BACKGROUND_UPDATE_JSON, update.toJson().toString())
            .apply()
        downloadId
    }

    fun isPendingBackgroundAppUpdate(
        context: Context,
        downloadId: Long
    ): Boolean =
        context.getSharedPreferences(UPDATE_PREFERENCES, Context.MODE_PRIVATE)
            .getLong(KEY_BACKGROUND_DOWNLOAD_ID, -1L) == downloadId

    fun canShowBackgroundAppUpdateNotification(context: Context): Boolean {
        if (
            Build.VERSION.SDK_INT >= 33 &&
                ContextCompat.checkSelfPermission(
                    context,
                    Manifest.permission.POST_NOTIFICATIONS
                ) != PackageManager.PERMISSION_GRANTED
        ) {
            return false
        }
        if (!NotificationManagerCompat.from(context).areNotificationsEnabled()) return false

        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            val channel = (context.getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager)
                .getNotificationChannel(APP_UPDATE_NOTIFICATION_CHANNEL)
            if (channel?.importance == NotificationManager.IMPORTANCE_NONE) return false
        }
        return true
    }

    fun openBackgroundUpdateNotificationSettings(context: Context) {
        val intent = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            Intent(Settings.ACTION_APP_NOTIFICATION_SETTINGS)
                .putExtra(Settings.EXTRA_APP_PACKAGE, context.packageName)
        } else {
            Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS)
                .setData(Uri.parse("package:${context.packageName}"))
        }
        context.startActivity(intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
    }

    fun resumePendingBackgroundAppUpdate(context: Context): Result<Boolean> {
        val downloadId = context.getSharedPreferences(UPDATE_PREFERENCES, Context.MODE_PRIVATE)
            .getLong(KEY_BACKGROUND_DOWNLOAD_ID, -1L)
        if (downloadId < 0L || !canShowBackgroundAppUpdateNotification(context)) {
            return Result.success(false)
        }
        return handleCompletedBackgroundAppUpdate(context, downloadId)
    }

    /**
     * Called by AppUpdateDownloadReceiver after DownloadManager finishes.
     * The downloaded bytes are copied into private cache, hashed and inspected before
     * a notification is allowed to launch the package installer.
     */
    fun handleCompletedBackgroundAppUpdate(
        context: Context,
        downloadId: Long
    ): Result<Boolean> = runCatching {
        if (!isPendingBackgroundAppUpdate(context, downloadId)) {
            return@runCatching false
        }

        val preferences = context.getSharedPreferences(UPDATE_PREFERENCES, Context.MODE_PRIVATE)
        val updateJson = preferences.getString(KEY_BACKGROUND_UPDATE_JSON, null)
            ?: throw IllegalStateException("Metadata kemas kini latar belakang tidak dijumpai.")
        val update = JSONObject(updateJson).toAndroidAppUpdate()
            ?: throw IllegalStateException("Metadata APK kemas kini tidak sah.")

        val downloadManager = context.getSystemService(Context.DOWNLOAD_SERVICE) as DownloadManager
        val status = downloadManager.query(
            DownloadManager.Query().setFilterById(downloadId)
        )?.use { cursor ->
            if (!cursor.moveToFirst()) null
            else cursor.getInt(cursor.getColumnIndexOrThrow(DownloadManager.COLUMN_STATUS))
        }

        when (status) {
            DownloadManager.STATUS_FAILED -> {
                clearBackgroundDownloadState(context)
                throw IllegalStateException("Muat turun APK gagal dalam Android Download Manager.")
            }
            DownloadManager.STATUS_SUCCESSFUL -> Unit
            else -> return@runCatching false
        }

        val downloadedUri = downloadManager.getUriForDownloadedFile(downloadId)
            ?: throw IllegalStateException("Fail muat turun APK tidak tersedia.")

        val directory = File(context.cacheDir, "app-updates")
        if (!directory.isDirectory && !directory.mkdirs()) {
            throw IllegalStateException("Tidak dapat menyediakan folder kemas kini.")
        }

        val safeVersion = update.version.replace(Regex("[^A-Za-z0-9._-]"), "-")
        val verifiedApk = File(directory, "verified-$safeVersion-${update.apkName}")
        val partialApk = File(directory, verifiedApk.name + ".part")
        partialApk.delete()

        try {
            val digest = MessageDigest.getInstance("SHA-256")
            var totalBytes = 0L
            context.contentResolver.openInputStream(downloadedUri)?.use { input ->
                FileOutputStream(partialApk).use { output ->
                    val buffer = ByteArray(DEFAULT_BUFFER_SIZE * 16)
                    while (true) {
                        val read = input.read(buffer)
                        if (read < 0) break
                        totalBytes += read
                        require(totalBytes <= MAX_APK_BYTES && totalBytes <= update.apkSizeBytes) {
                            "Fail APK melebihi saiz yang dibenarkan."
                        }
                        digest.update(buffer, 0, read)
                        output.write(buffer, 0, read)
                    }
                    output.fd.sync()
                }
            } ?: throw IllegalStateException("Tidak dapat membaca fail APK daripada Download Manager.")

            check(totalBytes == update.apkSizeBytes) {
                "Saiz APK yang dimuat turun tidak sepadan dengan release."
            }
            check(digest.digest().toHex().equals(update.sha256, ignoreCase = true)) {
                "Checksum APK tidak sepadan. Pemasangan dibatalkan."
            }
            verifyApkCompatibility(context, partialApk)

            if (verifiedApk.exists() && !verifiedApk.delete()) {
                throw IllegalStateException("Tidak dapat menggantikan APK kemas kini yang disahkan.")
            }
            if (!partialApk.renameTo(verifiedApk)) {
                throw IllegalStateException("Tidak dapat menyimpan APK kemas kini yang disahkan.")
            }

            val notificationShown = showBackgroundInstallNotification(context, update, verifiedApk)
            if (notificationShown) {
                downloadManager.remove(downloadId)
                clearBackgroundDownloadState(context)
            }
            // Keep the verified-download state when notifications are disabled.
            // MainActivity retries after the user enables notifications and returns.
            true
        } catch (error: Exception) {
            partialApk.delete()
            clearBackgroundDownloadState(context)
            downloadManager.remove(downloadId)
            throw error
        }
    }

    private fun validateUpdateMetadata(update: AndroidAppUpdate) {
        require(update.apkSizeBytes in 1L..MAX_APK_BYTES) {
            "Saiz APK tidak sah atau melebihi had 500 MB."
        }
        require(update.sha256.matches(Regex("^[a-fA-F0-9]{64}$"))) {
            "Checksum release tidak sah."
        }
        val parsedUrl = Uri.parse(update.apkUrl)
        require(
            parsedUrl.scheme == "https" &&
                parsedUrl.host.equals("github.com", ignoreCase = true)
        ) {
            "URL APK release bukan daripada GitHub yang dibenarkan."
        }
    }

    private fun showBackgroundInstallNotification(
        context: Context,
        update: AndroidAppUpdate,
        apk: File
    ): Boolean = runCatching {
        if (!canShowBackgroundAppUpdateNotification(context)) {
            return@runCatching false
        }

        val apkUri = FileProvider.getUriForFile(
            context,
            context.packageName + FILE_PROVIDER_SUFFIX,
            apk
        )
        val installIntent = Intent(Intent.ACTION_VIEW)
            .setDataAndType(apkUri, APK_MIME_TYPE)
            .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_GRANT_READ_URI_PERMISSION)
        installIntent.clipData = ClipData.newRawUri("Kirin Bots update", apkUri)

        val pendingIntent = PendingIntent.getActivity(
            context,
            APP_UPDATE_NOTIFICATION_ID,
            installIntent,
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE
        )

        val notificationManager =
            context.getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            notificationManager.createNotificationChannel(
                NotificationChannel(
                    APP_UPDATE_NOTIFICATION_CHANNEL,
                    "Kirin Bots app updates",
                    NotificationManager.IMPORTANCE_HIGH
                ).apply {
                    description = "Open verified Kirin Bots APK updates for installation"
                }
            )
        }

        val notification = NotificationCompat.Builder(context, APP_UPDATE_NOTIFICATION_CHANNEL)
            .setSmallIcon(android.R.drawable.stat_sys_download_done)
            .setContentTitle("Kirin Bots update ready")
            .setContentText("Tap to install version ${update.version}")
            .setContentIntent(pendingIntent)
            .setAutoCancel(true)
            .setPriority(NotificationCompat.PRIORITY_HIGH)
            .build()

        notificationManager.notify(APP_UPDATE_NOTIFICATION_ID, notification)
        true
    }.getOrDefault(false)

    private fun clearBackgroundDownloadState(context: Context) {
        context.getSharedPreferences(UPDATE_PREFERENCES, Context.MODE_PRIVATE)
            .edit()
            .remove(KEY_BACKGROUND_DOWNLOAD_ID)
            .remove(KEY_BACKGROUND_UPDATE_JSON)
            .apply()
    }

    suspend fun downloadAndVerify(
        context: Context,
        update: AndroidAppUpdate,
        onProgress: (Int) -> Unit = {}
    ): File = withContext(Dispatchers.IO) {
        validateUpdateMetadata(update)

        val directory = File(context.cacheDir, "app-updates")
        if (!directory.isDirectory && !directory.mkdirs()) {
            throw IllegalStateException("Tidak dapat menyediakan folder kemas kini.")
        }

        val destination = File(directory, update.apkName)
        val partial = File(directory, update.apkName + ".part")
        partial.delete()

        try {
            val request = Request.Builder()
                .url(update.apkUrl)
                .header("Accept", "application/octet-stream")
                .header("User-Agent", "Kirin-Bots-Android-Updater")
                .get()
                .build()

            httpClient.newCall(request).execute().use { response ->
                check(response.isSuccessful) { "Muat turun APK gagal (HTTP ${response.code})." }
                val body = response.body ?: error("Server tidak menghantar kandungan APK.")
                val contentLength = body.contentLength()
                if (contentLength > MAX_APK_BYTES) {
                    throw IllegalStateException("APK melebihi had saiz yang dibenarkan.")
                }
                if (contentLength >= 0L && contentLength != update.apkSizeBytes) {
                    throw IllegalStateException("Saiz APK tidak sepadan dengan metadata release.")
                }

                val digest = MessageDigest.getInstance("SHA-256")
                var totalBytes = 0L
                var lastReportedProgress = -1
                body.byteStream().use { input ->
                    FileOutputStream(partial).use { output ->
                        val buffer = ByteArray(DEFAULT_BUFFER_SIZE * 16)
                        while (true) {
                            val read = input.read(buffer)
                            if (read < 0) break
                            totalBytes += read
                            require(totalBytes <= MAX_APK_BYTES && totalBytes <= update.apkSizeBytes) {
                                "Muat turun APK melebihi saiz yang diiklankan."
                            }
                            digest.update(buffer, 0, read)
                            output.write(buffer, 0, read)
                            val progress = ((totalBytes * 100L) / update.apkSizeBytes).toInt().coerceIn(0, 100)
                            if (progress != lastReportedProgress) {
                                lastReportedProgress = progress
                                withContext(Dispatchers.Main.immediate) { onProgress(progress) }
                            }
                        }
                        output.fd.sync()
                    }
                }

                check(totalBytes == update.apkSizeBytes) {
                    "Muat turun APK tidak lengkap."
                }
                val actualHash = digest.digest().toHex()
                check(actualHash.equals(update.sha256, ignoreCase = true)) {
                    "Checksum APK tidak sepadan. Fail kemas kini ditolak."
                }
            }

            verifyApkCompatibility(context, partial)
            if (destination.exists() && !destination.delete()) {
                throw IllegalStateException("Tidak dapat menggantikan APK kemas kini lama.")
            }
            if (!partial.renameTo(destination)) {
                throw IllegalStateException("Tidak dapat menyimpan APK kemas kini yang telah disahkan.")
            }
            onProgress(100)
            destination
        } catch (error: Exception) {
            partial.delete()
            throw error
        }
    }

    fun canRequestInstallPermission(context: Context): Boolean =
        Build.VERSION.SDK_INT < Build.VERSION_CODES.O ||
            context.packageManager.canRequestPackageInstalls()

    fun openInstallPermissionSettings(context: Context) {
        check(Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            "Tetapan pemasangan sumber luar tidak diperlukan pada versi Android ini."
        }
        val intent = Intent(
            Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES,
            Uri.parse("package:${context.packageName}")
        ).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
        context.startActivity(intent)
    }

    fun launchPackageInstaller(context: Context, apk: File) {
        require(apk.isFile && apk.length() > 0L) { "APK kemas kini tidak dijumpai." }
        check(canRequestInstallPermission(context)) {
            "Benarkan Kirin Bots memasang aplikasi daripada sumber ini dahulu."
        }

        val uri = FileProvider.getUriForFile(
            context,
            context.packageName + FILE_PROVIDER_SUFFIX,
            apk
        )
        val intent = Intent(Intent.ACTION_VIEW)
            .setDataAndType(uri, APK_MIME_TYPE)
            .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_GRANT_READ_URI_PERMISSION)
        intent.clipData = ClipData.newRawUri("Kirin Bots update", uri)
        context.startActivity(intent)
    }

    private fun verifyApkCompatibility(context: Context, apk: File) {
        val flags = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.P) {
            PackageManager.GET_SIGNING_CERTIFICATES
        } else {
            @Suppress("DEPRECATION")
            PackageManager.GET_SIGNATURES
        }

        val archive = archivePackageInfo(context, apk, flags)
            ?: throw IllegalStateException("APK yang dimuat turun bukan pakej Android yang sah.")
        require(archive.packageName == context.packageName) {
            "Package ID APK tidak sepadan dengan Kirin Bots."
        }

        val installed = installedPackageInfo(context)
        val archiveVersionCode = packageVersionCode(archive)
        val installedVersionCode = packageVersionCode(installed)
        require(archiveVersionCode > installedVersionCode) {
            "APK tidak mempunyai versionCode yang lebih baharu."
        }

        val installedSignatures = signingCertificateDigests(installed)
        val archiveSignatures = signingCertificateDigests(archive)
        require(installedSignatures.isNotEmpty() && installedSignatures == archiveSignatures) {
            "Tandatangan APK tidak sepadan dengan aplikasi terpasang. Kemas kini dibatalkan untuk melindungi data."
        }
    }

    private fun installedPackageInfo(context: Context): PackageInfo {
        val flags = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.P) {
            PackageManager.GET_SIGNING_CERTIFICATES
        } else {
            @Suppress("DEPRECATION")
            PackageManager.GET_SIGNATURES
        }
        return if (Build.VERSION.SDK_INT >= 33) {
            context.packageManager.getPackageInfo(
                context.packageName,
                PackageManager.PackageInfoFlags.of(flags.toLong())
            )
        } else {
            @Suppress("DEPRECATION")
            context.packageManager.getPackageInfo(context.packageName, flags)
        }
    }

    private fun archivePackageInfo(context: Context, apk: File, flags: Int): PackageInfo? =
        if (Build.VERSION.SDK_INT >= 33) {
            context.packageManager.getPackageArchiveInfo(
                apk.absolutePath,
                PackageManager.PackageInfoFlags.of(flags.toLong())
            )
        } else {
            @Suppress("DEPRECATION")
            context.packageManager.getPackageArchiveInfo(apk.absolutePath, flags)
        }

    private fun packageVersionCode(info: PackageInfo): Long =
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.P) info.longVersionCode
        else {
            @Suppress("DEPRECATION")
            info.versionCode.toLong()
        }

    private fun signingCertificateDigests(info: PackageInfo): Set<String> {
        val signatures = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.P) {
            info.signingInfo?.apkContentsSigners?.toList().orEmpty()
        } else {
            @Suppress("DEPRECATION")
            info.signatures?.toList().orEmpty()
        }
        return signatures.map { signature ->
            MessageDigest.getInstance("SHA-256").digest(signature.toByteArray()).toHex()
        }.toSet()
    }

    private fun downloadText(url: String): String {
        val parsedUrl = Uri.parse(url)
        require(parsedUrl.scheme == "https" && parsedUrl.host?.lowercase(Locale.ROOT) in setOf("api.github.com", "github.com")) {
            "URL metadata release bukan daripada GitHub yang dibenarkan."
        }
        val request = Request.Builder()
            .url(url)
            .header("Accept", "application/vnd.github+json")
            .header("User-Agent", "Kirin-Bots-Android-Updater")
            .get()
            .build()
        httpClient.newCall(request).execute().use { response ->
            check(response.isSuccessful) { "GitHub release request failed (HTTP ${response.code})." }
            return response.body?.string()
                ?: throw IllegalStateException("GitHub returned an empty release response.")
        }
    }
}

internal fun compareAppVersions(left: String, right: String): Int {
    val leftVersion = parseAppReleaseVersion(left)
        ?: throw IllegalArgumentException("Versi aplikasi tidak sah: $left")
    val rightVersion = parseAppReleaseVersion(right)
        ?: throw IllegalArgumentException("Versi aplikasi tidak sah: $right")
    for (index in 0 until maxOf(leftVersion.numericParts.size, rightVersion.numericParts.size)) {
        val leftPart = leftVersion.numericParts.getOrElse(index) { 0L }
        val rightPart = rightVersion.numericParts.getOrElse(index) { 0L }
        if (leftPart != rightPart) return leftPart.compareTo(rightPart)
    }
    return comparePreReleaseIdentifiers(leftVersion.preReleaseIdentifiers, rightVersion.preReleaseIdentifiers)
}

private fun comparePreReleaseIdentifiers(left: List<String>?, right: List<String>?): Int {
    if (left == null && right == null) return 0
    if (left == null) return 1
    if (right == null) return -1
    for (index in 0 until maxOf(left.size, right.size)) {
        if (index >= left.size) return -1
        if (index >= right.size) return 1
        val leftId = left[index]
        val rightId = right[index]
        val leftNumber = leftId.toLongOrNull()
        val rightNumber = rightId.toLongOrNull()
        val comparison = when {
            leftNumber != null && rightNumber != null -> leftNumber.compareTo(rightNumber)
            leftNumber != null -> -1
            rightNumber != null -> 1
            else -> leftId.compareTo(rightId, ignoreCase = true)
        }
        if (comparison != 0) return comparison
    }
    return 0
}

private data class ParsedAppReleaseVersion(
    val numericParts: List<Long>,
    val preReleaseIdentifiers: List<String>?
)

private val APP_RELEASE_VERSION_PATTERN =
    Regex("^v?(\\d+)\\.(\\d+)\\.(\\d+)(?:\\.(\\d+))?(?:-(dev-(?:[1-9]|1[0-2])))?$")

private fun parseAppReleaseVersion(value: String): ParsedAppReleaseVersion? {
    val match = APP_RELEASE_VERSION_PATTERN.matchEntire(value.trim()) ?: return null
    val numericParts = mutableListOf<Long>()
    for (part in match.groupValues.slice(1..4)) {
        val parsed = part.ifBlank { "0" }.toLongOrNull() ?: return null
        numericParts += parsed
    }
    val preRelease = match.groupValues[5]
        .takeIf { it.isNotBlank() }
        ?.split(Regex("[.-]"))
        ?.takeIf { identifiers -> identifiers.all { it.isNotBlank() } }
    return ParsedAppReleaseVersion(numericParts, preRelease)
}

internal fun normalizeAppReleaseVersion(tag: String): String? {
    val normalized = tag.trim().removePrefix("v").removePrefix("V")
    return normalized.takeIf { parseAppReleaseVersion(it) != null }
}

internal fun isValidAppReleaseVersion(version: String): Boolean =
    parseAppReleaseVersion(version) != null

internal fun isDevelopmentAppVersion(version: String): Boolean =
    parseAppReleaseVersion(version)?.preReleaseIdentifiers != null

internal fun channelForInstalledAppVersion(version: String): AppUpdateChannel =
    if (isDevelopmentAppVersion(version)) AppUpdateChannel.PRE_RELEASE
    else AppUpdateChannel.STABLE

internal fun shouldSyncInstalledAppUpdateChannel(
    previousVersion: String?,
    installedVersion: String
): Boolean =
    previousVersion == null ||
        channelForInstalledAppVersion(previousVersion) !=
        channelForInstalledAppVersion(installedVersion)

internal fun shouldSyncInstalledBuildChannel(
    previousBuildChannel: String?,
    installedBuildChannel: AppUpdateChannel
): Boolean =
    previousBuildChannel != installedBuildChannel.name

internal fun isReleaseVersionConsistentWithChannel(
    version: String,
    isPreRelease: Boolean,
    channel: AppUpdateChannel
): Boolean {
    val parsed = parseAppReleaseVersion(version) ?: return false
    val isDevelopmentVersion = parsed.preReleaseIdentifiers != null
    return when (channel) {
        AppUpdateChannel.STABLE -> !isPreRelease && !isDevelopmentVersion
        // GitHub's prerelease flag is the channel marker. The public Android
        // versionName/tag remain plain (for example 0.3.19 / v0.3.19).
        AppUpdateChannel.PRE_RELEASE -> isPreRelease
    }
}

internal fun isUpdateAvailableForChannel(
    candidateVersion: String,
    installedVersion: String,
    channel: AppUpdateChannel
): Boolean {
    val candidate = parseAppReleaseVersion(candidateVersion) ?: return false
    val installed = parseAppReleaseVersion(installedVersion) ?: return false

    // Stable must never accept a legacy dev-suffixed tag. Pre-release eligibility
    // is determined by GitHub metadata before this comparison, not by versionName. 
    if (channel == AppUpdateChannel.STABLE && candidate.preReleaseIdentifiers != null) return false

    val coreComparison = compareNumericVersionParts(candidate.numericParts, installed.numericParts)
    if (coreComparison != 0) return coreComparison > 0
    if (channel == AppUpdateChannel.STABLE) {
        return comparePreReleaseIdentifiers(
            candidate.preReleaseIdentifiers,
            installed.preReleaseIdentifiers
        ) > 0
    }
    if (candidate.preReleaseIdentifiers == null) {
        return comparePreReleaseIdentifiers(null, installed.preReleaseIdentifiers) > 0
    }
    if (installed.preReleaseIdentifiers == null) return true
    return comparePreReleaseIdentifiers(
        candidate.preReleaseIdentifiers,
        installed.preReleaseIdentifiers
    ) > 0
}

private fun compareNumericVersionParts(left: List<Long>, right: List<Long>): Int {
    for (index in 0 until maxOf(left.size, right.size)) {
        val leftPart = left.getOrElse(index) { 0L }
        val rightPart = right.getOrElse(index) { 0L }
        if (leftPart != rightPart) return leftPart.compareTo(rightPart)
    }
    return 0
}

internal fun isReleaseEligibleForChannel(
    isDraft: Boolean,
    isPreRelease: Boolean,
    channel: AppUpdateChannel
): Boolean {
    if (isDraft) return false
    return when (channel) {
        AppUpdateChannel.STABLE -> !isPreRelease
        AppUpdateChannel.PRE_RELEASE -> isPreRelease
    }
}

internal fun isAutomaticUpdateCheckDue(
    currentVersion: String,
    lastCheckedVersion: String?,
    currentChannel: AppUpdateChannel,
    lastCheckedChannel: String?,
    lastCheckedAtMillis: Long,
    nowMillis: Long,
    intervalMillis: Long
): Boolean {
    require(intervalMillis > 0L) { "Tempoh semakan automatik mestilah lebih daripada sifar." }
    if (lastCheckedVersion != currentVersion) return true
    if (lastCheckedChannel != currentChannel.name) return true
    if (lastCheckedAtMillis <= 0L || nowMillis < lastCheckedAtMillis) return true
    return nowMillis - lastCheckedAtMillis >= intervalMillis
}

internal fun parseReleaseChecksum(checksumText: String, assetName: String): String? {
    for (line in checksumText.lineSequence()) {
        val parts = line.trim().split(Regex("\\s+"), limit = 2)
        if (parts.size != 2) continue
        val filename = parts[1].trim().removePrefix("*")
        val hash = parts[0].lowercase(Locale.ROOT)
        if (filename == assetName && hash.matches(Regex("^[a-f0-9]{64}$"))) return hash
    }
    return null
}

private fun ByteArray.toHex(): String = joinToString("") { "%02x".format(Locale.ROOT, it.toInt() and 0xff) }
