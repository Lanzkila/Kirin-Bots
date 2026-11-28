package com.lanzkila.kirinbots.runtime

import android.content.Context
import android.util.AtomicFile
import org.json.JSONArray
import org.json.JSONObject
import java.io.File

data class AutoModSettings(
    val spam: Boolean = false,
    val duplicates: Boolean = false,
    val mentions: Boolean = false,
    val invites: Boolean = false,
    val caps: Boolean = false
) {
    fun enabled(): Boolean = spam || duplicates || mentions || invites || caps
}

data class TemporaryRoleGrant(
    val guildId: String,
    val userId: String,
    val roleId: String,
    val expiresAt: Long
)

data class SuggestionRecord(
    val guildId: String,
    val id: Long,
    val authorId: String,
    val authorTag: String,
    val text: String,
    val channelId: String,
    val messageId: String?,
    val status: String,
    val upVotes: Set<String>,
    val downVotes: Set<String>,
    val createdAt: Long
)

data class TicketRecord(
    val guildId: String,
    val id: Long,
    val userId: String,
    val channelId: String,
    val openedAt: Long
)

data class PendingChannelDelete(
    val guildId: String,
    val channelId: String,
    val at: Long,
    val reason: String
)

/** Atomic, app-private persistence for Android community features. */
class CommunityDataStore(context: Context) {
    private val file = AtomicFile(File(context.applicationContext.filesDir, "community-data.json"))

    fun getAutoMod(guildId: String): AutoModSettings = synchronized(LOCK) {
        val obj = guildObject(readRoot(), guildId).optJSONObject("automod") ?: JSONObject()
        AutoModSettings(
            spam = obj.optBoolean("spam", false),
            duplicates = obj.optBoolean("duplicates", false),
            mentions = obj.optBoolean("mentions", false),
            invites = obj.optBoolean("invites", false),
            caps = obj.optBoolean("caps", false)
        )
    }

    fun updateAutoMod(guildId: String, filter: String, enabled: Boolean): AutoModSettings =
        synchronized(LOCK) {
            require(filter in FILTERS) { "Unknown AutoMod filter." }
            val root = readRoot()
            val guild = guildObject(root, guildId)
            val settings = guild.optJSONObject("automod") ?: JSONObject().also {
                guild.put("automod", it)
            }
            settings.put(filter, enabled)
            writeRoot(root)
            AutoModSettings(
                spam = settings.optBoolean("spam"),
                duplicates = settings.optBoolean("duplicates"),
                mentions = settings.optBoolean("mentions"),
                invites = settings.optBoolean("invites"),
                caps = settings.optBoolean("caps")
            )
        }

    fun addTemporaryRole(grant: TemporaryRoleGrant) = synchronized(LOCK) {
        val root = readRoot()
        val roles = root.optJSONArray("temporaryRoles") ?: JSONArray().also {
            root.put("temporaryRoles", it)
        }
        val retained = JSONArray()
        for (index in 0 until roles.length()) {
            val item = roles.optJSONObject(index) ?: continue
            val same = item.optString("guildId") == grant.guildId &&
                item.optString("userId") == grant.userId &&
                item.optString("roleId") == grant.roleId
            if (!same) retained.put(item)
        }
        retained.put(
            JSONObject()
                .put("guildId", grant.guildId)
                .put("userId", grant.userId)
                .put("roleId", grant.roleId)
                .put("expiresAt", grant.expiresAt)
        )
        root.put("temporaryRoles", retained)
        writeRoot(root)
    }

    fun dueTemporaryRoles(now: Long = System.currentTimeMillis()): List<TemporaryRoleGrant> =
        synchronized(LOCK) {
            val roles = readRoot().optJSONArray("temporaryRoles") ?: return@synchronized emptyList()
            buildList {
                for (index in 0 until roles.length()) {
                    val item = roles.optJSONObject(index) ?: continue
                    val grant = item.toGrant() ?: continue
                    if (grant.expiresAt <= now) add(grant)
                }
            }
        }

    fun removeTemporaryRole(grant: TemporaryRoleGrant) = synchronized(LOCK) {
        val root = readRoot()
        val roles = root.optJSONArray("temporaryRoles") ?: return@synchronized
        val retained = JSONArray()
        for (index in 0 until roles.length()) {
            val item = roles.optJSONObject(index) ?: continue
            val same = item.optString("guildId") == grant.guildId &&
                item.optString("userId") == grant.userId &&
                item.optString("roleId") == grant.roleId &&
                item.optLong("expiresAt") == grant.expiresAt
            if (!same) retained.put(item)
        }
        root.put("temporaryRoles", retained)
        writeRoot(root)
    }

    fun setSuggestionChannel(guildId: String, channelId: String?) = synchronized(LOCK) {
        val root = readRoot()
        val guild = guildObject(root, guildId)
        val settings = guild.optJSONObject("communitySettings") ?: JSONObject().also {
            guild.put("communitySettings", it)
        }
        if (channelId.isNullOrBlank()) settings.put("suggestionChannelId", JSONObject.NULL)
        else settings.put("suggestionChannelId", channelId)
        writeRoot(root)
    }

    fun suggestionChannel(guildId: String): String? = synchronized(LOCK) {
        guildObject(readRoot(), guildId).optJSONObject("communitySettings")
            ?.nullableString("suggestionChannelId")
    }

    fun setTicketCategory(guildId: String, categoryId: String?) = synchronized(LOCK) {
        val root = readRoot()
        val guild = guildObject(root, guildId)
        val settings = guild.optJSONObject("communitySettings") ?: JSONObject().also {
            guild.put("communitySettings", it)
        }
        if (categoryId.isNullOrBlank()) settings.put("ticketCategoryId", JSONObject.NULL)
        else settings.put("ticketCategoryId", categoryId)
        writeRoot(root)
    }

    fun ticketCategory(guildId: String): String? = synchronized(LOCK) {
        guildObject(readRoot(), guildId).optJSONObject("communitySettings")
            ?.nullableString("ticketCategoryId")
    }

    fun createSuggestion(
        guildId: String,
        authorId: String,
        authorTag: String,
        text: String,
        channelId: String
    ): SuggestionRecord = synchronized(LOCK) {
        require(authorId.isNotBlank() && channelId.isNotBlank())
        require(text.isNotBlank() && text.length <= 1500)
        val root = readRoot()
        val guild = guildObject(root, guildId)
        val bucket = guild.optJSONObject("suggestions") ?: JSONObject().also {
            guild.put("suggestions", it)
        }
        val id = bucket.optLong("counter", 0L) + 1L
        bucket.put("counter", id)
        val item = JSONObject()
            .put("id", id)
            .put("authorId", authorId)
            .put("authorTag", authorTag.take(100))
            .put("text", text)
            .put("channelId", channelId)
            .put("messageId", JSONObject.NULL)
            .put("status", "pending")
            .put("upVotes", JSONArray())
            .put("downVotes", JSONArray())
            .put("createdAt", System.currentTimeMillis())
        val items = bucket.optJSONObject("items") ?: JSONObject().also { bucket.put("items", it) }
        items.put(id.toString(), item)
        writeRoot(root)
        item.toSuggestion(guildId)!!
    }

    fun setSuggestionMessage(guildId: String, id: Long, messageId: String): SuggestionRecord? =
        synchronized(LOCK) {
            val root = readRoot()
            val item = suggestionObject(root, guildId, id) ?: return@synchronized null
            item.put("messageId", messageId)
            writeRoot(root)
            item.toSuggestion(guildId)
        }

    fun getSuggestion(guildId: String, id: Long): SuggestionRecord? = synchronized(LOCK) {
        suggestionObject(readRoot(), guildId, id)?.toSuggestion(guildId)
    }

    fun voteSuggestion(guildId: String, id: Long, userId: String, direction: String): SuggestionRecord? =
        synchronized(LOCK) {
            require(direction == "up" || direction == "down")
            require(userId.isNotBlank())
            val root = readRoot()
            val item = suggestionObject(root, guildId, id) ?: return@synchronized null
            if (item.optString("status", "pending") != "pending") return@synchronized null
            val up = item.optJSONArray("upVotes") ?: JSONArray()
            val down = item.optJSONArray("downVotes") ?: JSONArray()
            val upSet = up.toStringSet().toMutableSet()
            val downSet = down.toStringSet().toMutableSet()
            upSet.remove(userId)
            downSet.remove(userId)
            if (direction == "up") upSet.add(userId) else downSet.add(userId)
            item.put("upVotes", upSet.toJsonArray())
            item.put("downVotes", downSet.toJsonArray())
            writeRoot(root)
            item.toSuggestion(guildId)
        }

    fun setSuggestionStatus(guildId: String, id: Long, status: String): SuggestionRecord? =
        synchronized(LOCK) {
            require(status in SUGGESTION_STATUSES)
            val root = readRoot()
            val item = suggestionObject(root, guildId, id) ?: return@synchronized null
            item.put("status", status)
            item.put("updatedAt", System.currentTimeMillis())
            writeRoot(root)
            item.toSuggestion(guildId)
        }

    fun ticketByUser(guildId: String, userId: String): TicketRecord? = synchronized(LOCK) {
        val tickets = guildObject(readRoot(), guildId).optJSONObject("tickets") ?: return@synchronized null
        val channelId = tickets.optJSONObject("users")?.optString(userId)?.takeIf(String::isNotBlank)
            ?: return@synchronized null
        tickets.optJSONObject("channels")?.optJSONObject(channelId)?.toTicket(guildId)
    }

    fun ticketByChannel(guildId: String, channelId: String): TicketRecord? = synchronized(LOCK) {
        guildObject(readRoot(), guildId).optJSONObject("tickets")
            ?.optJSONObject("channels")
            ?.optJSONObject(channelId)
            ?.toTicket(guildId)
    }

    fun openTicket(guildId: String, userId: String, channelId: String): TicketRecord? = synchronized(LOCK) {
        require(userId.isNotBlank() && channelId.isNotBlank())
        val root = readRoot()
        val guild = guildObject(root, guildId)
        val tickets = guild.optJSONObject("tickets") ?: JSONObject().also { guild.put("tickets", it) }
        val users = tickets.optJSONObject("users") ?: JSONObject().also { tickets.put("users", it) }
        val channels = tickets.optJSONObject("channels") ?: JSONObject().also { tickets.put("channels", it) }
        if (!users.isNull(userId) && users.optString(userId).isNotBlank()) return@synchronized null
        val id = tickets.optLong("counter", 0L) + 1L
        tickets.put("counter", id)
        val now = System.currentTimeMillis()
        val item = JSONObject()
            .put("id", id)
            .put("userId", userId)
            .put("channelId", channelId)
            .put("openedAt", now)
            .put("status", "open")
        channels.put(channelId, item)
        users.put(userId, channelId)
        writeRoot(root)
        item.toTicket(guildId)
    }

    fun closeTicket(guildId: String, channelId: String): TicketRecord? = synchronized(LOCK) {
        val root = readRoot()
        val tickets = guildObject(root, guildId).optJSONObject("tickets") ?: return@synchronized null
        val channels = tickets.optJSONObject("channels") ?: return@synchronized null
        val item = channels.optJSONObject(channelId) ?: return@synchronized null
        val record = item.toTicket(guildId) ?: return@synchronized null
        channels.remove(channelId)
        tickets.optJSONObject("users")?.remove(record.userId)
        writeRoot(root)
        record
    }

    fun allOpenTickets(): List<TicketRecord> = synchronized(LOCK) {
        val root = readRoot()
        val guilds = root.optJSONObject("guilds") ?: return@synchronized emptyList()
        buildList {
            val iterator = guilds.keys()
            while (iterator.hasNext()) {
                val guildId = iterator.next()
                val channels = guilds.optJSONObject(guildId)
                    ?.optJSONObject("tickets")
                    ?.optJSONObject("channels") ?: continue
                val channelIds = channels.keys()
                while (channelIds.hasNext()) {
                    val channelId = channelIds.next()
                    channels.optJSONObject(channelId)?.toTicket(guildId)?.let(::add)
                }
            }
        }
    }

    fun addPendingDelete(item: PendingChannelDelete) = synchronized(LOCK) {
        val root = readRoot()
        val existing = root.optJSONArray("pendingDeletes") ?: JSONArray()
        val retained = JSONArray()
        for (index in 0 until existing.length()) {
            val current = existing.optJSONObject(index) ?: continue
            val same = current.optString("guildId") == item.guildId &&
                current.optString("channelId") == item.channelId
            if (!same) retained.put(current)
        }
        retained.put(
            JSONObject()
                .put("guildId", item.guildId)
                .put("channelId", item.channelId)
                .put("at", item.at)
                .put("reason", item.reason.take(200))
        )
        root.put("pendingDeletes", retained)
        writeRoot(root)
    }

    fun duePendingDeletes(now: Long = System.currentTimeMillis()): List<PendingChannelDelete> =
        synchronized(LOCK) {
            val values = readRoot().optJSONArray("pendingDeletes") ?: return@synchronized emptyList()
            buildList {
                for (index in 0 until values.length()) {
                    val obj = values.optJSONObject(index) ?: continue
                    val item = obj.toPendingDelete() ?: continue
                    if (item.at <= now) add(item)
                }
            }
        }

    fun removePendingDelete(item: PendingChannelDelete) = synchronized(LOCK) {
        val root = readRoot()
        val values = root.optJSONArray("pendingDeletes") ?: return@synchronized
        val retained = JSONArray()
        for (index in 0 until values.length()) {
            val current = values.optJSONObject(index) ?: continue
            val same = current.optString("guildId") == item.guildId &&
                current.optString("channelId") == item.channelId &&
                current.optLong("at") == item.at
            if (!same) retained.put(current)
        }
        root.put("pendingDeletes", retained)
        writeRoot(root)
    }

    fun removeStaleTicket(ticket: TicketRecord) = synchronized(LOCK) {
        val root = readRoot()
        val tickets = guildObject(root, ticket.guildId).optJSONObject("tickets") ?: return@synchronized
        tickets.optJSONObject("channels")?.remove(ticket.channelId)
        tickets.optJSONObject("users")?.let { users ->
            if (users.optString(ticket.userId) == ticket.channelId) users.remove(ticket.userId)
        }
        writeRoot(root)
    }

    private fun JSONObject.toGrant(): TemporaryRoleGrant? {
        val guildId = optString("guildId").takeIf(String::isNotBlank) ?: return null
        val userId = optString("userId").takeIf(String::isNotBlank) ?: return null
        val roleId = optString("roleId").takeIf(String::isNotBlank) ?: return null
        val expiry = optLong("expiresAt", 0L)
        if (expiry <= 0L) return null
        return TemporaryRoleGrant(guildId, userId, roleId, expiry)
    }

    private fun JSONObject.toSuggestion(guildId: String): SuggestionRecord? {
        val id = optLong("id", 0L).takeIf { it > 0 } ?: return null
        val authorId = optString("authorId").takeIf(String::isNotBlank) ?: return null
        val text = optString("text").takeIf(String::isNotBlank) ?: return null
        val channelId = optString("channelId").takeIf(String::isNotBlank) ?: return null
        return SuggestionRecord(
            guildId = guildId,
            id = id,
            authorId = authorId,
            authorTag = optString("authorTag", authorId),
            text = text,
            channelId = channelId,
            messageId = nullableString("messageId"),
            status = optString("status", "pending"),
            upVotes = (optJSONArray("upVotes") ?: JSONArray()).toStringSet(),
            downVotes = (optJSONArray("downVotes") ?: JSONArray()).toStringSet(),
            createdAt = optLong("createdAt", 0L)
        )
    }

    private fun JSONObject.toTicket(guildId: String): TicketRecord? {
        val id = optLong("id", 0L).takeIf { it > 0 } ?: return null
        val userId = optString("userId").takeIf(String::isNotBlank) ?: return null
        val channelId = optString("channelId").takeIf(String::isNotBlank) ?: return null
        return TicketRecord(guildId, id, userId, channelId, optLong("openedAt", 0L))
    }

    private fun JSONObject.toPendingDelete(): PendingChannelDelete? {
        val guildId = optString("guildId").takeIf(String::isNotBlank) ?: return null
        val channelId = optString("channelId").takeIf(String::isNotBlank) ?: return null
        val at = optLong("at", 0L).takeIf { it > 0 } ?: return null
        return PendingChannelDelete(guildId, channelId, at, optString("reason", "Ticket closed"))
    }

    private fun suggestionObject(root: JSONObject, guildId: String, id: Long): JSONObject? =
        guildObject(root, guildId).optJSONObject("suggestions")?.optJSONObject("items")?.optJSONObject(id.toString())

    private fun JSONObject.nullableString(key: String): String? =
        if (isNull(key)) null else optString(key).takeIf(String::isNotBlank)

    private fun JSONArray.toStringSet(): Set<String> = buildSet {
        for (index in 0 until length()) {
            optString(index).takeIf(String::isNotBlank)?.let(::add)
        }
    }

    private fun Set<String>.toJsonArray(): JSONArray = JSONArray().also { array ->
        sorted().forEach(array::put)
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

    private fun guildObject(root: JSONObject, guildId: String): JSONObject {
        require(guildId.isNotBlank() && guildId.length <= 32) { "Invalid guild ID." }
        val guilds = root.optJSONObject("guilds") ?: JSONObject().also { root.put("guilds", it) }
        return guilds.optJSONObject(guildId) ?: JSONObject().also { guilds.put(guildId, it) }
    }

    private companion object {
        val LOCK = Any()
        val FILTERS = setOf("spam", "duplicates", "mentions", "invites", "caps")
        val SUGGESTION_STATUSES = setOf("pending", "accepted", "rejected")
    }
}
