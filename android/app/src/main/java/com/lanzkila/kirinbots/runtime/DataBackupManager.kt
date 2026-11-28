package com.lanzkila.kirinbots.runtime

import android.content.Context
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.io.FileOutputStream
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale
import java.util.TimeZone
import java.util.zip.ZipEntry
import java.util.zip.ZipOutputStream

data class DataBackupResult(
    val created: Boolean,
    val fileName: String? = null,
    val retainedCount: Int = 0
)

/** Daily app-private snapshot of the persistent JSON stores. */
class DataBackupManager(context: Context) {
    private val filesDir = context.applicationContext.filesDir
    private val backupDir = File(filesDir, "data/backups")

    fun createIfDue(now: Long = System.currentTimeMillis()): DataBackupResult =
        createArchive(now, force = false)

    fun createNow(now: Long = System.currentTimeMillis()): DataBackupResult =
        createArchive(now, force = true)

    fun backupFile(fileName: String): File? {
        if (!fileName.matches(Regex("kirinbots-full-backup-[0-9]{8}-[0-9]{6}\\.zip"))) return null
        return File(backupDir, fileName).takeIf { it.isFile }
    }

    private fun createArchive(now: Long, force: Boolean): DataBackupResult =
        synchronized(LOCK) {
            if (!backupDir.exists() && !backupDir.mkdirs()) {
                throw IllegalStateException("Tidak dapat menyediakan folder data/backups.")
            }

            val existing = snapshots()
            val latest = existing.maxByOrNull { it.lastModified() }
            if (!force && latest != null && now >= latest.lastModified() &&
                now - latest.lastModified() < DAILY_INTERVAL_MS
            ) {
                return@synchronized DataBackupResult(false, latest.name, existing.size)
            }

            // Explicit allowlist excludes tokens, preferences, cache and media files.
            val sourceFiles = PERSISTENT_FILES.map { File(filesDir, it) }.filter { it.isFile }
            if (sourceFiles.isEmpty()) {
                return@synchronized DataBackupResult(false, retainedCount = existing.size)
            }

            val stamp = SimpleDateFormat("yyyyMMdd-HHmmss", Locale.US).apply {
                timeZone = TimeZone.getTimeZone("UTC")
            }.format(Date(now))
            val target = File(backupDir, "kirinbots-full-backup-$stamp.zip")
            val temp = File(backupDir, target.name + ".tmp")

            try {
                val manifestFiles = JSONArray()
                sourceFiles.forEach { file ->
                    manifestFiles.put(
                        JSONObject()
                            .put("path", "data/${file.name}")
                            .put("bytes", file.length())
                    )
                }
                val manifest = JSONObject()
                    .put("format", "kirinbots-full-data-backup")
                    .put("version", 1)
                    .put("createdAtUtc", SimpleDateFormat("yyyy-MM-dd'T'HH:mm:ss'Z'", Locale.US).apply {
                        timeZone = TimeZone.getTimeZone("UTC")
                    }.format(Date(now)))
                    .put("files", manifestFiles)
                    .put("excluded", "Discord token, manager credentials, Keystore, SharedPreferences, cache and media")

                FileOutputStream(temp).use { output ->
                    ZipOutputStream(output).use { zip ->
                        writeEntry(zip, "BACKUP-MANIFEST.json", manifest.toString(2).toByteArray(Charsets.UTF_8))
                        writeEntry(
                            zip,
                            "README.txt",
                            (
                                "KirinBots - Full Persistent Data Backup\n\n" +
                                    "Contains app-private JSON stores for bot settings, moderation/community state, " +
                                    "leveling, reminders, anime feeds, social and Telegram bridge subscriptions/queues, notification settings and music library/session data.\n\n" +
                                    "Restore only while KirinBots is stopped. Keep a copy of the original files first.\n" +
                                    "Discord tokens and manager credentials are deliberately excluded.\n"
                                ).toByteArray(Charsets.UTF_8)
                        )
                        sourceFiles.forEach { file ->
                            zip.putNextEntry(ZipEntry("data/${file.name}"))
                            file.inputStream().use { input -> input.copyTo(zip) }
                            zip.closeEntry()
                        }
                        zip.finish()
                        output.fd.sync()
                    }
                }

                if (!temp.renameTo(target)) throw IllegalStateException("Gagal menyimpan arkib backup.")
                prune(now)
                DataBackupResult(true, target.name, snapshots().size)
            } catch (error: Exception) {
                temp.delete()
                throw error
            }
        }

    private fun writeEntry(zip: ZipOutputStream, name: String, bytes: ByteArray) {
        zip.putNextEntry(ZipEntry(name))
        zip.write(bytes)
        zip.closeEntry()
    }

    private fun snapshots(): List<File> =
        backupDir.listFiles()
            ?.filter { it.isFile && it.name.startsWith("kirinbots-full-backup-") && it.name.endsWith(".zip") }
            .orEmpty()
            .sortedByDescending { it.lastModified() }

    /** Prune only after the replacement archive was written successfully. */
    private fun prune(now: Long) {
        val cutoff = now - RETENTION_MS
        snapshots().forEachIndexed { index, file ->
            if (file.lastModified() < cutoff || index >= MAX_SNAPSHOTS) file.delete()
        }
    }

    private companion object {
        val LOCK = Any()
        const val DAILY_INTERVAL_MS = 24L * 60L * 60L * 1000L
        const val RETENTION_MS = 7L * 24L * 60L * 60L * 1000L
        const val MAX_SNAPSHOTS = 7
        val PERSISTENT_FILES = listOf("bot-data.json", "community-data.json", "leveling-data.json", "notification-data.json", "anilist-data.json", "mal-news-data.json", "social-data.json", "telegram-bridge-data.json", "music-data.json", "advanced-data.json", "rss-feed-data.json", "anime-watchlist-data.json")
    }
}
