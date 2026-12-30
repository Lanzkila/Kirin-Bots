package com.lanzkila.kirinbots.runtime

import dev.kord.common.DiscordBitSet
import dev.kord.common.entity.ChannelType
import dev.kord.common.entity.Permissions
import dev.kord.common.entity.Permission
import dev.kord.common.entity.Snowflake
import dev.kord.core.Kord
import dev.kord.core.behavior.ban
import dev.kord.core.behavior.edit
import dev.kord.core.behavior.channel.edit as editTextChannel
import dev.kord.core.behavior.channel.editRolePermission
import dev.kord.core.event.interaction.GuildButtonInteractionCreateEvent
import dev.kord.core.event.guild.MemberJoinEvent
import dev.kord.core.event.guild.MemberLeaveEvent
import dev.kord.core.entity.channel.GuildMessageChannel
import dev.kord.core.entity.channel.TextChannel
import dev.kord.core.entity.interaction.SubCommand
import dev.kord.core.behavior.interaction.respondEphemeral
import dev.kord.core.event.interaction.GuildChatInputCommandInteractionCreateEvent
import dev.kord.rest.builder.interaction.ChatInputCreateBuilder
import dev.kord.rest.builder.interaction.channel
import dev.kord.rest.builder.interaction.integer
import dev.kord.rest.builder.interaction.role
import dev.kord.rest.builder.interaction.string
import dev.kord.rest.builder.interaction.subCommand
import dev.kord.rest.builder.interaction.user
import kotlin.time.Clock
import kotlin.time.Duration.Companion.minutes
import kotlin.time.Duration.Companion.seconds
import kotlinx.coroutines.flow.toList

/**
 * Server-side command port for the Android build, following the laptop command
 * definitions and moderation router.
 */
class ServerCommandPort(context: android.content.Context) {
    private val store = BotDataStore(context.applicationContext)
    private val automation = ServerAutomationPort(context.applicationContext)

    suspend fun register(kord: Kord, guildId: Snowflake, existingNames: MutableSet<String>) {
        automation.register(kord, guildId, existingNames)
        suspend fun add(
            name: String,
            description: String,
            builder: ChatInputCreateBuilder.() -> Unit = {}
        ) {
            if (name !in existingNames) {
                kord.createGuildChatInputCommand(guildId, name, description, builder)
                existingNames += name
            }
        }

        add("setup", "Tetapan channel dan role server") {
            channel("welcome_channel", "Channel welcome ahli baru") {
                required = false
                channelTypes = listOf(ChannelType.GuildText)
            }
            channel("leave_channel", "Channel notifikasi ahli keluar") {
                required = false
                channelTypes = listOf(ChannelType.GuildText)
            }
            channel("log_channel", "Channel log moderation") {
                required = false
                channelTypes = listOf(ChannelType.GuildText)
            }
            channel("error_log_channel", "Channel khas error bot") {
                required = false
                channelTypes = listOf(ChannelType.GuildText)
            }
            role("auto_role", "Role automatik untuk ahli baru") { required = false }
        }

        add("warn", "Beri amaran kepada ahli") {
            user("user", "Pengguna sasaran") { required = true }
            string("reason", "Sebab amaran") { required = false; maxLength = 500 }
        }
        add("warnings", "Lihat rekod amaran ahli") {
            user("user", "Pengguna sasaran") { required = true }
        }
        add("clearwarnings", "Padam semua amaran ahli") {
            user("user", "Pengguna sasaran") { required = true }
        }
        add("timeout", "Sekat ahli daripada berinteraksi sementara") {
            user("user", "Pengguna sasaran") { required = true }
            integer("minutes", "Tempoh 1 hingga 40320 minit") {
                required = true
                minValue = 1L
                maxValue = 40320L
            }
            string("reason", "Sebab timeout") { required = false; maxLength = 500 }
        }
        add("kick", "Keluarkan ahli daripada server") {
            user("user", "Pengguna sasaran") { required = true }
            string("reason", "Sebab kick") { required = false; maxLength = 500 }
        }
        add("ban", "Sekat ahli daripada masuk server") {
            user("user", "Pengguna sasaran") { required = true }
            string("reason", "Sebab ban") { required = false; maxLength = 500 }
        }
        add("unban", "Buka sekatan melalui Discord User ID") {
            string("user_id", "Discord User ID") { required = true; minLength = 17; maxLength = 20 }
            string("reason", "Sebab unban") { required = false; maxLength = 500 }
        }
        add("case", "Lihat satu rekod moderation") {
            integer("id", "Nombor case") { required = true; minValue = 1L }
        }
        add("cases", "Lihat rekod moderation seorang ahli") {
            user("user", "Pengguna sasaran") { required = true }
        }
        add("caseadmin", "Urus rekod moderation server") {
            defaultMemberPermissions = Permissions(Permission.ManageGuild)
            subCommand("delete", "Padam satu rekod moderation") {
                integer("id", "Nombor case") { required = true; minValue = 1L }
            }
        }
        add("purge", "Padam mesej terkini dalam channel") {
            integer("amount", "Bilangan mesej, 2 hingga 100") {
                required = true
                minValue = 2L
                maxValue = 100L
            }
            channel("channel", "Channel sasaran; kosong untuk channel semasa") {
                required = false
                channelTypes = listOf(ChannelType.GuildText)
            }
        }
        add("lock", "Kunci channel daripada mesej ahli") {
            channel("channel", "Channel sasaran; kosong untuk channel semasa") {
                required = false
                channelTypes = listOf(ChannelType.GuildText)
            }
        }
        add("unlock", "Buka semula channel yang dikunci bot") {
            channel("channel", "Channel sasaran; kosong untuk channel semasa") {
                required = false
                channelTypes = listOf(ChannelType.GuildText)
            }
        }
        add("slowmode", "Tetapkan slowmode channel") {
            integer("seconds", "Tempoh 0 hingga 21600 saat; 0 untuk matikan") {
                required = true
                minValue = 0L
                maxValue = 21600L
            }
            channel("channel", "Channel sasaran; kosong untuk channel semasa") {
                required = false
                channelTypes = listOf(ChannelType.GuildText)
            }
        }
    }

    suspend fun handle(event: GuildChatInputCommandInteractionCreateEvent): Boolean {
        if (automation.handleCommand(event)) return true
        val interaction = event.interaction
        val command = interaction.command
        val guild = interaction.getGuild()
        val guildId = guild.id.toString()

        when (command.legacyFamilyRootName()) {
            "setup" -> {
                if (!requirePermission(event, Permission.ManageGuild, "Manage Server")) return true
                val patch = buildMap {
                    command.channels["welcome_channel"]?.let { put("welcomeChannelId", it.id.toString()) }
                    command.channels["leave_channel"]?.let { put("leaveChannelId", it.id.toString()) }
                    command.channels["log_channel"]?.let { put("logChannelId", it.id.toString()) }
                    command.channels["error_log_channel"]?.let { put("errorLogChannelId", it.id.toString()) }
                    command.roles["auto_role"]?.let { put("autoRoleId", it.id.toString()) }
                }

                val settings = if (patch.isEmpty()) store.getSettings(guildId) else store.updateSettings(guildId, patch)
                interaction.respondEphemeral {
                    content = buildString {
                        if (patch.isEmpty()) appendLine("**Tetapan server semasa**")
                        else appendLine("✅ **Tetapan server disimpan**")
                        appendLine("Welcome: " + (settings.welcomeChannelId?.let { "<#$it>" } ?: "Belum ditetapkan"))
                        appendLine("Leave: " + (settings.leaveChannelId?.let { "<#$it>" } ?: "Belum ditetapkan"))
                        appendLine("Moderation log: " + (settings.logChannelId?.let { "<#$it>" } ?: "Belum ditetapkan"))
                        appendLine("Error log: " + (settings.errorLogChannelId?.let { "<#$it>" } ?: "Belum ditetapkan"))
                        append("Auto role: " + (settings.autoRoleId?.let { "<@&$it>" } ?: "Belum ditetapkan"))
                    }
                }
                return true
            }

            "warn", "warnings", "clearwarnings", "timeout", "cases" -> {
                if (!requirePermission(event, Permission.ModerateMembers, "Moderate Members")) return true
            }

            "kick" -> {
                if (!requirePermission(event, Permission.KickMembers, "Kick Members")) return true
            }

            "ban" -> {
                if (!requirePermission(event, Permission.BanMembers, "Ban Members")) return true
            }

            "purge" -> {
                if (!requirePermission(event, Permission.ManageMessages, "Manage Messages")) return true
            }

            "lock", "unlock", "slowmode" -> {
                if (!requirePermission(event, Permission.ManageChannels, "Manage Channels")) return true
            }

            "caseadmin" -> {
                if (!requirePermission(event, Permission.ManageGuild, "Manage Server")) return true
                val sub = command.legacyFamilySubCommandName()
                if (sub != "delete") {
                    interaction.respondEphemeral { content = "Gunakan /moderation caseadmin delete id:<case>." }
                    return true
                }
                val caseId = command.integers["id"]?.toInt() ?: 0
                val deleted = store.deleteCase(guildId, caseId)
                interaction.respondEphemeral {
                    content = if (deleted) "✅ Moderation case #$caseId dipadam." else "❌ Case #$caseId tidak dijumpai."
                }
                return true
            }

            "case" -> {
                if (!requirePermission(event, Permission.ModerateMembers, "Moderate Members")) return true
                val caseId = command.integers["id"]?.toInt() ?: 0
                val item = store.getCase(guildId, caseId)
                interaction.respondEphemeral {
                    content = item?.let(::formatCase) ?: "Rekod case #$caseId tidak dijumpai."
                }
                return true
            }

            "unban" -> {
                if (!requirePermission(event, Permission.BanMembers, "Ban Members")) return true
                val rawId = command.strings["user_id"].orEmpty()
                if (rawId.toLongOrNull() == null || rawId.length !in 17..20) {
                    interaction.respondEphemeral { content = "Discord User ID tidak sah." }
                    return true
                }
                val reason = command.strings["reason"]?.take(500) ?: "Tiada sebab diberikan"
                guild.unban(Snowflake(rawId), reason)
                val item = store.recordCase(guildId, "UNBAN", rawId, interaction.user.id.toString(), reason)
                interaction.respondEphemeral {
                    content = "✅ Ban dibuka untuk User ID $rawId. Case #${item.id} direkodkan."
                }
                automation.audit(guild, "Ban dibuka", "User ID: " + rawId + "\nModerator: " + interaction.user.id + "\nSebab: " + reason)
                return true
            }

            else -> return false
        }

        when (command.legacyFamilyRootName()) {
            "purge" -> return handlePurge(event, guild)
            "lock" -> return handleLock(event, guild)
            "unlock" -> return handleUnlock(event, guild)
            "slowmode" -> return handleSlowmode(event, guild)
        }

        val targetUser = command.users["user"]
        if (targetUser == null) {
            interaction.respondEphemeral { content = "Pengguna sasaran tidak dijumpai dalam pilihan command." }
            return true
        }

        val targetMember = runCatching { guild.getMember(targetUser.id) }.getOrNull()
        if (targetMember == null) {
            interaction.respondEphemeral { content = "Ahli itu tidak ditemui dalam server ini." }
            return true
        }

        if (command.legacyFamilyRootName() in setOf("warn", "timeout", "kick", "ban")) {
            val hierarchyError = moderationHierarchyError(event, guild, targetMember.id, targetMember.roleIds)
            if (hierarchyError != null) {
                interaction.respondEphemeral { content = hierarchyError }
                return true
            }
        }

        when (command.legacyFamilyRootName()) {
            "warn" -> {
                val reason = command.strings["reason"]?.take(500) ?: "Tiada sebab diberikan"
                val count = store.addWarning(
                    guildId,
                    targetUser.id.toString(),
                    ModerationWarning(reason, interaction.user.id.toString(), System.currentTimeMillis())
                )
                val item = store.recordCase(
                    guildId, "WARN", targetUser.id.toString(), interaction.user.id.toString(), reason
                )
                interaction.respondEphemeral {
                    content = "⚠️ **${targetUser.username}** diberi amaran. Jumlah: **$count**. Case #${item.id}."
                }
            }

            "warnings" -> {
                val warnings = store.getWarnings(guildId, targetUser.id.toString())
                val description = if (warnings.isEmpty()) {
                    "Tiada amaran direkodkan untuk **${targetUser.username}**."
                } else {
                    warnings.takeLast(12).mapIndexed { index, warning ->
                        "${index + 1}. **${warning.reason}** — ${warning.moderatorId} <t:${warning.atEpochMillis / 1000}:R>"
                    }.joinToString("\n").take(1800)
                }
                interaction.respondEphemeral {
                    content = "**Amaran ${targetUser.username}**\n$description"
                }
            }

            "clearwarnings" -> {
                val removed = store.clearWarnings(guildId, targetUser.id.toString())
                val item = store.recordCase(
                    guildId,
                    "CLEAR_WARNINGS",
                    targetUser.id.toString(),
                    interaction.user.id.toString(),
                    "Semua warnings dipadam ($removed)"
                )
                interaction.respondEphemeral {
                    content = "✅ $removed amaran untuk **${targetUser.username}** dipadam. Case #${item.id}."
                }
            }

            "timeout" -> {
                val minutes = command.integers["minutes"]?.toInt() ?: 0
                if (minutes !in 1..40320) {
                    interaction.respondEphemeral { content = "Tempoh timeout mesti antara 1 hingga 40320 minit." }
                    return true
                }
                val reason = command.strings["reason"]?.take(500) ?: "Tiada sebab diberikan"
                targetMember.edit {
                    communicationDisabledUntil = Clock.System.now() + minutes.minutes
                    this.reason = reason
                }
                val item = store.recordCase(
                    guildId, "TIMEOUT", targetUser.id.toString(), interaction.user.id.toString(), reason, minutes
                )
                interaction.respondEphemeral {
                    content = "⏳ **${targetUser.username}** diberi timeout selama $minutes minit. Case #${item.id}."
                }
            }

            "kick" -> {
                val reason = command.strings["reason"]?.take(500) ?: "Tiada sebab diberikan"
                targetMember.kick(reason)
                val item = store.recordCase(
                    guildId, "KICK", targetUser.id.toString(), interaction.user.id.toString(), reason
                )
                interaction.respondEphemeral {
                    content = "✅ **${targetUser.username}** telah dikeluarkan. Case #${item.id}."
                }
            }

            "ban" -> {
                val reason = command.strings["reason"]?.take(500) ?: "Tiada sebab diberikan"
                guild.ban(targetUser.id) { this.reason = reason }
                val item = store.recordCase(
                    guildId, "BAN", targetUser.id.toString(), interaction.user.id.toString(), reason
                )
                interaction.respondEphemeral {
                    content = "🔨 **${targetUser.username}** telah diban. Case #${item.id}."
                }
            }

            "cases" -> {
                val cases = store.casesFor(guildId, targetUser.id.toString(), 10)
                val description = if (cases.isEmpty()) {
                    "Tiada rekod moderation untuk **${targetUser.username}**."
                } else {
                    cases.joinToString("\n") { formatCase(it) }.take(1800)
                }
                interaction.respondEphemeral {
                    content = "**Moderation cases ${targetUser.username}**\n$description"
                }
            }
        }
        val auditTitle = when (command.legacyFamilyRootName()) {
            "warn" -> "Amaran ahli"
            "clearwarnings" -> "Amaran dibersihkan"
            "timeout" -> "Timeout ahli"
            "kick" -> "Ahli dikeluarkan"
            "ban" -> "Ahli diban"
            else -> null
        }
        if (auditTitle != null) {
            automation.audit(guild, auditTitle, "Ahli: " + targetUser.username + " (" + targetUser.id + ")\nModerator: " + interaction.user.id)
        }
        return true
    }


    suspend fun handleButton(event: GuildButtonInteractionCreateEvent): Boolean = automation.handleButton(event)

    suspend fun onMemberJoin(event: MemberJoinEvent) = automation.onMemberJoin(event)

    suspend fun onMemberLeave(event: MemberLeaveEvent) = automation.onMemberLeave(event)

    suspend fun reportError(kord: Kord, guildId: String?, source: String, error: Throwable) =
        automation.reportError(kord, guildId, source, error)

    private suspend fun handlePurge(
        event: GuildChatInputCommandInteractionCreateEvent,
        guild: dev.kord.core.entity.Guild
    ): Boolean {
        val command = event.interaction.command
        val amount = command.integers["amount"]?.toInt() ?: 0
        if (amount !in 2..100) {
            event.interaction.respondEphemeral { content = "Jumlah purge mesti antara 2 hingga 100 mesej." }
            return true
        }
        val channelId = command.channels["channel"]?.id ?: event.interaction.channelId
        val channel = runCatching { guild.getChannel(channelId) as? GuildMessageChannel }.getOrNull()
        if (channel == null) {
            event.interaction.respondEphemeral { content = "Pilih text channel yang sah untuk purge." }
            return true
        }
        val messages = channel.getMessagesBefore(Snowflake.max, limit = amount).toList()
        if (messages.isEmpty()) {
            event.interaction.respondEphemeral { content = "Tiada mesej untuk dipadam dalam channel ini." }
            return true
        }
        channel.bulkDelete(
            messages.map { it.id },
            deleteOlderMessages = true,
            reason = "Purge requested by " + event.interaction.user.id.toString()
        )
        event.interaction.respondEphemeral {
            content = "✅ " + messages.size + " mesej dipadam dari <#" + channelId.toString() + ">."
        }
        automation.audit(guild, "Mesej dipadam", "Moderator: " + event.interaction.user.id + "\nChannel: <#" + channelId + ">\nJumlah: " + messages.size)
        return true
    }

    private suspend fun handleLock(
        event: GuildChatInputCommandInteractionCreateEvent,
        guild: dev.kord.core.entity.Guild
    ): Boolean {
        val channelId = event.interaction.command.channels["channel"]?.id ?: event.interaction.channelId
        val channel = runCatching { guild.getChannel(channelId) as? TextChannel }.getOrNull()
        if (channel == null) {
            event.interaction.respondEphemeral { content = "Lock hanya disokong untuk text channel biasa." }
            return true
        }
        val guildId = guild.id.toString()
        val channelKey = channel.id.toString()
        if (store.getChannelLock(guildId, channelKey) != null) {
            event.interaction.respondEphemeral { content = "Channel ini sudah dikunci oleh KirinBots." }
            return true
        }

        val current = channel.getPermissionOverwritesForRole(guild.id)
        val saved = store.saveChannelLock(
            guildId = guildId,
            channelId = channelKey,
            hadOverwrite = current != null,
            allowedCode = current?.allowed?.code?.value ?: "0",
            deniedCode = current?.denied?.code?.value ?: "0"
        )
        if (!saved) {
            event.interaction.respondEphemeral { content = "Channel ini sudah mempunyai lock state yang disimpan." }
            return true
        }

        try {
            channel.editRolePermission(guild.id) {
                allowed = (current?.allowed ?: Permissions()) - Permission.SendMessages
                denied = (current?.denied ?: Permissions()) + Permission.SendMessages
                reason = "Channel locked by KirinBots moderator " + event.interaction.user.id.toString()
            }
        } catch (error: Exception) {
            store.clearChannelLock(guildId, channelKey)
            throw error
        }

        event.interaction.respondEphemeral {
            content = "🔒 Channel <#" + channelKey + "> dikunci. Permission asal disimpan untuk unlock."
        }
        automation.audit(guild, "Channel dikunci", "Moderator: " + event.interaction.user.id + "\nChannel: <#" + channelKey + ">")
        return true
    }

    private suspend fun handleUnlock(
        event: GuildChatInputCommandInteractionCreateEvent,
        guild: dev.kord.core.entity.Guild
    ): Boolean {
        val channelId = event.interaction.command.channels["channel"]?.id ?: event.interaction.channelId
        val channel = runCatching { guild.getChannel(channelId) as? TextChannel }.getOrNull()
        if (channel == null) {
            event.interaction.respondEphemeral { content = "Unlock hanya disokong untuk text channel biasa." }
            return true
        }
        val guildId = guild.id.toString()
        val channelKey = channel.id.toString()
        val saved = store.getChannelLock(guildId, channelKey)
        if (saved == null) {
            event.interaction.respondEphemeral { content = "Channel ini tidak dikunci oleh KirinBots." }
            return true
        }

        if (saved.hadOverwrite) {
            channel.editRolePermission(guild.id) {
                allowed = permissionsFromCode(saved.allowedCode)
                denied = permissionsFromCode(saved.deniedCode)
                reason = "Channel unlocked by KirinBots moderator " + event.interaction.user.id.toString()
            }
        } else {
            channel.getPermissionOverwritesForRole(guild.id)?.delete(
                "Channel unlocked by KirinBots moderator " + event.interaction.user.id.toString()
            )
        }

        store.clearChannelLock(guildId, channelKey)
        event.interaction.respondEphemeral {
            content = "🔓 Channel <#" + channelKey + "> dibuka semula dan permission asal dipulihkan."
        }
        automation.audit(guild, "Channel dibuka", "Moderator: " + event.interaction.user.id + "\nChannel: <#" + channelKey + ">")
        return true
    }

    private suspend fun handleSlowmode(
        event: GuildChatInputCommandInteractionCreateEvent,
        guild: dev.kord.core.entity.Guild
    ): Boolean {
        val command = event.interaction.command
        val secondsValue = command.integers["seconds"]?.toInt() ?: -1
        if (secondsValue !in 0..21600) {
            event.interaction.respondEphemeral { content = "Slowmode mesti antara 0 hingga 21600 saat." }
            return true
        }
        val channelId = command.channels["channel"]?.id ?: event.interaction.channelId
        val channel = runCatching { guild.getChannel(channelId) as? TextChannel }.getOrNull()
        if (channel == null) {
            event.interaction.respondEphemeral { content = "Slowmode hanya disokong untuk text channel biasa." }
            return true
        }

        channel.editTextChannel {
            rateLimitPerUser = if (secondsValue == 0) null else secondsValue.seconds
            reason = "Slowmode updated by KirinBots moderator " + event.interaction.user.id.toString()
        }
        val message = if (secondsValue == 0) {
            "✅ Slowmode dimatikan untuk <#" + channel.id.toString() + ">."
        } else {
            "✅ Slowmode ditetapkan kepada " + secondsValue + " saat untuk <#" + channel.id.toString() + ">."
        }
        event.interaction.respondEphemeral { content = message }
        automation.audit(guild, "Slowmode dikemas kini", "Moderator: " + event.interaction.user.id + "\nChannel: <#" + channel.id + ">\nTempoh: " + secondsValue + " saat")
        return true
    }

    private fun permissionsFromCode(value: String): Permissions {
        val bits = DiscordBitSet(value)
        return Permissions {
            for (shift in 0 until bits.size) {
                if (bits[shift]) +Permission.fromShift(shift)
            }
        }
    }

    private suspend fun requirePermission(
        event: GuildChatInputCommandInteractionCreateEvent,
        permission: Permission,
        label: String
    ): Boolean {
        if (permission in event.interaction.permissions) return true
        event.interaction.respondEphemeral {
            content = "❌ Command ini memerlukan permission **$label**."
        }
        return false
    }

    /**
     * Prevents the bot and moderators from acting on the server owner or a member
     * whose highest role is equal to or above their own. Discord remains the final
     * authority if roles or permissions change between this check and the request.
     */
    private suspend fun moderationHierarchyError(
        event: GuildChatInputCommandInteractionCreateEvent,
        guild: dev.kord.core.entity.Guild,
        targetId: Snowflake,
        targetRoleIds: Set<Snowflake>
    ): String? {
        if (targetId == guild.ownerId) return "Pemilik server tidak boleh menjadi sasaran tindakan moderation."
        if (targetId == event.kord.selfId) return "Bot tidak boleh menjadi sasaran moderation."
        if (targetId == event.interaction.user.id) return "Kau tidak boleh menggunakan tindakan ini pada akaun sendiri."

        val positions = guild.roles.toList().associate { it.id to it.rawPosition }
        // The everyone role is implicit in member role lists, so include it in every comparison.
        fun highest(roleIds: Set<Snowflake>): Int =
            (roleIds + guild.id).maxOfOrNull { positions[it] ?: 0 } ?: 0

        val targetPosition = highest(targetRoleIds)
        val moderator = event.interaction.user
        if (moderator.id != guild.ownerId && targetPosition >= highest(moderator.roleIds)) {
            return "Role pengguna sasaran sama tinggi atau lebih tinggi daripada role kau."
        }

        val botMember = runCatching { guild.getMember(event.kord.selfId) }.getOrNull()
            ?: return "Bot tidak dapat mengesahkan role sendiri dalam server ini."
        if (targetPosition >= highest(botMember.roleIds)) {
            return "Role bot mesti berada lebih tinggi daripada role pengguna sasaran."
        }
        return null
    }

    private fun formatCase(item: ModerationCase): String = buildString {
        append("**#${item.id} · ${item.type}** — <${item.targetId}>\n")
        append(item.reason.take(240))
        append(" · Moderator ID: ${item.moderatorId} · <t:${item.atEpochMillis / 1000}:R>")
        item.minutes?.let { append(" · $it min") }
    }
}
