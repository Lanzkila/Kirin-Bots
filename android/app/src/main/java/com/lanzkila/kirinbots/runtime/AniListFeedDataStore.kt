package com.lanzkila.kirinbots.runtime

import android.content.Context
import android.util.AtomicFile
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.io.FileOutputStream

data class AniListUserReminder(
    val mediaId: Int,
    val title: String,
    val channelId: String,
    val addedAt: Long
)

data class AniListGuildSettings(
    val channelId: String? = null,
    val roleId: String? = null,
    val subscriptions: Set<Int> = emptySet(),
    val sentSchedules: Map<String, Long> = emptyMap(),
    val userSubscriptions: Map<String, List<AniListUserReminder>> = emptyMap(),
    val userSent: Map<String, Long> = emptyMap()
)

/** Server AniList subscriptions, personal reminders and 45-day deduplication. */
class AniListFeedDataStore(context: Context) {
    private val file = AtomicFile(File(context.applicationContext.filesDir, "anilist-data.json"))

    fun settings(guildId: String): AniListGuildSettings = synchronized(LOCK) {
        val guild = guild(readRoot(), guildId)
        val subscriptions = linkedSetOf<Int>()
        val ids = guild.optJSONArray("subscriptions") ?: JSONArray()
        for (i in 0 until ids.length()) ids.optInt(i).takeIf { it > 0 }?.let(subscriptions::add)

        val sent = linkedMapOf<String, Long>()
        val sentJson = guild.optJSONObject("sent") ?: JSONObject()
        val sentKeys = sentJson.keys()
        while (sentKeys.hasNext()) {
            val key = sentKeys.next()
            sentJson.optLong(key, 0L).takeIf { it > 0L }?.let { sent[key] = it }
        }

        val userSubscriptions = linkedMapOf<String, List<AniListUserReminder>>()
        val users = guild.optJSONObject("userSubscriptions") ?: JSONObject()
        val userKeys = users.keys()
        while (userKeys.hasNext()) {
            val userId = userKeys.next()
            val list = users.optJSONArray(userId) ?: JSONArray()
            val reminders = buildList {
                for (index in 0 until list.length()) {
                    val item = list.optJSONObject(index) ?: continue
                    val mediaId = item.optInt("id", 0)
                    val channelId = item.optString("channelId")
                    if (mediaId <= 0 || channelId.isBlank()) continue
                    add(AniListUserReminder(mediaId, item.optString("title", "AniList #$mediaId"), channelId, item.optLong("addedAt")))
                }
            }
            if (reminders.isNotEmpty()) userSubscriptions[userId] = reminders
        }

        val userSent = linkedMapOf<String, Long>()
        val userSentJson = guild.optJSONObject("userSent") ?: JSONObject()
        val userSentKeys = userSentJson.keys()
        while (userSentKeys.hasNext()) {
            val key = userSentKeys.next()
            userSentJson.optLong(key, 0L).takeIf { it > 0L }?.let { userSent[key] = it }
        }

        AniListGuildSettings(
            channelId = guild.optString("channelId").takeIf { it.isNotBlank() },
            roleId = guild.optString("roleId").takeIf { it.isNotBlank() },
            subscriptions = subscriptions,
            sentSchedules = sent,
            userSubscriptions = userSubscriptions,
            userSent = userSent
        )
    }

    fun guildIds(): List<String> = synchronized(LOCK) {
        val guilds = readRoot().optJSONObject("guilds") ?: return@synchronized emptyList()
        val result = mutableListOf<String>()
        val iterator = guilds.keys()
        while (iterator.hasNext()) {
            val id = iterator.next()
            val item = guilds.optJSONObject(id) ?: continue
            val users = item.optJSONObject("userSubscriptions")
            val hasPersonal = users?.keys()?.asSequence()?.any { users.optJSONArray(it)?.length()?.let { count -> count > 0 } == true } == true
            if (item.optString("channelId").isNotBlank() || hasPersonal) result += id
        }
        result
    }

    fun setChannel(guildId: String, channelId: String?) = mutate(guildId) {
        if (channelId.isNullOrBlank()) it.remove("channelId") else it.put("channelId", channelId)
    }

    fun setRole(guildId: String, roleId: String?) = mutate(guildId) {
        if (roleId.isNullOrBlank()) it.remove("roleId") else it.put("roleId", roleId)
    }

    fun addSubscription(guildId: String, id: Int): Boolean = synchronized(LOCK) {
        if (id <= 0) return@synchronized false
        val root = readRoot()
        val item = guild(root, guildId)
        val list = item.optJSONArray("subscriptions") ?: JSONArray().also { item.put("subscriptions", it) }
        if ((0 until list.length()).any { list.optInt(it) == id }) return@synchronized false
        list.put(id)
        save(root)
        true
    }

    fun removeSubscription(guildId: String, id: Int): Boolean = synchronized(LOCK) {
        val root = readRoot()
        val item = guild(root, guildId)
        val list = item.optJSONArray("subscriptions") ?: return@synchronized false
        val next = JSONArray()
        var removed = false
        for (index in 0 until list.length()) {
            val value = list.optInt(index)
            if (value == id && !removed) removed = true else next.put(value)
        }
        if (removed) {
            item.put("subscriptions", next)
            save(root)
        }
        removed
    }

    fun clearSubscriptions(guildId: String): Int = synchronized(LOCK) {
        val root = readRoot()
        val item = guild(root, guildId)
        val count = item.optJSONArray("subscriptions")?.length() ?: 0
        item.put("subscriptions", JSONArray())
        save(root)
        count
    }

    fun addUserReminder(guildId: String, userId: String, reminder: AniListUserReminder): Boolean = synchronized(LOCK) {
        if (!ID_PATTERN.matches(userId) || reminder.mediaId <= 0 || !ID_PATTERN.matches(reminder.channelId)) return@synchronized false
        val root = readRoot()
        val item = guild(root, guildId)
        val users = item.optJSONObject("userSubscriptions") ?: JSONObject().also { item.put("userSubscriptions", it) }
        val list = users.optJSONArray(userId) ?: JSONArray().also { users.put(userId, it) }
        if ((0 until list.length()).any { list.optJSONObject(it)?.optInt("id") == reminder.mediaId }) return@synchronized false
        list.put(JSONObject().put("id", reminder.mediaId).put("title", reminder.title.take(200))
            .put("channelId", reminder.channelId).put("addedAt", reminder.addedAt))
        save(root)
        true
    }

    fun removeUserReminder(guildId: String, userId: String, mediaId: Int): Boolean = synchronized(LOCK) {
        val root = readRoot()
        val item = guild(root, guildId)
        val users = item.optJSONObject("userSubscriptions") ?: return@synchronized false
        val list = users.optJSONArray(userId) ?: return@synchronized false
        val next = JSONArray()
        var removed = false
        for (index in 0 until list.length()) {
            val raw = list.optJSONObject(index) ?: continue
            if (raw.optInt("id") == mediaId && !removed) removed = true else next.put(raw)
        }
        if (removed) {
            if (next.length() == 0) users.remove(userId) else users.put(userId, next)
            save(root)
        }
        removed
    }

    fun isUserScheduleSent(guildId: String, userId: String, scheduleId: String): Boolean = synchronized(LOCK) {
        guild(readRoot(), guildId).optJSONObject("userSent")?.has("$userId:$scheduleId") == true
    }

    fun markUserScheduleSent(guildId: String, userId: String, scheduleId: String, at: Long = System.currentTimeMillis()) =
        mutate(guildId) { item ->
            val sent = item.optJSONObject("userSent") ?: JSONObject().also { item.put("userSent", it) }
            sent.put("$userId:$scheduleId", at)
            prune(sent, at)
        }

    fun isSent(guildId: String, scheduleId: String): Boolean = synchronized(LOCK) {
        guild(readRoot(), guildId).optJSONObject("sent")?.has(scheduleId) == true
    }

    fun markSent(guildId: String, scheduleId: String, at: Long = System.currentTimeMillis()) = mutate(guildId) { item ->
        val sent = item.optJSONObject("sent") ?: JSONObject().also { item.put("sent", it) }
        sent.put(scheduleId, at)
        prune(sent, at)
    }

    private fun prune(sent: JSONObject, now: Long) {
        val cutoff = now - RETENTION_MS
        val expired = mutableListOf<String>()
        val keys = sent.keys()
        while (keys.hasNext()) {
            val key = keys.next()
            if (sent.optLong(key, 0L) < cutoff) expired += key
        }
        expired.forEach(sent::remove)
    }

    private fun mutate(guildId: String, action: (JSONObject) -> Unit) = synchronized(LOCK) {
        val root = readRoot()
        action(guild(root, guildId))
        save(root)
    }

    private fun guild(root: JSONObject, guildId: String): JSONObject {
        require(ID_PATTERN.matches(guildId)) { "Invalid Discord guild ID." }
        val guilds = root.optJSONObject("guilds") ?: JSONObject().also { root.put("guilds", it) }
        return guilds.optJSONObject(guildId) ?: JSONObject().also { guilds.put(guildId, it) }
    }

    private fun save(root: JSONObject) = writeRoot(root)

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

    private companion object {
        val LOCK = Any()
        val ID_PATTERN = Regex("^[0-9]{17,20}$")
        const val RETENTION_MS = 45L * 24L * 60L * 60L * 1000L
    }
}
