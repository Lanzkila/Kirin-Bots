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
import kotlinx.coroutines.async
import kotlinx.coroutines.awaitAll
import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.withContext
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.MultipartBody
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import java.util.concurrent.TimeUnit
import java.math.BigInteger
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
                val response = interaction.deferEphemeralResponse()
                val sent = sendRankCard(event.kord, guildId, interaction.channelId.toString(), target.id.toString(), interaction.user.id.toString(), null)
                response.respond {
                    content = if (sent) "✅ Kad Rank untuk **" + target.username + "** telah dihantar bersama menu XP."
                    else "Kad Rank tidak dapat dihantar sekarang. Semak permission Attach Files dan sambungan Discord."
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
                val sent = sendLeaderboardPage(event.kord, guildId, interaction.channelId.toString(), null, 1, interaction.user.id.toString())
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
                    "setup" -> interaction.respondEphemeral { content = setupRewardRoles(event.kord, guildId, interaction.user.id.toString()) }
                    else -> interaction.respondEphemeral { content = "Pilih setup atau status." }
                }
                return true
            }
        }
        return false
    }


    suspend fun handleButton(event: GuildButtonInteractionCreateEvent): Boolean {
        val interaction = event.interaction
        val guildId = interaction.guildId.toString()
        val channelId = interaction.message.channelId.toString()
        val messageId = interaction.message.id.toString()
        val leaderboard = LEADERBOARD_BUTTON.matchEntire(interaction.componentId)
        if (leaderboard != null) {
            val ownerId = leaderboard.groupValues[1].ifBlank { null }
            val page = leaderboard.groupValues[2].toIntOrNull() ?: return true
            if (ownerId != null && ownerId != interaction.user.id.toString()) {
                interaction.respondEphemeral { content = "Leaderboard ini dibuka oleh pengguna lain." }
                return true
            }
            val response = interaction.deferEphemeralResponse()
            val result = runCatching {
                sendLeaderboardPage(event.kord, guildId, channelId, messageId, page, interaction.user.id.toString())
            }.getOrElse { error ->
                RuntimeEventMonitor.warning("Leaderboard", "Could not change leaderboard page.", error)
                false
            }
            response.respond { content = if (result) "✅ Leaderboard halaman $page dikemaskini." else "❌ Halaman leaderboard tidak dapat dikemaskini." }
            return true
        }

        val rank = RANK_BUTTON.matchEntire(interaction.componentId) ?: return false
        val ownerId = rank.groupValues[1]
        val targetId = rank.groupValues[2]
        val action = rank.groupValues[3]
        if (ownerId != interaction.user.id.toString()) {
            interaction.respondEphemeral { content = "Menu Rank ini milik pengguna yang membuka kad. Gunakan /rank untuk kad sendiri." }
            return true
        }
        when (action) {
            "more" -> {
                val guild = event.kord.getGuild(Snowflake(guildId))
                val member = runCatching { guild.getMember(Snowflake(targetId)) }.getOrNull()
                val stats = store.getStats(guildId, targetId)
                val details = levelDetails(stats.xp)
                val position = store.rankPosition(guildId, targetId)
                val roles = store.getRewardRoles(guildId)
                val activeReward = roles.filter { it.level <= details.level }.maxByOrNull { it.level }
                val nextReward = REWARD_TIERS.firstOrNull { it.first > details.level }
                val lines = listOf(
                    "### Maklumat Rank",
                    "**${member?.effectiveName ?: "User " + targetId.takeLast(4)}**",
                    "Level **${details.level}** · Server rank **${position?.let { "#$it" } ?: "—"}**",
                    "Jumlah XP: **${formatXp(stats.xp)}**",
                    "Chat XP: **${formatXp(stats.chatXp)}** · Voice XP: **${formatXp(stats.voiceXp)}**",
                    "Progress: **${details.percent}%** · ${formatXp(details.current)} / ${formatXp(details.needed)} XP",
                    "Baki ke Level ${details.level + 1}: **${formatXp((nextLevelXp(details.level) - stats.xp).coerceAtLeast(0L))} XP**",
                    "Tier aktif: **${activeReward?.roleName ?: "Belum ada"}**",
                    "Tier seterusnya: **${nextReward?.second ?: "Semua tier dicapai"}**" + (nextReward?.let { " · Level ${it.first}" } ?: "")
                )
                interaction.respondEphemeral { content = lines.joinToString("\n") }
                return true
            }
            "rewards" -> {
                val level = levelDetails(store.getStats(guildId, targetId).xp).level
                val saved = store.getRewardRoles(guildId).associateBy { it.level }
                val result = buildString {
                    append("### 🎖️ Ganjaran Level Kirin\nLevel semasa: **$level**\n\n")
                    REWARD_TIERS.forEach { (threshold, defaultName) ->
                        val reached = level >= threshold
                        append(if (reached) "✅ " else "🔒 ")
                        append("**Lv.$threshold · ${saved[threshold]?.roleName ?: defaultName}**")
                        append(if (reached) " · Dicapai" else " · Terkunci")
                        append('\n')
                    }
                    if (saved.isEmpty()) append("\nAdmin boleh jalankan /levelrewards action:setup untuk sediakan role.")
                }
                interaction.respondEphemeral { content = result.take(1950) }
                return true
            }
            "leaderboard" -> {
                val response = interaction.deferEphemeralResponse()
                val sent = runCatching { sendLeaderboardPage(event.kord, guildId, channelId, null, 1, ownerId) }
                    .getOrElse { error ->
                        RuntimeEventMonitor.warning("Leaderboard", "Could not open leaderboard from rank card.", error)
                        false
                    }
                response.respond { content = if (sent) "✅ Leaderboard server dihantar." else "❌ Leaderboard gagal dihantar." }
                return true
            }
            "refresh" -> {
                val response = interaction.deferEphemeralResponse()
                val sent = runCatching { sendRankCard(event.kord, guildId, channelId, targetId, ownerId, messageId) }
                    .getOrElse { error ->
                        RuntimeEventMonitor.warning("Rank card", "Could not refresh a rank card.", error)
                        false
                    }
                response.respond { content = if (sent) "✅ Kad Rank dikemas kini dengan XP terkini." else "❌ Kad Rank gagal dikemas kini." }
                return true
            }
            "setup" -> {
                val response = interaction.deferEphemeralResponse()
                val result = setupRewardRoles(event.kord, guildId, ownerId)
                response.respond { content = result }
                return true
            }
        }
        return true
    }

    private suspend fun sendLeaderboardPage(
        kord: Kord,
        guildId: String,
        channelId: String,
        messageId: String?,
        requestedPage: Int,
        requesterId: String
    ): Boolean = withContext(Dispatchers.IO) {
        val total = store.leaderboardCount(guildId)
        if (total == 0) return@withContext false
        val pageSize = 10
        val totalPages = maxOf(1, (total + pageSize - 1) / pageSize)
        val page = requestedPage.coerceIn(1, totalPages)
        val guild = kord.getGuild(Snowflake(guildId))
        val users = store.leaderboardPage(guildId, page, pageSize)
        val rows = coroutineScope {
            users.map { stats ->
                async {
                    val member = runCatching { guild.getMember(Snowflake(stats.userId)) }.getOrNull()
                    val profile = fetchUserProfile(stats.userId)
                    val avatar = userAvatarUrl(stats.userId, profile)?.let { loadAvatar(it) }
                    RankCardRow(
                        userId = stats.userId,
                        displayName = member?.effectiveName
                            ?: profile?.optString("global_name")?.takeIf { it.isNotBlank() && it != "null" }
                            ?: profile?.optString("username")?.takeIf { it.isNotBlank() && it != "null" }
                            ?: "User " + stats.userId.takeLast(4),
                        xp = stats.xp,
                        level = levelDetails(stats.xp).level,
                        avatarBytes = avatar
                    )
                }
            }.awaitAll()
        }
        val requesterStats = store.getStats(guildId, requesterId)
        val requesterRank = store.rankPosition(guildId, requesterId)
        val guildIcon = loadGuildIcon(guildId)
        val image = RankCardRenderer.renderLeaderboard(
            guildName = guild.name, rows = rows, page = page, totalPages = totalPages,
            requesterRank = requesterRank, requesterXp = requesterStats.xp, requesterId = requesterId,
            memberCount = total, guildIconBytes = guildIcon
        )
        val fileName = "kirin-leaderboard.png"
        val payload = leaderboardPayload(guild.name, page, totalPages, requesterId, fileName)
            .toRequestBody("application/json; charset=utf-8".toMediaType())
        val body = MultipartBody.Builder().setType(MultipartBody.FORM)
            .addFormDataPart("payload_json", null, payload)
            .addFormDataPart("files[0]", fileName, image.toRequestBody("image/png".toMediaType()))
            .build()
        val route = DISCORD_API + "/channels/" + channelId + "/messages" + (messageId?.let { "/$it" } ?: "")
        val request = Request.Builder().url(route).header("Authorization", "Bot " + discordToken)
            .apply { if (messageId == null) post(body) else patch(body) }.build()
        http.newCall(request).execute().use { it.isSuccessful }
    }

    private fun leaderboardPayload(guildName: String, page: Int, totalPages: Int, requesterId: String, fileName: String): String {
        val previous = JSONObject().put("type", 2).put("style", 2)
            .put("custom_id", "kirin_lb:$requesterId:${page - 1}").put("label", "Previous").put("disabled", page <= 1)
        val next = JSONObject().put("type", 2).put("style", 2)
            .put("custom_id", "kirin_lb:$requesterId:${page + 1}").put("label", "Next").put("disabled", page >= totalPages)
        val row = JSONObject().put("type", 1).put("components", org.json.JSONArray().put(previous).put(next))
        return JSONObject().put("content", "🏆 $guildName · Server leaderboard · Page $page/$totalPages")
            .put("components", org.json.JSONArray().put(row))
            .put("attachments", org.json.JSONArray().put(JSONObject().put("id", 0).put("filename", fileName))).toString()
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

    private suspend fun setupRewardRoles(kord: Kord, guildId: String, actorId: String): String {
        val guild = runCatching { kord.getGuild(Snowflake(guildId)) }.getOrNull()
            ?: return "Tidak dapat membuka server untuk setup ganjaran."
        val actor = runCatching { guild.getMember(Snowflake(actorId)) }.getOrNull()
            ?: return "Tidak dapat mengesahkan permission ahli."
        val actorPermissions = actor.getPermissions()
        if (Permission.ManageGuild !in actorPermissions || Permission.ManageRoles !in actorPermissions) return "Perlukan Manage Server dan Manage Roles."
        val botMember = runCatching { guild.getMember(kord.selfId) }.getOrNull()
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
                if (matches.size > 1) return "Ditemui lebih daripada satu role bernama $name. Namakan semula role pendua dahulu."
                role = matches.singleOrNull()
            }
            if (role != null) {
                if (role.managed || role.permissions.values.isNotEmpty()) return "Role $name managed atau mempunyai permission. Ganjaran mesti role kosmetik tanpa permission."
            } else {
                role = guild.createRole {
                    this.name = name
                    permissions = Permissions { }
                    hoist = false
                    mentionable = false
                }
                roles += role
            }
            if (role.rawPosition >= botTop) return "Letakkan role bot lebih tinggi daripada $name, kemudian jalankan setup semula."
            configured += LevelRewardRole(level, role.id.toString(), role.name)
        }
        store.setRewardRoles(guildId, configured)
        return "✅ 20 role ganjaran level disediakan. Role kosmetik tanpa permission digunakan; ahli hanya memegang satu role ganjaran tertinggi."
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

    private suspend fun sendRankCard(kord: Kord, guildId: String, channelId: String, targetId: String, requesterId: String, messageId: String?): Boolean {
        val guild = kord.getGuild(Snowflake(guildId))
        val member = runCatching { guild.getMember(Snowflake(targetId)) }.getOrNull()
        val profile = fetchUserProfile(targetId)
        val username = profile?.optString("username")?.takeIf { it.isNotBlank() && it != "null" } ?: member?.effectiveName ?: "user"
        val displayName = member?.effectiveName
            ?: profile?.optString("global_name")?.takeIf { it.isNotBlank() && it != "null" }
            ?: username
        val stats = store.getStats(guildId, targetId)
        val details = levelDetails(stats.xp)
        val position = store.rankPosition(guildId, targetId)
        val reward = store.getRewardRoles(guildId).filter { it.level <= details.level }.maxByOrNull { it.level }
        val avatar = userAvatarUrl(targetId, profile)?.let { loadAvatar(it) }
        val image = RankCardRenderer.renderRank(
            guildName = guild.name, displayName = displayName, username = username, rank = position,
            stats = stats, level = details.level, current = details.current, needed = details.needed,
            percent = details.percent, avatarBytes = avatar, rewardName = reward?.roleName
        )
        val admin = isRankAdmin(guild, requesterId)
        val fileName = "kirin-rank-$targetId.png"
        val safeName = displayName.replace("@", "@\u200B").replace("\n", " ").take(100)
        val payload = rankCardPayload(safeName, requesterId, targetId, fileName, admin)
            .toRequestBody("application/json; charset=utf-8".toMediaType())
        return sendImageMessage(channelId, messageId, fileName, image, payload)
    }

    private fun rankCardPayload(displayName: String, requesterId: String, targetId: String, fileName: String, showSetup: Boolean): String {
        fun button(label: String, action: String, style: Int = 2, emoji: String? = null): JSONObject {
            val item = JSONObject().put("type", 2).put("style", style)
                .put("custom_id", "kirin_rank:$requesterId:$targetId:$action").put("label", label)
            if (emoji != null) item.put("emoji", JSONObject().put("name", emoji))
            return item
        }
        val buttons = org.json.JSONArray()
            .put(button("More Info", "more", emoji = "ℹ️"))
            .put(button("Rewards", "rewards", emoji = "🎖️"))
            .put(button("Leaderboard", "leaderboard", emoji = "🏆"))
            .put(button("Refresh", "refresh", emoji = "🔄"))
        if (showSetup) buttons.put(button("Setup Rewards", "setup", 3, "⚙️"))
        return JSONObject().put("content", "🏆 **Rank Card** · $displayName")
            .put("components", org.json.JSONArray().put(JSONObject().put("type", 1).put("components", buttons)))
            .put("attachments", org.json.JSONArray().put(JSONObject().put("id", 0).put("filename", fileName)))
            .toString()
    }

    private suspend fun sendImageMessage(channelId: String, messageId: String?, fileName: String, image: ByteArray, payload: okhttp3.RequestBody): Boolean =
        withContext(Dispatchers.IO) {
            val body = MultipartBody.Builder().setType(MultipartBody.FORM)
                .addFormDataPart("payload_json", null, payload)
                .addFormDataPart("files[0]", fileName, image.toRequestBody("image/png".toMediaType())).build()
            val route = DISCORD_API + "/channels/" + channelId + "/messages" + (messageId?.let { "/$it" } ?: "")
            val request = Request.Builder().url(route).header("Authorization", "Bot " + discordToken)
                .apply { if (messageId == null) post(body) else patch(body) }.build()
            http.newCall(request).execute().use { it.isSuccessful }
        }

    private suspend fun fetchUserProfile(userId: String): JSONObject? = withContext(Dispatchers.IO) {
        runCatching {
            val request = Request.Builder().url("$DISCORD_API/users/$userId").header("Authorization", "Bot $discordToken").get().build()
            http.newCall(request).execute().use { response ->
                if (!response.isSuccessful) null else response.body?.string()?.let(::JSONObject)
            }
        }.getOrNull()
    }

    private fun userAvatarUrl(userId: String, profile: JSONObject?): String? {
        if (profile == null) return null
        val hash = profile.optString("avatar").takeIf { it.isNotBlank() && it != "null" }
        if (hash != null) {
            val extension = if (hash.startsWith("a_")) "gif" else "png"
            return "https://cdn.discordapp.com/avatars/$userId/$hash.$extension?size=256"
        }
        val index = runCatching { BigInteger(userId).shiftRight(22).mod(BigInteger.valueOf(6L)).toInt() }.getOrDefault(0)
        return "https://cdn.discordapp.com/embed/avatars/$index.png"
    }

    private suspend fun loadGuildIcon(guildId: String): ByteArray? = withContext(Dispatchers.IO) {
        runCatching {
            val request = Request.Builder().url("$DISCORD_API/guilds/$guildId").header("Authorization", "Bot $discordToken").get().build()
            val hash = http.newCall(request).execute().use { response ->
                if (!response.isSuccessful) null else response.body?.string()?.let { JSONObject(it).optString("icon") }
            }?.takeIf { it.isNotBlank() && it != "null" } ?: return@withContext null
            val extension = if (hash.startsWith("a_")) "gif" else "png"
            loadAvatar("https://cdn.discordapp.com/icons/$guildId/$hash.$extension?size=256")
        }.getOrNull()
    }

    private suspend fun isRankAdmin(guild: dev.kord.core.entity.Guild, userId: String): Boolean {
        val member = runCatching { guild.getMember(Snowflake(userId)) }.getOrNull() ?: return false
        val permissions = member.getPermissions()
        return Permission.ManageGuild in permissions && Permission.ManageRoles in permissions
    }

    private fun formatXp(value: Long): String =
        java.text.NumberFormat.getIntegerInstance(java.util.Locale.US).format(value.coerceAtLeast(0L))

    private fun nextLevelXp(level: Int): Long = (level + 1L) * (level + 1L) * XP_PER_LEVEL


    private suspend fun loadAvatar(url: String): ByteArray? = withContext(Dispatchers.IO) {
        runCatching {
            val request = Request.Builder().url(url).header("User-Agent", "KirinBots-Android/0.8").get().build()
            http.newCall(request).execute().use { response ->
                if (!response.isSuccessful) null else response.body?.bytes()?.takeIf { it.size <= MAX_AVATAR_BYTES }
            }
        }.getOrNull()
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
        val LEADERBOARD_BUTTON = Regex("^kirin_lb:(?:(\\d{17,20}):)?([0-9]{1,8})$")
        val RANK_BUTTON = Regex("^kirin_rank:(\\d{17,20}):(\\d{17,20}):(more|rewards|leaderboard|refresh|setup)$")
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
