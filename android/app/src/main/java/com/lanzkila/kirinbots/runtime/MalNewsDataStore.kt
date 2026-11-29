package com.lanzkila.kirinbots.runtime

import android.content.Context
import android.util.AtomicFile
import org.json.JSONObject
import java.io.File
import java.io.FileOutputStream

data class MalNewsGuildSettings(
    val channelId: String? = null,
    val lastGuid: String? = null,
    val lastSeenAt: Long? = null,
    val roleId: String? = null,
    val syncDirty: Boolean = false
)

class MalNewsDataStore(context: Context) {
    private val file = AtomicFile(File(context.applicationContext.filesDir, "mal-news-data.json"))

    fun settings(guildId: String): MalNewsGuildSettings = synchronized(LOCK) {
        val guild = readRoot().optJSONObject("guilds")?.optJSONObject(guildId) ?: JSONObject()
        MalNewsGuildSettings(
            channelId = guild.optString("channelId").takeIf { it.isNotBlank() },
            lastGuid = guild.optString("lastGuid").takeIf { it.isNotBlank() },
            lastSeenAt = guild.optLong("lastSeenAt").takeIf { it > 0L },
            roleId = guild.optString("roleId").takeIf { it.isNotBlank() },
            syncDirty = guild.optBoolean("syncDirty", false)
        )
    }

    /** Guilds with active news channels; used by the delivery loop. */
    fun guildIds(): List<String> = synchronized(LOCK) {
        val guilds = readRoot().optJSONObject("guilds") ?: return@synchronized emptyList()
        val ids = mutableListOf<String>()
        val iterator = guilds.keys()
        while (iterator.hasNext()) {
            val id = iterator.next()
            if (guilds.optJSONObject(id)?.optString("channelId").orEmpty().isNotBlank()) ids += id
        }
        ids
    }

    /** Includes role-only, cursor-only and pending records so they can be synchronized. */
    fun allGuildIds(): List<String> = synchronized(LOCK) {
        val guilds = readRoot().optJSONObject("guilds") ?: return@synchronized emptyList()
        val ids = mutableListOf<String>()
        val iterator = guilds.keys()
        while (iterator.hasNext()) {
            val id = iterator.next()
            val guild = guilds.optJSONObject(id) ?: continue
            if (guild.optBoolean("syncDirty") ||
                guild.optString("channelId").isNotBlank() ||
                guild.optString("roleId").isNotBlank() ||
                guild.optString("lastGuid").isNotBlank() ||
                guild.optLong("lastSeenAt") > 0L
            ) ids += id
        }
        ids
    }

    fun setChannel(guildId: String, channelId: String?) = mutate(guildId) { guild ->
        if (channelId.isNullOrBlank()) guild.remove("channelId") else guild.put("channelId", channelId)
    }

    fun setRole(guildId: String, roleId: String?) = mutate(guildId) { guild ->
        if (roleId.isNullOrBlank()) guild.remove("roleId") else guild.put("roleId", roleId)
    }

    fun updateCursor(guildId: String, guid: String, publishedAt: Long) = mutate(guildId) { guild ->
        guild.put("lastGuid", guid)
        guild.put("lastSeenAt", publishedAt)
    }

    fun markDirty(guildId: String) = mutate(guildId) { }

    fun markSynced(guildId: String) = mutate(guildId, markDirty = false) { guild ->
        guild.put("syncDirty", false)
    }

    /** Cloud state is authoritative unless the local record has a pending offline edit. */
    fun applyRemote(guildId: String, remote: JSONObject) = mutate(guildId, markDirty = false) { guild ->
        putNullable(guild, "channelId", remote.optString("channelId").takeIf { it.isNotBlank() })
        putNullable(guild, "roleId", remote.optString("roleId").takeIf { it.isNotBlank() })
        putNullable(guild, "lastGuid", remote.optString("lastGuid").takeIf { it.isNotBlank() })
        val lastSeenAt = remote.optLong("lastSeenAt").takeIf { it > 0L }
        if (lastSeenAt == null) guild.remove("lastSeenAt") else guild.put("lastSeenAt", lastSeenAt)
        guild.put("syncDirty", false)
    }

    private fun putNullable(target: JSONObject, key: String, value: String?) {
        if (value == null) target.remove(key) else target.put(key, value)
    }

    private fun mutate(
        guildId: String,
        markDirty: Boolean = true,
        action: (JSONObject) -> Unit
    ) = synchronized(LOCK) {
        val root = readRoot()
        val guilds = root.optJSONObject("guilds") ?: JSONObject().also { root.put("guilds", it) }
        val guild = guilds.optJSONObject(guildId) ?: JSONObject().also { guilds.put(guildId, it) }
        action(guild)
        if (markDirty) guild.put("syncDirty", true)
        writeRoot(root)
    }

    private fun readRoot(): JSONObject = runCatching {
        file.openRead().bufferedReader(Charsets.UTF_8).use { JSONObject(it.readText()) }
    }.getOrElse { JSONObject().put("guilds", JSONObject()) }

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

    private companion object {
        val LOCK = Any()
    }
}
