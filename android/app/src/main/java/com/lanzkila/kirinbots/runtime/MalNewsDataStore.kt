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
    val roleId: String? = null
)

class MalNewsDataStore(context: Context) {
    private val file = AtomicFile(File(context.applicationContext.filesDir, "mal-news-data.json"))

    init {
        removeLegacySyncMetadata()
    }

    /**
     * One-time local migration for data written by older builds.
     * This only deletes obsolete fields; it performs no network or cross-device work.
     */
    private fun removeLegacySyncMetadata() = synchronized(LOCK) {
        val root = readRoot()
        val guilds = root.optJSONObject("guilds") ?: return@synchronized
        var changed = false
        val iterator = guilds.keys()
        while (iterator.hasNext()) {
            val guild = guilds.optJSONObject(iterator.next()) ?: continue
            if (guild.has("syncDirty") || guild.has("syncPending")) {
                guild.remove("syncDirty")
                guild.remove("syncPending")
                changed = true
            }
        }
        if (changed) writeRoot(root)
    }

    fun settings(guildId: String): MalNewsGuildSettings = synchronized(LOCK) {
        val guild = readRoot().optJSONObject("guilds")?.optJSONObject(guildId) ?: JSONObject()
        MalNewsGuildSettings(
            channelId = guild.optString("channelId").takeIf { it.isNotBlank() },
            lastGuid = guild.optString("lastGuid").takeIf { it.isNotBlank() },
            lastSeenAt = guild.optLong("lastSeenAt").takeIf { it > 0L },
            roleId = guild.optString("roleId").takeIf { it.isNotBlank() }
        )
    }

    /** Guilds with active news channels; used by the local delivery loop. */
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

    private fun mutate(guildId: String, action: (JSONObject) -> Unit) = synchronized(LOCK) {
        val root = readRoot()
        val guilds = root.optJSONObject("guilds") ?: JSONObject().also { root.put("guilds", it) }
        val guild = guilds.optJSONObject(guildId) ?: JSONObject().also { guilds.put(guildId, it) }
        action(guild)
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
