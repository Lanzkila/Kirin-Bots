package com.lanzkila.kirinbots.runtime

import dev.kord.common.entity.Permission
import dev.kord.common.entity.Snowflake
import dev.kord.core.Kord
import dev.kord.core.behavior.interaction.respondEphemeral
import dev.kord.core.event.interaction.GuildButtonInteractionCreateEvent
import dev.kord.core.event.interaction.GuildChatInputCommandInteractionCreateEvent
import dev.kord.core.event.message.MessageCreateEvent
import dev.kord.rest.builder.interaction.ChatInputCreateBuilder
import dev.kord.rest.builder.interaction.integer
import dev.kord.rest.builder.interaction.role
import dev.kord.rest.builder.interaction.string
import dev.kord.rest.builder.interaction.user
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.flow.toList
import kotlin.time.Duration.Companion.seconds

/** Android-local AutoMod and temporary-role port from Kirin-Bots. */
class CommunityCommandPort(context: android.content.Context) {
    private val store = CommunityDataStore(context.applicationContext)
    private val flowPort = CommunityFlowPort(context.applicationContext)
    private val dataStore = BotDataStore(context.applicationContext)
    private val serverAutomation = ServerAutomationPort(context.applicationContext)
    private val recentMessages = mutableMapOf<String, ArrayDeque<Long>>()
    private val duplicateMessages = mutableMapOf<String, DuplicateState>()

    private data class DuplicateState(val normalized: String, val count: Int, val lastAt: Long)

    suspend fun register(kord: Kord, guildId: Snowflake, existingNames: MutableSet<String>) {
        suspend fun add(name: String, description: String, builder: ChatInputCreateBuilder.() -> Unit = {}) {
            if (name !in existingNames) {
                kord.createGuildChatInputCommand(guildId, name, description, builder)
                existingNames += name
            }
        }

        add("automod", "Tetapkan penapis AutoMod Kirin") {
            string("filter", "spam, duplicates, mentions, invites, caps atau status") {
                required = false
                maxLength = 20
            }
            string("state", "on atau off untuk filter; kosong untuk status") {
                required = false
                maxLength = 3
            }
        }
        add("temprole", "Beri role sementara kepada ahli") {
            user("user", "Ahli sasaran") { required = true }
            role("role", "Role sementara") { required = true }
            integer("minutes", "Tempoh 1 hingga 525600 minit") {
                required = true
                minValue = 1L
                maxValue = 525600L
            }
        }
        flowPort.register(kord, guildId, existingNames)
    }

    suspend fun handle(event: GuildChatInputCommandInteractionCreateEvent): Boolean {
        if (flowPort.handle(event)) return true
        val interaction = event.interaction
        val command = interaction.command
        val guild = interaction.getGuild()
        val guildId = guild.id.toString()

        when (command.legacyFamilyRootName()) {
            "automod" -> {
                if (!requirePermission(event, Permission.ManageGuild, "Manage Server")) return true
                val filter = command.strings["filter"]?.lowercase()?.trim()
                val state = command.strings["state"]?.lowercase()?.trim()
                val valid = setOf("spam", "duplicates", "mentions", "invites", "caps")
                if (filter == null || filter == "status") {
                    interaction.respondEphemeral { content = statusText(store.getAutoMod(guildId)) }
                    return true
                }
                if (filter !in valid || state !in setOf("on", "off")) {
                    interaction.respondEphemeral {
                        content = "Gunakan filter: spam, duplicates, mentions, invites, caps; state: on/off. Untuk status, pilih filter=status."
                    }
                    return true
                }
                val settings = store.updateAutoMod(guildId, filter, state == "on")
                serverAutomation.audit(guild, "Tetapan AutoMod diubah", "Filter: " + filter + " " + state!!.uppercase() + "\nModerator: " + interaction.user.id)
                interaction.respondEphemeral {
                    content = "✅ AutoMod **$filter ${state!!.uppercase()}**.\n\n${statusText(settings)}\n\nAktifkan Message Content Intent di Discord Developer Portal."
                }
                return true
            }

            "temprole" -> {
                if (!requirePermission(event, Permission.ManageRoles, "Manage Roles")) return true
                val targetUser = command.users["user"]
                val selectedRole = command.roles["role"]
                val minutes = command.integers["minutes"]?.toInt() ?: 0
                if (targetUser == null || selectedRole == null || minutes !in 1..525600) {
                    interaction.respondEphemeral { content = "Pengguna/role tidak sah. Tempoh mesti 1 hingga 525600 minit." }
                    return true
                }

                val roles = guild.roles.toList()
                val role = roles.firstOrNull { it.id == selectedRole.id }
                if (role == null || role.managed || role.id == guild.id) {
                    interaction.respondEphemeral { content = "Role tidak dijumpai atau dikawal oleh integration." }
                    return true
                }
                val botMember = runCatching { guild.getMember(event.kord.selfId) }.getOrNull()
                if (botMember == null) {
                    interaction.respondEphemeral { content = "Bot tidak dapat mengesahkan role sendiri." }
                    return true
                }
                val positions = roles.associate { it.id to it.rawPosition }
                fun highest(roleIds: Set<Snowflake>): Int =
                    (roleIds + guild.id).maxOfOrNull { positions[it] ?: 0 } ?: 0

                val rolePosition = positions[role.id] ?: 0
                if (rolePosition >= highest(botMember.roleIds)) {
                    interaction.respondEphemeral { content = "Role bot mesti berada lebih tinggi daripada role sasaran." }
                    return true
                }
                if (interaction.user.id != guild.ownerId && rolePosition >= highest(interaction.user.roleIds)) {
                    interaction.respondEphemeral { content = "Role itu sama tinggi atau lebih tinggi daripada role kau." }
                    return true
                }

                if (targetUser.id == guild.ownerId) {
                    interaction.respondEphemeral { content = "Role sementara tidak boleh diberikan melalui bot kepada pemilik server." }
                    return true
                }
                val member = runCatching { guild.getMember(targetUser.id) }.getOrNull()
                if (member == null) {
                    interaction.respondEphemeral { content = "Ahli sasaran tidak ditemui dalam server ini." }
                    return true
                }
                if (highest(member.roleIds) >= highest(botMember.roleIds)) {
                    interaction.respondEphemeral {
                        content = "Role tertinggi ahli sasaran mesti berada di bawah role tertinggi bot."
                    }
                    return true
                }
                val expiry = System.currentTimeMillis() + minutes * 60_000L
                member.addRole(role.id, "Temporary role by ${interaction.user.id}")
                store.addTemporaryRole(
                    TemporaryRoleGrant(guildId, targetUser.id.toString(), role.id.toString(), expiry)
                )
                val case = dataStore.recordCase(
                    guildId = guildId,
                    type = "TEMP_ROLE",
                    targetId = targetUser.id.toString(),
                    moderatorId = interaction.user.id.toString(),
                    reason = "Role ${role.name} diberikan selama $minutes minit",
                    minutes = minutes
                )
                interaction.respondEphemeral {
                    content = "✅ Role **${role.name}** diberikan kepada **${targetUser.username}** selama $minutes minit. Case #${case.id}."
                }
                serverAutomation.audit(guild, "Temporary role diberikan", "Ahli: " + targetUser.username + " (" + targetUser.id + ")\nRole: " + role.name + " (" + role.id + ")\nModerator: " + interaction.user.id + "\nTempoh: " + minutes + " minit")
                return true
            }
        }
        return false
    }

    suspend fun handleButton(event: GuildButtonInteractionCreateEvent): Boolean = flowPort.handleButton(event)

    suspend fun restore(kord: Kord) = flowPort.restore(kord)

    suspend fun onMessage(event: MessageCreateEvent): Boolean {
        val guildId = event.guildId?.toString() ?: return false
        val message = event.message
        val author = message.author ?: return false
        if (author.isBot || message.content.isBlank()) return false

        val permissions = event.member?.let { member ->
            runCatching { member.getPermissions() }.getOrNull()
        }
        if (permissions != null &&
            (Permission.ManageMessages in permissions || Permission.Administrator in permissions)
        ) return false

        val config = store.getAutoMod(guildId)
        if (!config.enabled()) return false

        val now = System.currentTimeMillis()
        val key = "$guildId:${author.id}"
        val times = recentMessages.getOrPut(key) { ArrayDeque() }
        while (times.isNotEmpty() && now - times.first() >= 6000L) times.removeFirst()
        times.addLast(now)

        val normalized = message.content.lowercase().replace(Regex("\\s+"), " ").trim()
        val duplicate = duplicateMessages[key]
        val duplicateCount = if (
            normalized.length >= 4 && duplicate?.normalized == normalized && now - duplicate.lastAt < 30_000L
        ) (duplicate.count + 1) else 1
        duplicateMessages[key] = DuplicateState(normalized, duplicateCount, now)
        if (recentMessages.size > 2048) {
            recentMessages.entries.removeAll { entry ->
                entry.value.isEmpty() || now - entry.value.last() > 60_000L
            }
            duplicateMessages.entries.removeAll { entry -> now - entry.value.lastAt > 60_000L }
        }

        val mentionCount = message.mentionedUserIds.size + message.mentionedRoleIds.size
        val letters = message.content.filter(Char::isLetter)
        val upperRatio = if (letters.isEmpty()) 0.0 else letters.count(Char::isUpperCase).toDouble() / letters.length
        val reason = when {
            config.spam && times.size >= 7 -> "spam terlalu cepat"
            config.duplicates && duplicateCount >= 3 -> "mesej duplicate berulang"
            config.mentions && mentionCount >= 6 -> "terlalu banyak mention"
            config.invites && INVITE_REGEX.containsMatchIn(message.content) -> "Discord invite tidak dibenarkan"
            config.caps && letters.length >= 15 && upperRatio >= 0.8 -> "terlalu banyak huruf besar"
            else -> null
        } ?: return false

        runCatching { message.delete() }.onFailure { return false }
        runCatching {
            val notice = message.channel.createMessage("🛡️ <@${author.id}>, mesej dibuang: **$reason**.")
            event.kord.launch {
                delay(5.seconds)
                runCatching { notice.delete() }
            }
        }
        runCatching {
            dataStore.recordCase(
                guildId = guildId,
                type = "AUTOMOD",
                targetId = author.id.toString(),
                moderatorId = event.kord.selfId.toString(),
                reason = reason
            )
        }
        return true
    }

    suspend fun poll(kord: Kord) {
        val due = store.dueTemporaryRoles()
        if (due.isNotEmpty()) {
            val guilds = kord.guilds.toList().associateBy { it.id.toString() }
            due.forEach { grant ->
                val guild = guilds[grant.guildId]
                if (guild == null) {
                    store.removeTemporaryRole(grant)
                } else {
                    val member = runCatching { guild.getMember(Snowflake(grant.userId)) }.getOrNull()
                    if (member == null) {
                        store.removeTemporaryRole(grant)
                    } else {
                        // Keep the expiry record when Discord rejects the API request so a later poll can retry.
                        runCatching {
                            member.removeRole(Snowflake(grant.roleId), "Temporary role expired")
                        }.onSuccess {
                            store.removeTemporaryRole(grant)
                        }
                    }
                }
            }
        }
        flowPort.poll(kord)
    }

    private suspend fun requirePermission(
        event: GuildChatInputCommandInteractionCreateEvent,
        permission: Permission,
        label: String
    ): Boolean {
        if (permission in event.interaction.permissions) return true
        event.interaction.respondEphemeral { content = "❌ Command ini memerlukan permission **$label**." }
        return false
    }

    private fun statusText(settings: AutoModSettings): String = buildString {
        appendLine("**AutoMod Kirin**")
        appendLine("Spam: ${enabled(settings.spam)}")
        appendLine("Duplicates: ${enabled(settings.duplicates)}")
        appendLine("Mention spam: ${enabled(settings.mentions)}")
        appendLine("Discord invites: ${enabled(settings.invites)}")
        append("Excessive caps: ${enabled(settings.caps)}")
    }

    private fun enabled(value: Boolean) = if (value) "ON" else "OFF"

    private companion object {
        val INVITE_REGEX = Regex("(?:discord\\.gg|discord(?:app)?\\.com/invite)/[A-Za-z0-9-]+", RegexOption.IGNORE_CASE)
    }
}
