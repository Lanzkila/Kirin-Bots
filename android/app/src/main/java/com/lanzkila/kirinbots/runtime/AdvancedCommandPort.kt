package com.lanzkila.kirinbots.runtime

import android.content.Context
import dev.kord.common.entity.ChannelType
import dev.kord.common.entity.Permission
import dev.kord.common.entity.Permissions
import dev.kord.common.entity.Snowflake
import dev.kord.core.Kord
import dev.kord.core.behavior.channel.editMemberPermission
import dev.kord.core.behavior.createVoiceChannel
import dev.kord.core.behavior.interaction.respondEphemeral
import dev.kord.core.behavior.interaction.respondPublic
import dev.kord.core.behavior.interaction.response.respond
import dev.kord.core.behavior.reply
import dev.kord.core.entity.channel.GuildMessageChannel
import dev.kord.core.entity.channel.VoiceChannel
import dev.kord.core.event.interaction.GuildChatInputCommandInteractionCreateEvent
import dev.kord.core.event.message.MessageCreateEvent
import dev.kord.core.event.user.VoiceStateUpdateEvent
import dev.kord.rest.builder.interaction.ChatInputCreateBuilder
import dev.kord.rest.builder.interaction.channel
import dev.kord.rest.builder.interaction.string
import dev.kord.rest.builder.interaction.user
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.toList
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import kotlinx.coroutines.Dispatchers
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import org.json.JSONArray
import org.json.JSONObject
import java.net.URLEncoder
import java.util.concurrent.ConcurrentHashMap
import java.util.concurrent.TimeUnit

/** Android implementation of Gemini AI, temporary voice channels and utility commands. */
class AdvancedCommandPort(context: Context, private val discordToken: String) {
    private val store = AdvancedDataStore(context.applicationContext)
    private val geminiKeys = GeminiApiKeyStore(context.applicationContext)
    private val http = OkHttpClient.Builder()
        .callTimeout(35, TimeUnit.SECONDS)
        .connectTimeout(10, TimeUnit.SECONDS)
        .readTimeout(30, TimeUnit.SECONDS)
        .build()
    private val aiCooldowns = ConcurrentHashMap<String, Long>()

    suspend fun register(kord: Kord, guildId: Snowflake, existingNames: MutableSet<String>) {
        suspend fun add(name: String, description: String, builder: ChatInputCreateBuilder.() -> Unit = {}) {
            if (name !in existingNames) {
                kord.createGuildChatInputCommand(guildId, name, description, builder)
                existingNames += name
            }
        }
        add("ai", "Tanya Gemini AI Kirin") {
            string("prompt", "Soalan atau arahan untuk AI") {
                required = true
                minLength = 1
                maxLength = 1500
            }
        }
        add("setaichannel", "Tetapkan channel balasan AI automatik") {
            defaultMemberPermissions = Permissions(Permission.ManageGuild)
            channel("channel", "Channel AI") {
                required = true
                channelTypes = listOf(ChannelType.GuildText)
            }
        }
        add("settempvoice", "Tetapkan voice channel pencipta temporary voice") {
            defaultMemberPermissions = Permissions(Permission.ManageGuild)
            channel("channel", "Voice channel pencipta") {
                required = true
                channelTypes = listOf(ChannelType.GuildVoice)
            }
        }
        add("serverstats", "Lihat statistik server dan aktiviti bot")
        add("avatar", "Lihat avatar pengguna") {
            user("user", "Pengguna sasaran") { required = false }
        }
    }

    suspend fun handle(event: GuildChatInputCommandInteractionCreateEvent): Boolean {
        val interaction = event.interaction
        val command = interaction.command
        when (command.legacyFamilyRootName()) {
            "ai" -> {
                val prompt = command.strings["prompt"]?.trim().orEmpty()
                if (prompt.isBlank()) {
                    interaction.respondEphemeral { content = "Tulis soalan untuk Gemini AI." }
                    return true
                }
                val response = interaction.deferEphemeralResponse()
                val answer = runCatching { generateAnswer(prompt, interaction.user.effectiveName) }
                    .getOrElse { error ->
                        RuntimeEventMonitor.warning("Gemini AI", "AI request failed. API key and request URL were not logged.", error)
                        "⚠️ Gemini tidak dapat menjawab sekarang. Semak API key di Settings → Tokens dan sambungan internet."
                    }
                response.respond { content = answer.take(1950) }
                return true
            }
            "setaichannel" -> {
                if (Permission.ManageGuild !in interaction.permissions) {
                    interaction.respondEphemeral { content = "Perlukan permission Manage Server." }
                    return true
                }
                val selected = command.channels["channel"]?.id
                val channel = selected?.let {
                    runCatching { interaction.getGuild().getChannel(it) as? GuildMessageChannel }.getOrNull()
                }
                if (channel == null) {
                    interaction.respondEphemeral { content = "Pilih text channel yang sah." }
                } else {
                    store.setAiChannelId(interaction.guildId.toString(), channel.id.toString())
                    interaction.respondEphemeral { content = "✅ Channel AI disimpan: <#" + channel.id + ">." }
                }
                return true
            }
            "settempvoice" -> {
                if (Permission.ManageGuild !in interaction.permissions) {
                    interaction.respondEphemeral { content = "Perlukan permission Manage Server." }
                    return true
                }
                val selected = command.channels["channel"]?.id
                val channel = selected?.let {
                    runCatching { interaction.getGuild().getChannel(it) as? VoiceChannel }.getOrNull()
                }
                if (channel == null) {
                    interaction.respondEphemeral { content = "Pilih voice channel pencipta yang sah." }
                } else {
                    store.setTempCreatorId(interaction.guildId.toString(), channel.id.toString())
                    interaction.respondEphemeral { content = "✅ Voice pencipta temporary channel disimpan: <#" + channel.id + ">." }
                }
                return true
            }
            "serverstats" -> {
                val guild = interaction.getGuild()
                val channelCount = guild.channels.toList().size
                val roleCount = guild.roles.toList().size
                val states = guild.voiceStates.toList()
                val humansInVoice = states.count { state -> state.channelId != null && state.getMemberOrNull()?.isBot == false }
                interaction.respondPublic {
                    content = "## Statistik " + guild.name.replace("@", "@\u200B") +
                        "\n**Ahli:** " + (guild.memberCount ?: 0) +
                        "\n**Channel:** " + channelCount +
                        "\n**Role:** " + roleCount +
                        "\n**Ahli dalam voice:** " + humansInVoice +
                        "\n**Mesej direkod KirinBots:** " + store.messageCount(guild.id.toString())
                }
                return true
            }
            "avatar" -> {
                val target = command.users["user"] ?: interaction.user
                val avatar = target.avatar?.cdnUrl?.toUrl() ?: target.defaultAvatar.cdnUrl.toUrl()
                interaction.respondPublic {
                    content = "## Avatar " + target.username.replace("@", "@\u200B") +
                        "\n" + avatar + "?size=1024"
                }
                return true
            }
        }
        return false
    }

    suspend fun onMessage(event: MessageCreateEvent, kord: Kord) {
        val guildId = event.guildId?.toString() ?: return
        val message = event.message
        val author = message.author ?: return
        if (author.isBot) return
        store.recordMessage(guildId)

        val botId = kord.selfId.toString()
        val mentionA = "<@" + botId + ">"
        val mentionB = "<@!" + botId + ">"
        val messageText = message.content
        val mentioned = messageText.contains(mentionA) || messageText.contains(mentionB)
        if (!mentioned && store.aiChannelId(guildId) != message.channelId.toString()) return

        val cooldownKey = guildId + ":" + author.id.toString()
        val now = System.currentTimeMillis()
        val previous = aiCooldowns[cooldownKey] ?: 0L
        if (now - previous < AI_COOLDOWN_MS) return
        aiCooldowns[cooldownKey] = now

        val prompt = messageText.replace(mentionA, "").replace(mentionB, "").trim()
            .ifBlank { "Hai Kirin." }.take(1500)
        val answer = runCatching { generateAnswer(prompt, author.username) }
            .getOrElse { error ->
                RuntimeEventMonitor.warning("Gemini AI", "Automatic AI reply failed. API key and request URL were not logged.", error)
                "⚠️ Gemini AI belum tersedia. Admin perlu menyimpan Gemini API key di Settings → Tokens."
            }
        runCatching { message.reply { content = answer.take(1900) } }
            .onFailure { RuntimeEventMonitor.warning("Gemini AI", "Could not send the AI reply.", it) }
    }

    suspend fun onVoiceState(event: VoiceStateUpdateEvent, kord: Kord) {
        val guildId = event.state.guildId.toString()
        val member = event.state.getMemberOrNull() ?: event.old?.getMemberOrNull()
        if (member?.isBot == true) return

        val previousChannelId = event.old?.channelId?.toString()
        if (previousChannelId != null && previousChannelId in store.temporaryChannels(guildId)) {
            kord.launch {
                delay(TEMP_EMPTY_CHECK_DELAY_MS)
                deleteIfEmpty(kord, guildId, previousChannelId)
            }
        }

        val newChannelId = event.state.channelId?.toString() ?: return
        if (newChannelId != store.tempCreatorId(guildId) || member == null) return
        val guild = runCatching { kord.getGuild(event.state.guildId) }.getOrNull() ?: return
        val creator = runCatching { guild.getChannel(event.state.channelId!!) as? VoiceChannel }.getOrNull()
        val temporary = runCatching {
            guild.createVoiceChannel("🔊 " + member.effectiveName.take(85)) {
                parentId = creator?.categoryId
                userLimit = 0
                reason = "Temporary voice channel created by KirinBots"
            }
        }.getOrElse { error ->
            RuntimeEventMonitor.warning("Temporary voice", "Could not create a temporary voice channel.", error)
            return
        }

        try {
            temporary.editMemberPermission(member.id) {
                allowed = Permissions(
                    Permission.ViewChannel,
                    Permission.Connect,
                    Permission.Speak,
                    Permission.ManageChannels,
                    Permission.MoveMembers
                )
                denied = Permissions()
                reason = "Temporary voice channel owner"
            }
            moveMember(guildId, member.id.toString(), temporary.id.toString())
            store.addTemporaryChannel(guildId, temporary.id.toString())
            RuntimeEventMonitor.info("Temporary voice", "Created and assigned a temporary voice channel.")
        } catch (error: Exception) {
            RuntimeEventMonitor.warning("Temporary voice", "Could not move the member into the temporary voice channel.", error)
            runCatching { deleteChannel(temporary.id.toString()) }
        }
    }

    suspend fun restoreTemporaryChannels(kord: Kord, guildIds: Iterable<Snowflake>) {
        for (guildId in guildIds) {
            for (channelId in store.temporaryChannels(guildId.toString())) {
                deleteIfEmpty(kord, guildId.toString(), channelId)
            }
        }
    }

    private suspend fun deleteIfEmpty(kord: Kord, guildId: String, channelId: String) {
        val guild = runCatching { kord.getGuild(Snowflake(guildId)) }.getOrNull() ?: return
        val snowflake = runCatching { Snowflake(channelId) }.getOrNull() ?: return
        val occupied = runCatching {
            guild.voiceStates.toList().any { it.channelId == snowflake }
        }.getOrDefault(true)
        if (occupied) return
        runCatching { deleteChannel(channelId) }
            .onFailure { RuntimeEventMonitor.warning("Temporary voice", "Could not delete an empty temporary voice channel.", it) }
        store.removeTemporaryChannel(guildId, channelId)
    }

    private suspend fun moveMember(guildId: String, userId: String, channelId: String) = withContext(Dispatchers.IO) {
        val body = JSONObject().put("channel_id", channelId).toString().toRequestBody(JSON_MEDIA)
        val request = Request.Builder()
            .url("$DISCORD_API/guilds/$guildId/members/$userId")
            .header("Authorization", "Bot $discordToken")
            .patch(body)
            .build()
        http.newCall(request).execute().use { response ->
            if (!response.isSuccessful) throw IllegalStateException("Discord voice move failed with HTTP " + response.code)
        }
    }

    private suspend fun deleteChannel(channelId: String) = withContext(Dispatchers.IO) {
        val request = Request.Builder()
            .url("$DISCORD_API/channels/$channelId")
            .header("Authorization", "Bot $discordToken")
            .delete()
            .build()
        http.newCall(request).execute().use { response ->
            if (!response.isSuccessful && response.code != 404) {
                throw IllegalStateException("Discord channel cleanup failed with HTTP " + response.code)
            }
        }
    }

    private suspend fun generateAnswer(prompt: String, userName: String): String {
        val key = geminiKeys.readKey() ?: throw IllegalStateException("Gemini API key is not configured.")
        return withContext(Dispatchers.IO) {
            val body = JSONObject()
                .put("contents", JSONArray().put(JSONObject().put("parts", JSONArray().put(
                    JSONObject().put("text", "Jawab ringkas dan sesuai untuk Discord. Pengguna $userName: $prompt")
                ))))
                .put("generationConfig", JSONObject().put("maxOutputTokens", 700))
                .toString().toRequestBody(JSON_MEDIA)
            val encodedKey = URLEncoder.encode(key, Charsets.UTF_8.name())
            val request = Request.Builder()
                .url("$GEMINI_API/models/gemini-2.5-flash:generateContent?key=$encodedKey")
                .header("Content-Type", "application/json")
                .post(body)
                .build()
            http.newCall(request).execute().use { response ->
                val raw = response.body?.string().orEmpty()
                if (!response.isSuccessful) throw IllegalStateException("Gemini API returned HTTP " + response.code)
                val parts = JSONObject(raw).optJSONArray("candidates")?.optJSONObject(0)
                    ?.optJSONObject("content")?.optJSONArray("parts") ?: JSONArray()
                val answer = buildString {
                    for (index in 0 until parts.length()) {
                        val item = parts.optJSONObject(index)?.optString("text").orEmpty()
                        if (item.isNotBlank()) {
                            if (isNotEmpty()) append('\n')
                            append(item)
                        }
                    }
                }.trim()
                answer.ifBlank { "Gemini tidak mengembalikan jawapan teks." }
            }
        }
    }

    private companion object {
        const val DISCORD_API = "https://discord.com/api/v10"
        const val GEMINI_API = "https://generativelanguage.googleapis.com/v1beta"
        const val AI_COOLDOWN_MS = 8_000L
        const val TEMP_EMPTY_CHECK_DELAY_MS = 1_200L
        val JSON_MEDIA = "application/json; charset=utf-8".toMediaType()
    }
}
