package com.lanzkila.kirinbots.runtime

import android.content.Context
import android.util.AtomicFile
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.io.FileOutputStream
import java.util.UUID

data class SocialFeedSource(
    val id: String,
    val type: String,
    val source: String,
    val url: String,
    val channelId: String,
    val lastKey: String? = null,
    val lastSeenAt: Long? = null,
    val lastCheckedAt: Long? = null,
    val lastError: String? = null,
    val roleId: String? = null
)

/** Per-server YouTube/GitHub feed subscriptions and durable 48-hour cursors. */
class SocialFeedDataStore(context: Context) {
    private val file = AtomicFile(File(context.applicationContext.filesDir, "social-data.json"))

    fun guildIds(): List<String> = synchronized(LOCK) {
        val guilds = readRoot().optJSONObject("guilds") ?: return@synchronized emptyList()
        val result = mutableListOf<String>()
        val iterator = guilds.keys()
        while (iterator.hasNext()) {
            val guildId = iterator.next()
            if ((guilds.optJSONObject(guildId)?.optJSONArray("sources")?.length() ?: 0) > 0) {
                result += guildId
            }
        }
        result
    }

    fun sources(guildId: String): List<SocialFeedSource> = synchronized(LOCK) {
        val array = guildObject(readRoot(), guildId).optJSONArray("sources") ?: JSONArray()
        buildList {
            for (index in 0 until array.length()) {
                array.optJSONObject(index)?.toSource()?.let(::add)
            }
        }
    }

    fun sourceAt(guildId: String, oneBasedIndex: Int): SocialFeedSource? =
        sources(guildId).getOrNull(oneBasedIndex - 1)

    fun add(guildId: String, source: SocialFeedSource): Boolean = synchronized(LOCK) {
        requireValidGuildId(guildId)
        val root = readRoot()
        val guild = guildObject(root, guildId)
        val array = guild.optJSONArray("sources") ?: JSONArray().also { guild.put("sources", it) }
        if (array.length() >= MAX_SOURCES) return@synchronized false
        for (index in 0 until array.length()) {
            val current = array.optJSONObject(index)?.toSource() ?: continue
            if (current.type == source.type && current.source.equals(source.source, ignoreCase = true)) {
                return@synchronized false
            }
        }
        array.put(source.toJson())
        saveGuild(root, guildId, guild)
        true
    }

    fun removeAt(guildId: String, oneBasedIndex: Int): SocialFeedSource? = synchronized(LOCK) {
        requireValidGuildId(guildId)
        val root = readRoot()
        val guild = guildObject(root, guildId)
        val array = guild.optJSONArray("sources") ?: return@synchronized null
        val targetIndex = oneBasedIndex - 1
        if (targetIndex !in 0 until array.length()) return@synchronized null
        val removed = array.optJSONObject(targetIndex)?.toSource() ?: return@synchronized null
        val next = JSONArray()
        for (index in 0 until array.length()) {
            if (index != targetIndex) array.optJSONObject(index)?.let(next::put)
        }
        guild.put("sources", next)
        saveGuild(root, guildId, guild)
        removed
    }

    fun updateState(
        guildId: String,
        sourceId: String,
        lastKey: String? = null,
        lastSeenAt: Long? = null,
        lastCheckedAt: Long = System.currentTimeMillis(),
        lastError: String? = null
    ): Boolean = synchronized(LOCK) {
        val root = readRoot()
        val guild = guildObject(root, guildId)
        val array = guild.optJSONArray("sources") ?: return@synchronized false
        var updated = false
        for (index in 0 until array.length()) {
            val raw = array.optJSONObject(index) ?: continue
            if (raw.optString("id") != sourceId) continue
            if (lastKey != null) raw.put("lastKey", lastKey)
            if (lastSeenAt != null) raw.put("lastSeenAt", lastSeenAt)
            raw.put("lastCheckedAt", lastCheckedAt)
            raw.put("lastError", lastError?.take(300) ?: JSONObject.NULL)
            updated = true
            break
        }
        if (updated) saveGuild(root, guildId, guild)
        updated
    }

    private fun readRoot(): JSONObject = runCatching {
        file.openRead().bufferedReader(Charsets.UTF_8).use { JSONObject(it.readText()) }
    }.getOrElse {
        JSONObject().put("guilds", JSONObject())
    }

    private fun writeRoot(root: JSONObject) {
        val stream: FileOutputStream = file.startWrite()
        try {
            stream.write(root.toString().toByteArray(Charsets.UTF_8))
            stream.fd.sync()
            file.finishWrite(stream)
        } catch (error: Exception) {
            file.failWrite(stream)
            throw error
        }
    }

    private fun guildObject(root: JSONObject, guildId: String): JSONObject {
        requireValidGuildId(guildId)
        val guilds = root.optJSONObject("guilds") ?: JSONObject().also { root.put("guilds", it) }
        return guilds.optJSONObject(guildId) ?: JSONObject().also { guilds.put(guildId, it) }
    }

    private fun saveGuild(root: JSONObject, guildId: String, guild: JSONObject) {
        val guilds = root.optJSONObject("guilds") ?: JSONObject().also { root.put("guilds", it) }
        guilds.put(guildId, guild)
        writeRoot(root)
    }

    private fun requireValidGuildId(guildId: String) {
        require(DISCORD_ID.matches(guildId)) { "Invalid Discord guild ID." }
    }

    private fun SocialFeedSource.toJson() = JSONObject()
        .put("id", id)
        .put("type", type)
        .put("source", source)
        .put("url", url)
        .put("channelId", channelId)
        .put("lastKey", lastKey ?: JSONObject.NULL)
        .put("lastSeenAt", lastSeenAt ?: JSONObject.NULL)
        .put("lastCheckedAt", lastCheckedAt ?: JSONObject.NULL)
        .put("lastError", lastError ?: JSONObject.NULL)
        .put("roleId", roleId ?: JSONObject.NULL)

    private fun JSONObject.toSource(): SocialFeedSource? {
        val id = optString("id")
        val type = optString("type")
        val source = optString("source")
        val url = optString("url")
        val channelId = optString("channelId")
        if (id.isBlank() || type !in SUPPORTED_TYPES || source.isBlank() ||
            url.isBlank() || !DISCORD_ID.matches(channelId)
        ) return null
        return SocialFeedSource(
            id = id,
            type = type,
            source = source,
            url = url,
            channelId = channelId,
            lastKey = optNullableString("lastKey"),
            lastSeenAt = optNullableLong("lastSeenAt"),
            lastCheckedAt = optNullableLong("lastCheckedAt"),
            lastError = optNullableString("lastError"),
            roleId = optNullableString("roleId")?.takeIf { DISCORD_ID.matches(it) }
        )
    }

    private fun JSONObject.optNullableString(key: String): String? =
        if (has(key) && !isNull(key)) optString(key).takeIf { it.isNotBlank() && it != "null" } else null

    private fun JSONObject.optNullableLong(key: String): Long? =
        if (has(key) && !isNull(key)) optLong(key).takeIf { it > 0L } else null

    private companion object {
        val LOCK = Any()
        val DISCORD_ID = Regex("^[0-9]{17,20}$")
        val SUPPORTED_TYPES = setOf("youtube", "github", "twitch")
        const val MAX_SOURCES = 20
    }
}
