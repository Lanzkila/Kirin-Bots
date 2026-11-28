package com.lanzkila.kirinbots.runtime

import android.content.Context
import android.util.AtomicFile
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.io.FileOutputStream
import java.util.UUID

data class NotificationQuietHours(
    val enabled: Boolean = false,
    val start: String = "23:00",
    val end: String = "07:00",
    val timeZone: String = "Asia/Kuala_Lumpur"
)

data class PendingNotification(
    val id: String, val guildId: String, val channelId: String, val source: String,
    val content: String, val createdAt: Long, val expiresAt: Long,
    val attempts: Int, val lastError: String?,
    val allowedRoleIds: List<String> = emptyList(),
    val allowedUserIds: List<String> = emptyList()
)

/** Text-only persistent retry queue. Items expire after 48 hours. */
class NotificationDataStore(context: Context) {
    private val file = AtomicFile(File(context.applicationContext.filesDir, "notification-data.json"))

    fun quietHours(guildId: String): NotificationQuietHours = synchronized(LOCK) {
        val guild = readRoot().optJSONObject("guilds")?.optJSONObject(guildId) ?: JSONObject()
        NotificationQuietHours(
            guild.optBoolean("enabled", false),
            guild.optString("start", "23:00"),
            guild.optString("end", "07:00"),
            guild.optString("timeZone", "Asia/Kuala_Lumpur")
        )
    }

    fun setQuietHours(guildId: String, quiet: NotificationQuietHours) = synchronized(LOCK) {
        val root = readRoot()
        val guilds = root.optJSONObject("guilds") ?: JSONObject().also { root.put("guilds", it) }
        guilds.put(guildId, JSONObject()
            .put("enabled", quiet.enabled).put("start", quiet.start)
            .put("end", quiet.end).put("timeZone", quiet.timeZone))
        writeRoot(root)
    }

    fun enqueue(guildId: String, channelId: String, source: String, content: String,
                now: Long = System.currentTimeMillis(),
                allowedRoleIds: List<String> = emptyList(),
                allowedUserIds: List<String> = emptyList()): PendingNotification? = synchronized(LOCK) {
        if (guildId.isBlank() || channelId.isBlank() || content.isBlank()) return@synchronized null
        val root = readRoot()
        val queue = root.optJSONArray("pending") ?: JSONArray().also { root.put("pending", it) }
        if (queue.length() >= MAX_PENDING) return@synchronized null
        val item = PendingNotification(
            UUID.randomUUID().toString(), guildId, channelId, source.take(80),
            content.take(MAX_CONTENT), now, now + RETENTION_MS, 0, null,
            sanitizeRoleIds(allowedRoleIds), sanitizeUserIds(allowedUserIds)
        )
        queue.put(item.toJson())
        appendLog(root, item, "queued", null, now)
        writeRoot(root)
        item
    }

    fun pending(guildId: String? = null): List<PendingNotification> = synchronized(LOCK) {
        val queue = readRoot().optJSONArray("pending") ?: JSONArray()
        buildList {
            for (i in 0 until queue.length()) {
                val item = queue.optJSONObject(i)?.toPending() ?: continue
                if (guildId == null || item.guildId == guildId) add(item)
            }
        }.sortedBy { it.createdAt }
    }

    fun remove(id: String, status: String = "sent", now: Long = System.currentTimeMillis()): Boolean =
        synchronized(LOCK) {
            val root = readRoot()
            val queue = root.optJSONArray("pending") ?: return@synchronized false
            var removed: PendingNotification? = null
            val next = JSONArray()
            for (i in 0 until queue.length()) {
                val raw = queue.optJSONObject(i) ?: continue
                val item = raw.toPending()
                if (item?.id == id && removed == null) removed = item else next.put(raw)
            }
            val item = removed ?: return@synchronized false
            root.put("pending", next)
            appendLog(root, item, status, null, now)
            writeRoot(root)
            true
        }

    fun markFailure(id: String, error: String, now: Long = System.currentTimeMillis()): Boolean =
        synchronized(LOCK) {
            val root = readRoot()
            val queue = root.optJSONArray("pending") ?: return@synchronized false
            var changed = false
            for (i in 0 until queue.length()) {
                val raw = queue.optJSONObject(i) ?: continue
                val item = raw.toPending() ?: continue
                if (item.id == id) {
                    raw.put("attempts", item.attempts + 1)
                    raw.put("lastError", error.take(300))
                    appendLog(root, item, "retry-failed", error, now)
                    changed = true
                    break
                }
            }
            if (changed) writeRoot(root)
            changed
        }

    fun expire(now: Long = System.currentTimeMillis()): Int = synchronized(LOCK) {
        val root = readRoot()
        val queue = root.optJSONArray("pending") ?: return@synchronized 0
        var expired = 0
        val next = JSONArray()
        for (i in 0 until queue.length()) {
            val item = queue.optJSONObject(i)?.toPending() ?: continue
            if (now >= item.expiresAt) {
                appendLog(root, item, "expired", null, now)
                expired++
            } else next.put(item.toJson())
        }
        if (expired > 0) {
            root.put("pending", next)
            writeRoot(root)
        }
        expired
    }

    fun pendingCount(guildId: String? = null): Int = pending(guildId).size

    fun guildIds(): List<String> = synchronized(LOCK) {
        val root = readRoot()
        val ids = linkedSetOf<String>()
        val guilds = root.optJSONObject("guilds") ?: JSONObject()
        val iterator = guilds.keys()
        while (iterator.hasNext()) ids.add(iterator.next())
        val queue = root.optJSONArray("pending") ?: JSONArray()
        for (i in 0 until queue.length()) {
            queue.optJSONObject(i)?.optString("guildId")?.takeIf { it.isNotBlank() }?.let(ids::add)
        }
        ids.toList()
    }

    fun recentLog(guildId: String? = null, limit: Int = 10): List<String> = synchronized(LOCK) {
        val log = readRoot().optJSONArray("deliveryLog") ?: JSONArray()
        val result = mutableListOf<String>()
        for (i in log.length() - 1 downTo 0) {
            val entry = log.optJSONObject(i) ?: continue
            if (guildId != null && entry.optString("guildId") != guildId) continue
            result.add(entry.optString("status") + " · " + entry.optString("source") +
                " · " + entry.optString("channelId") +
                entry.optString("error").takeIf { it.isNotBlank() }?.let { " · " + it }.orEmpty())
            if (result.size >= limit.coerceIn(1, MAX_LOG)) break
        }
        result
    }

    fun logExternal(guildId: String, source: String, status: String, channelId: String) = synchronized(LOCK) {
        val root = readRoot()
        appendLog(root, PendingNotification("", guildId, channelId, source, "", 0, 0, 0, null),
            status, null, System.currentTimeMillis())
        writeRoot(root)
    }

    private fun appendLog(root: JSONObject, item: PendingNotification, status: String,
                          error: String?, now: Long) {
        val log = root.optJSONArray("deliveryLog") ?: JSONArray().also { root.put("deliveryLog", it) }
        log.put(JSONObject().put("at", now).put("guildId", item.guildId)
            .put("source", item.source.take(80)).put("status", status)
            .put("channelId", item.channelId).put("error", error?.take(300)))
        val trimmed = JSONArray()
        val from = (log.length() - MAX_LOG).coerceAtLeast(0)
        for (i in from until log.length()) trimmed.put(log.getJSONObject(i))
        root.put("deliveryLog", trimmed)
    }

    private fun readRoot(): JSONObject = runCatching {
        file.openRead().bufferedReader(Charsets.UTF_8).use { JSONObject(it.readText()) }
    }.getOrElse {
        JSONObject().put("guilds", JSONObject()).put("pending", JSONArray()).put("deliveryLog", JSONArray())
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

    private fun PendingNotification.toJson() = JSONObject()
        .put("id", id).put("guildId", guildId).put("channelId", channelId)
        .put("source", source).put("content", content).put("createdAt", createdAt)
        .put("expiresAt", expiresAt).put("attempts", attempts).put("lastError", lastError)
        .put("allowedRoleIds", JSONArray().apply { allowedRoleIds.forEach { put(it) } })
        .put("allowedUserIds", JSONArray().apply { allowedUserIds.forEach { put(it) } })

    private fun JSONObject.toPending(): PendingNotification? {
        val id = optString("id")
        val guildId = optString("guildId")
        val channelId = optString("channelId")
        val content = optString("content")
        if (id.isBlank() || guildId.isBlank() || channelId.isBlank() || content.isBlank()) return null
        val roleIds = buildList {
            val allowed = optJSONArray("allowedRoleIds") ?: JSONArray()
            for (index in 0 until allowed.length()) {
                val roleId = allowed.optString(index)
                if (DISCORD_ID.matches(roleId)) add(roleId)
            }
        }.distinct().take(MAX_ALLOWED_ROLE_PINGS)
        val userIds = buildList {
            val allowed = optJSONArray("allowedUserIds") ?: JSONArray()
            for (index in 0 until allowed.length()) {
                val userId = allowed.optString(index)
                if (DISCORD_ID.matches(userId)) add(userId)
            }
        }.distinct().take(MAX_ALLOWED_USER_PINGS)
        return PendingNotification(id, guildId, channelId, optString("source", "Notification"),
            content, optLong("createdAt"), optLong("expiresAt"), optInt("attempts"),
            optString("lastError").takeIf { it.isNotBlank() }, roleIds, userIds)
    }

    private fun sanitizeRoleIds(values: List<String>): List<String> =
        values.filter { DISCORD_ID.matches(it) }.distinct().take(MAX_ALLOWED_ROLE_PINGS)

    private fun sanitizeUserIds(values: List<String>): List<String> =
        values.filter { DISCORD_ID.matches(it) }.distinct().take(MAX_ALLOWED_USER_PINGS)

    private companion object {
        val LOCK = Any()
        val DISCORD_ID = Regex("^[0-9]{17,20}$")
        const val MAX_ALLOWED_ROLE_PINGS = 5
        const val MAX_ALLOWED_USER_PINGS = 10
        const val RETENTION_MS = 48L * 60L * 60L * 1000L
        const val MAX_CONTENT = 4000
        const val MAX_PENDING = 500
        const val MAX_LOG = 200
    }
}
