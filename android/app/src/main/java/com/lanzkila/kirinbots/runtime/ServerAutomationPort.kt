package com.lanzkila.kirinbots.runtime

import dev.kord.common.entity.ButtonStyle
import dev.kord.common.entity.Permission
import dev.kord.common.entity.Permissions
import dev.kord.common.entity.Snowflake
import dev.kord.core.Kord
import dev.kord.core.behavior.channel.createMessage
import dev.kord.core.behavior.interaction.respondEphemeral
import dev.kord.core.entity.Guild
import dev.kord.core.entity.channel.GuildMessageChannel
import dev.kord.core.entity.interaction.SubCommand
import dev.kord.core.event.guild.MemberJoinEvent
import dev.kord.core.event.guild.MemberLeaveEvent
import dev.kord.core.event.interaction.GuildButtonInteractionCreateEvent
import dev.kord.core.event.interaction.GuildChatInputCommandInteractionCreateEvent
import dev.kord.rest.builder.component.actionRow
import dev.kord.rest.builder.interaction.role
import dev.kord.rest.builder.interaction.string
import dev.kord.rest.builder.interaction.subCommand
import dev.kord.rest.builder.message.allowedMentions
import kotlinx.coroutines.flow.toList
import java.util.concurrent.ConcurrentHashMap

/** Welcome/leave, auto-role, self-role panels and server logging ported from Kirin-Bots. */
class ServerAutomationPort(context: android.content.Context) {
    private val store = BotDataStore(context.applicationContext)
    private val recentErrors = ConcurrentHashMap<String, Long>()

    suspend fun register(kord: Kord, guildId: Snowflake, existingNames: MutableSet<String>) {
        if ("rolemenu" in existingNames) return
        kord.createGuildChatInputCommand(guildId, "rolemenu", "Buat button role menu") {
            defaultMemberPermissions = Permissions(Permission.ManageRoles)
            subCommand("create", "Buat role menu di channel semasa") {
                string("title", "Tajuk menu") { required = true; maxLength = 100 }
                role("role1", "Role 1") { required = true }
                role("role2", "Role 2") { required = false }
                role("role3", "Role 3") { required = false }
                role("role4", "Role 4") { required = false }
                role("role5", "Role 5") { required = false }
            }
        }
        existingNames += "rolemenu"
    }

    suspend fun handleCommand(event: GuildChatInputCommandInteractionCreateEvent): Boolean {
        val interaction = event.interaction
        if (interaction.command.rootName != "rolemenu") return false
        if (Permission.ManageRoles !in interaction.permissions) {
            interaction.respondEphemeral { content = "❌ Command ini memerlukan permission **Manage Roles**." }
            return true
        }
        val command = interaction.command as? SubCommand
        if (command?.name != "create") {
            interaction.respondEphemeral { content = "Gunakan /rolemenu create untuk membina panel self-role." }
            return true
        }
        val title = command.strings["title"]?.trim().orEmpty().take(100)
        if (title.isBlank()) {
            interaction.respondEphemeral { content = "Tajuk role menu tidak boleh kosong." }
            return true
        }
        val selectedIds = listOf("role1", "role2", "role3", "role4", "role5")
            .mapNotNull { command.roles[it]?.id }
            .distinct()
        if (selectedIds.isEmpty() || selectedIds.size > 5) {
            interaction.respondEphemeral { content = "Pilih sekurang-kurangnya satu role." }
            return true
        }
        val guild = interaction.getGuild()
        val roles = guild.roles.toList()
        val selectedRoles = selectedIds.mapNotNull { id -> roles.firstOrNull { it.id == id } }
        if (selectedRoles.size != selectedIds.size) {
            interaction.respondEphemeral { content = "Satu atau lebih role yang dipilih tidak lagi wujud." }
            return true
        }
        if (selectedRoles.any { it.managed || it.id == guild.id }) {
            interaction.respondEphemeral {
                content = "Role @everyone atau role milik integration tidak boleh dimasukkan ke self-role menu."
            }
            return true
        }
        val botMember = runCatching { guild.getMember(event.kord.selfId) }.getOrNull()
        if (botMember == null) {
            interaction.respondEphemeral { content = "KirinBots tidak dapat mengesahkan role bot dalam server ini." }
            return true
        }
        val botPermissions = runCatching { botMember.getPermissions() }.getOrNull()
        if (botPermissions == null || Permission.ManageRoles !in botPermissions) {
            interaction.respondEphemeral { content = "Bot memerlukan permission **Manage Roles**." }
            return true
        }
        val positions = roles.associate { it.id to it.rawPosition }
        val botHighest = (botMember.roleIds + guild.id).maxOfOrNull { positions[it] ?: 0 } ?: 0
        if (selectedRoles.any { (positions[it.id] ?: 0) >= botHighest }) {
            interaction.respondEphemeral { content = "Semua role dalam menu mesti berada di bawah role tertinggi bot." }
            return true
        }
        val channel = runCatching {
            guild.getChannel(interaction.channelId) as? GuildMessageChannel
        }.getOrNull()
        if (channel == null) {
            interaction.respondEphemeral { content = "Role menu hanya boleh dibuat dalam text channel." }
            return true
        }
        val message = channel.createMessage {
            content = "## " + title.replace("@", "@\u200B") +
                "\nTekan button untuk tambah atau buang role sendiri.\n\n" +
                selectedRoles.joinToString("\n") { "• **" + it.name.replace("@", "@\u200B") + "**" }
            allowedMentions { }
            actionRow {
                selectedRoles.forEach { role ->
                    interactionButton(ButtonStyle.Secondary, "role_menu:" + role.id.toString()) {
                        label = role.name.replace(Regex("\\s+"), " ").take(80).ifBlank { "Role" }
                    }
                }
            }
        }
        store.setRoleMenu(guild.id.toString(), message.id.toString(), selectedRoles.map { it.id.toString() })
        interaction.respondEphemeral {
            content = "✅ Role menu dibuat di <#" + channel.id.toString() + "> dengan " +
                selectedRoles.size + " pilihan role."
        }
        return true
    }

    suspend fun handleButton(event: GuildButtonInteractionCreateEvent): Boolean {
        val interaction = event.interaction
        val match = ROLE_BUTTON.matchEntire(interaction.componentId) ?: return false
        val roleId = match.groupValues[1]
        val guild = interaction.getGuild()
        val allowedRoles = store.getRoleMenu(guild.id.toString(), interaction.message.id.toString())
        if (allowedRoles == null || roleId !in allowedRoles) {
            interaction.respondEphemeral { content = "❌ Role menu ini sudah tidak aktif." }
            return true
        }
        val roles = guild.roles.toList()
        val role = roles.firstOrNull { it.id.toString() == roleId }
        if (role == null || role.managed || role.id == guild.id) {
            interaction.respondEphemeral { content = "❌ Role ini sudah tiada atau tidak boleh diurus." }
            return true
        }
        val botMember = runCatching { guild.getMember(event.kord.selfId) }.getOrNull()
        if (botMember == null) {
            interaction.respondEphemeral { content = "❌ Bot tidak dapat mengesahkan role sendiri." }
            return true
        }
        val permissions = runCatching { botMember.getPermissions() }.getOrNull()
        if (permissions == null || Permission.ManageRoles !in permissions) {
            interaction.respondEphemeral { content = "❌ Bot memerlukan permission Manage Roles." }
            return true
        }
        val positions = roles.associate { it.id to it.rawPosition }
        val botHighest = (botMember.roleIds + guild.id).maxOfOrNull { positions[it] ?: 0 } ?: 0
        if ((positions[role.id] ?: 0) >= botHighest) {
            interaction.respondEphemeral { content = "❌ Role bot mesti berada lebih tinggi daripada role menu ini." }
            return true
        }
        val member = runCatching { guild.getMember(interaction.user.id) }.getOrNull()
        if (member == null) {
            interaction.respondEphemeral { content = "❌ Maklumat ahli tidak dapat diambil. Cuba lagi." }
            return true
        }
        if (role.id in member.roleIds) {
            member.removeRole(role.id, "Self role menu")
            interaction.respondEphemeral { content = "➖ Role **" + role.name + "** dibuang." }
        } else {
            member.addRole(role.id, "Self role menu")
            interaction.respondEphemeral { content = "✅ Role **" + role.name + "** ditambah." }
        }
        return true
    }

    suspend fun onMemberJoin(event: MemberJoinEvent) {
        val guild = event.getGuild()
        val settings = store.getSettings(guild.id.toString())
        settings.autoRoleId?.let { rawRoleId ->
            try {
                val roleId = Snowflake(rawRoleId)
                val roles = guild.roles.toList()
                val role = roles.firstOrNull { it.id == roleId }
                    ?: throw IllegalStateException("Auto-role yang disimpan tidak lagi wujud.")
                if (role.managed || role.id == guild.id) {
                    throw IllegalStateException("Auto-role tidak boleh diberi kerana ia role managed atau @everyone.")
                }
                val botMember = guild.getMember(event.kord.selfId)
                if (Permission.ManageRoles !in botMember.getPermissions()) {
                    throw IllegalStateException("Bot memerlukan permission Manage Roles untuk auto-role.")
                }
                val positions = roles.associate { it.id to it.rawPosition }
                val botHighest = (botMember.roleIds + guild.id).maxOfOrNull { positions[it] ?: 0 } ?: 0
                if ((positions[role.id] ?: 0) >= botHighest) {
                    throw IllegalStateException("Auto-role mesti berada di bawah role tertinggi bot.")
                }
                event.member.addRole(role.id, "Auto role on member join")
            } catch (error: Exception) {
                reportError(guild, "Auto role on member join", error)
            }
        }
        settings.welcomeChannelId?.let { rawChannelId ->
            try {
                val channel = guild.getChannel(Snowflake(rawChannelId)) as? GuildMessageChannel
                    ?: throw IllegalStateException("Welcome channel yang disimpan tidak lagi wujud.")
                val memberCount = guild.memberCount?.toString()
                val suffix = memberCount?.let { "\nAhli ke-" + it + "." } ?: ""
                channel.createMessage {
                    content = "🎉 Selamat datang **" + event.member.username.replace("@", "@\u200B") +
                        "** ke **" + guild.name.replace("@", "@\u200B") + "**!" + suffix
                    allowedMentions { }
                }
            } catch (error: Exception) {
                reportError(guild, "Welcome message", error)
            }
        }
    }

    suspend fun onMemberLeave(event: MemberLeaveEvent) {
        val guild = event.getGuild()
        val leaveChannelId = store.getSettings(guild.id.toString()).leaveChannelId ?: return
        try {
            val channel = guild.getChannel(Snowflake(leaveChannelId)) as? GuildMessageChannel
                ?: throw IllegalStateException("Leave channel yang disimpan tidak lagi wujud.")
            channel.createMessage {
                content = "👋 **" + event.user.username.replace("@", "@\u200B") +
                    "** telah meninggalkan **" + guild.name.replace("@", "@\u200B") + "**."
                allowedMentions { }
            }
        } catch (error: Exception) {
            reportError(guild, "Leave message", error)
        }
    }

    suspend fun audit(guild: Guild, title: String, details: String) {
        val channelId = store.getSettings(guild.id.toString()).logChannelId ?: return
        val channel = runCatching { guild.getChannel(Snowflake(channelId)) as? GuildMessageChannel }.getOrNull() ?: return
        val body = "📋 **" + title.replace("@", "@\u200B").take(100) + "**\n" +
            details.replace("@", "@\u200B").take(1450) +
            "\n<t:" + (System.currentTimeMillis() / 1000L) + ":R>"
        runCatching {
            channel.createMessage {
                content = body
                allowedMentions { }
            }
        }
    }

    suspend fun reportError(kord: Kord, guildId: String?, source: String, error: Throwable) {
        if (guildId.isNullOrBlank()) return
        val guild = runCatching {
            kord.guilds.toList().firstOrNull { it.id.toString() == guildId }
        }.getOrNull() ?: return
        reportError(guild, source, error)
    }

    private suspend fun reportError(guild: Guild, source: String, error: Throwable) {
        val channelId = store.getSettings(guild.id.toString()).errorLogChannelId ?: return
        val message = sanitize(error.message ?: error::class.simpleName ?: "Unknown error").take(1200)
        val signature = guild.id.toString() + ":" + source + ":" + message
        val now = System.currentTimeMillis()
        val previous = recentErrors.put(signature, now) ?: 0L
        if (now - previous < ERROR_THROTTLE_MS) return
        if (recentErrors.size > 500) {
            val cutoff = now - ERROR_THROTTLE_MS
            recentErrors.entries.removeAll { it.value < cutoff }
        }
        val channel = runCatching { guild.getChannel(Snowflake(channelId)) as? GuildMessageChannel }.getOrNull() ?: return
        runCatching {
            channel.createMessage {
                content = "⚠️ **KirinBots Error**\n" +
                    "Source: " + source.replace("@", "@\u200B").take(100) +
                    "\nError: " + message +
                    "\n<t:" + (now / 1000L) + ":R>"
                allowedMentions { }
            }
        }
    }

    private fun sanitize(value: String): String = value
        .replace(DISCORD_TOKEN_REGEX, "[REDACTED DISCORD TOKEN]")
        .replace(SECRET_VALUE_REGEX, "$1=[REDACTED]")

    private companion object {
        val ROLE_BUTTON = Regex("^role_menu:([0-9]{17,20})$")
        val DISCORD_TOKEN_REGEX = Regex("(?:Bot\\s+)?[A-Za-z0-9_-]{24}\\.[A-Za-z0-9_-]{6}\\.[A-Za-z0-9_-]{20,}")
        val SECRET_VALUE_REGEX = Regex("(?i)(authorization|token)\\s*[:=]\\s*[^\\s,;]+")
        const val ERROR_THROTTLE_MS = 10 * 60_000L
    }
}
