package com.lanzkila.kirinbots.runtime

import dev.kord.common.entity.ButtonStyle
import dev.kord.common.entity.ChannelType
import dev.kord.common.entity.Permission
import dev.kord.common.entity.Permissions
import dev.kord.common.entity.Snowflake
import dev.kord.core.Kord
import dev.kord.core.behavior.createTextChannel
import dev.kord.core.behavior.edit
import dev.kord.core.behavior.channel.createMessage
import dev.kord.core.behavior.channel.editMemberPermission
import dev.kord.core.behavior.channel.editRolePermission
import dev.kord.core.behavior.interaction.respondEphemeral
import dev.kord.core.entity.Guild
import dev.kord.core.entity.channel.Category
import dev.kord.core.entity.channel.GuildMessageChannel
import dev.kord.core.entity.interaction.SubCommand
import dev.kord.core.event.interaction.GuildButtonInteractionCreateEvent
import dev.kord.core.event.interaction.GuildChatInputCommandInteractionCreateEvent
import dev.kord.rest.builder.component.actionRow
import dev.kord.rest.builder.interaction.ChatInputCreateBuilder
import dev.kord.rest.builder.interaction.channel
import dev.kord.rest.builder.interaction.integer
import dev.kord.rest.builder.interaction.string
import dev.kord.rest.builder.interaction.subCommand
import dev.kord.rest.builder.message.allowedMentions
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.toList
import kotlinx.coroutines.launch
import kotlin.time.Duration.Companion.seconds

/** Persistent suggestion and private-ticket workflows ported from Kirin-Bots. */
class CommunityFlowPort(context: android.content.Context) {
    private val store = CommunityDataStore(context.applicationContext)

    suspend fun register(kord: Kord, guildId: Snowflake, existingNames: MutableSet<String>) {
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

        add("suggestconfig", "Tetapan sistem suggestion") {
            defaultMemberPermissions = Permissions(Permission.ManageGuild)
            subCommand("setchannel", "Tetapkan channel suggestion") {
                channel("channel", "Channel untuk suggestion") {
                    required = true
                    channelTypes = listOf(ChannelType.GuildText)
                }
            }
            subCommand("removechannel", "Buang channel suggestion")
        }
        add("suggest", "Hantar cadangan kepada server") {
            string("text", "Cadangan") {
                required = true
                minLength = 1
                maxLength = 1500
            }
        }
        add("suggeststatus", "Ubah status suggestion") {
            defaultMemberPermissions = Permissions(Permission.ManageMessages)
            integer("id", "Suggestion ID") {
                required = true
                minValue = 1L
            }
            string("status", "Status baru") {
                required = true
                choice("Pending", "pending")
                choice("Accepted", "accepted")
                choice("Rejected", "rejected")
            }
        }
        add("ticket", "Sistem ticket dan support") {
            subCommand("panel", "Buat panel Open Ticket") {
                channel("channel", "Channel panel; kosong untuk channel semasa") {
                    required = false
                    channelTypes = listOf(ChannelType.GuildText)
                }
                channel("category", "Category untuk ticket baharu") {
                    required = false
                    channelTypes = listOf(ChannelType.GuildCategory)
                }
            }
            subCommand("close", "Tutup ticket semasa")
        }
    }

    suspend fun handle(event: GuildChatInputCommandInteractionCreateEvent): Boolean {
        val interaction = event.interaction
        val command = interaction.command
        val guild = interaction.getGuild()
        val guildId = guild.id.toString()

        when (command.legacyFamilyRootName()) {
            "suggestconfig" -> {
                if (!requirePermission(event, Permission.ManageGuild, "Manage Server")) return true
                when (command.legacyFamilySubCommandName()) {
                    "setchannel" -> {
                        val channelId = command.channels["channel"]?.id
                        val target = channelId?.let {
                            runCatching { guild.getChannel(it) as? GuildMessageChannel }.getOrNull()
                        }
                        if (target == null) {
                            interaction.respondEphemeral { content = "Pilih text channel yang sah." }
                        } else {
                            store.setSuggestionChannel(guildId, target.id.toString())
                            interaction.respondEphemeral { content = "✅ Suggestion channel ditetapkan ke <#" + target.id + ">." }
                        }
                    }
                    "removechannel" -> {
                        store.setSuggestionChannel(guildId, null)
                        interaction.respondEphemeral {
                            content = "✅ Suggestion channel dibuang. Cadangan baharu akan dihantar ke channel semasa."
                        }
                    }
                    else -> interaction.respondEphemeral {
                        content = "Gunakan /community suggestconfig setchannel atau /community suggestconfig removechannel."
                    }
                }
                return true
            }

            "suggest" -> {
                val text = command.strings["text"]?.trim().orEmpty()
                if (text.isBlank() || text.length > 1500) {
                    interaction.respondEphemeral { content = "Cadangan mesti mengandungi 1 hingga 1500 aksara." }
                    return true
                }
                val destinationId = store.suggestionChannel(guildId)?.let(::Snowflake) ?: interaction.channelId
                val channel = runCatching {
                    guild.getChannel(destinationId) as? GuildMessageChannel
                }.getOrNull()
                if (channel == null) {
                    interaction.respondEphemeral {
                        content = "Suggestion channel tidak sah. Tetapkan semula dengan /community suggestconfig setchannel."
                    }
                    return true
                }
                val item = store.createSuggestion(
                    guildId = guildId,
                    authorId = interaction.user.id.toString(),
                    authorTag = interaction.user.username,
                    text = text,
                    channelId = destinationId.toString()
                )
                try {
                    val message = channel.createMessage {
                        content = suggestionText(item)
                        allowedMentions { }
                        actionRow {
                            interactionButton(ButtonStyle.Success, "suggest_vote_up:" + item.id) {
                                label = "👍 " + item.upVotes.size
                            }
                            interactionButton(ButtonStyle.Danger, "suggest_vote_down:" + item.id) {
                                label = "👎 " + item.downVotes.size
                            }
                        }
                    }
                    store.setSuggestionMessage(guildId, item.id, message.id.toString())
                    interaction.respondEphemeral {
                        content = "✅ Suggestion #" + item.id + " dihantar ke <#" + destinationId + ">."
                    }
                } catch (error: Exception) {
                    interaction.respondEphemeral {
                        content = "Cadangan tidak dapat dihantar. Semak permission bot dalam channel suggestion."
                    }
                    throw error
                }
                return true
            }

            "suggeststatus" -> {
                if (!requirePermission(event, Permission.ManageMessages, "Manage Messages")) return true
                val id = command.integers["id"] ?: 0L
                val status = command.strings["status"]?.lowercase()
                if (id <= 0L || status !in SUGGESTION_STATUSES) {
                    interaction.respondEphemeral { content = "ID atau status suggestion tidak sah." }
                    return true
                }
                val item = store.setSuggestionStatus(guildId, id, status!!)
                if (item == null) {
                    interaction.respondEphemeral { content = "Suggestion ID tidak dijumpai." }
                    return true
                }
                updateSuggestionMessage(guild, item)
                interaction.respondEphemeral {
                    content = "✅ Suggestion #" + item.id + " → **" + item.status.uppercase() + "**."
                }
                return true
            }

            "ticket" -> {
                when (command.legacyFamilySubCommandName()) {
                    "panel" -> {
                        if (!requirePermission(event, Permission.ManageGuild, "Manage Server")) return true
                        val panelId = command.channels["channel"]?.id ?: interaction.channelId
                        val panelChannel = runCatching {
                            guild.getChannel(panelId) as? GuildMessageChannel
                        }.getOrNull()
                        if (panelChannel == null) {
                            interaction.respondEphemeral { content = "Pilih text channel yang sah untuk ticket panel." }
                            return true
                        }
                        val categoryId = command.channels["category"]?.id
                        if (categoryId != null) {
                            val category = runCatching { guild.getChannel(categoryId) as? Category }.getOrNull()
                            if (category == null) {
                                interaction.respondEphemeral { content = "Pilihan category tidak sah." }
                                return true
                            }
                            store.setTicketCategory(guildId, category.id.toString())
                        }
                        panelChannel.createMessage {
                            content = "🎫 **Support Ticket**\nTekan **Open Ticket** untuk membuka channel bantuan peribadi."
                            actionRow {
                                interactionButton(ButtonStyle.Primary, "ticket_open") {
                                    label = "🎫 Open Ticket"
                                }
                            }
                        }
                        interaction.respondEphemeral {
                            content = "✅ Ticket panel dibuat di <#" + panelId + ">."
                        }
                        return true
                    }
                    "close" -> {
                        closeTicketFromCommand(event, guild)
                        return true
                    }
                    else -> {
                        interaction.respondEphemeral { content = "Gunakan /community ticket panel atau /community ticket close." }
                        return true
                    }
                }
            }
        }
        return false
    }

    suspend fun handleButton(event: GuildButtonInteractionCreateEvent): Boolean {
        val interaction = event.interaction
        val vote = VOTE_BUTTON_REGEX.matchEntire(interaction.componentId)
        if (vote != null) {
            val direction = vote.groupValues[1]
            val id = vote.groupValues[2].toLongOrNull() ?: return true
            val guild = interaction.getGuild()
            val item = store.voteSuggestion(
                guild.id.toString(), id, interaction.user.id.toString(), direction
            )
            if (item == null) {
                interaction.respondEphemeral { content = "❌ Suggestion tidak dijumpai atau undian sudah ditutup." }
                return true
            }
            interaction.message.edit {
                content = suggestionText(item)
                allowedMentions { }
                actionRow {
                    interactionButton(ButtonStyle.Success, "suggest_vote_up:" + item.id) {
                        label = "👍 " + item.upVotes.size
                        disabled = item.status != "pending"
                    }
                    interactionButton(ButtonStyle.Danger, "suggest_vote_down:" + item.id) {
                        label = "👎 " + item.downVotes.size
                        disabled = item.status != "pending"
                    }
                }
            }
            interaction.respondEphemeral {
                content = if (direction == "up") "✅ Undian 👍 direkodkan." else "✅ Undian 👎 direkodkan."
            }
            return true
        }

        when (interaction.componentId) {
            "ticket_open" -> openTicketFromButton(event)
            "ticket_close" -> closeTicketFromButton(event)
            else -> return false
        }
        return true
    }

    suspend fun restore(kord: Kord) {
        store.allOpenTickets().forEach { ticket ->
            val channel = runCatching { kord.getChannel(Snowflake(ticket.channelId)) }.getOrNull()
            if (channel == null) store.removeStaleTicket(ticket)
        }
        poll(kord)
    }

    suspend fun poll(kord: Kord) {
        store.duePendingDeletes().forEach { pending ->
            deletePendingChannel(kord, pending)
        }
    }

    private suspend fun openTicketFromButton(event: GuildButtonInteractionCreateEvent) {
        val interaction = event.interaction
        val guild = interaction.getGuild()
        val guildId = guild.id.toString()
        val userId = interaction.user.id.toString()
        val existing = store.ticketByUser(guildId, userId)
        if (existing != null) {
            val channel = runCatching { guild.getChannel(Snowflake(existing.channelId)) }.getOrNull()
            if (channel != null) {
                interaction.respondEphemeral { content = "ℹ️ Kau sudah ada ticket: <#" + existing.channelId + ">." }
                return
            }
            store.removeStaleTicket(existing)
        }

        val category = store.ticketCategory(guildId)?.let { savedId ->
            runCatching { guild.getChannel(Snowflake(savedId)) as? Category }.getOrNull()
        }
        val safeName = interaction.user.username.lowercase()
            .replace(Regex("[^a-z0-9-]"), "-")
            .trim('-')
            .take(18)
            .ifBlank { userId.takeLast(8) }
        val ticketChannel = guild.createTextChannel("ticket-" + safeName) {
            parentId = category?.id
            reason = "Kirin ticket opened by " + userId
        }

        try {
            val staffPermissions = Permissions(
                Permission.ViewChannel,
                Permission.SendMessages,
                Permission.ReadMessageHistory
            )
            ticketChannel.editRolePermission(guild.id) {
                allowed = Permissions()
                denied = Permissions(Permission.ViewChannel)
                reason = "Private ticket default permissions"
            }
            ticketChannel.editMemberPermission(interaction.user.id) {
                allowed = Permissions(
                    Permission.ViewChannel,
                    Permission.SendMessages,
                    Permission.ReadMessageHistory,
                    Permission.AttachFiles
                )
                denied = Permissions()
                reason = "Private ticket requester access"
            }
            ticketChannel.editMemberPermission(event.kord.selfId) {
                allowed = Permissions(
                    Permission.ViewChannel,
                    Permission.SendMessages,
                    Permission.ReadMessageHistory,
                    Permission.ManageChannels
                )
                denied = Permissions()
                reason = "Private ticket bot access"
            }
            guild.roles.toList()
                .filter {
                    it.id != guild.id && !it.managed &&
                        (Permission.Administrator in it.permissions || Permission.ManageMessages in it.permissions)
                }
                .forEach { role ->
                    ticketChannel.editRolePermission(role.id) {
                        allowed = staffPermissions
                        denied = Permissions()
                        reason = "Private ticket moderator access"
                    }
                }

            val record = store.openTicket(guildId, userId, ticketChannel.id.toString())
            if (record == null) {
                ticketChannel.delete("Duplicate ticket prevented")
                interaction.respondEphemeral { content = "ℹ️ Kau sudah mempunyai ticket yang masih aktif." }
                return
            }
            ticketChannel.createMessage {
                content = "🎫 **Ticket #" + record.id + "**\n<@" + userId + "> sila terangkan masalah atau pertanyaan kau di sini. Moderator boleh menutup ticket bila selesai."
                allowedMentions { }
                actionRow {
                    interactionButton(ButtonStyle.Danger, "ticket_close") {
                        label = "🔒 Close Ticket"
                    }
                }
            }
            interaction.respondEphemeral {
                content = "✅ Ticket berjaya dibuat: <#" + ticketChannel.id + ">."
            }
        } catch (error: Exception) {
            store.closeTicket(guildId, ticketChannel.id.toString())
            runCatching { ticketChannel.delete("Ticket setup failed") }
            throw error
        }
    }

    private suspend fun closeTicketFromCommand(
        event: GuildChatInputCommandInteractionCreateEvent,
        guild: Guild
    ) {
        val interaction = event.interaction
        val guildId = guild.id.toString()
        val ticket = store.ticketByChannel(guildId, interaction.channelId.toString())
        if (ticket == null) {
            interaction.respondEphemeral { content = "❌ Channel ini bukan ticket aktif." }
            return
        }
        val canClose = interaction.user.id.toString() == ticket.userId ||
            Permission.ManageMessages in interaction.permissions ||
            Permission.Administrator in interaction.permissions
        if (!canClose) {
            interaction.respondEphemeral {
                content = "❌ Hanya pemilik ticket atau moderator dengan Manage Messages boleh menutup ticket."
            }
            return
        }
        queueTicketClose(event.kord, ticket, interaction.user.id.toString())
        interaction.respondEphemeral { content = "🔒 Ticket akan ditutup dalam 3 saat." }
    }

    private suspend fun closeTicketFromButton(event: GuildButtonInteractionCreateEvent) {
        val interaction = event.interaction
        val guild = interaction.getGuild()
        val ticket = store.ticketByChannel(guild.id.toString(), interaction.channelId.toString())
        if (ticket == null) {
            interaction.respondEphemeral { content = "❌ Channel ini bukan ticket aktif." }
            return
        }
        val member = runCatching { guild.getMember(interaction.user.id) }.getOrNull()
        val permissions = member?.let { runCatching { it.getPermissions() }.getOrNull() }
        val canClose = interaction.user.id.toString() == ticket.userId ||
            permissions?.let { Permission.ManageMessages in it || Permission.Administrator in it } == true
        if (!canClose) {
            interaction.respondEphemeral {
                content = "❌ Hanya pemilik ticket atau moderator dengan Manage Messages boleh menutup ticket."
            }
            return
        }
        queueTicketClose(event.kord, ticket, interaction.user.id.toString())
        interaction.respondEphemeral { content = "🔒 Ticket akan ditutup dalam 3 saat." }
    }

    private fun queueTicketClose(kord: Kord, ticket: TicketRecord, actorId: String) {
        val pending = PendingChannelDelete(
            guildId = ticket.guildId,
            channelId = ticket.channelId,
            at = System.currentTimeMillis() + 3_000L,
            reason = "Ticket #" + ticket.id + " closed by " + actorId
        )
        store.closeTicket(ticket.guildId, ticket.channelId)
        store.addPendingDelete(pending)
        kord.launch {
            delay(3.seconds)
            deletePendingChannel(kord, pending)
        }
    }

    private suspend fun deletePendingChannel(kord: Kord, pending: PendingChannelDelete) {
        val channel = runCatching { kord.getChannel(Snowflake(pending.channelId)) }.getOrNull()
        if (channel == null) {
            store.removePendingDelete(pending)
            return
        }
        runCatching { channel.delete(pending.reason) }
            .onSuccess { store.removePendingDelete(pending) }
    }

    private suspend fun updateSuggestionMessage(guild: Guild, item: SuggestionRecord) {
        val messageId = item.messageId ?: return
        val channel = runCatching {
            guild.getChannel(Snowflake(item.channelId)) as? GuildMessageChannel
        }.getOrNull() ?: return
        val message = runCatching { channel.getMessage(Snowflake(messageId)) }.getOrNull() ?: return
        runCatching {
            message.edit {
                content = suggestionText(item)
                allowedMentions { }
                actionRow {
                    interactionButton(ButtonStyle.Success, "suggest_vote_up:" + item.id) {
                        label = "👍 " + item.upVotes.size
                        disabled = item.status != "pending"
                    }
                    interactionButton(ButtonStyle.Danger, "suggest_vote_down:" + item.id) {
                        label = "👎 " + item.downVotes.size
                        disabled = item.status != "pending"
                    }
                }
            }
        }
    }

    private fun suggestionText(item: SuggestionRecord): String = buildString {
        appendLine("💡 **Suggestion #" + item.id + "**")
        appendLine(item.text.replace("@", "@\u200b"))
        appendLine()
        appendLine("**Status:** " + item.status.uppercase() + "  ·  **👍** " +
            item.upVotes.size + "  ·  **👎** " + item.downVotes.size)
        append("Daripada " + item.authorTag)
    }

    private suspend fun requirePermission(
        event: GuildChatInputCommandInteractionCreateEvent,
        permission: Permission,
        label: String
    ): Boolean {
        if (permission in event.interaction.permissions) return true
        event.interaction.respondEphemeral { content = "❌ Command ini memerlukan permission **" + label + "**." }
        return false
    }

    private companion object {
        val VOTE_BUTTON_REGEX = Regex("suggest_vote_(up|down):(\\d+)")
        val SUGGESTION_STATUSES = setOf("pending", "accepted", "rejected")
    }
}
