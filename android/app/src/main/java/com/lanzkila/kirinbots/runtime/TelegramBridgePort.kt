package com.lanzkila.kirinbots.runtime

import android.util.Log
import dev.kord.common.entity.ChannelType
import dev.kord.common.entity.Permission
import dev.kord.common.entity.Snowflake
import dev.kord.core.Kord
import dev.kord.core.behavior.channel.createMessage
import dev.kord.core.behavior.interaction.respondEphemeral
import dev.kord.core.behavior.interaction.response.respond
import dev.kord.core.entity.channel.GuildMessageChannel
import dev.kord.core.entity.interaction.SubCommand
import dev.kord.core.event.interaction.GuildChatInputCommandInteractionCreateEvent
import dev.kord.rest.builder.interaction.channel
import dev.kord.rest.builder.interaction.integer
import dev.kord.rest.builder.interaction.role
import dev.kord.rest.builder.interaction.string
import dev.kord.rest.builder.interaction.subCommand
import dev.kord.rest.builder.message.allowedMentions
import io.ktor.client.request.forms.ChannelProvider
import io.ktor.utils.io.jvm.javaio.toByteReadChannel
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.io.FileOutputStream
import java.net.URI
import java.util.UUID
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicBoolean

/** Telegram Bot API bridge to Discord text and media, with persistent 48-hour delivery retries. */
class TelegramBridgePort(context: android.content.Context) {
    private val cacheDir = context.applicationContext.cacheDir
    private val tokenStore = TelegramBotTokenStore(context.applicationContext)
    private val store = TelegramBridgeDataStore(context.applicationContext)
    private val notificationFeed = UnifiedNotificationDataStore(context.applicationContext)
    private val http = OkHttpClient.Builder()
        .callTimeout(45, TimeUnit.SECONDS)
        .connectTimeout(8, TimeUnit.SECONDS)
        .readTimeout(35, TimeUnit.SECONDS)
        .build()
    private val polling = AtomicBoolean(false)

    @Volatile private var lastPollAt: Long? = null
    @Volatile private var lastError: String? = null

    suspend fun register(kord: Kord, guildId: Snowflake, existingNames: MutableSet<String>) {
        if ("telegram" in existingNames) return
        kord.createGuildChatInputCommand(guildId, "telegram", "Bridge Telegram ke Discord dengan late notification 24 jam") {
            subCommand("add", "Sambungkan Telegram channel/group ke Discord") {
                string("source", "Username, link t.me awam atau Chat ID -100...") {
                    required = true
                    maxLength = 160
                }
                channel("channel", "Channel Discord tujuan") {
                    required = true
                    channelTypes = listOf(ChannelType.GuildText)
                }
                role("role", "Role pilihan untuk ping terkawal") { required = false }
            }
            subCommand("list", "Lihat semua Telegram bridge")
            subCommand("remove", "Buang Telegram bridge") {
                integer("id", "ID daripada /notify telegram list") { required = true; minValue = 1L; maxValue = 20L }
            }
            subCommand("test", "Uji Discord channel untuk bridge") {
                integer("id", "ID daripada /notify telegram list") { required = true; minValue = 1L; maxValue = 20L }
            }
            subCommand("discover", "Lihat Telegram channel/group yang pernah dikesan")
            subCommand("status", "Semak status Telegram bridge dan pending notification")
        }
        existingNames += "telegram"
    }

    suspend fun handle(
        event: GuildChatInputCommandInteractionCreateEvent,
        kord: Kord,
        notifications: NotificationCommandPort
    ): Boolean {
        if (event.interaction.command.legacyFamilyRootName() != "telegram") return false
        val interaction = event.interaction
        val guildId = interaction.guildId.toString()
        val sub = interaction.command.legacyFamilySubCommandName()

        when (sub) {
            "list" -> {
                val entries = store.bridges(guildId)
                val lines = entries.mapIndexed { index, item ->
                    val source = item.username?.let { "@" + it } ?: item.chatId
                    (index + 1).toString() + ". **" + item.title + "** (" + source + ") → <#" +
                        item.discordChannelId + ">" + (if (item.lastError != null) " ⚠️" else "")
                }
                interaction.respondEphemeral {
                    content = lines.joinToString("\n").take(1800).ifBlank { "Tiada Telegram bridge lagi." }
                }
                return true
            }

            "discover" -> {
                val chats = store.recentChats()
                val lines = chats.take(15).mapIndexed { index, chat ->
                    (index + 1).toString() + ". **" + chat.title.take(90) + "**" +
                        (chat.username?.let { " (@" + it + ")" } ?: "") +
                        "\n   ID: " + chat.chatId + " · " + chat.chatType
                }
                interaction.respondEphemeral {
                    content = lines.joinToString("\n").take(1800)
                        .ifBlank { "Belum ada channel/group dikesan. Tambah Telegram bot ke channel/group dan tunggu kemas kini baharu." }
                }
                return true
            }

            "status" -> {
                if (!tokenStore.hasToken()) {
                    interaction.respondEphemeral { content = "❌ Simpan Telegram bot token dahulu dalam KirinBots Settings." }
                    return true
                }
                val response = interaction.deferEphemeralResponse()
                try {
                    val me = apiRequest("getMe", JSONObject()).optJSONObject("result") ?: JSONObject()
                    val output = listOf(
                        "✅ Telegram bot: **@" + me.optString("username").ifBlank { me.optString("first_name", "Bot") } + "**",
                        "Bridge server ini: **" + store.bridges(guildId).size + "**",
                        "Pending notification: **" + store.pendingCount(guildId) + "**",
                        "Telegram backlog: **maksimum 24 jam** (had upstream)",
                        "Local retry queue: **hingga 48 jam**",
                        "Last poll: " + (lastPollAt?.let { "<t:" + it / 1000L + ":R>" } ?: "belum"),
                        lastError?.let { "⚠️ Last error: " + it.take(180) } ?: "Status poll: **OK**"
                    )
                    response.respond { content = output.joinToString("\n").take(1900) }
                } catch (error: Exception) {
                    response.respond { content = "❌ Telegram API gagal: " + safeError(error) }
                }
                return true
            }

            "add" -> {
                if (!requireManageGuild(event)) return true
                if (!tokenStore.hasToken()) {
                    interaction.respondEphemeral { content = "Simpan Telegram bot token dahulu dalam KirinBots Settings." }
                    return true
                }
                val response = interaction.deferEphemeralResponse()
                try {
                    val source = normalizeSource(interaction.command.strings["source"].orEmpty())
                    val chat = apiRequest("getChat", JSONObject().put("chat_id", source))
                        .optJSONObject("result") ?: throw IllegalStateException("Telegram chat tidak dijumpai.")
                    val chatId = chat.optString("id").takeIf { it.isNotBlank() }
                        ?: throw IllegalStateException("Telegram Chat ID tidak sah.")
                    val chatType = chat.optString("type")
                    if (chatType !in CHAT_TYPES) throw IllegalArgumentException("Bridge hanya menyokong channel, group dan supergroup.")
                    val channelId = interaction.command.channels["channel"]?.id?.toString()
                        ?: throw IllegalArgumentException("Pilih text channel Discord.")
                    val roleId = interaction.command.roles["role"]?.id?.toString()
                    val entry = TelegramBridgeEntry(
                        id = UUID.randomUUID().toString(),
                        chatId = chatId,
                        title = chat.optString("title").ifBlank {
                            chat.optString("username").ifBlank { chatId }
                        },
                        username = chat.optString("username").takeIf { it.isNotBlank() },
                        chatType = chatType,
                        discordChannelId = channelId,
                        roleId = roleId
                    )
                    if (!store.addBridge(guildId, entry)) {
                        response.respond { content = "❌ Source itu sudah disambungkan ke channel tersebut atau had 20 bridge telah dicapai." }
                    } else {
                        response.respond {
                            content = "✅ **" + entry.title.take(120) + "** → <#" + channelId + "> berjaya ditambah.\n" +
                                "Bot Telegram mesti berada dalam channel/group dan dibenarkan menerima post. Post sebelum bridge ditambah tidak dihantar.\n" +
                                "Telegram menyimpan update untuk tempoh terhad (maksimum 24 jam); retry tempatan disimpan sehingga 48 jam."
                        }
                    }
                } catch (error: Exception) {
                    RuntimeEventMonitor.warning("Telegram bridge", "Bridge add failed: " + safeError(error))
                    response.respond { content = "❌ Gagal tambah bridge: " + safeError(error) }
                }
                return true
            }

            "remove" -> {
                if (!requireManageGuild(event)) return true
                val index = interaction.command.integers["id"]?.toInt() ?: 0
                val removed = store.removeBridgeAt(guildId, index)
                interaction.respondEphemeral {
                    content = if (removed != null) "✅ Telegram bridge dibuang dan pending berkaitannya dibersihkan."
                    else "ID bridge tidak dijumpai."
                }
                return true
            }

            "test" -> {
                if (!requireManageGuild(event)) return true
                val index = interaction.command.integers["id"]?.toInt() ?: 0
                val bridge = store.bridgeAt(guildId, index)
                if (bridge == null) {
                    interaction.respondEphemeral { content = "ID bridge tidak dijumpai." }
                    return true
                }
                val response = interaction.deferEphemeralResponse()
                val text = buildString {
                    bridge.roleId?.let { append("<@&" + it + ">\n") }
                    append("✅ Sambungan Telegram → Discord untuk **" + bridge.title.take(100) + "** aktif.\n")
                    append("Chat ID: " + bridge.chatId + "\n")
                    append("Media disalin sebagai lampiran Discord apabila tersedia (maksimum 20 MiB setiap fail).")
                }
                val result = notifications.sendOrQueue(
                    kord, guildId, bridge.discordChannelId, "telegram", text,
                    bridge.roleId?.let(::listOf).orEmpty()
                )
                response.respond {
                    content = when {
                        result.sent -> "✅ Test bridge dihantar ke Discord channel tujuan."
                        result.queued -> "✅ Test dimasukkan ke notification queue Quiet Hours."
                        else -> "❌ Test gagal dihantar atau disimpan."
                    }
                }
                return true
            }

            else -> {
                interaction.respondEphemeral {
                    content = "Gunakan /notify telegram add, list, remove, test, discover atau status."
                }
                return true
            }
        }
    }

    suspend fun poll(kord: Kord, notifications: NotificationCommandPort) {
        if (!tokenStore.hasToken() || !polling.compareAndSet(false, true)) return
        try {
            cleanupStaleMediaCache()
            lastPollAt = System.currentTimeMillis()
            val cursor = store.lastUpdateId()
            val payload = JSONObject()
                .put("limit", 100)
                .put("timeout", 0)
                .put("allowed_updates", JSONArray().put("message").put("channel_post"))
            if (cursor != null) payload.put("offset", cursor + 1L)
            val response = apiRequest("getUpdates", payload)
            val updates = response.optJSONArray("result") ?: JSONArray()
            for (index in 0 until updates.length()) {
                val update = updates.optJSONObject(index) ?: continue
                val updateId = update.optLong("update_id", -1L)
                if (updateId < 0L) continue
                val message = update.optJSONObject("channel_post") ?: update.optJSONObject("message")
                val incoming = message?.let(::parseIncoming)
                if (incoming != null) store.acceptUpdate(updateId, incoming, baseline = cursor == null)
                else store.setLastUpdateId(updateId)
            }
            if (cursor == null && updates.length() == 0) store.setLastUpdateId(0L)
            deliverPending(kord, notifications)
            lastError = null
        } catch (error: Exception) {
            lastError = safeError(error)
            RuntimeEventMonitor.warning("Telegram bridge", "Telegram polling failed: " + (lastError ?: "Network/API request failed."))
        } finally {
            polling.set(false)
        }
    }

    private suspend fun cleanupStaleMediaCache() = withContext(Dispatchers.IO) {
        val directory = File(cacheDir, "telegram-bridge-media")
        val cutoff = System.currentTimeMillis() - MEDIA_CACHE_RETENTION_MS
        directory.listFiles()?.forEach { file ->
            if (file.isFile && file.lastModified() < cutoff) file.delete()
        }
        if (directory.isDirectory && directory.listFiles()?.isEmpty() == true) directory.delete()
    }

    private suspend fun deliverPending(kord: Kord, notifications: NotificationCommandPort) {
        for (item in store.pending().take(MAX_DELIVERIES_PER_POLL)) {
            val bridge = store.bridges(item.guildId).firstOrNull { it.id == item.bridgeId }
            if (bridge == null) {
                store.markDelivered(item.id)
                continue
            }

            val allowedRoleIds = bridge.roleId?.let(::listOf).orEmpty()
            val content = formatDeliveryMessage(bridge, item)
            val media = item.media
            if (media == null) {
                val result = notifications.sendOrQueue(
                    kord, item.guildId, bridge.discordChannelId, "telegram", content, allowedRoleIds
                )
                if (result.sent || result.queued) {
                    recordNotification(item, bridge, result.queued)
                    store.markDelivered(item.id)
                } else store.markFailure(item.id, "Discord channel unavailable or send failed.")
                continue
            }

            // Attachments stay in Telegram's own durable queue during Quiet Hours.
            // The shared notification queue is text-only and must not discard media.
            if (notifications.isQuietHoursActive(item.guildId)) {
                recordNotification(item, bridge, queued = true)
                continue
            }

            val download = downloadMedia(media)
            val file = download.file
            if (file != null) {
                try {
                    if (sendWithMedia(kord, bridge, item, file, content)) {
                        recordNotification(item, bridge, queued = false)
                        store.markDelivered(item.id)
                        continue
                    }
                } finally {
                    file.delete()
                }
            }

            val warning = download.note ?: "Discord tidak menerima lampiran."
            val fallback = formatDeliveryMessage(bridge, item, warning)
            val result = notifications.sendOrQueue(
                kord, item.guildId, bridge.discordChannelId, "telegram", fallback, allowedRoleIds
            )
            if (result.sent || result.queued) {
                recordNotification(item, bridge, result.queued, fallback)
                store.markDelivered(item.id)
            } else store.markFailure(item.id, warning)
        }
    }

    private fun formatDeliveryMessage(
        bridge: TelegramBridgeEntry,
        item: TelegramPendingDelivery,
        mediaNote: String? = null
    ): String = buildString {
        bridge.roleId?.let { append("<@&$it>\n") }
        appendLine("📨 **Telegram · " + item.title.replace("@", "@\u200B").take(120) + "**")
        appendLine(item.text.take(1300))
        if (!mediaNote.isNullOrBlank()) appendLine("⚠️ Media: " + mediaNote.take(220))
        appendLine()
        val time = item.publishedAt / 1000L
        appendLine("Diterbitkan: <t:$time:F> · <t:$time:R>")
        if (!item.publicUrl.isNullOrBlank()) appendLine(item.publicUrl)
    }.take(1900)

    private suspend fun sendWithMedia(
        kord: Kord,
        bridge: TelegramBridgeEntry,
        item: TelegramPendingDelivery,
        file: File,
        content: String
    ): Boolean = runCatching {
        val guild = kord.getGuild(Snowflake(item.guildId))
        val channel = guild.getChannel(Snowflake(bridge.discordChannelId)) as? GuildMessageChannel
            ?: return@runCatching false
        channel.createMessage {
            this.content = content.take(1900)
            allowedMentions {
                bridge.roleId?.takeIf { ROLE_ID_PATTERN.matches(it) }
                    ?.let { roles.add(Snowflake(it)) }
            }
            addFile(file.name, ChannelProvider(file.length()) {
                file.inputStream().toByteReadChannel(Dispatchers.IO)
            })
        }
        true
    }.onFailure { error ->
        RuntimeEventMonitor.warning("Telegram bridge", "Attachment forwarding failed: " + safeError(error))
    }.getOrDefault(false)

    private suspend fun downloadMedia(media: TelegramMediaAttachment): MediaDownloadResult {
        if (media.fileSize != null && media.fileSize > MAX_MEDIA_BYTES) {
            return MediaDownloadResult(null, "Fail melebihi had pindahan 20 MiB.")
        }

        return try {
            val token = tokenStore.readToken()
                ?: throw IllegalStateException("Telegram bot token belum disimpan.")
            val result = apiRequest("getFile", JSONObject().put("file_id", media.fileId))
                .optJSONObject("result") ?: throw IllegalStateException("Telegram tidak memulangkan maklumat fail.")
            val filePath = result.optString("file_path")
            require(FILE_PATH_PATTERN.matches(filePath) && filePath.split('/').none { it == ".." }) {
                "Telegram file path tidak sah."
            }
            val declaredSize = result.optLong("file_size", media.fileSize ?: -1L)
            if (declaredSize > MAX_MEDIA_BYTES) {
                return MediaDownloadResult(null, "Fail melebihi had pindahan 20 MiB.")
            }

            val tempDirectory = File(cacheDir, "telegram-bridge-media")
            if (!tempDirectory.exists() && !tempDirectory.mkdirs()) {
                throw IllegalStateException("Folder cache media tidak dapat disediakan.")
            }
            val target = File.createTempFile("telegram-media-", ".upload", tempDirectory)
            try {
                withContext(Dispatchers.IO) {
                    val request = Request.Builder()
                        .url("$API_ROOT/file/bot$token/$filePath")
                        .get()
                        .build()
                    http.newCall(request).execute().use { response ->
                        if (!response.isSuccessful) {
                            throw IllegalStateException("Telegram media download HTTP " + response.code)
                        }
                        val body = response.body ?: throw IllegalStateException("Telegram media response kosong.")
                        if (body.contentLength() > MAX_MEDIA_BYTES) throw MediaTooLargeException()
                        body.byteStream().use { input ->
                            FileOutputStream(target).use { output ->
                                val buffer = ByteArray(DEFAULT_BUFFER_SIZE)
                                var total = 0L
                                while (true) {
                                    val count = input.read(buffer)
                                    if (count < 0) break
                                    total += count
                                    if (total > MAX_MEDIA_BYTES) throw MediaTooLargeException()
                                    output.write(buffer, 0, count)
                                }
                                output.flush()
                                output.fd.sync()
                            }
                        }
                    }
                }
                if (target.length() <= 0L) throw IllegalStateException("Telegram media file kosong.")
                val safeName = safeFileName(media.fileName, "telegram-media.bin")
                val renamed = File(tempDirectory, UUID.randomUUID().toString() + "-" + safeName)
                if (!target.renameTo(renamed)) {
                    target.delete()
                    throw IllegalStateException("Fail media sementara tidak dapat dinamakan.")
                }
                MediaDownloadResult(renamed, null)
            } catch (error: Exception) {
                target.delete()
                throw error
            }
        } catch (_: MediaTooLargeException) {
            MediaDownloadResult(null, "Fail melebihi had pindahan 20 MiB.")
        } catch (error: Exception) {
            RuntimeEventMonitor.warning("Telegram bridge", "Media download failed: " + safeError(error))
            MediaDownloadResult(null, safeError(error))
        }
    }

    private fun parseIncoming(message: JSONObject): TelegramIncomingMessage? {
        val chat = message.optJSONObject("chat") ?: return null
        val chatId = chat.optString("id").takeIf { it.isNotBlank() } ?: return null
        val chatType = chat.optString("type")
        if (chatType !in CHAT_TYPES) return null
        val messageId = message.optLong("message_id", 0L)
        if (messageId <= 0L) return null
        val publishedAt = message.optLong("date", 0L).takeIf { it > 0L }?.times(1000L)
            ?: System.currentTimeMillis()
        val attachment = parseMediaAttachment(message, messageId)
        val rawText = message.optString("text").ifBlank { message.optString("caption") }
        val content = rawText
            .ifBlank { attachment?.let { it.label + " daripada Telegram" } ?: "Kemas kini baru daripada Telegram." }
            .replace("@", "@\u200B")
            .take(1300)
        val username = chat.optString("username").takeIf { it.isNotBlank() }
        val publicUrl = username?.let { "https://t.me/" + it + "/" + messageId }
        return TelegramIncomingMessage(
            chatId = chatId,
            title = chat.optString("title").ifBlank { username ?: chatId },
            username = username,
            chatType = chatType,
            messageId = messageId,
            publishedAt = publishedAt,
            text = content,
            publicUrl = publicUrl,
            media = attachment
        )
    }

    private fun parseMediaAttachment(message: JSONObject, messageId: Long): TelegramMediaAttachment? {
        var media: JSONObject? = null
        var label = ""
        var fallbackName = "telegram-$messageId.bin"

        val photos = message.optJSONArray("photo")
        if (photos != null && photos.length() > 0) {
            for (index in 0 until photos.length()) {
                val candidate = photos.optJSONObject(index) ?: continue
                if (media == null || candidate.optLong("file_size") >= media.optLong("file_size")) {
                    media = candidate
                }
            }
            label = "📷 Photo"
            fallbackName = "telegram-$messageId.jpg"
        } else {
            val keys = listOf(
                Triple("video", "🎬 Video", "telegram-$messageId.mp4"),
                Triple("animation", "🎞️ Animation", "telegram-$messageId.mp4"),
                Triple("document", "📎 Document", "telegram-$messageId.bin"),
                Triple("audio", "🎵 Audio", "telegram-$messageId.mp3"),
                Triple("voice", "🎙️ Voice message", "telegram-$messageId.ogg"),
                Triple("video_note", "🎥 Video note", "telegram-$messageId.mp4"),
                Triple("sticker", "🧩 Sticker", "telegram-$messageId.webp")
            )
            for ((key, candidateLabel, candidateName) in keys) {
                val candidate = message.optJSONObject(key)
                if (candidate != null) {
                    media = candidate
                    label = candidateLabel
                    fallbackName = if (key == "sticker") {
                        when {
                            candidate.optBoolean("is_animated") -> "telegram-$messageId.tgs"
                            candidate.optBoolean("is_video") -> "telegram-$messageId.webm"
                            else -> candidateName
                        }
                    } else candidateName
                    break
                }
            }
        }

        val value = media ?: return null
        val fileId = value.optString("file_id").takeIf { it.isNotBlank() } ?: return null
        val providedName = value.optString("file_name").takeIf { it.isNotBlank() } ?: fallbackName
        return TelegramMediaAttachment(
            fileId = fileId,
            fileName = safeFileName(providedName, fallbackName),
            mimeType = value.optString("mime_type").takeIf { it.isNotBlank() },
            fileSize = value.optLong("file_size").takeIf { it > 0L },
            label = label.ifBlank { "📎 Media" }
        )
    }

    private fun safeFileName(value: String, fallback: String): String = value
        .replace(Regex("""[\\/:*?"<>|\u0000-\u001F]"""), "_")
        .replace(Regex("\\s+"), " ")
        .trim()
        .take(100)
        .ifBlank { fallback }

    private data class MediaDownloadResult(val file: File?, val note: String?)

    private class MediaTooLargeException : IllegalStateException("Telegram media exceeds 20 MiB.")

    private fun normalizeSource(input: String): String {
        val raw = input.trim()
        require(raw.isNotBlank() && raw.length <= 160) { "Masukkan Telegram @username, link t.me atau Chat ID." }
        if (raw.matches(Regex("^-?[0-9]{5,20}$"))) return raw
        val value = if (raw.startsWith("http://") || raw.startsWith("https://")) {
            val uri = runCatching { URI(raw) }.getOrNull() ?: throw IllegalArgumentException("Link Telegram tidak sah.")
            require(uri.scheme == "https" && uri.host?.lowercase() in setOf("t.me", "www.t.me", "telegram.me", "www.telegram.me")) {
                "Hanya link awam t.me atau telegram.me disokong."
            }
            val part = uri.path.orEmpty().trim('/').split('/').firstOrNull().orEmpty()
            require(part.isNotBlank() && !part.startsWith("+") && part != "joinchat") {
                "Invite link peribadi tidak boleh di-resolve terus. Guna /notify telegram discover."
            }
            part
        } else raw.removePrefix("@")
        require(Regex("^[A-Za-z0-9_]{5,32}$").matches(value)) { "Username Telegram tidak sah." }
        return "@" + value
    }

    private suspend fun apiRequest(method: String, payload: JSONObject): JSONObject = withContext(Dispatchers.IO) {
        val token = tokenStore.readToken() ?: throw IllegalStateException("Telegram bot token belum disimpan.")
        val request = Request.Builder()
            .url(API_ROOT + "/bot" + token + "/" + method)
            .header("Content-Type", "application/json")
            .post(payload.toString().toRequestBody(JSON_MEDIA))
            .build()
        http.newCall(request).execute().use { response ->
            val body = JSONObject(response.body?.string().orEmpty().ifBlank { "{}" })
            if (!response.isSuccessful || !body.optBoolean("ok")) {
                val description = body.optString("description").take(140)
                throw IllegalStateException(
                    if (description.isBlank()) "Telegram API HTTP " + response.code else description
                )
            }
            body
        }
    }

    private suspend fun requireManageGuild(event: GuildChatInputCommandInteractionCreateEvent): Boolean {
        val guild = event.interaction.getGuild()
        val member = runCatching { guild.getMember(event.interaction.user.id) }.getOrNull()
        if (member == null || Permission.ManageGuild !in member.getPermissions()) {
            event.interaction.respondEphemeral {
                content = "❌ Perintah ini memerlukan permission **Manage Server**."
            }
            return false
        }
        return true
    }

    private fun recordNotification(
        item: TelegramPendingDelivery,
        bridge: TelegramBridgeEntry,
        queued: Boolean,
        body: String = item.text.ifBlank { item.media?.label.orEmpty() }
    ) {
        runCatching {
            notificationFeed.record(
                platform = "telegram",
                title = item.title,
                body = body,
                source = item.title,
                url = item.publicUrl,
                publishedAt = item.publishedAt,
                key = item.chatId + ":" + item.messageId,
                guildId = item.guildId,
                channelId = bridge.discordChannelId,
                queued = queued
            )
        }.onFailure { error ->
            Log.w(TAG, "Could not persist a Telegram notification card.", error)
        }
    }

    private fun safeError(error: Throwable): String {
        return error.message.orEmpty()
            .replace(Regex("bot[0-9]+:[A-Za-z0-9_-]+"), "bot<redacted>")
            .take(180)
            .ifBlank { "Network/API request failed." }
    }

    private companion object {
        const val TAG = "KirinBotsTelegram"
        const val API_ROOT = "https://api.telegram.org"
        const val MAX_DELIVERIES_PER_POLL = 20
        const val MAX_MEDIA_BYTES = 20L * 1024L * 1024L
        const val MEDIA_CACHE_RETENTION_MS = 24L * 60L * 60L * 1000L
        val CHAT_TYPES = setOf("channel", "group", "supergroup")
        val FILE_PATH_PATTERN = Regex("^[A-Za-z0-9_./-]{1,512}$")
        val ROLE_ID_PATTERN = Regex("^[0-9]{17,20}$")
        val JSON_MEDIA = "application/json; charset=utf-8".toMediaType()
    }
}
