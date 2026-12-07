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
import okhttp3.Response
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
    val apkAssetId: Long,
    val apkSizeBytes: Long,
    val sha256: String
)

private data class UpdateServiceConfig(
    val baseUrl: String,
    val token: String
) {
    fun assetUrl(platform: String, tagName: String, assetId: Long): String =
        baseUrl + "/v1/app-updates/" + platform + "/releases/" +
            Uri.encode(tagName) + "/assets/" + assetId
}

/**
 * Stable Android updater backed by the authenticated Cloud Sync Worker.
 *
 * The Worker keeps the private GitHub read token secret and returns short-lived
 * GitHub asset redirects. This app only stores the existing Cloud Sync bearer
 * token, downloads the selected APK, verifies SHA-256 and signing identity,
 * then opens Android's package installer for the final user confirmation.
 */
object AppUpdateManager {
    private const val UPDATE_SERVICE_PATH = "/v1/app-updates/android"
    private const val FILE_PROVIDER_SUFFIX = ".fileprovider"
    private const val MAX_APK_BYTES = 500L * 1024L * 1024L
    private const val APK_MIME_TYPE = "application/vnd.android.package-archive"
    private val stableTagPattern = Regex("""^v(\d+)\.(\d+)\.(\d+)$""")
    private val trustedAssetHosts = setOf(
        "release-assets.githubusercontent.com",
        "objects.githubusercontent.com",
        "github-cloud.s3.amazonaws.com"
    )

    private val httpClient by lazy {
        OkHttpClient.Builder()
            .connectTimeout(15, TimeUnit.SECONDS)
            .readTimeout(90, TimeUnit.SECONDS)
            .callTimeout(10, TimeUnit.MINUTES)
            .followRedirects(false)
            .followSslRedirects(false)
            .build()
    }

    suspend fun checkForStableUpdate(context: Context): AndroidAppUpdate? = withContext(Dispatchers.IO) {
        val service = updateServiceConfig(context)
        val installedVersion = installedPackageInfo(context).versionName.orEmpty()
        require(installedVersion.isNotBlank()) { "Versi aplikasi terpasang tidak dapat dibaca." }

        val response = requestWorkerJson(service, UPDATE_SERVICE_PATH)
        check(response.optBoolean("ok")) {
            response.optString("error").ifBlank { "Worker tidak dapat menyemak release Android." }
        }
        val release = response.optJSONObject("release") ?: return@withContext null

        val tagName = release.optString("tagName")
        val match = stableTagPattern.matchEntire(tagName)
            ?: throw IllegalStateException("Worker returned an invalid stable Android release tag.")
        val version = match.groupValues.drop(1).joinToString(".")
        require(release.optString("version") == version) {
            "Versi release Android tidak sepadan dengan tag stable."
        }
        if (compareAppVersions(version, installedVersion) <= 0) return@withContext null

        val assets = release.optJSONArray("assets")
            ?: throw IllegalStateException("Stable Android release tidak mempunyai senarai asset.")
        val assetByName = buildMap {
            for (index in 0 until assets.length()) {
                val asset = assets.optJSONObject(index) ?: continue
                val name = asset.optString("name")
                val id = asset.optLong("id", -1L)
                if (name.isNotBlank() && id > 0L) put(name, asset)
            }
        }

        val selectedApk = Build.SUPPORTED_ABIS.firstNotNullOfOrNull { abi ->
            assetByName["KirinBots-" + version + "-" + abi + ".apk"]
        } ?: assetByName["KirinBots-" + version + "-universal.apk"]
            ?: throw IllegalStateException("Stable Android release tidak menyediakan APK untuk ABI telefon ini.")

        val checksumAsset = assetByName["SHA256SUMS-ANDROID.txt"]
            ?: assetByName["SHA256SUMS.txt"]
            ?: throw IllegalStateException("Stable Android release tidak mempunyai SHA256SUMS file.")

        val apkName = selectedApk.optString("name")
        val expectedHash = parseReleaseChecksum(
            downloadReleaseAssetText(service, tagName, checksumAsset.optLong("id", -1L)),
            apkName
        ) ?: throw IllegalStateException("Checksum APK tiada dalam manifest release.")

        val apkAssetId = selectedApk.optLong("id", -1L)
        val apkSize = selectedApk.optLong("size", 0L)
        require(apkAssetId > 0L && apkSize in 1..MAX_APK_BYTES) {
            "Metadata APK stable release tidak sah."
        }

        AndroidAppUpdate(
            version = version,
            tagName = tagName,
            releaseNotes = release.optString("releaseNotes").take(8_000),
            publishedAt = release.optString("publishedAt"),
            apkName = apkName,
            apkAssetId = apkAssetId,
            apkSizeBytes = apkSize,
            sha256 = expectedHash
        )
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

        val service = updateServiceConfig(context)
        val directory = File(context.cacheDir, "app-updates")
        if (!directory.isDirectory && !directory.mkdirs()) {
            throw IllegalStateException("Tidak dapat menyediakan folder kemas kini.")
        }

        val destination = File(directory, update.apkName)
        val partial = File(directory, update.apkName + ".part")
        partial.delete()

        try {
            val response = openReleaseAsset(
                service,
                service.assetUrl("android", update.tagName, update.apkAssetId)
            )
            response.use { assetResponse ->
                check(assetResponse.isSuccessful) {
                    "Muat turun APK gagal (HTTP " + assetResponse.code + ")."
                }
                val body = assetResponse.body ?: error("Worker tidak menghantar kandungan APK.")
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
            directory.listFiles()
                ?.filter { file ->
                    file.isFile && file != destination &&
                        (file.name.endsWith(".apk", ignoreCase = true) || file.name.endsWith(".part", ignoreCase = true))
                }
                ?.forEach { it.delete() }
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
            Uri.parse("package:" + context.packageName)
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

    private fun updateServiceConfig(context: Context): UpdateServiceConfig {
        val store = MalNewsSyncConfigStore(context.applicationContext)
        val endpoint = store.endpoint()?.trim()?.trimEnd('/').orEmpty()
        val token = store.token().orEmpty()
        require(endpoint.isNotBlank() && token.length >= 32) {
            "Configure Cloud Sync Worker URL dan token dahulu. Update aplikasi menggunakan Worker yang sama untuk akses release private."
        }
        val uri = Uri.parse(endpoint)
        require(uri.scheme == "https" && !uri.host.isNullOrBlank() &&
            uri.query == null && uri.fragment == null &&
            (uri.path.isNullOrBlank() || uri.path == "/")
        ) { "Cloud Sync Worker URL tidak sah untuk pemeriksaan update." }
        return UpdateServiceConfig(endpoint, token)
    }

    private fun requestWorkerJson(config: UpdateServiceConfig, path: String): JSONObject {
        val request = Request.Builder()
            .url(config.baseUrl + path)
            .header("Accept", "application/json")
            .header("Authorization", "Bearer " + config.token)
            .header("User-Agent", "Kirin-Bots-Android-Updater")
            .get()
            .build()
        httpClient.newCall(request).execute().use { response ->
            check(response.isSuccessful) {
                "Update Worker request gagal (HTTP " + response.code + "). Semak GITHUB_RELEASES_TOKEN pada Worker."
            }
            return JSONObject(response.body?.string() ?: error("Update Worker returned an empty response."))
        }
    }

    private fun downloadReleaseAssetText(
        config: UpdateServiceConfig,
        tagName: String,
        assetId: Long
    ): String {
        val response = openReleaseAsset(config, config.assetUrl("android", tagName, assetId))
        response.use {
            check(it.isSuccessful) { "Gagal membaca checksum release (HTTP " + it.code + ")." }
            return it.body?.string() ?: throw IllegalStateException("Checksum release kosong.")
        }
    }

    private fun openReleaseAsset(config: UpdateServiceConfig, workerUrl: String): Response {
        val workerRequest = Request.Builder()
            .url(workerUrl)
            .header("Accept", "application/octet-stream")
            .header("Authorization", "Bearer " + config.token)
            .header("User-Agent", "Kirin-Bots-Android-Updater")
            .get()
            .build()
        val workerResponse = httpClient.newCall(workerRequest).execute()

        if (workerResponse.code in 300..399) {
            val location = workerResponse.header("Location")
            workerResponse.close()
            require(!location.isNullOrBlank()) { "Update Worker tidak memberikan URL asset sementara." }
            val target = Uri.parse(location)
            val host = target.host?.lowercase(Locale.ROOT).orEmpty()
            require(target.scheme == "https" &&
                (host.endsWith(".githubusercontent.com") || host == "github-cloud.s3.amazonaws.com")
            ) { "Update Worker memberikan redirect asset yang tidak dipercayai." }

            val redirectRequest = Request.Builder()
                .url(location)
                .header("User-Agent", "Kirin-Bots-Android-Updater")
                .get()
                .build()
            return httpClient.newCall(redirectRequest).execute()
        }

        if (!workerResponse.isSuccessful) {
            val status = workerResponse.code
            workerResponse.close()
            throw IllegalStateException("Update Worker gagal mendapatkan asset (HTTP " + status + ").")
        }
        return workerResponse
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
        val parts = line.trim().split(Regex("""\s+"""), limit = 2)
        if (parts.size != 2) continue
        val filename = parts[1].trim().removePrefix("*")
        val hash = parts[0].lowercase(Locale.ROOT)
        if (filename == assetName && hash.matches(Regex("^[a-f0-9]{64}$"))) return hash
    }
    return null
}

private fun ByteArray.toHex(): String = joinToString("") { "%02x".format(Locale.ROOT, it.toInt() and 0xff) }
