package com.lanzkila.kirinbots.runtime

import android.content.Context
import android.util.AtomicFile
import org.json.JSONArray
import org.json.JSONObject
import java.io.File

data class LevelUserStats(
    val userId: String,
    val xp: Long,
    val chatXp: Long,
    val voiceXp: Long,
    val lastChatAt: Long
)

data class LevelXpAward(
    val before: LevelUserStats,
    val after: LevelUserStats
)

data class LevelReminder(
    val id: Long,
    val guildId: String,
    val channelId: String,
    val userId: String,
    val text: String,
    val dueAt: Long
)

data class LevelRewardRole(
    val level: Int,
    val roleId: String,
    val roleName: String
)

/** Atomic app-private storage for leveling, voice checkpoints, rewards and reminders. */
class LevelingDataStore(context: Context) {
    private val file = AtomicFile(File(context.applicationContext.filesDir, "leveling-data.json"))

    fun getStats(guildId: String, userId: String): LevelUserStats = synchronized(LOCK) {
        userObject(readRoot(), guildId, userId).toStats(userId)
    }

    fun guildIds(): List<String> = synchronized(LOCK) {
        val guilds = readRoot().optJSONObject("guilds") ?: return@synchronized emptyList()
        val result = mutableListOf<String>()
        val iterator = guilds.keys()
        while (iterator.hasNext()) result += iterator.next()
        result
    }

    fun awardChatXp(guildId: String, userId: String, now: Long, amount: Int): LevelXpAward? =
        synchronized(LOCK) {
            require(amount in CHAT_XP_MIN..CHAT_XP_MAX)
            val root = readRoot()
            val user = userObject(root, guildId, userId)
            val before = user.toStats(userId)
            if (before.lastChatAt > 0L && now - before.lastChatAt < CHAT_COOLDOWN_MS) {
                return@synchronized null
            }
            user.put("xp", before.xp + amount)
            user.put("chatXp", before.chatXp + amount)
            user.put("lastChatAt", now)
            writeRoot(root)
            LevelXpAward(before, user.toStats(userId))
        }

    /** Award complete voice minutes and retain any partial minute for the next checkpoint. */
    fun checkpointVoice(guildId: String, userId: String, channelId: String, now: Long): LevelXpAward? =
        synchronized(LOCK) {
            val root = readRoot()
            val guild = guildObject(root, guildId)
            val sessions = guild.optJSONObject("voiceSessions")
                ?: JSONObject().also { guild.put("voiceSessions", it) }
            val session = sessions.optJSONObject(userId)
            if (session == null) {
                sessions.put(
                    userId,
                    JSONObject()
                        .put("channelId", channelId)
                        .put("startedAt", now)
                        .put("checkpointAt", now)
                        .put("lastSeenAt", now)
                )
                writeRoot(root)
                return@synchronized null
            }

            session.put("channelId", channelId)
            val checkpointAt = session.optLong("checkpointAt", now).coerceAtMost(now)
            val fullMinutes = ((now - checkpointAt) / MINUTE_MS).toInt().coerceAtLeast(0)
            session.put("lastSeenAt", now)
            if (fullMinutes == 0) {
                writeRoot(root)
                return@synchronized null
            }

            val earned = fullMinutes.toLong() * VOICE_XP_PER_MINUTE
            val user = userObject(root, guildId, userId)
            val before = user.toStats(userId)
            user.put("xp", before.xp + earned)
            user.put("voiceXp", before.voiceXp + earned)
            session.put("checkpointAt", checkpointAt + fullMinutes * MINUTE_MS)
            writeRoot(root)
            LevelXpAward(before, user.toStats(userId))
        }

    fun endVoiceSession(guildId: String, userId: String, now: Long): LevelXpAward? =
        synchronized(LOCK) {
            val guild = guildObject(readRoot(), guildId)
            val channelId = guild.optJSONObject("voiceSessions")
                ?.optJSONObject(userId)
                ?.optString("channelId")
                .orEmpty()
            val result = if (channelId.isNotBlank()) {
                checkpointVoice(guildId, userId, channelId, now)
            } else {
                null
            }
            val root = readRoot()
            guildObject(root, guildId).optJSONObject("voiceSessions")?.remove(userId)
            writeRoot(root)
            result
        }

    /**
     * Called on Gateway READY/reconnect. Active sessions restart at now, so
     * time while the bot was offline is never converted to voice XP.
     */
    fun restoreVoiceSessions(guildId: String, activeChannels: Map<String, String>, now: Long) =
        synchronized(LOCK) {
            val root = readRoot()
            val guild = guildObject(root, guildId)
            val oldSessions = guild.optJSONObject("voiceSessions")
            val sessions = JSONObject()
            activeChannels.forEach { (userId, channelId) ->
                val previous = oldSessions?.optJSONObject(userId)
                sessions.put(
                    userId,
                    JSONObject()
                        .put("channelId", channelId)
                        .put("startedAt", previous?.optLong("startedAt", now) ?: now)
                        .put("checkpointAt", now)
                        .put("lastSeenAt", now)
                )
            }
            guild.put("voiceSessions", sessions)
            writeRoot(root)
        }

    fun removeInactiveVoiceSessions(guildId: String, activeUserIds: Set<String>) = synchronized(LOCK) {
        val root = readRoot()
        val sessions = guildObject(root, guildId).optJSONObject("voiceSessions")
            ?: return@synchronized
        val remove = mutableListOf<String>()
        val iterator = sessions.keys()
        while (iterator.hasNext()) {
            val userId = iterator.next()
            if (userId !in activeUserIds) remove += userId
        }
        if (remove.isNotEmpty()) {
            remove.forEach(sessions::remove)
            writeRoot(root)
        }
    }

    fun leaderboard(guildId: String, limit: Int = 10): List<LevelUserStats> =
        allUsers(guildId).take(limit.coerceIn(1, MAX_LEADERBOARD_SIZE))

    fun leaderboardCount(guildId: String): Int = synchronized(LOCK) {
        guildObject(readRoot(), guildId).optJSONObject("users")?.length() ?: 0
    }

    fun leaderboardPage(guildId: String, page: Int, pageSize: Int = 10): List<LevelUserStats> {
        val safePage = page.coerceAtLeast(1)
        val safeSize = pageSize.coerceIn(1, 25)
        val start = (safePage - 1) * safeSize
        if (start < 0) return emptyList()
        return allUsers(guildId).drop(start).take(safeSize)
    }

    fun rankPosition(guildId: String, userId: String): Int? =
        allUsers(guildId).indexOfFirst { it.userId == userId }.takeIf { it >= 0 }?.plus(1)

    private fun allUsers(guildId: String): List<LevelUserStats> = synchronized(LOCK) {
        val users = guildObject(readRoot(), guildId).optJSONObject("users")
            ?: return@synchronized emptyList()
        val result = mutableListOf<LevelUserStats>()
        val iterator = users.keys()
        while (iterator.hasNext()) {
            val userId = iterator.next()
            users.optJSONObject(userId)?.let { result += it.toStats(userId) }
        }
        result.sortedWith(
            compareByDescending<LevelUserStats> { it.xp }
                .thenByDescending { it.voiceXp }
                .thenBy { it.userId }
        )
    }

    fun setRewardRoles(guildId: String, rewards: List<LevelRewardRole>) = synchronized(LOCK) {
        val root = readRoot()
        val guild = guildObject(root, guildId)
        val array = JSONArray()
        rewards.sortedBy { it.level }.forEach { reward ->
            array.put(
                JSONObject()
                    .put("level", reward.level)
                    .put("roleId", reward.roleId)
                    .put("roleName", reward.roleName)
            )
        }
        guild.put("rewardRoles", array)
        writeRoot(root)
    }

    fun getRewardRoles(guildId: String): List<LevelRewardRole> = synchronized(LOCK) {
        val rewards = guildObject(readRoot(), guildId).optJSONArray("rewardRoles")
            ?: return@synchronized emptyList()
        buildList {
            for (index in 0 until rewards.length()) {
                val item = rewards.optJSONObject(index) ?: continue
                val level = item.optInt("level")
                val roleId = item.optString("roleId")
                if (level > 0 && roleId.isNotBlank()) {
                    add(LevelRewardRole(level, roleId, item.optString("roleName")))
                }
            }
        }.sortedBy { it.level }
    }

    fun addReminder(
        guildId: String,
        channelId: String,
        userId: String,
        text: String,
        dueAt: Long
    ): LevelReminder = synchronized(LOCK) {
        val root = readRoot()
        val guild = guildObject(root, guildId)
        val reminders = guild.optJSONArray("reminders")
            ?: JSONArray().also { guild.put("reminders", it) }
        val id = root.optLong("nextReminderId", 0L) + 1L
        root.put("nextReminderId", id)
        val reminder = LevelReminder(id, guildId, channelId, userId, text.take(MAX_REMINDER_TEXT), dueAt)
        reminders.put(
            JSONObject()
                .put("id", reminder.id)
                .put("channelId", reminder.channelId)
                .put("userId", reminder.userId)
                .put("text", reminder.text)
                .put("dueAt", reminder.dueAt)
        )
        writeRoot(root)
        reminder
    }

    fun pendingReminders(guildId: String): List<LevelReminder> = synchronized(LOCK) {
        val reminders = guildObject(readRoot(), guildId).optJSONArray("reminders")
            ?: return@synchronized emptyList()
        buildList {
            for (index in 0 until reminders.length()) {
                val item = reminders.optJSONObject(index) ?: continue
                val id = item.optLong("id", 0L)
                val channelId = item.optString("channelId")
                val userId = item.optString("userId")
                val dueAt = item.optLong("dueAt", 0L)
                if (id > 0 && channelId.isNotBlank() && userId.isNotBlank() && dueAt > 0L) {
                    add(LevelReminder(id, guildId, channelId, userId, item.optString("text"), dueAt))
                }
            }
        }.sortedBy { it.dueAt }
    }

    fun removeReminder(guildId: String, reminderId: Long) = synchronized(LOCK) {
        val root = readRoot()
        val guild = guildObject(root, guildId)
        val existing = guild.optJSONArray("reminders") ?: return@synchronized
        val remaining = JSONArray()
        for (index in 0 until existing.length()) {
            val item = existing.optJSONObject(index) ?: continue
            if (item.optLong("id") != reminderId) remaining.put(item)
        }
        guild.put("reminders", remaining)
        writeRoot(root)
    }

    /** Old reminders are dropped after one day; failed sends remain queued for retry. */
    fun removeExpiredReminders(guildId: String, now: Long): Int = synchronized(LOCK) {
        val root = readRoot()
        val guild = guildObject(root, guildId)
        val existing = guild.optJSONArray("reminders") ?: return@synchronized 0
        val remaining = JSONArray()
        var removed = 0
        for (index in 0 until existing.length()) {
            val item = existing.optJSONObject(index) ?: continue
            val dueAt = item.optLong("dueAt", 0L)
            if (dueAt > 0L && now - dueAt > REMINDER_MAX_LATE_MS) removed++ else remaining.put(item)
        }
        if (removed > 0) {
            guild.put("reminders", remaining)
            writeRoot(root)
        }
        removed
    }

    private fun userObject(root: JSONObject, guildId: String, userId: String): JSONObject {
        require(userId.isNotBlank() && userId.length <= 32) { "Invalid user ID." }
        val guild = guildObject(root, guildId)
        val users = guild.optJSONObject("users") ?: JSONObject().also { guild.put("users", it) }
        return users.optJSONObject(userId) ?: JSONObject().also { users.put(userId, it) }
    }

    private fun JSONObject.toStats(userId: String) = LevelUserStats(
        userId = userId,
        xp = optLong("xp", 0L).coerceAtLeast(0L),
        chatXp = optLong("chatXp", 0L).coerceAtLeast(0L),
        voiceXp = optLong("voiceXp", 0L).coerceAtLeast(0L),
        lastChatAt = optLong("lastChatAt", 0L)
    )

    private fun guildObject(root: JSONObject, guildId: String): JSONObject {
        require(guildId.isNotBlank() && guildId.length <= 32) { "Invalid guild ID." }
        val guilds = root.optJSONObject("guilds") ?: JSONObject().also { root.put("guilds", it) }
        return guilds.optJSONObject(guildId) ?: JSONObject().also { guilds.put(guildId, it) }
    }

    private fun readRoot(): JSONObject = runCatching {
        file.openRead().bufferedReader(Charsets.UTF_8).use { JSONObject(it.readText()) }
    }.getOrElse { JSONObject() }

    private fun writeRoot(root: JSONObject) {
        var output: java.io.FileOutputStream? = null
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
        const val CHAT_XP_MIN = 15
        const val CHAT_XP_MAX = 25
        const val CHAT_COOLDOWN_MS = 60_000L
        const val MINUTE_MS = 60_000L
        const val VOICE_XP_PER_MINUTE = 5L
        const val REMINDER_MAX_LATE_MS = 24L * 60L * MINUTE_MS
        const val MAX_REMINDER_TEXT = 1000
        const val MAX_LEADERBOARD_SIZE = 25
    }
}
