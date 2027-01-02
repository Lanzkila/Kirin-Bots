package com.lanzkila.kirinbots.runtime.feeds.storage

import android.content.Context
import android.util.AtomicFile
import com.lanzkila.kirinbots.runtime.feeds.FeedSubscription
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.io.FileNotFoundException
import java.io.FileOutputStream
import java.util.UUID

/** App-private durable subscriptions with one-way, idempotent migration from both legacy feed stores. */
class FeedSubscriptionStore(context: Context) {
    private val appContext = context.applicationContext
    private val file = AtomicFile(File(appContext.filesDir, "notification-feeds.json"))

    init { migrateLegacyStores() }

    fun guildIds(): List<String> = synchronized(LOCK) {
        val guilds = readRoot().optJSONObject("guilds") ?: return@synchronized emptyList()
        val iterator = guilds.keys()
        buildList { while (iterator.hasNext()) add(iterator.next()) }
    }

    fun all(): List<FeedSubscription> = guildIds().flatMap(::subscriptions)

    fun subscriptions(guildId: String): List<FeedSubscription> = synchronized(LOCK) {
        val rows = guildObject(readRoot(), guildId).optJSONArray("feeds") ?: JSONArray()
        buildList {
            for (index in 0 until rows.length()) {
                rows.optJSONObject(index)?.toSubscription()?.let(::add)
            }
        }
    }

    fun add(guildId: String, feed: FeedSubscription): Boolean = synchronized(LOCK) {
        require(DISCORD_ID.matches(guildId) && DISCORD_ID.matches(feed.channelId))
        val root = readRoot()
        val guild = guildObject(root, guildId)
        val feeds = guild.optJSONArray("feeds") ?: JSONArray().also { guild.put("feeds", it) }
        if (feeds.length() >= MAX_FEEDS) return@synchronized false
        if ((0 until feeds.length()).any { index ->
                val old = feeds.optJSONObject(index)?.toSubscription() ?: return@any false
                old.type == feed.type && old.source.equals(feed.source, true) && old.channelId == feed.channelId
            }
        ) return@synchronized false
        feeds.put(feed.toJson())
        save(root)
        true
    }

    fun remove(guildId: String, oneBasedId: Int): FeedSubscription? = synchronized(LOCK) {
        val root = readRoot()
        val guild = guildObject(root, guildId)
        val feeds = guild.optJSONArray("feeds") ?: return@synchronized null
        val target = feeds.optJSONObject(oneBasedId - 1)?.toSubscription()
            ?: return@synchronized null
        val next = JSONArray()
        for (index in 0 until feeds.length()) {
            if (index != oneBasedId - 1) feeds.optJSONObject(index)?.let(next::put)
        }
        guild.put("feeds", next)
        save(root)
        target
    }

    fun update(feed: FeedSubscription): Boolean = synchronized(LOCK) {
        val root = readRoot()
        val guild = guildObject(root, feedGuildId(root, feed.id) ?: return@synchronized false)
        val feeds = guild.optJSONArray("feeds") ?: return@synchronized false
        for (index in 0 until feeds.length()) {
            val old = feeds.optJSONObject(index) ?: continue
            if (old.optString("id") == feed.id) {
                feeds.put(index, feed.toJson())
                save(root)
                return@synchronized true
            }
        }
        false
    }

    fun updateError(guildId: String, feedId: String, checkedAt: Long, message: String): Boolean = synchronized(LOCK) {
        val root = readRoot()
        val feeds = guildObject(root, guildId).optJSONArray("feeds") ?: return@synchronized false
        for (index in 0 until feeds.length()) {
            val row = feeds.optJSONObject(index) ?: continue
            if (row.optString("id") == feedId) {
                row.put("lastCheckedAt", checkedAt)
                row.put("lastError", message.take(300))
                save(root)
                return@synchronized true
            }
        }
        false
    }

    private fun feedGuildId(root: JSONObject, id: String): String? {
        val guilds = root.optJSONObject("guilds") ?: return null
        val keys = guilds.keys()
        while (keys.hasNext()) {
            val guildId = keys.next()
            val rows = guilds.optJSONObject(guildId)?.optJSONArray("feeds") ?: continue
            for (index in 0 until rows.length()) {
                if (rows.optJSONObject(index)?.optString("id") == id) return guildId
            }
        }
        return null
    }

    private fun migrateLegacyStores() = synchronized(LOCK) {
        val root = readRoot()
        if (root.optLong("legacyMigrationVersion", 0L) >= MIGRATION_VERSION) return@synchronized
        val guilds = root.optJSONObject("guilds") ?: JSONObject().also { root.put("guilds", it) }
        migrateSocial(File(appContext.filesDir, "social-data.json"), guilds)
        migrateRss(File(appContext.filesDir, "rss-feed-data.json"), guilds)
        root.put("legacyMigrationVersion", MIGRATION_VERSION)
        root.put("legacyMigratedAt", System.currentTimeMillis())
        save(root)
    }

    private fun migrateSocial(sourceFile: File, destinationGuilds: JSONObject) {
        val legacy = readLegacyFile(sourceFile).optJSONObject("guilds") ?: return
        val guildKeys = legacy.keys()
        while (guildKeys.hasNext()) {
            val guildId = guildKeys.next()
            if (!DISCORD_ID.matches(guildId)) continue
            val oldRows = legacy.optJSONObject(guildId)?.optJSONArray("sources") ?: continue
            val destination = destinationGuild(destinationGuilds, guildId)
            val rows = destination.optJSONArray("feeds") ?: JSONArray().also { destination.put("feeds", it) }
            for (index in 0 until oldRows.length()) {
                val old = oldRows.optJSONObject(index) ?: continue
                val type = old.optString("type")
                val source = old.optString("source")
                val url = old.optString("url")
                val channel = old.optString("channelId")
                if (type !in SUPPORTED_TYPES || source.isBlank() || url.isBlank() || !DISCORD_ID.matches(channel)) continue
                val candidate = JSONObject()
                    .put("id", old.optString("id").ifBlank { UUID.randomUUID().toString() })
                    .put("type", type).put("source", source).put("url", url)
                    .put("feedUrl", old.optString("feedUrl").ifBlank { defaultFeedUrl(type, source, url) })
                    .put("channelId", channel)
                    .put("roleId", old.optString("roleId").takeIf { DISCORD_ID.matches(it) } ?: JSONObject.NULL)
                    .put("lastKey", old.optString("lastKey").takeIf { it.isNotBlank() && it != "null" } ?: JSONObject.NULL)
                    .put("lastSeenAt", old.optLong("lastSeenAt").takeIf { it > 0L } ?: JSONObject.NULL)
                    .put("lastCheckedAt", old.optLong("lastCheckedAt").takeIf { it > 0L } ?: JSONObject.NULL)
                    .put("lastError", old.optString("lastError").takeIf { it.isNotBlank() && it != "null" } ?: JSONObject.NULL)
                    .put("createdAt", old.optLong("createdAt").takeIf { it > 0L } ?: System.currentTimeMillis())
                    .put("lastVideoKey", old.optString("lastVideoKey").takeIf { it.isNotBlank() && it != "null" } ?: JSONObject.NULL)
                    .put("lastVideoSeenAt", old.optLong("lastVideoSeenAt").takeIf { it > 0L } ?: JSONObject.NULL)
                    .put("lastLiveStatus", old.optString("lastLiveStatus").takeIf { it.isNotBlank() && it != "null" } ?: JSONObject.NULL)
                    .put("lastLiveKey", old.optString("lastLiveKey").takeIf { it.isNotBlank() && it != "null" } ?: JSONObject.NULL)
                mergeLegacy(rows, candidate)
            }
        }
    }

    private fun migrateRss(sourceFile: File, destinationGuilds: JSONObject) {
        val legacy = readLegacyFile(sourceFile).optJSONObject("guilds") ?: return
        val guildKeys = legacy.keys()
        while (guildKeys.hasNext()) {
            val guildId = guildKeys.next()
            if (!DISCORD_ID.matches(guildId)) continue
            val oldRows = legacy.optJSONObject(guildId)?.optJSONArray("sources") ?: continue
            val destination = destinationGuild(destinationGuilds, guildId)
            val rows = destination.optJSONArray("feeds") ?: JSONArray().also { destination.put("feeds", it) }
            for (index in 0 until oldRows.length()) {
                val old = oldRows.optJSONObject(index) ?: continue
                val url = old.optString("url")
                val channel = old.optString("channelId")
                if (url.isBlank() || !DISCORD_ID.matches(channel)) continue
                val candidate = JSONObject()
                    .put("id", "legacy-rss-$guildId-" + old.optInt("id", index + 1))
                    .put("type", "rss").put("source", url).put("url", url).put("feedUrl", url)
                    .put("channelId", channel)
                    .put("roleId", old.optString("roleId").takeIf { DISCORD_ID.matches(it) } ?: JSONObject.NULL)
                    .put("lastKey", old.optString("lastKey").takeIf { it.isNotBlank() && it != "null" } ?: JSONObject.NULL)
                    .put("lastSeenAt", old.optLong("lastSeenAt").takeIf { it > 0L } ?: JSONObject.NULL)
                    .put("lastCheckedAt", old.optLong("lastSeenAt").takeIf { it > 0L } ?: JSONObject.NULL)
                    .put("createdAt", System.currentTimeMillis())
                mergeLegacy(rows, candidate)
            }
        }
    }

    private fun mergeLegacy(rows: JSONArray, candidate: JSONObject) {
        val type = candidate.optString("type")
        val source = candidate.optString("source")
        val channel = candidate.optString("channelId")
        for (index in 0 until rows.length()) {
            val existing = rows.optJSONObject(index) ?: continue
            if (existing.optString("type") == type &&
                existing.optString("source").equals(source, true) &&
                existing.optString("channelId") == channel
            ) {
                listOf(
                    "roleId", "lastKey", "lastSeenAt", "lastCheckedAt", "lastError",
                    "lastVideoKey", "lastVideoSeenAt", "lastLiveStatus", "lastLiveKey"
                ).forEach { key ->
                    if ((!existing.has(key) || existing.isNull(key)) && candidate.has(key)) {
                        existing.put(key, candidate.opt(key))
                    }
                }
                return
            }
        }
        if (rows.length() < MAX_FEEDS) rows.put(candidate)
    }

    private fun defaultFeedUrl(type: String, source: String, url: String): String = when (type) {
        "youtube" -> "https://www.youtube.com/feeds/videos.xml?channel_id=" + source
        "github" -> "https://github.com/" + source + "/releases.atom"
        "tiktok" -> "https://rsshub.app/tiktok/user/@" + source
        else -> url
    }

    private fun destinationGuild(guilds: JSONObject, guildId: String): JSONObject =
        guilds.optJSONObject(guildId) ?: JSONObject().also { guilds.put(guildId, it) }

    private fun readLegacyFile(path: File): JSONObject = try {
        AtomicFile(path).openRead().bufferedReader(Charsets.UTF_8).use { JSONObject(it.readText()) }
    } catch (_: FileNotFoundException) {
        JSONObject()
    } catch (_: Exception) {
        JSONObject()
    }

    private fun readRoot(): JSONObject = try {
        file.openRead().bufferedReader(Charsets.UTF_8).use { JSONObject(it.readText()) }
    } catch (_: FileNotFoundException) {
        JSONObject().put("version", 1).put("guilds", JSONObject())
    } catch (_: Exception) {
        JSONObject().put("version", 1).put("guilds", JSONObject())
    }

    private fun save(root: JSONObject) {
        root.put("version", 1)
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

    private fun guildObject(root: JSONObject, guildId: String): JSONObject {
        require(DISCORD_ID.matches(guildId))
        val guilds = root.optJSONObject("guilds") ?: JSONObject().also { root.put("guilds", it) }
        return destinationGuild(guilds, guildId)
    }

    private fun FeedSubscription.toJson() = JSONObject()
        .put("id", id).put("type", type).put("source", source).put("url", url)
        .put("feedUrl", feedUrl).put("channelId", channelId).put("roleId", roleId ?: JSONObject.NULL)
        .put("lastKey", lastKey ?: JSONObject.NULL).put("lastSeenAt", lastSeenAt ?: JSONObject.NULL)
        .put("lastCheckedAt", lastCheckedAt ?: JSONObject.NULL).put("lastError", lastError ?: JSONObject.NULL)
        .put("createdAt", createdAt).put("lastVideoKey", lastVideoKey ?: JSONObject.NULL)
        .put("lastVideoSeenAt", lastVideoSeenAt ?: JSONObject.NULL)
        .put("lastLiveStatus", lastLiveStatus ?: JSONObject.NULL).put("lastLiveKey", lastLiveKey ?: JSONObject.NULL)

    private fun JSONObject.toSubscription(): FeedSubscription? {
        val id = optString("id")
        val type = optString("type")
        val source = optString("source")
        val url = optString("url")
        val channel = optString("channelId")
        if (id.isBlank() || type !in SUPPORTED_TYPES || source.isBlank() || url.isBlank() ||
            !DISCORD_ID.matches(channel)
        ) return null
        return FeedSubscription(
            id = id, type = type, source = source, url = url,
            feedUrl = optString("feedUrl").ifBlank { defaultFeedUrl(type, source, url) },
            channelId = channel, roleId = nullableString("roleId")?.takeIf { DISCORD_ID.matches(it) },
            lastKey = nullableString("lastKey"), lastSeenAt = nullableLong("lastSeenAt"),
            lastCheckedAt = nullableLong("lastCheckedAt"), lastError = nullableString("lastError"),
            createdAt = optLong("createdAt").takeIf { it > 0L } ?: System.currentTimeMillis(),
            lastVideoKey = nullableString("lastVideoKey"), lastVideoSeenAt = nullableLong("lastVideoSeenAt"),
            lastLiveStatus = nullableString("lastLiveStatus"), lastLiveKey = nullableString("lastLiveKey")
        )
    }

    private fun JSONObject.nullableString(key: String): String? =
        if (!has(key) || isNull(key)) null else optString(key).takeIf { it.isNotBlank() && it != "null" }

    private fun JSONObject.nullableLong(key: String): Long? =
        if (!has(key) || isNull(key)) null else optLong(key).takeIf { it > 0L }

    private companion object {
        val LOCK = Any()
        val DISCORD_ID = Regex("^[0-9]{17,20}$")
        const val MAX_FEEDS = 50
        const val MIGRATION_VERSION = 1L
        val SUPPORTED_TYPES = setOf(
            "youtube", "twitch", "github", "tiktok", "instagram",
            "bluesky", "mastodon", "medium", "tumblr", "substack", "rss"
        )
    }
}
