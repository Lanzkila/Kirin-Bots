package com.lanzkila.kirinbots.runtime

import android.content.Context
import android.util.AtomicFile
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.io.FileOutputStream

/** Persistent Android-local settings and counters ported from Kirin-Bots advanced.js. */
class AdvancedDataStore(context: Context) {
    private val file = AtomicFile(File(context.applicationContext.filesDir, "advanced-data.json"))

    fun aiChannelId(guildId: String): String? = synchronized(LOCK) {
        guild(readRoot(), guildId).optString("aiChannelId").takeIf { it.isNotBlank() && it != "null" }
    }

    fun setAiChannelId(guildId: String, channelId: String?) = synchronized(LOCK) {
        val root = readRoot()
        val item = guild(root, guildId)
        if (channelId.isNullOrBlank()) item.remove("aiChannelId") else item.put("aiChannelId", channelId)
        writeRoot(root)
    }

    fun tempCreatorId(guildId: String): String? = synchronized(LOCK) {
        guild(readRoot(), guildId).optString("tempCreatorId").takeIf { it.isNotBlank() && it != "null" }
    }

    fun setTempCreatorId(guildId: String, channelId: String?) = synchronized(LOCK) {
        val root = readRoot()
        val item = guild(root, guildId)
        if (channelId.isNullOrBlank()) item.remove("tempCreatorId") else item.put("tempCreatorId", channelId)
        writeRoot(root)
    }

    fun addTemporaryChannel(guildId: String, channelId: String) = synchronized(LOCK) {
        val root = readRoot()
        val item = guild(root, guildId)
        val channels = item.optJSONArray("tempChannels") ?: JSONArray().also { item.put("tempChannels", it) }
        if ((0 until channels.length()).none { channels.optString(it) == channelId }) channels.put(channelId)
        writeRoot(root)
    }

    fun temporaryChannels(guildId: String): List<String> = synchronized(LOCK) {
        val channels = guild(readRoot(), guildId).optJSONArray("tempChannels") ?: return@synchronized emptyList()
        buildList {
            for (index in 0 until channels.length()) {
                val id = channels.optString(index)
                if (DISCORD_ID.matches(id)) add(id)
            }
        }
    }

    fun removeTemporaryChannel(guildId: String, channelId: String) = synchronized(LOCK) {
        val root = readRoot()
        val item = guild(root, guildId)
        val channels = item.optJSONArray("tempChannels") ?: return@synchronized
        val retained = JSONArray()
        for (index in 0 until channels.length()) {
            val id = channels.optString(index)
            if (id != channelId) retained.put(id)
        }
        item.put("tempChannels", retained)
        writeRoot(root)
    }

    fun recordMessage(guildId: String) = synchronized(LOCK) {
        val root = readRoot()
        val item = guild(root, guildId)
        val stats = item.optJSONObject("stats") ?: JSONObject().also { item.put("stats", it) }
        stats.put("messages", stats.optLong("messages", 0L) + 1L)
        writeRoot(root)
    }

    fun messageCount(guildId: String): Long = synchronized(LOCK) {
        guild(readRoot(), guildId).optJSONObject("stats")?.optLong("messages", 0L) ?: 0L
    }

    private fun readRoot(): JSONObject = runCatching {
        file.openRead().bufferedReader(Charsets.UTF_8).use { JSONObject(it.readText()) }
    }.getOrElse { JSONObject().put("guilds", JSONObject()) }

    private fun writeRoot(root: JSONObject) {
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

    private fun guild(root: JSONObject, guildId: String): JSONObject {
        require(DISCORD_ID.matches(guildId)) { "Invalid Discord guild ID." }
        val guilds = root.optJSONObject("guilds") ?: JSONObject().also { root.put("guilds", it) }
        return guilds.optJSONObject(guildId) ?: JSONObject().also { guilds.put(guildId, it) }
    }

    private companion object {
        val LOCK = Any()
        val DISCORD_ID = Regex("[0-9]{17,20}")
    }
}
