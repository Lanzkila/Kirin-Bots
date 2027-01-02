package com.lanzkila.kirinbots.runtime

import android.content.Context
import android.util.AtomicFile
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.io.FileNotFoundException
import java.io.FileOutputStream
import java.net.URI
import java.security.MessageDigest
import java.util.Locale

data class UnifiedNotificationEntry(
    val id: String,
    val platform: String,
    val title: String,
    val body: String,
    val source: String,
    val url: String?,
    val imageUrl: String?,
    val publishedAt: Long,
    val recordedAt: Long,
    val guildId: String,
    val channelId: String,
    val status: String
)

/** Shared Android event history for the existing social and Telegram pollers. */
class UnifiedNotificationDataStore(context: Context) {
    private val file = AtomicFile(File(context.applicationContext.filesDir, FILE_NAME))

    fun list(limit: Int = MAX_ENTRIES): List<UnifiedNotificationEntry> = synchronized(LOCK) {
        readEntries().sortedByDescending { it.recordedAt }.take(limit.coerceIn(1, MAX_ENTRIES))
    }

    fun record(
        platform: String,
        title: String,
        body: String = "",
        source: String = "",
        url: String? = null,
        imageUrl: String? = null,
        publishedAt: Long? = null,
        key: String = "",
        guildId: String = "",
        channelId: String = "",
        queued: Boolean = false
    ) = synchronized(LOCK) {
        val safePlatform = platform.trim().lowercase(Locale.ROOT)
        require(safePlatform in SUPPORTED_PLATFORMS) { "Unsupported notification platform." }
        val safeTitle = UnifiedNotificationPolicy.clean(title, 180)
        require(safeTitle.isNotBlank()) { "Notification title cannot be empty." }

        val now = System.currentTimeMillis()
        val safeSource = UnifiedNotificationPolicy.clean(source, 180)
        val safeBody = UnifiedNotificationPolicy.clean(body, MAX_BODY)
        val safeUrl = UnifiedNotificationPolicy.safeItemUrl(url)
        val safeImage = UnifiedNotificationPolicy.safeImageUrl(imageUrl)
        val eventTime = (publishedAt ?: now).takeIf { it > 0L }?.coerceAtMost(now + MAX_FUTURE_SKEW_MS) ?: now
        val identityKey = UnifiedNotificationPolicy.clean(key, 240).ifBlank { safeUrl.orEmpty() }
        val identity = if (identityKey.isNotBlank()) {
            listOf(safePlatform, safeSource, identityKey).joinToString("|")
        } else {
            listOf(safePlatform, safeSource, safeUrl.orEmpty(), safeTitle, eventTime.toString()).joinToString("|")
        }
        val item = UnifiedNotificationEntry(
            id = UnifiedNotificationPolicy.hash(identity),
            platform = safePlatform,
            title = safeTitle,
            body = safeBody,
            source = safeSource,
            url = safeUrl,
            imageUrl = safeImage,
            publishedAt = eventTime,
            recordedAt = now,
            guildId = UnifiedNotificationPolicy.clean(guildId, 24),
            channelId = UnifiedNotificationPolicy.clean(channelId, 24),
            status = if (queued) STATUS_QUEUED else STATUS_SENT
        )

        val entries = readEntries().toMutableList()
        val oldIndex = entries.indexOfFirst { it.id == item.id }
        if (oldIndex >= 0) {
            if (entries[oldIndex].status == STATUS_SENT) {
                entries.removeAt(oldIndex)
                writeEntries((entries + item.copy(status = STATUS_SENT)).sortedByDescending { it.recordedAt }.take(MAX_ENTRIES))
                return@synchronized
            }
            entries.removeAt(oldIndex)
        }
        writeEntries((entries + item).sortedByDescending { it.recordedAt }.take(MAX_ENTRIES))
    }

    private fun readEntries(): List<UnifiedNotificationEntry> {
        return try {
            val root = file.openRead().bufferedReader(Charsets.UTF_8).use { JSONObject(it.readText()) }
            val array = root.optJSONArray("notifications") ?: JSONArray()
            buildList {
                for (index in 0 until array.length()) {
                    val json = array.optJSONObject(index) ?: continue
                    val platform = json.optString("platform").lowercase(Locale.ROOT)
                    val title = UnifiedNotificationPolicy.clean(json.optString("title"), 180)
                    if (platform !in SUPPORTED_PLATFORMS || title.isBlank()) continue
                    val publishedAt = json.optLong("publishedAt", 0L).takeIf { it > 0L } ?: continue
                    add(
                        UnifiedNotificationEntry(
                            id = json.optString("id").take(64),
                            platform = platform,
                            title = title,
                            body = UnifiedNotificationPolicy.clean(json.optString("body"), MAX_BODY),
                            source = UnifiedNotificationPolicy.clean(json.optString("source"), 180),
                            url = UnifiedNotificationPolicy.safeSourceUrl(platform, json.optString("url").takeUnless { it == "null" }),
                            imageUrl = UnifiedNotificationPolicy.safeImageUrl(json.optString("imageUrl").takeUnless { it == "null" }),
                            publishedAt = publishedAt,
                            recordedAt = json.optLong("recordedAt", publishedAt).coerceAtLeast(publishedAt),
                            guildId = UnifiedNotificationPolicy.clean(json.optString("guildId"), 24),
                            channelId = UnifiedNotificationPolicy.clean(json.optString("channelId"), 24),
                            status = if (json.optString("status") == STATUS_QUEUED) STATUS_QUEUED else STATUS_SENT
                        )
                    )
                }
            }
        } catch (_: FileNotFoundException) {
            emptyList()
        } catch (_: Exception) {
            emptyList()
        }
    }

    private fun writeEntries(entries: List<UnifiedNotificationEntry>) {
        val array = JSONArray()
        entries.take(MAX_ENTRIES).forEach { item ->
            array.put(
                JSONObject()
                    .put("id", item.id)
                    .put("platform", item.platform)
                    .put("title", item.title)
                    .put("body", item.body)
                    .put("source", item.source)
                    .put("url", item.url ?: JSONObject.NULL)
                    .put("imageUrl", item.imageUrl ?: JSONObject.NULL)
                    .put("publishedAt", item.publishedAt)
                    .put("recordedAt", item.recordedAt)
                    .put("guildId", item.guildId)
                    .put("channelId", item.channelId)
                    .put("status", item.status)
            )
        }
        val root = JSONObject().put("version", 1).put("notifications", array)
        var output: FileOutputStream? = null
        try {
            output = file.startWrite()
            output.write(root.toString().toByteArray(Charsets.UTF_8))
            output.fd.sync()
            file.finishWrite(output)
        } catch (error: Exception) {
            output?.let(file::failWrite)
            throw error
        }
    }

    private companion object {
        const val FILE_NAME = "unified-notifications.json"
        const val MAX_ENTRIES = 120
        const val MAX_BODY = 1600
        const val MAX_FUTURE_SKEW_MS = 5L * 60L * 1000L
        const val STATUS_SENT = "sent"
        const val STATUS_QUEUED = "queued"
        val SUPPORTED_PLATFORMS = setOf(
            "youtube", "twitch", "github", "tiktok", "instagram", "bluesky",
            "mastodon", "medium", "tumblr", "substack", "rss", "telegram"
        )
        val LOCK = Any()
    }
}

internal object UnifiedNotificationPolicy {
    private val fixedSourceHosts = mapOf(
        "youtube" to setOf("youtube.com", "www.youtube.com", "m.youtube.com", "youtu.be"),
        "twitch" to setOf("twitch.tv", "www.twitch.tv", "m.twitch.tv"),
        "github" to setOf("github.com", "www.github.com"),
        "telegram" to setOf("t.me", "www.t.me", "telegram.me", "www.telegram.me"),
        "tiktok" to setOf("tiktok.com", "www.tiktok.com", "m.tiktok.com"),
        "instagram" to setOf("instagram.com", "www.instagram.com"),
        "bluesky" to setOf("bsky.app"),
        "medium" to setOf("medium.com", "www.medium.com", "*.medium.com"),
        "tumblr" to setOf("*.tumblr.com"),
        "substack" to setOf("*.substack.com")
    )
    private val imageHosts = setOf(
        "i.ytimg.com", "static-cdn.jtvnw.net",
        "avatars.githubusercontent.com", "user-images.githubusercontent.com",
        "*.tiktokcdn.com", "*.tiktokv.com", "*.cdninstagram.com", "*.fbcdn.net",
        "cdn.bsky.app", "*.substackcdn.com", "64.media.tumblr.com"
    )

    fun clean(value: String?, max: Int): String = value.orEmpty()
        .replace(Regex("<[^>]*>"), " ")
        .replace(Regex("[\\u0000-\\u001f\\u007f]"), " ")
        .replace(Regex("\\s+"), " ")
        .trim()
        .take(max)

    fun safeSourceUrl(platform: String, value: String?): String? {
        if (platform == "rss" || platform == "mastodon") return safePublicHttpsUrl(value)
        val allowed = fixedSourceHosts[platform] ?: return null
        return safeHttpsUrl(value, allowed)
    }

    fun safeItemUrl(value: String?): String? = safePublicHttpsUrl(value)

    fun safeImageUrl(value: String?): String? = safeHttpsUrl(value, imageHosts)

    private fun safeHttpsUrl(value: String?, allowedHosts: Set<String>): String? {
        val uri = parseHttps(value) ?: return null
        val host = uri.host.lowercase(Locale.ROOT)
        if (allowedHosts.none { rule ->
            if (rule.startsWith("*.")) host.endsWith(rule.removePrefix("*")) && host != rule.removePrefix("*").removePrefix(".")
            else host == rule
        }) return null
        return runCatching { uri.toASCIIString() }.getOrNull()
    }

    private fun safePublicHttpsUrl(value: String?): String? {
        val uri = parseHttps(value) ?: return null
        val host = uri.host.lowercase(Locale.ROOT).trimEnd('.')
        if (host.isBlank() || host == "localhost" ||
            listOf(".localhost", ".local", ".localdomain", ".internal", ".lan", ".home", ".test").any(host::endsWith) ||
            host.matches(Regex("^[0-9.]+$")) || host.contains(":")
        ) return null
        return runCatching { uri.toASCIIString() }.getOrNull()
    }

    private fun parseHttps(value: String?): URI? {
        if (value.isNullOrBlank() || value.length > 2048) return null
        val uri = runCatching { URI(value) }.getOrNull() ?: return null
        if (!uri.scheme.equals("https", ignoreCase = true) ||
            uri.host.isNullOrBlank() || uri.rawUserInfo != null || uri.port != -1 || uri.fragment != null
        ) return null
        return uri
    }

    fun hash(value: String): String {
        val digest = MessageDigest.getInstance("SHA-256").digest(value.toByteArray(Charsets.UTF_8))
        return digest.take(16).joinToString("") { byte ->
            "%02x".format(Locale.ROOT, byte.toInt() and 0xff)
        }
    }
}
