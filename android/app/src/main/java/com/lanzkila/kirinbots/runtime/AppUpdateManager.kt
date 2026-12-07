package com.lanzkila.kirinbots.runtime

import android.content.ClipData
import android.content.Context
import android.content.Intent
import android.content.pm.PackageInfo
import android.content.pm.PackageManager
import android.net.Uri
import android.os.Build
import android.provider.Settings
import androidx.core.content.FileProvider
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

data class AndroidAppUpdate(
    val version: String,
    val tagName: String,
    val releaseNotes: String,
    val publishedAt: String,
    val apkName: String,
    val apkUrl: String,
    val apkSizeBytes: Long,
    val sha256: String
)

/**
 * Stable GitHub Release updater for sideloaded Android builds.
 *
 * The APK is downloaded in-app, SHA-256 checked against the release checksum,
 * and checked for the expected package name, higher versionCode and identical
 * signing certificate before Android's package installer is opened.
 */
object AppUpdateManager {
    private const val RELEASES_URL = "https://api.github.com/repos/Lanzkila/Kirin-Bots/releases?per_page=100"
    private const val CHECKSUM_ASSET = "SHA256SUMS-ANDROID.txt"
    private const val FILE_PROVIDER_SUFFIX = ".fileprovider"
    private const val MAX_APK_BYTES = 500L * 1024L * 1024L
    private const val APK_MIME_TYPE = "application/vnd.android.package-archive"
    private val stableTagPattern = Regex("^v(\\d+)\\.(\\d+)\\.(\\d+)$")

    private val httpClient by lazy {
        OkHttpClient.Builder()
            .connectTimeout(15, TimeUnit.SECONDS)
            .readTimeout(45, TimeUnit.SECONDS)
            .callTimeout(90, TimeUnit.SECONDS)
            .build()
    }

    suspend fun checkForStableUpdate(context: Context): AndroidAppUpdate? = withContext(Dispatchers.IO) {
        val installedVersion = installedPackageInfo(context).versionName.orEmpty()
        require(installedVersion.isNotBlank()) { "Versi aplikasi terpasang tidak dapat dibaca." }

        val releases = JSONArray(downloadText(RELEASES_URL))
        val candidates = buildList {
            for (index in 0 until releases.length()) {
                val release = releases.optJSONObject(index) ?: continue
                if (release.optBoolean("draft") || release.optBoolean("prerelease")) continue

                val tag = release.optString("tag_name")
                val match = stableTagPattern.matchEntire(tag) ?: continue
                val version = match.groupValues.drop(1).joinToString(".")
                if (compareAppVersions(version, installedVersion) <= 0) continue

                val assets = release.optJSONArray("assets") ?: continue
                val assetByName = buildMap {
                    for (assetIndex in 0 until assets.length()) {
                        val asset = assets.optJSONObject(assetIndex) ?: continue
                        val name = asset.optString("name")
                        val url = asset.optString("browser_download_url")
                        if (name.isNotBlank() && url.startsWith("https://")) {
                            put(name, asset)
                        }
                    }
                }

                val selectedApk = Build.SUPPORTED_ABIS.firstNotNullOfOrNull { abi ->
                    assetByName["KirinBots-$version-$abi.apk"]
                } ?: assetByName["KirinBots-$version-universal.apk"]
                    ?: continue

                val checksumAsset = assetByName[CHECKSUM_ASSET] ?: continue
                val apkName = selectedApk.optString("name")
                val checksumText = downloadText(checksumAsset.optString("browser_download_url"))
                val expectedHash = parseReleaseChecksum(checksumText, apkName) ?: continue
                val apkUrl = selectedApk.optString("browser_download_url")
                if (!apkUrl.startsWith("https://")) continue

                add(
                    AndroidAppUpdate(
                        version = version,
                        tagName = tag,
                        releaseNotes = release.optString("body").take(8_000),
                        publishedAt = release.optString("published_at"),
                        apkName = apkName,
                        apkUrl = apkUrl,
                        apkSizeBytes = selectedApk.optLong("size", 0L),
                        sha256 = expectedHash
                    )
                )
            }
        }

        candidates.maxWithOrNull { left, right -> compareAppVersions(left.version, right.version) }
    }

    suspend fun downloadAndVerify(
        context: Context,
        update: AndroidAppUpdate,
        onProgress: (Int) -> Unit = {}
    ): File = withContext(Dispatchers.IO) {
        require(update.apkSizeBytes in 1..MAX_APK_BYTES) {
            "Saiz APK tidak sah atau melebihi had 500 MB."
        }
        require(update.sha256.matches(Regex("^[a-fA-F0-9]{64}$"))) {
            "Checksum release tidak sah."
        }

        val parsedUrl = Uri.parse(update.apkUrl)
        require(parsedUrl.scheme == "https" && parsedUrl.host.equals("github.com", ignoreCase = true)) {
            "URL APK release bukan daripada GitHub yang dibenarkan."
        }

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
            .setClipData(ClipData.newRawUri("Kirin Bots update", uri))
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
    val leftParts = left.split('.').map { it.toLongOrNull() ?: 0L }
    val rightParts = right.split('.').map { it.toLongOrNull() ?: 0L }
    for (index in 0 until maxOf(leftParts.size, rightParts.size)) {
        val leftPart = leftParts.getOrElse(index) { 0L }
        val rightPart = rightParts.getOrElse(index) { 0L }
        if (leftPart != rightPart) return leftPart.compareTo(rightPart)
    }
    return 0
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
