package com.lanzkila.kirinbots.runtime

import dev.kord.common.entity.Permission
import dev.kord.common.entity.Permissions
import dev.kord.common.entity.Snowflake
import dev.kord.core.Kord
import dev.kord.core.behavior.createRole
import dev.kord.core.behavior.channel.createMessage
import dev.kord.core.behavior.interaction.respondEphemeral
import dev.kord.core.behavior.interaction.respondPublic
import dev.kord.core.entity.Role
import dev.kord.core.entity.channel.GuildMessageChannel
import dev.kord.core.event.user.VoiceStateUpdateEvent
import dev.kord.core.event.interaction.GuildChatInputCommandInteractionCreateEvent
import dev.kord.core.event.interaction.GuildButtonInteractionCreateEvent
import dev.kord.core.event.message.MessageCreateEvent
import dev.kord.rest.builder.interaction.ChatInputCreateBuilder
import dev.kord.rest.builder.interaction.integer
import dev.kord.rest.builder.interaction.string
import dev.kord.rest.builder.interaction.user
import dev.kord.core.behavior.interaction.response.respond
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.MultipartBody
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import java.util.concurrent.TimeUnit
import kotlinx.coroutines.flow.toList
import kotlin.math.sqrt
import kotlin.random.Random
import org.json.JSONObject

/** Android-local port of Kirin-Bots chat/voice leveling and reminders. */
class LevelingCommandPort(context: android.content.Context, private val discordToken: String) {
    private val store = LevelingDataStore(context.applicationContext)
    private val http = OkHttpClient.Builder()
        .callTimeout(25, TimeUnit.SECONDS)
        .connectTimeout(8, TimeUnit.SECONDS)
        .readTimeout(18, TimeUnit.SECONDS)
        .build()

    suspend fun register(kord: Kord, guildId: Snowflake, existingNames: MutableSet<String>) {
        suspend fun add(name: String, description: String, builder: ChatInputCreateBuilder.() -> Unit = {}) {
            if (name !in existingNames) {
                kord.createGuildChatInputCommand(guildId, name, description, builder)
                existingNames += name
            }
        }
        add("rank", "Lihat XP, level dan kedudukan ahli") {
            user("user", "Ahli yang mahu dilihat") { required = false }
        }
        add("leaderboard", "Lihat leaderboard XP dengan butang halaman")
        add("reminder", "Tetapkan peringatan dalam channel ini") {
            integer("minutes", "Peringatan dalam 1 hingga 525600 minit") {
                required = true
                minValue = 1L
                maxValue = 525600L
            }
            string("text", "Teks peringatan") {
                required = true
                minLength = 1
                maxLength = 1000
            }
        }
        add("levelrewards", "Sediakan atau semak 20 role ganjaran level") {
            string("action", "setup atau status") {
                required = true
                maxLength = 10
            }
        }
    }

    suspend fun handle(event: GuildChatInputCommandInteractionCreateEvent): Boolean {
        val interaction = event.interaction
        val command = interaction.command
        val guildId = interaction.guildId.toString()
        when (command.rootName) {
            "rank" -> {
                val target = command.users["user"] ?: interaction.user
                val guild = interaction.getGuild()
                val member = runCatching { guild.getMember(target.id) }.getOrNull()
                val displayName = member?.effectiveName ?: target.username
                val stats = store.getStats(guildId, target.id.toString())
                val details = levelDetails(stats.xp)
                val position = store.rankPosition(guildId, target.id.toString())
                val response = interaction.deferEphemeralResponse()
                val avatarUrl = target.avatar?.cdnUrl?.toUrl() ?: target.defaultAvatar.cdnUrl.toUrl()
                val avatarBytes = loadAvatar(avatarUrl)
                val imageBytes = RankCardRenderer.renderRank(
                    guildName = guild.name,
                    displayName = displayName,
                    username = target.username,
                    rank = position,
                    stats = stats,
                    level = details.level,
                    current = details.current,
                    needed = details.needed,
                    percent = details.percent,
                    avatarBytes = avatarBytes
                )
                val sent = uploadCard(
                    interaction.channelId.toString(),
                    "kirin-rank-" + target.id + ".png",
                    imageBytes,
                    "🏆 Rank card · " + displayName
                )
                response.respond {
                    content = if (sent) "✅ Rank card untuk **" + displayName + "** telah dihantar ke channel."
                    else "Rank card tidak dapat dihantar sekarang. XP: " + stats.xp +
                        " · Level " + details.level + " · Server rank #" + (position ?: "—")
                }
                return true
            }

            "leaderboard" -> {
                val total = store.leaderboardCount(guildId)
                if (total == 0) {
                    interaction.respondEphemeral { content = "Belum ada XP direkodkan untuk server ini." }
                    return true
                }
                val response = interaction.deferEphemeralResponse()
                val sent = sendLeaderboardPage(
                    kord = event.kord,
                    guildId = guildId,
                    channelId = interaction.channelId.toString(),
                    messageId = null,
                    requestedPage = 1
                )
                response.respond {
                    content = if (sent) "✅ Leaderboard bergambar dihantar. Gunakan butang Previous / Next untuk halaman lain."
                    else "Leaderboard image gagal dihantar. Cuba semula kemudian."
                }
                return true
            }

            "reminder" -> {
                val minutes = command.integers["minutes"]?.toInt() ?: 0
                val text = command.strings["text"].orEmpty().trim()
                if (minutes !in 1..525600 || text.isBlank()) {
                    interaction.respondEphemeral {
                        content = "Tempoh mesti 1 hingga 525600 minit dan teks tidak boleh kosong."
                    }
                    return true
                }
                val dueAt = System.currentTimeMillis() + minutes.toLong() * MINUTE_MS
                store.addReminder(
                    guildId = guildId,
                    channelId = interaction.channelId.toString(),
                    userId = interaction.user.id.toString(),
                    text = text,
                    dueAt = dueAt
                )
                interaction.respondEphemeral {
                    content = "✅ Peringatan disimpan. Aku akan tag kau dalam ${minutes} minit walaupun bot restart."
                }
                return true
            }

            "levelrewards" -> {
                when (command.strings["action"]?.lowercase()?.trim()) {
                    "status" -> {
                        val roles = store.getRewardRoles(guildId)
                        interaction.respondEphemeral {
                            content = if (roles.isEmpty()) {
                                "Ganjaran level belum disediakan. Admin boleh jalankan /levelrewards action:setup."
                            } else {
                                "✅ Ganjaran level tersedia · ${roles.size}/20 tier dipautkan.\n" +
                                    roles.joinToString("\n") { "• Level ${it.level} — ${it.roleName}" }
                            }
                        }
                    }
                    "setup" -> interaction.respondEphemeral { content = setupRewardRoles(event) }
                    else -> interaction.respondEphemeral { content = "Pilih setup atau status." }
                }
                return true
            }
        }
        return false
    }


    suspend fun handleButton(event: GuildButtonInteractionCreateEvent): Boolean {
        val match = LEADERBOARD_BUTTON.matchEntire(event.interaction.componentId) ?: return false
        val page = match.groupValues[1].toIntOrNull() ?: return true
        val guildId = event.interaction.guildId.toString()
        val channelId = event.interaction.message.channelId.toString()
        val messageId = event.interaction.message.id.toString()
        val response = event.interaction.deferEphemeralResponse()
        val result = runCatching {
            sendLeaderboardPage(event.kord, guildId, channelId, messageId, page)
        }.getOrElse { error ->
            RuntimeEventMonitor.warning("Leaderboard", "Could not change leaderboard page.", error)
            false
        }
        response.respond {
            content = if (result) "✅ Leaderboard halaman " + page + " dikemaskini."
            else "❌ Halaman leaderboard tidak dapat dikemaskini. Cuba /leaderboard semula."
        }
        return true
    }

    private suspend fun sendLeaderboardPage(
        kord: Kord,
        guildId: String,
        channelId: String,
        messageId: String?,
        requestedPage: Int
    ): Boolean = withContext(Dispatchers.IO) {
        val total = store.leaderboardCount(guildId)
        if (total == 0) return@withContext false
        val pageSize = 10
        val totalPages = maxOf(1, (total + pageSize - 1) / pageSize)
        val page = requestedPage.coerceIn(1, totalPages)
        val guild = kord.getGuild(Snowflake(guildId))
        val users = store.leaderboardPage(guildId, page, pageSize)
        val rows = users.map { stats ->
            val member = runCatching { guild.getMember(Snowflake(stats.userId)) }.getOrNull()
            RankCardRow(
                userId = stats.userId,
                displayName = member?.effectiveName ?: "User " + stats.userId.takeLast(4),
                xp = stats.xp,
                level = levelDetails(stats.xp).level
            )
        }
        val image = RankCardRenderer.renderLeaderboard(guild.name, rows, page, totalPages)
        val fileName = "kirin-leaderboard.png"
        val payload = leaderboardPayload(guild.name, page, totalPages, fileName)
            .toRequestBody("application/json; charset=utf-8".toMediaType())
        val body = MultipartBody.Builder()
            .setType(MultipartBody.FORM)
            .addFormDataPart("payload_json", null, payload)
            .addFormDataPart("files[0]", fileName, image.toRequestBody("image/png".toMediaType()))
            .build()
        val route = DISCORD_API + "/channels/" + channelId + "/messages" +
            (messageId?.let { "/" + it } ?: "")
        val request = Request.Builder()
            .url(route)
            .header("Authorization", "Bot " + discordToken)
            .apply { if (messageId == null) post(body) else patch(body) }
            .build()
        http.newCall(request).execute().use { response ->
            response.isSuccessful
        }
    }

    private fun leaderboardPayload(guildName: String, page: Int, totalPages: Int, fileName: String): String {
        val previous = JSONObject()
            .put("type", 2).put("style", 2).put("custom_id", "kirin_lb:" + (page - 1))
            .put("label", "Previous").put("disabled", page <= 1)
        val next = JSONObject()
            .put("type", 2).put("style", 2).put("custom_id", "kirin_lb:" + (page + 1))
            .put("label", "Next").put("disabled", page >= totalPages)
        val row = JSONObject().put("type", 1).put("components", org.json.JSONArray().put(previous).put(next))
        return JSONObject()
            .put("content", "🏆 " + guildName + " · Server leaderboard · Page " + page + "/" + totalPages)
            .put("components", org.json.JSONArray().put(row))
            .put("attachments", org.json.JSONArray().put(JSONObject().put("id", 0).put("filename", fileName)))
            .toString()
    }

    suspend fun onMessage(event: MessageCreateEvent, kord: Kord) {
        val guildId = event.guildId?.toString() ?: return
        val author = event.message.author ?: return
        if (author.isBot) return
        val award = store.awardChatXp(
            guildId = guildId,
            userId = author.id.toString(),
            now = System.currentTimeMillis(),
            amount = Random.nextInt(CHAT_XP_MIN, CHAT_XP_MAX + 1)
        ) ?: return
        if (award.after.xp > award.before.xp) syncRewardRole(kord, guildId, author.id.toString())
    }

    suspend fun onVoiceState(event: VoiceStateUpdateEvent, kord: Kord) {
        val old = event.old
        val state = event.state
        if (old?.channelId == state.channelId) return
        val member = state.getMemberOrNull() ?: old?.getMemberOrNull() ?: return
        if (member.isBot) return
        val guildId = state.guildId.toString()
        val userId = state.userId.toString()
        val now = System.currentTimeMillis()
        val award = when {
            old?.channelId == null && state.channelId != null ->
                store.checkpointVoice(guildId, userId, state.channelId.toString(), now)
            old?.channelId != null && state.channelId != null ->
                store.checkpointVoice(guildId, userId, state.channelId.toString(), now)
            old?.channelId != null && state.channelId == null ->
                store.endVoiceSession(guildId, userId, now)
            else -> null
        }
        if (award != null && award.after.xp > award.before.xp) syncRewardRole(kord, guildId, userId)
    }

    /** Reset checkpoints on READY so offline time is never converted to XP. */
    suspend fun restoreVoiceSessions(kord: Kord, guildIds: Iterable<Snowflake>) {
        val now = System.currentTimeMillis()
        for (guildId in guildIds) {
            val guild = runCatching { kord.getGuild(guildId) }.getOrNull() ?: continue
            val active = linkedMapOf<String, String>()
            for (state in guild.voiceStates.toList()) {
                val channelId = state.channelId ?: continue
                val member = state.getMemberOrNull() ?: continue
                if (!member.isBot) active[state.userId.toString()] = channelId.toString()
            }
            store.restoreVoiceSessions(guildId.toString(), active, now)
        }
    }

    suspend fun poll(kord: Kord) {
        val now = System.currentTimeMillis()
        for (guildId in store.guildIds()) {
            val guild = runCatching { kord.getGuild(Snowflake(guildId)) }.getOrNull() ?: continue

            // Match Kirin-Bots: checkpoint complete voice minutes every poll,
            // retaining partial minutes in the store for the next checkpoint.
            val activeUsers = mutableSetOf<String>()
            for (state in guild.voiceStates.toList()) {
                val channelId = state.channelId ?: continue
                val member = state.getMemberOrNull() ?: continue
                if (member.isBot) continue
                val userId = state.userId.toString()
                activeUsers += userId
                val award = store.checkpointVoice(guildId, userId, channelId.toString(), now)
                if (award != null && award.after.xp > award.before.xp) {
                    syncRewardRole(kord, guildId, userId)
                }
            }
            store.removeInactiveVoiceSessions(guildId, activeUsers)

            store.removeExpiredReminders(guildId, now)
            val due = store.pendingReminders(guildId).filter { it.dueAt <= now }
            for (reminder in due) {
                val channel = runCatching {
                    guild.getChannel(Snowflake(reminder.channelId)) as? GuildMessageChannel
                }.getOrNull() ?: continue
                val safeText = reminder.text.replace("@", "@\u200B")
                runCatching {
                    channel.createMessage { content = "⏰ <@${reminder.userId}> $safeText" }
                }.onSuccess {
                    store.removeReminder(guildId, reminder.id)
                }
            }
        }
    }

    private suspend fun setupRewardRoles(event: GuildChatInputCommandInteractionCreateEvent): String {
        val interaction = event.interaction
        val guild = interaction.getGuild()
        val guildId = guild.id.toString()
        val actor = runCatching { guild.getMember(interaction.user.id) }.getOrNull()
            ?: return "Tidak dapat mengesahkan permission ahli."
        val actorPermissions = actor.getPermissions()
        if (Permission.ManageGuild !in actorPermissions || Permission.ManageRoles !in actorPermissions) {
            return "Perlukan Manage Server dan Manage Roles."
        }
        val botMember = runCatching { guild.getMember(event.kord.selfId) }.getOrNull()
            ?: return "Bot tidak dapat mengesahkan role sendiri."
        if (Permission.ManageRoles !in botMember.getPermissions()) return "Bot memerlukan Manage Roles."

        val roles = guild.roles.toList().toMutableList()
        val saved = store.getRewardRoles(guildId).associateBy { it.level }
        val botTop = highestPosition(botMember.roleIds, guild.id, roles)
        val configured = mutableListOf<LevelRewardRole>()

        for ((level, name) in REWARD_TIERS) {
            val savedId = saved[level]?.roleId
            var role: Role? = savedId?.let { id -> roles.firstOrNull { it.id.toString() == id } }
            if (role == null) {
                val matches = roles.filter { it.name == name && it.id != guild.id }
                if (matches.size > 1) {
                    return "Ditemui lebih daripada satu role bernama $name. Namakan semula role pendua dahulu."
                }
                role = matches.singleOrNull()
            }
            if (role != null) {
                if (role.managed || role.permissions.values.isNotEmpty()) {
                    return "Role $name managed atau mempunyai permission. Ganjaran mesti role kosmetik tanpa permission."
                }
            } else {
                role = guild.createRole {
                    this.name = name
                    permissions = Permissions { }
                    hoist = false
                    mentionable = false
                }
                roles += role
            }
            if (role.rawPosition >= botTop) {
                return "Letakkan role bot lebih tinggi daripada $name, kemudian jalankan setup semula."
            }
            configured += LevelRewardRole(level, role.id.toString(), role.name)
        }
        store.setRewardRoles(guildId, configured)
        return "20 role ganjaran level disediakan. Semua role ganjaran kosong daripada permission khas. Ahli hanya memegang satu role ganjaran tertinggi; role lain tidak disentuh."
    }

    private suspend fun syncRewardRole(kord: Kord, guildId: String, userId: String) {
        val rewards = store.getRewardRoles(guildId)
        if (rewards.isEmpty()) return
        val level = levelDetails(store.getStats(guildId, userId).xp).level
        val selected = rewards.filter { it.level <= level }.maxByOrNull { it.level } ?: return
        val roleId = runCatching { Snowflake(selected.roleId) }.getOrNull() ?: return
        val guild = runCatching { kord.getGuild(Snowflake(guildId)) }.getOrNull() ?: return
        val member = runCatching { guild.getMember(Snowflake(userId)) }.getOrNull() ?: return
        val roles = guild.roles.toList()
        val role = roles.firstOrNull { it.id == roleId } ?: return
        if (role.managed || role.id == guild.id) return
        val botMember = runCatching { guild.getMember(kord.selfId) }.getOrNull() ?: return
        if (Permission.ManageRoles !in botMember.getPermissions()) return
        if (role.rawPosition >= highestPosition(botMember.roleIds, guild.id, roles)) return
        if (roleId !in member.roleIds) {
            runCatching { member.addRole(roleId, "Kirin level reward: level $level") }
                .onFailure { return }
        }
        val rewardIds = rewards.mapNotNull { runCatching { Snowflake(it.roleId) }.getOrNull() }.toSet()
        for (oldRoleId in rewardIds) {
            if (oldRoleId == roleId || oldRoleId !in member.roleIds) continue
            runCatching { member.removeRole(oldRoleId, "Kirin: keep highest level reward only") }
        }
    }

    private fun highestPosition(roleIds: Set<Snowflake>, everyoneId: Snowflake, roles: List<Role>): Int =
        (roleIds + everyoneId).maxOfOrNull { id ->
            roles.firstOrNull { it.id == id }?.rawPosition ?: 0
        } ?: 0

    private suspend fun loadAvatar(url: String): ByteArray? = withContext(Dispatchers.IO) {
        runCatching {
            val request = Request.Builder().url(url).header("User-Agent", "KirinBots-Android/0.8").get().build()
            http.newCall(request).execute().use { response ->
                if (!response.isSuccessful) null else response.body?.bytes()?.takeIf { it.size <= MAX_AVATAR_BYTES }
            }
        }.getOrNull()
    }

    private suspend fun uploadCard(channelId: String, fileName: String, bytes: ByteArray, caption: String): Boolean =
        withContext(Dispatchers.IO) {
            runCatching {
                val payload = org.json.JSONObject().put("content", caption.take(1800)).toString()
                    .toRequestBody("application/json; charset=utf-8".toMediaType())
                val body = MultipartBody.Builder()
                    .setType(MultipartBody.FORM)
                    .addFormDataPart("payload_json", null, payload)
                    .addFormDataPart(
                        "files[0]", fileName,
                        bytes.toRequestBody("image/png".toMediaType())
                    )
                    .build()
                val request = Request.Builder()
                    .url(DISCORD_API + "/channels/" + channelId + "/messages")
                    .header("Authorization", "Bot " + discordToken)
                    .post(body)
                    .build()
                http.newCall(request).execute().use { it.isSuccessful }
            }.getOrDefault(false)
        }

    private fun levelDetails(xp: Long): LevelDetails {
        val safeXp = xp.coerceAtLeast(0L)
        val level = sqrt(safeXp / XP_PER_LEVEL.toDouble()).toInt()
        val start = level.toLong() * level.toLong() * XP_PER_LEVEL
        val next = (level + 1L) * (level + 1L) * XP_PER_LEVEL
        val needed = (next - start).coerceAtLeast(1L)
        val current = (safeXp - start).coerceIn(0L, needed)
        val percent = ((current * 100L) / needed).toInt().coerceIn(0, 100)
        return LevelDetails(level, current, needed, percent)
    }

    private fun xpBar(percent: Int, size: Int = 14): String {
        val filled = ((percent.coerceIn(0, 100) * size) / 100.0).toInt().coerceIn(0, size)
        return "▰".repeat(filled) + "▱".repeat(size - filled)
    }

    private data class LevelDetails(val level: Int, val current: Long, val needed: Long, val percent: Int)

    private companion object {
        const val DISCORD_API = "https://discord.com/api/v10"
        val LEADERBOARD_BUTTON = Regex("^kirin_lb:([0-9]{1,8})$")
        const val MAX_AVATAR_BYTES = 3 * 1024 * 1024
        const val CHAT_XP_MIN = 15
        const val CHAT_XP_MAX = 25
        const val MINUTE_MS = 60_000L
        const val XP_PER_LEVEL = 100L
        val REWARD_TIERS = listOf(
            5 to "Rank E", 10 to "Rank D", 20 to "Rank C", 50 to "Rank B",
            100 to "Rank A", 200 to "Rank S", 350 to "Rank SS", 500 to "Rank SSS",
            750 to "Kirin Mythic", 1000 to "Kirin Immortal", 1500 to "Kirin Ascendant",
            2000 to "Kirin Celestial", 3000 to "Kirin Cosmic", 4000 to "Kirin Eternal",
            5000 to "Kirin Divine", 6000 to "Kirin Transcendent", 7000 to "Kirin Primordial",
            8000 to "Kirin Sovereign", 9000 to "Kirin Omniversal", 10000 to "Kirin Absolute"
        )
    }
}
