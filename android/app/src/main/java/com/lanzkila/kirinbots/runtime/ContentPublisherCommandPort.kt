package com.lanzkila.kirinbots.runtime

import dev.kord.common.Color
import dev.kord.common.entity.ChannelType
import dev.kord.common.entity.Permission
import dev.kord.common.entity.Permissions
import dev.kord.common.entity.Snowflake
import dev.kord.core.Kord
import dev.kord.core.behavior.channel.createMessage
import dev.kord.core.behavior.interaction.respondEphemeral
import dev.kord.core.behavior.interaction.response.respond
import dev.kord.core.entity.channel.TextChannel
import dev.kord.core.entity.interaction.SubCommand
import dev.kord.core.event.interaction.GuildChatInputCommandInteractionCreateEvent
import dev.kord.rest.builder.component.ActionRowBuilder
import dev.kord.rest.builder.component.MessageComponentBuilder
import dev.kord.rest.builder.interaction.ChatInputCreateBuilder
import dev.kord.rest.builder.interaction.attachment
import dev.kord.rest.builder.interaction.channel
import dev.kord.rest.builder.interaction.integer
import dev.kord.rest.builder.interaction.string
import dev.kord.rest.builder.interaction.subCommand
import dev.kord.rest.builder.message.EmbedBuilder
import java.net.URI
import java.util.Locale
import kotlin.time.Clock

/** Manual /adult and /l4d2 card publishers, separate from automatic link previews. */
class ContentPublisherCommandPort {
    private data class Card(
        val title: String,
        val description: String,
        val link: String?,
        val image: String?,
        val color: Int,
        val author: String,
        val footer: String,
        val button: String,
        val fields: List<Pair<String, String>>
    )

    suspend fun register(kord: Kord, guildId: Snowflake, existingNames: MutableSet<String>) {
        suspend fun add(name: String, description: String, builder: ChatInputCreateBuilder.() -> Unit) {
            if (name !in existingNames) {
                kord.createGuildChatInputCommand(guildId, name, description, builder)
                existingNames += name
            }
        }

        add("adult", "Post kad manual koleksi dewasa dalam channel 18+") {
            defaultMemberPermissions = Permissions(Permission.ManageGuild)
            nsfw = true
            subCommand("cosplay", "Post kad cosplay") {
                string("name", "Nama post atau tajuk cosplay") { required = true; minLength = 1; maxLength = 200 }
                string("description", "Penerangan cosplay") { required = true; minLength = 1; maxLength = 1800 }
                string("link", "Pautan sumber asal") { required = true; maxLength = 500 }
                string("character", "Nama karakter (pilihan)") { required = false; maxLength = 100 }
                string("cosplayer", "Nama cosplayer (pilihan)") { required = false; maxLength = 100 }
                string("source", "Credit atau sumber gambar (pilihan)") { required = false; maxLength = 150 }
                attachment("image", "Gambar preview manual (pilihan)") { required = false }
            }
            subCommand("manga", "Post kad manga") {
                string("title", "Tajuk manga") { required = true; minLength = 1; maxLength = 200 }
                string("description", "Sinopsis atau penerangan") { required = true; minLength = 1; maxLength = 1800 }
                string("link", "Pautan sumber manga") { required = true; maxLength = 500 }
                string("author", "Nama author (pilihan)") { required = false; maxLength = 100 }
                string("artist", "Nama artist (pilihan)") { required = false; maxLength = 100 }
                string("genre", "Genre manga (pilihan)") { required = false; maxLength = 100 }
                string("chapter", "Chapter atau volume (pilihan)") { required = false; maxLength = 100 }
                attachment("image", "Gambar cover manual (pilihan)") { required = false }
            }
            subCommand("video", "Post kad video") {
                string("title", "Tajuk video") { required = true; minLength = 1; maxLength = 200 }
                string("description", "Penerangan video") { required = true; minLength = 1; maxLength = 1800 }
                string("link", "Pautan video") { required = true; maxLength = 500 }
                string("creator", "Nama creator (pilihan)") { required = false; maxLength = 100 }
                string("category", "Kategori video (pilihan)") { required = false; maxLength = 100 }
                string("duration", "Durasi video (pilihan)") { required = false; maxLength = 50 }
                attachment("image", "Gambar preview manual (pilihan)") { required = false }
            }
        }
        add("l4d2", "Post kad map dan addon Left 4 Dead 2") {
            defaultMemberPermissions = Permissions(Permission.ManageGuild)
            subCommand("map", "Post map atau campaign L4D2") {
                string("name", "Nama map") { required = true; minLength = 1; maxLength = 100 }
                string("description", "Penerangan map") { required = true; minLength = 1; maxLength = 1800 }
                string("campaign", "Nama campaign (pilihan)") { required = false; maxLength = 100 }
                string("map_code", "Map ID, contoh c1m1_hotel (pilihan)") { required = false; maxLength = 100 }
                integer("map_count", "Bilangan map dalam campaign atau pack (pilihan)") {
                    required = false; minValue = 1L; maxValue = 100L
                }
                string("creator", "Nama pembuat map (pilihan)") { required = false; maxLength = 100 }
                string("link", "Pautan Workshop atau sumber map (pilihan)") { required = false; maxLength = 500 }
                attachment("image", "Gambar cover map (pilihan)") { required = false }
                channel("channel", "Channel tujuan; kosong = channel semasa") {
                    required = false; channelTypes = listOf(ChannelType.GuildText)
                }
            }
            subCommand("addon", "Post addon L4D2") {
                string("name", "Nama addon") { required = true; minLength = 1; maxLength = 100 }
                string("description", "Penerangan addon") { required = true; minLength = 1; maxLength = 1800 }
                string("link", "Pautan Workshop atau download") { required = true; maxLength = 500 }
                string("category", "Kategori addon (pilihan)") { required = false; maxLength = 100 }
                string("author", "Nama creator (pilihan)") { required = false; maxLength = 100 }
                string("version", "Versi addon (pilihan)") { required = false; maxLength = 50 }
                string("updated", "Tarikh kemas kini (pilihan)") { required = false; maxLength = 50 }
                attachment("image", "Gambar cover addon (pilihan)") { required = false }
                channel("channel", "Channel tujuan; kosong = channel semasa") {
                    required = false; channelTypes = listOf(ChannelType.GuildText)
                }
            }
        }
    }

    suspend fun handle(event: GuildChatInputCommandInteractionCreateEvent, kord: Kord): Boolean {
        val interaction = event.interaction
        val root = interaction.command.rootName
        if (root != "adult" && root != "l4d2") return false
        if (Permission.ManageGuild !in interaction.permissions) {
            interaction.respondEphemeral { content = "❌ Command ini memerlukan permission Manage Server." }
            return true
        }

        val command = interaction.command as? SubCommand
        if (command == null) {
            interaction.respondEphemeral { content = "Pilih subcommand yang sah untuk /$root." }
            return true
        }

        val guild = interaction.getGuild()
        val channelId = if (root == "l4d2") {
            command.channels["channel"]?.id ?: interaction.channelId
        } else {
            interaction.channelId
        }
        val channel = runCatching { guild.getChannel(channelId) as? TextChannel }.getOrNull()
        if (channel == null) {
            interaction.respondEphemeral { content = "Pilih text channel Discord yang sah." }
            return true
        }
        if (root == "adult" && !channel.isNsfw) {
            interaction.respondEphemeral { content = "🔞 /adult hanya boleh digunakan dalam channel Age-Restricted (18+)." }
            return true
        }

        val botPermissions = runCatching { channel.getEffectivePermissions(kord.selfId) }.getOrNull()
        if (botPermissions == null ||
            Permission.ViewChannel !in botPermissions ||
            Permission.SendMessages !in botPermissions ||
            Permission.EmbedLinks !in botPermissions
        ) {
            interaction.respondEphemeral {
                content = "Bot memerlukan View Channel, Send Messages dan Embed Links pada channel tujuan."
            }
            return true
        }

        val attachment = command.attachments["image"]
        if (attachment != null &&
            attachment.contentType?.startsWith("image/", ignoreCase = true) != true &&
            !attachment.isImage
        ) {
            interaction.respondEphemeral { content = "Preview mesti fail gambar PNG, JPG, WEBP atau format imej yang disokong." }
            return true
        }

        val card = when (root) {
            "adult" -> buildAdultCard(command, attachment?.url)
            "l4d2" -> buildL4d2Card(command, attachment?.url)
            else -> null
        }
        if (card == null) {
            interaction.respondEphemeral { content = "Subcommand /$root tidak dikenali atau ada medan wajib yang kosong." }
            return true
        }
        if (card.link.isNullOrBlank() && !(root == "l4d2" && command.name == "map")) {
            interaction.respondEphemeral { content = "Pautan sumber http/https yang sah diperlukan." }
            return true
        }

        val embed = EmbedBuilder().apply {
            color = Color(card.color)
            title = card.title.take(250)
            card.link?.let { url = it }
            description = card.description.take(1800)
            author { name = card.author }
            card.fields.take(8).forEach { (label, value) ->
                field {
                    name = label.take(256)
                    this.value = value.take(1024)
                    inline = true
                }
            }
            footer { text = card.footer }
            timestamp = Clock.System.now()
            card.image?.let { image = it }
        }

        val response = interaction.deferEphemeralResponse()
        val safeLink = card.link
        try {
            channel.createMessage {
                embeds = mutableListOf(embed)
                if (!safeLink.isNullOrBlank()) {
                    components = mutableListOf<MessageComponentBuilder>(
                        ActionRowBuilder().apply {
                            linkButton(safeLink) { label = card.button }
                        }
                    )
                }
            }
            response.respond {
                content = "✅ Kad **${card.button}** berjaya dipost dalam <#${channel.id}>."
            }
        } catch (error: Exception) {
            RuntimeEventMonitor.warning("Content publisher", "Could not publish a manual content card.", error)
            response.respond { content = "❌ Kad gagal dipost. Semak permission channel dan cuba lagi." }
        }
        return true
    }

    private fun buildAdultCard(command: SubCommand, image: String?): Card? {
        val name = command.name
        val link = validateLink(command.strings["link"].orEmpty()) ?: return null
        val title: String
        val description = command.strings["description"].orEmpty().trim()
        val fields = mutableListOf<Pair<String, String>>()
        val color: Int
        val button: String
        when (name) {
            "cosplay" -> {
                title = command.strings["name"].orEmpty().trim()
                command.strings["character"]?.takeIf(String::isNotBlank)?.let { fields += "Character" to it }
                command.strings["cosplayer"]?.takeIf(String::isNotBlank)?.let { fields += "Cosplayer" to it }
                command.strings["source"]?.takeIf(String::isNotBlank)?.let { fields += "Source / Credit" to it }
                color = 0xD66BA0
                button = "Open Cosplay"
            }
            "manga" -> {
                title = command.strings["title"].orEmpty().trim()
                command.strings["author"]?.takeIf(String::isNotBlank)?.let { fields += "Author" to it }
                command.strings["artist"]?.takeIf(String::isNotBlank)?.let { fields += "Artist" to it }
                command.strings["genre"]?.takeIf(String::isNotBlank)?.let { fields += "Genre" to it }
                command.strings["chapter"]?.takeIf(String::isNotBlank)?.let { fields += "Chapter / Volume" to it }
                color = 0x9B7AE6
                button = "Open Manga"
            }
            "video" -> {
                title = command.strings["title"].orEmpty().trim()
                command.strings["creator"]?.takeIf(String::isNotBlank)?.let { fields += "Creator" to it }
                command.strings["category"]?.takeIf(String::isNotBlank)?.let { fields += "Category" to it }
                command.strings["duration"]?.takeIf(String::isNotBlank)?.let { fields += "Duration" to it }
                color = 0x4D8DCC
                button = "Open Video"
            }
            else -> return null
        }
        if (title.isBlank() || description.isBlank()) return null
        return Card(title, description, link, image, color, "KIRIN • ADULT COLLECTION • 18+",
            "Kirin Bots • 18+ Age-Restricted Channel", button, fields)
    }

    private fun buildL4d2Card(command: SubCommand, image: String?): Card? {
        val title = command.strings["name"].orEmpty().trim()
        val description = command.strings["description"].orEmpty().trim()
        if (title.isBlank() || description.isBlank()) return null
        val rawLink = command.strings["link"].orEmpty().trim()
        val link = if (rawLink.isBlank()) null else validateLink(rawLink) ?: return null
        val fields = mutableListOf<Pair<String, String>>()
        val color: Int
        val author: String
        val button: String
        when (command.name) {
            "map" -> {
                command.strings["campaign"]?.takeIf(String::isNotBlank)?.let { fields += "Campaign" to it }
                command.strings["map_code"]?.takeIf(String::isNotBlank)?.let { fields += "Map ID" to it }
                command.integers["map_count"]?.let { fields += "Map Count" to it.toString() }
                command.strings["creator"]?.takeIf(String::isNotBlank)?.let { fields += "Creator" to it }
                color = 0xE67E22
                author = "KIRIN • LEFT 4 DEAD 2 • MAP"
                button = "View Map"
            }
            "addon" -> {
                command.strings["category"]?.takeIf(String::isNotBlank)?.let { fields += "Category" to it }
                command.strings["author"]?.takeIf(String::isNotBlank)?.let { fields += "Author" to it }
                command.strings["version"]?.takeIf(String::isNotBlank)?.let { fields += "Version" to it }
                command.strings["updated"]?.takeIf(String::isNotBlank)?.let { fields += "Updated" to it }
                if (link == null) return null
                color = 0x5865F2
                author = "KIRIN • LEFT 4 DEAD 2 • ADD-ON"
                button = "Open Add-on"
            }
            else -> return null
        }
        return Card(title, description, link, image, color, author,
            "Kirin Bots • Left 4 Dead 2 Community", button, fields)
    }

    private fun validateLink(raw: String): String? {
        if (raw.length !in 9..500) return null
        val uri = runCatching { URI(raw.trim()) }.getOrNull() ?: return null
        if (uri.scheme?.lowercase(Locale.ROOT) !in setOf("http", "https") ||
            uri.host.isNullOrBlank() ||
            uri.rawUserInfo != null
        ) return null
        return uri.toASCIIString()
    }
}
