package com.lanzkila.kirinbots.runtime

import android.content.Context
import android.util.AtomicFile
import org.json.JSONArray
import org.json.JSONObject
import java.io.File

data class GuildSetupSettings(
    val welcomeChannelId: String? = null,
    val leaveChannelId: String? = null,
    val logChannelId: String? = null,
    val errorLogChannelId: String? = null,
    val autoRoleId: String? = null
)

data class ModerationWarning(
    val reason: String,
    val moderatorId: String,
    val atEpochMillis: Long
)

data class ModerationCase(
    val id: Int,
    val type: String,
    val targetId: String,
    val moderatorId: String,
    val reason: String,
    val atEpochMillis: Long,
    val minutes: Int? = null
)

data class ChannelLockSnapshot(
    val hadOverwrite: Boolean,
    val allowedCode: String,
    val deniedCode: String
)

/**
 * Durable per-phone data used by the Android port of Kirin-Bots server setup
 * and moderation. Writes are atomic so an app/process interruption cannot leave
 * a partially written JSON file behind.
 */
class BotDataStore(context: Context) {
    private val file = AtomicFile(File(context.applicationContext.filesDir, "bot-data.json"))

    fun getSettings(guildId: String): GuildSetupSettings = synchronized(LOCK) {
        val settings = guildObject(readRoot(), guildId).optJSONObject("settings") ?: JSONObject()
        GuildSetupSettings(
            welcomeChannelId = settings.optNullableString("welcomeChannelId"),
            leaveChannelId = settings.optNullableString("leaveChannelId"),
            logChannelId = settings.optNullableString("logChannelId"),
            errorLogChannelId = settings.optNullableString("errorLogChannelId"),
            autoRoleId = settings.optNullableString("autoRoleId")
        )
    }

    fun setRoleMenu(guildId: String, messageId: String, roleIds: List<String>) = synchronized(LOCK) {
        require(messageId.matches(DISCORD_ID_REGEX)) { "Invalid role menu message ID." }
        require(roleIds.size in 1..5 && roleIds.distinct().size == roleIds.size) { "A role menu must contain 1 to 5 unique roles." }
        require(roleIds.all { it.matches(DISCORD_ID_REGEX) }) { "Invalid role menu role ID." }

        val root = readRoot()
        val guild = guildObject(root, guildId)
        val menus = guild.optJSONObject("roleMenus") ?: JSONObject().also { guild.put("roleMenus", it) }
        val roles = JSONArray()
        roleIds.forEach(roles::put)
        menus.put(messageId, roles)
        writeRoot(root)
    }

    fun getRoleMenu(guildId: String, messageId: String): List<String>? = synchronized(LOCK) {
        val roles = guildObject(readRoot(), guildId).optJSONObject("roleMenus")?.optJSONArray(messageId)
            ?: return@synchronized null
        buildList {
            for (index in 0 until roles.length()) {
                val roleId = roles.optString(index).takeIf { it.matches(DISCORD_ID_REGEX) } ?: continue
                add(roleId)
            }
        }.takeIf { it.isNotEmpty() }
    }

    fun updateSettings(guildId: String, patch: Map<String, String>): GuildSetupSettings =
        synchronized(LOCK) {
            val root = readRoot()
            val guild = guildObject(root, guildId)
            val settings = guild.optJSONObject("settings") ?: JSONObject().also {
                guild.put("settings", it)
            }
            patch.forEach { (key, value) ->
                require(key in SETTING_KEYS) { "Unknown server setting." }
                require(value.isNotBlank() && value.length <= 32) { "Invalid Discord ID." }
                settings.put(key, value)
            }
            writeRoot(root)
            GuildSetupSettings(
                welcomeChannelId = settings.optNullableString("welcomeChannelId"),
                leaveChannelId = settings.optNullableString("leaveChannelId"),
                logChannelId = settings.optNullableString("logChannelId"),
                errorLogChannelId = settings.optNullableString("errorLogChannelId"),
                autoRoleId = settings.optNullableString("autoRoleId")
            )
        }

    fun addWarning(guildId: String, userId: String, warning: ModerationWarning): Int =
        synchronized(LOCK) {
            val root = readRoot()
            val guild = guildObject(root, guildId)
            val warnings = guild.optJSONObject("warnings") ?: JSONObject().also {
                guild.put("warnings", it)
            }
            val list = warnings.optJSONArray(userId) ?: JSONArray()
            list.put(
                JSONObject()
                    .put("reason", warning.reason.take(MAX_REASON_LENGTH))
                    .put("moderatorId", warning.moderatorId)
                    .put("at", warning.atEpochMillis)
            )
            warnings.put(userId, list)
            writeRoot(root)
            list.length()
        }

    fun getWarnings(guildId: String, userId: String): List<ModerationWarning> =
        synchronized(LOCK) {
            val list = guildObject(readRoot(), guildId)
                .optJSONObject("warnings")
                ?.optJSONArray(userId)
                ?: return@synchronized emptyList()
            buildList {
                for (index in 0 until list.length()) {
                    val item = list.optJSONObject(index) ?: continue
                    add(
                        ModerationWarning(
                            reason = item.optString("reason", "Tiada sebab diberikan"),
                            moderatorId = item.optString("moderatorId", ""),
                            atEpochMillis = item.optLong("at", 0L)
                        )
                    )
                }
            }
        }

    fun clearWarnings(guildId: String, userId: String): Int = synchronized(LOCK) {
        val root = readRoot()
        val guild = guildObject(root, guildId)
        val warnings = guild.optJSONObject("warnings") ?: return@synchronized 0
        val count = warnings.optJSONArray(userId)?.length() ?: 0
        warnings.remove(userId)
        writeRoot(root)
        count
    }

    fun recordCase(
        guildId: String,
        type: String,
        targetId: String,
        moderatorId: String,
        reason: String,
        minutes: Int? = null
    ): ModerationCase = synchronized(LOCK) {
        val root = readRoot()
        val guild = guildObject(root, guildId)
        val cases = guild.optJSONArray("cases") ?: JSONArray().also { guild.put("cases", it) }
        val nextId = guild.optInt("caseCounter", 0) + 1
        guild.put("caseCounter", nextId)

        val safeType = type.uppercase().take(32)
        val item = JSONObject()
            .put("id", nextId)
            .put("type", safeType)
            .put("targetId", targetId)
            .put("moderatorId", moderatorId)
            .put("reason", reason.take(MAX_REASON_LENGTH))
            .put("at", System.currentTimeMillis())
        if (minutes != null) item.put("minutes", minutes)
        cases.put(item)
        writeRoot(root)

        ModerationCase(
            id = nextId,
            type = safeType,
            targetId = targetId,
            moderatorId = moderatorId,
            reason = reason.take(MAX_REASON_LENGTH),
            atEpochMillis = item.optLong("at"),
            minutes = minutes
        )
    }

    fun getCase(guildId: String, caseId: Int): ModerationCase? = synchronized(LOCK) {
        val cases = guildObject(readRoot(), guildId).optJSONArray("cases") ?: return@synchronized null
        for (index in cases.length() - 1 downTo 0) {
            val item = cases.optJSONObject(index) ?: continue
            if (item.optInt("id") == caseId) return@synchronized item.toModerationCase()
        }
        null
    }

    fun deleteCase(guildId: String, caseId: Int): Boolean = synchronized(LOCK) {
        if (caseId <= 0) return@synchronized false
        val root = readRoot()
        val guild = guildObject(root, guildId)
        val cases = guild.optJSONArray("cases") ?: return@synchronized false
        val retained = JSONArray()
        var removed = false
        for (index in 0 until cases.length()) {
            val item = cases.optJSONObject(index) ?: continue
            if (!removed && item.optInt("id") == caseId) removed = true else retained.put(item)
        }
        if (removed) {
            guild.put("cases", retained)
            writeRoot(root)
        }
        removed
    }

    fun casesFor(guildId: String, userId: String, limit: Int = 10): List<ModerationCase> =
        synchronized(LOCK) {
            val cases = guildObject(readRoot(), guildId).optJSONArray("cases")
                ?: return@synchronized emptyList()
            buildList {
                for (index in cases.length() - 1 downTo 0) {
                    val item = cases.optJSONObject(index) ?: continue
                    if (item.optString("targetId") == userId) add(item.toModerationCase())
                    if (size >= limit.coerceIn(1, 20)) break
                }
            }
        }


    /**
     * Records the @everyone overwrite before the bot locks a channel.
     * Returns false when the channel is already locked by this bot.
     */
    fun saveChannelLock(
        guildId: String,
        channelId: String,
        hadOverwrite: Boolean,
        allowedCode: String,
        deniedCode: String
    ): Boolean = synchronized(LOCK) {
        val root = readRoot()
        val guild = guildObject(root, guildId)
        val locks = guild.optJSONObject("channelLocks") ?: JSONObject().also {
            guild.put("channelLocks", it)
        }
        if (locks.has(channelId)) return@synchronized false
        locks.put(
            channelId,
            JSONObject()
                .put("hadOverwrite", hadOverwrite)
                .put("allowedCode", allowedCode)
                .put("deniedCode", deniedCode)
        )
        writeRoot(root)
        true
    }

    fun getChannelLock(guildId: String, channelId: String): ChannelLockSnapshot? =
        synchronized(LOCK) {
            val lock = guildObject(readRoot(), guildId)
                .optJSONObject("channelLocks")
                ?.optJSONObject(channelId)
                ?: return@synchronized null
            ChannelLockSnapshot(
                hadOverwrite = lock.optBoolean("hadOverwrite", false),
                allowedCode = lock.optString("allowedCode", "0"),
                deniedCode = lock.optString("deniedCode", "0")
            )
        }

    fun clearChannelLock(guildId: String, channelId: String) = synchronized(LOCK) {
        val root = readRoot()
        val locks = guildObject(root, guildId).optJSONObject("channelLocks")
            ?: return@synchronized
        locks.remove(channelId)
        writeRoot(root)
    }

    private fun readRoot(): JSONObject {
        return runCatching {
            file.openRead().bufferedReader(Charsets.UTF_8).use { JSONObject(it.readText()) }
        }.getOrElse { JSONObject() }
    }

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

    private fun guildObject(root: JSONObject, guildId: String): JSONObject {
        require(guildId.isNotBlank() && guildId.length <= 32) { "Invalid guild ID." }
        val guilds = root.optJSONObject("guilds") ?: JSONObject().also { root.put("guilds", it) }
        return guilds.optJSONObject(guildId) ?: JSONObject().also { guilds.put(guildId, it) }
    }

    private fun JSONObject.optNullableString(key: String): String? =
        if (has(key) && !isNull(key)) optString(key).takeIf(String::isNotBlank) else null

    private fun JSONObject.toModerationCase() = ModerationCase(
        id = optInt("id"),
        type = optString("type", "UNKNOWN"),
        targetId = optString("targetId"),
        moderatorId = optString("moderatorId"),
        reason = optString("reason"),
        atEpochMillis = optLong("at"),
        minutes = if (has("minutes")) optInt("minutes") else null
    )

    private companion object {
        val LOCK = Any()
        const val MAX_REASON_LENGTH = 500
        val DISCORD_ID_REGEX = Regex("[0-9]{17,20}")
        val SETTING_KEYS = setOf(
            "welcomeChannelId",
            "leaveChannelId",
            "logChannelId",
            "errorLogChannelId",
            "autoRoleId"
        )
    }
}
