package com.lanzkila.kirinbots.runtime

import android.content.Context
import android.util.AtomicFile
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.io.FileOutputStream

data class TelegramBridgeEntry(
    val id: String,
    val chatId: String,
    val title: String,
    val username: String?,
    val chatType: String,
    val discordChannelId: String,
    val roleId: String?,
    val lastError: String? = null
)

data class TelegramSeenChat(
    val chatId: String,
    val title: String,
    val username: String?,
    val chatType: String
)

data class TelegramMediaAttachment(
    val fileId: String,
    val fileName: String,
    val mimeType: String?,
    val fileSize: Long?,
    val label: String
)

data class TelegramIncomingMessage(
    val chatId: String,
    val title: String,
    val username: String?,
    val chatType: String,
    val messageId: Long,
    val publishedAt: Long,
    val text: String,
    val publicUrl: String?,
    val media: TelegramMediaAttachment? = null
)

data class TelegramPendingDelivery(
    val id: String,
    val guildId: String,
    val bridgeId: String,
    val updateId: Long,
    val chatId: String,
    val title: String,
    val text: String,
    val publishedAt: Long,
    val publicUrl: String?,
    val expiresAt: Long,
    val attempts: Int,
    val lastError: String?,
    val media: TelegramMediaAttachment? = null,
    val messageId: Long = 0L
)

/** Per-phone Telegram bridge configuration, discovery cache and 48-hour delivery queue. */
class TelegramBridgeDataStore(context: Context) {
    private val file = AtomicFile(File(context.applicationContext.filesDir, FILE_NAME))

    fun lastUpdateId(): Long? = synchronized(LOCK) {
        val root = readRoot()
        if (!root.has("lastUpdateId") || root.isNull("lastUpdateId")) null
        else root.optLong("lastUpdateId").takeIf { it >= 0L }
    }

    fun setLastUpdateId(value: Long) = synchronized(LOCK) {
        val root = readRoot()
        val current = if (root.has("lastUpdateId") && !root.isNull("lastUpdateId")) root.optLong("lastUpdateId") else -1L
        if (value > current) root.put("lastUpdateId", value)
        writeRoot(root)
    }

    fun bridges(guildId: String): List<TelegramBridgeEntry> = synchronized(LOCK) {
        val array = guildObject(readRoot(), guildId).optJSONArray("bridges") ?: JSONArray()
        buildList {
            for (index in 0 until array.length()) {
                array.optJSONObject(index)?.toBridge()?.let(::add)
            }
        }
    }

    fun bridgeAt(guildId: String, oneBasedIndex: Int): TelegramBridgeEntry? =
        bridges(guildId).getOrNull(oneBasedIndex - 1)

    fun addBridge(guildId: String, bridge: TelegramBridgeEntry): Boolean = synchronized(LOCK) {
        val root = readRoot()
        val guild = guildObject(root, guildId)
        val array = guild.optJSONArray("bridges") ?: JSONArray().also { guild.put("bridges", it) }
        if (array.length() >= MAX_BRIDGES) return@synchronized false
        for (index in 0 until array.length()) {
            val current = array.optJSONObject(index)?.toBridge() ?: continue
            if (current.chatId == bridge.chatId && current.discordChannelId == bridge.discordChannelId) {
                return@synchronized false
            }
        }
        array.put(bridge.toJson())
        writeRoot(root)
        true
    }

    fun removeBridgeAt(guildId: String, oneBasedIndex: Int): TelegramBridgeEntry? = synchronized(LOCK) {
        val root = readRoot()
        val guild = guildObject(root, guildId)
        val array = guild.optJSONArray("bridges") ?: return@synchronized null
        val target = oneBasedIndex - 1
        if (target !in 0 until array.length()) return@synchronized null
        val removed = array.optJSONObject(target)?.toBridge() ?: return@synchronized null
        val next = JSONArray()
        for (index in 0 until array.length()) {
            if (index != target) array.optJSONObject(index)?.let(next::put)
        }
        guild.put("bridges", next)
        val pending = root.optJSONArray("pending") ?: JSONArray()
        val kept = JSONArray()
        for (index in 0 until pending.length()) {
            val item = pending.optJSONObject(index) ?: continue
            if (item.optString("guildId") != guildId || item.optString("bridgeId") != removed.id) kept.put(item)
        }
        root.put("pending", kept)
        writeRoot(root)
        removed
    }

    /** Advances the Telegram offset and enqueues matching bridge deliveries atomically. */
    fun acceptUpdate(updateId: Long, message: TelegramIncomingMessage, baseline: Boolean) = synchronized(LOCK) {
        val root = readRoot()
        val current = if (root.has("lastUpdateId") && !root.isNull("lastUpdateId")) root.optLong("lastUpdateId") else -1L
        if (updateId <= current) return@synchronized

        rememberChat(root, message)
        root.put("lastUpdateId", updateId)
        if (!baseline && message.publishedAt >= System.currentTimeMillis() - CATCHUP_WINDOW_MS) {
            val guilds = root.optJSONObject("guilds") ?: JSONObject()
            val guildIterator = guilds.keys()
            val pending = root.optJSONArray("pending") ?: JSONArray().also { root.put("pending", it) }
            while (guildIterator.hasNext()) {
                val guildId = guildIterator.next()
                val bridges = guilds.optJSONObject(guildId)?.optJSONArray("bridges") ?: continue
                for (index in 0 until bridges.length()) {
                    val bridge = bridges.optJSONObject(index) ?: continue
                    if (bridge.optBoolean("enabled", true).not()) continue
                    if (bridge.optString("chatId") != message.chatId) continue
                    val bridgeId = bridge.optString("id")
                    val queueId = guildId + ":" + bridgeId + ":" + updateId
                    val exists = (0 until pending.length()).any { pending.optJSONObject(it)?.optString("id") == queueId }
                    if (exists) continue
                    pending.put(
                        JSONObject()
                            .put("id", queueId)
                            .put("guildId", guildId)
                            .put("bridgeId", bridgeId)
                            .put("updateId", updateId)
                            .put("chatId", message.chatId)
                            .put("title", message.title)
                            .put("text", message.text.take(MAX_TEXT))
                            .put("publishedAt", message.publishedAt)
                            .put("publicUrl", message.publicUrl ?: JSONObject.NULL)
                            .put("media", message.media?.toJson() ?: JSONObject.NULL)
                            .put("messageId", message.messageId)
                            .put("expiresAt", message.publishedAt + CATCHUP_WINDOW_MS)
                            .put("attempts", 0)
                            .put("lastError", JSONObject.NULL)
                    )
                }
            }
        }
        writeRoot(root)
    }

    fun recentChats(): List<TelegramSeenChat> = synchronized(LOCK) {
        val array = readRoot().optJSONArray("seenChats") ?: JSONArray()
        buildList {
            for (index in 0 until array.length()) {
                array.optJSONObject(index)?.toSeenChat()?.let(::add)
            }
        }.take(MAX_DISCOVERED)
    }

    fun pending(guildId: String? = null, now: Long = System.currentTimeMillis()): List<TelegramPendingDelivery> =
        synchronized(LOCK) {
            val root = readRoot()
            val array = root.optJSONArray("pending") ?: JSONArray()
            val kept = JSONArray()
            val result = mutableListOf<TelegramPendingDelivery>()
            for (index in 0 until array.length()) {
                val raw = array.optJSONObject(index) ?: continue
                val item = raw.toPending() ?: continue
                if (now >= item.expiresAt) continue
                kept.put(raw)
                if (guildId == null || item.guildId == guildId) result += item
            }
            if (kept.length() != array.length()) {
                root.put("pending", kept)
                writeRoot(root)
            }
            result.sortedBy { it.publishedAt }
        }

    fun markDelivered(id: String): Boolean = synchronized(LOCK) {
        val root = readRoot()
        val array = root.optJSONArray("pending") ?: return@synchronized false
        var found = false
        val next = JSONArray()
        for (index in 0 until array.length()) {
            val raw = array.optJSONObject(index) ?: continue
            if (raw.optString("id") == id && !found) found = true else next.put(raw)
        }
        if (found) {
            root.put("pending", next)
            writeRoot(root)
        }
        found
    }

    fun markFailure(id: String, error: String) = synchronized(LOCK) {
        val root = readRoot()
        val array = root.optJSONArray("pending") ?: return@synchronized
        for (index in 0 until array.length()) {
            val raw = array.optJSONObject(index) ?: continue
            if (raw.optString("id") != id) continue
            raw.put("attempts", raw.optInt("attempts") + 1)
            raw.put("lastError", error.take(200))
            writeRoot(root)
            return@synchronized
        }
    }

    fun pendingCount(guildId: String): Int = pending(guildId).size

    private fun rememberChat(root: JSONObject, message: TelegramIncomingMessage) {
        val array = root.optJSONArray("seenChats") ?: JSONArray().also { root.put("seenChats", it) }
        val next = JSONArray()
        next.put(
            JSONObject()
                .put("chatId", message.chatId)
                .put("title", message.title.take(120))
                .put("username", message.username ?: JSONObject.NULL)
                .put("chatType", message.chatType)
                .put("lastSeenAt", System.currentTimeMillis())
        )
        for (index in 0 until array.length()) {
            val raw = array.optJSONObject(index) ?: continue
            if (raw.optString("chatId") != message.chatId && next.length() < MAX_DISCOVERED) next.put(raw)
        }
        root.put("seenChats", next)
    }

    private fun readRoot(): JSONObject = runCatching {
        file.openRead().bufferedReader(Charsets.UTF_8).use { JSONObject(it.readText()) }
    }.getOrElse {
        JSONObject()
            .put("version", 1)
            .put("lastUpdateId", JSONObject.NULL)
            .put("seenChats", JSONArray())
            .put("pending", JSONArray())
            .put("guilds", JSONObject())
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
        require(DISCORD_ID.matches(guildId)) { "Invalid Discord guild ID." }
        val guilds = root.optJSONObject("guilds") ?: JSONObject().also { root.put("guilds", it) }
        return guilds.optJSONObject(guildId) ?: JSONObject().also { guilds.put(guildId, it) }
    }

    private fun JSONObject.toBridge(): TelegramBridgeEntry? {
        val id = optString("id")
        val chatId = optString("chatId")
        val channelId = optString("discordChannelId")
        val type = optString("chatType")
        if (id.isBlank() || chatId.isBlank() || !DISCORD_ID.matches(channelId) || type !in CHAT_TYPES) return null
        return TelegramBridgeEntry(
            id = id,
            chatId = chatId,
            title = optString("title", chatId),
            username = optNullableString("username"),
            chatType = type,
            discordChannelId = channelId,
            roleId = optNullableString("roleId")?.takeIf { DISCORD_ID.matches(it) },
            lastError = optNullableString("lastError")
        )
    }

    private fun TelegramBridgeEntry.toJson() = JSONObject()
        .put("id", id)
        .put("chatId", chatId)
        .put("title", title.take(120))
        .put("username", username ?: JSONObject.NULL)
        .put("chatType", chatType)
        .put("discordChannelId", discordChannelId)
        .put("roleId", roleId ?: JSONObject.NULL)
        .put("enabled", true)
        .put("lastError", lastError ?: JSONObject.NULL)

    private fun JSONObject.toSeenChat(): TelegramSeenChat? {
        val id = optString("chatId")
        val type = optString("chatType")
        if (id.isBlank() || type !in CHAT_TYPES) return null
        return TelegramSeenChat(id, optString("title", id), optNullableString("username"), type)
    }

    private fun JSONObject.toPending(): TelegramPendingDelivery? {
        val id = optString("id")
        val guildId = optString("guildId")
        val bridgeId = optString("bridgeId")
        val chatId = optString("chatId")
        val publishedAt = optLong("publishedAt")
        val expiresAt = optLong("expiresAt")
        if (id.isBlank() || !DISCORD_ID.matches(guildId) || bridgeId.isBlank() ||
            chatId.isBlank() || publishedAt <= 0L || expiresAt <= publishedAt
        ) return null
        return TelegramPendingDelivery(
            id, guildId, bridgeId, optLong("updateId"), chatId,
            optString("title", "Telegram"), optString("text"), publishedAt,
            optNullableString("publicUrl"), expiresAt, optInt("attempts"),
            optNullableString("lastError"), optJSONObject("media")?.toMediaAttachment(), optLong("messageId")
        )
    }

    private fun TelegramMediaAttachment.toJson() = JSONObject()
        .put("fileId", fileId)
        .put("fileName", fileName)
        .put("mimeType", mimeType ?: JSONObject.NULL)
        .put("fileSize", fileSize ?: JSONObject.NULL)
        .put("label", label)

    private fun JSONObject.toMediaAttachment(): TelegramMediaAttachment? {
        val fileId = optString("fileId")
        val fileName = optString("fileName")
        val label = optString("label")
        if (fileId.isBlank() || fileId.length > 512 || fileName.isBlank() || label.isBlank()) return null
        return TelegramMediaAttachment(
            fileId = fileId,
            fileName = fileName.take(100),
            mimeType = optNullableString("mimeType")?.take(120),
            fileSize = if (has("fileSize") && !isNull("fileSize")) optLong("fileSize").takeIf { it > 0L } else null,
            label = label.take(40)
        )
    }

    private fun JSONObject.optNullableString(key: String): String? =
        if (has(key) && !isNull(key)) optString(key).takeIf { it.isNotBlank() && it != "null" } else null

    private companion object {
        val LOCK = Any()
        val DISCORD_ID = Regex("^[0-9]{17,20}$")
        val CHAT_TYPES = setOf("channel", "group", "supergroup")
        const val FILE_NAME = "telegram-bridge-data.json"
        const val MAX_BRIDGES = 20
        const val MAX_DISCOVERED = 30
        const val MAX_TEXT = 3900
        const val CATCHUP_WINDOW_MS = 48L * 60L * 60L * 1000L
    }
}
