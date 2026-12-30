package com.lanzkila.kirinbots.runtime

import android.content.Context
import android.os.Build
import dev.kord.common.entity.Snowflake
import dev.kord.core.Kord
import dev.kord.core.behavior.interaction.respondEphemeral
import dev.kord.core.behavior.interaction.respondPublic
import dev.kord.core.behavior.interaction.response.respond
import dev.kord.core.entity.interaction.SubCommand
import dev.kord.core.event.interaction.GuildChatInputCommandInteractionCreateEvent
import dev.kord.rest.builder.interaction.ChatInputCreateBuilder
import dev.kord.rest.builder.interaction.attachment
import dev.kord.rest.builder.interaction.string
import dev.kord.rest.builder.interaction.subCommand
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.MultipartBody
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import org.json.JSONObject
import java.io.File
import java.net.URI
import java.util.concurrent.TimeUnit
import java.util.zip.ZipEntry
import java.util.zip.ZipOutputStream
import java.io.FileOutputStream

/** Owner dashboard, manual backup and server-scoped config transfer. */
class OwnerCommandPort(context: Context, private val discordToken: String) {
    private val appContext = context.applicationContext
    private val configs = ServerConfigTransferStore(appContext)
    private val http = OkHttpClient.Builder()
        .callTimeout(90, TimeUnit.SECONDS)
        .connectTimeout(10, TimeUnit.SECONDS)
        .readTimeout(60, TimeUnit.SECONDS)
        .followRedirects(false)
        .followSslRedirects(false)
        .build()

    suspend fun register(kord: Kord, guildId: Snowflake, existing: MutableSet<String>) {
        suspend fun add(name: String, description: String, builder: ChatInputCreateBuilder.() -> Unit = {}) {
            if (name !in existing) {
                kord.createGuildChatInputCommand(guildId, name, description, builder)
                existing += name
            }
        }
        add("owner", "Owner dashboard KirinBots Android")
        add("status", "Semak status runtime dan health bot")
        add("changelog", "Lihat perubahan ciri KirinBots Android")
        add("backup", "Buat backup konfigurasi server ini sebagai ZIP")
        add("bot", "Owner console KirinBots Android") {
            subCommand("diagnostics", "Lihat diagnostik dan log runtime")
            subCommand("cleanup", "Periksa notification queue dan temporary voice")
            subCommand("cache", "Lihat penggunaan memori runtime")
            subCommand("reload", "Segarkan queue dan state runtime yang selamat")
        }
        add("config", "Export atau import konfigurasi server") {
            subCommand("export", "Hantar fail JSON konfigurasi server")
            subCommand("import", "Import config daripada fail JSON") {
                attachment("file", "Fail JSON daripada /server config export") { required = true }
            }
        }
    }

    suspend fun handle(
        event: GuildChatInputCommandInteractionCreateEvent,
        kord: Kord,
        notifications: NotificationCommandPort,
        guildIds: Iterable<Snowflake>,
        advanced: AdvancedCommandPort
    ): Boolean {
        val interaction = event.interaction
        val rootName = interaction.command.legacyFamilyRootName()
        if (rootName !in ROOTS) return false
        val guild = interaction.getGuild()
        val isServerOwner = guild.ownerId == interaction.user.id

        when (rootName) {
            "status" -> {
                val snapshot = BotRuntimeState.snapshot.value
                val entries = RuntimeEventMonitor.entries.value
                val errors = entries.count {
                    it.severity == RuntimeLogSeverity.ERROR || it.severity == RuntimeLogSeverity.FATAL
                }
                val warnings = entries.count { it.severity == RuntimeLogSeverity.WARNING }
                val uptimeSeconds = snapshot.runtimeStartedAtMillis?.let {
                    ((System.currentTimeMillis() - it).coerceAtLeast(0L) / 1000L)
                } ?: 0L
                interaction.respondPublic {
                    content = "## KirinBots Runtime Status\n" +
                        "State: **" + snapshot.state.name + "**\n" +
                        "Bot: " + (snapshot.botName ?: "Not connected") + "\n" +
                        "Servers: " + snapshot.serverCount + "\n" +
                        "Uptime: " + formatUptime(uptimeSeconds) + "\n" +
                        "Warnings: " + warnings + " · Errors: " + errors + "\n" +
                        "Android: " + Build.VERSION.RELEASE
                }
                return true
            }
            "changelog" -> {
                interaction.respondEphemeral {
                    content = listOf(
                        "## KirinBots Android · Changelog",
                        "**Runtime** — Local Kord runtime, foreground service and encrypted Discord token.",
                        "**Community** — Moderation, AutoMod, suggestions, private tickets, role menus and leveling.",
                        "**Anime** — AniList search, random anime, watchlist, season schedule, studio, manga, staff and episode reminders.",
                        "**Feeds** — AniList, MAL, YouTube, GitHub, Twitch, generic RSS/RSSHub and Telegram bridge.",
                        "**Advanced** — Gemini AI, temporary voice channel, server stats and moderation case management.",
                        "**Music** — Queue, player, playlists, favourites, history, DJ settings and voice session persistence.",
                        "**Data** — Manual ZIP backup and server-scoped config export/import."
                    ).joinToString("\n")
                }
                return true
            }
            "owner" -> {
                if (!isServerOwner) {
                    interaction.respondEphemeral { content = "Owner dashboard hanya untuk pemilik server ini." }
                    return true
                }
                val entries = RuntimeEventMonitor.entries.value
                val errors = entries.count {
                    it.severity == RuntimeLogSeverity.ERROR || it.severity == RuntimeLogSeverity.FATAL
                }
                val runtime = Runtime.getRuntime()
                val used = (runtime.totalMemory() - runtime.freeMemory()) / 1024L / 1024L
                interaction.respondEphemeral {
                    content = "## KirinBots Owner Dashboard\n" +
                        "Bot: **" + (BotRuntimeState.snapshot.value.botName ?: "Not connected") + "**\n" +
                        "Servers: **" + guildIds.count() + "**\n" +
                        "Runtime events: **" + entries.size + "** · Errors: **" + errors + "**\n" +
                        "Memory used: **" + used + " MB**\n" +
                        "Console: /bot tools diagnostics, /bot tools cleanup, /bot tools cache, /bot tools reload\n" +
                        "Data tools: /bot backup, /server config export, /server config import"
                }
                return true
            }
            "bot" -> {
                if (!isServerOwner) {
                    interaction.respondEphemeral { content = "Owner console hanya untuk pemilik server ini." }
                    return true
                }
                when (interaction.command.legacyFamilySubCommandName()) {
                    "diagnostics" -> {
                        val entries = RuntimeEventMonitor.entries.value.takeLast(12)
                        val details = entries.joinToString("\n") { entry ->
                            val icon = when (entry.severity) {
                                RuntimeLogSeverity.INFO -> "INFO"
                                RuntimeLogSeverity.WARNING -> "WARN"
                                RuntimeLogSeverity.ERROR, RuntimeLogSeverity.FATAL -> "ERROR"
                            }
                            icon + " [" + entry.source + "] " + entry.message
                        }.ifBlank { "Health log belum tersedia." }
                        interaction.respondEphemeral {
                            content = ("## Owner Diagnostics\n" +
                                "Runtime: " + BotRuntimeState.snapshot.value.state.name + "\n" +
                                "Android: " + Build.VERSION.RELEASE + "\n\n" + details).take(1900)
                        }
                    }
                    "cache" -> {
                        val runtime = Runtime.getRuntime()
                        val used = (runtime.totalMemory() - runtime.freeMemory()) / 1024L / 1024L
                        interaction.respondEphemeral {
                            content = "## Runtime Memory\n" +
                                "Used: **" + used + " MB**\n" +
                                "Allocated: **" + runtime.totalMemory() / 1024L / 1024L + " MB**\n" +
                                "Maximum: **" + runtime.maxMemory() / 1024L / 1024L + " MB**\n" +
                                "Event buffer: **" + RuntimeEventMonitor.entries.value.size + "** entries."
                        }
                    }
                    "cleanup" -> {
                        val guildList = guildIds.toList()
                        notifications.poll(kord)
                        advanced.restoreTemporaryChannels(kord, guildList)
                        interaction.respondEphemeral {
                            content = "Safe cleanup selesai. Notification queue diperiksa dan temporary voice kosong dibersihkan."
                        }
                    }
                    "reload" -> {
                        notifications.poll(kord)
                        interaction.respondEphemeral {
                            content = "Persistent stores dibaca terus daripada fail semasa digunakan; tiada cache config lama untuk reload. Notification queue telah diperiksa semula."
                        }
                    }
                    else -> interaction.respondEphemeral {
                        content = "Gunakan /bot tools diagnostics, cleanup, cache atau reload."
                    }
                }
                return true
            }
            "backup" -> {
                if (!isServerOwner) {
                    interaction.respondEphemeral { content = "Backup penuh hanya untuk pemilik server ini." }
                    return true
                }
                val response = interaction.deferEphemeralResponse()
                var file: File? = null
                try {
                    val backupFile = createServerBackup(interaction.guildId.toString())
                    file = backupFile
                    if (backupFile.length() > MAX_UPLOAD_BYTES) {
                        response.respond {
                            content = "Backup konfigurasi server bersaiz " + formatBytes(backupFile.length()) +
                                " dan melebihi had attachment 8 MiB."
                        }
                    } else {
                        val sent = upload(interaction.channelId.toString(), backupFile,
                            "Server-scoped KirinBots backup. Token, API keys, personal watchlists and other servers are excluded.")
                        response.respond {
                            content = if (sent) "Backup konfigurasi server dihantar: " + backupFile.name + " · " + formatBytes(backupFile.length())
                            else "Backup ZIP dibuat tetapi Discord gagal menerima attachment. Cuba semula."
                        }
                    }
                } catch (error: Exception) {
                    RuntimeEventMonitor.warning("Backup", "Could not create or upload server backup.", error)
                    response.respond { content = "Backup gagal: " + safe(error.message ?: "unknown error") }
                } finally {
                    file?.delete()
                }
                return true
            }
            "config" -> {
                if (dev.kord.common.entity.Permission.ManageGuild !in interaction.permissions) {
                    interaction.respondEphemeral { content = "Config transfer memerlukan permission Manage Server." }
                    return true
                }
                when (interaction.command.legacyFamilySubCommandName()) {
                    "export" -> {
                        val response = interaction.deferEphemeralResponse()
                        var file: File? = null
                        try {
                            val exportFile = configs.export(interaction.guildId.toString())
                            file = exportFile
                            if (exportFile.length() > MAX_UPLOAD_BYTES) {
                                response.respond { content = "Config export terlalu besar untuk Discord attachment." }
                            } else {
                                val sent = upload(interaction.channelId.toString(), exportFile,
                                    "KirinBots server config export. Credentials and tokens are not included.")
                                response.respond {
                                    content = if (sent) "Config server diexport: " + exportFile.name
                                    else "Gagal menghantar config. Cuba semula."
                                }
                            }
                        } catch (error: Exception) {
                            response.respond { content = "Config export gagal: " + safe(error.message ?: "unknown error") }
                        } finally {
                            file?.delete()
                        }
                    }
                    "import" -> {
                        val attachment = interaction.command.attachments["file"]
                        val url = attachment?.url ?: interaction.command.strings["url"]?.trim().orEmpty()
                        val fileName = attachment?.filename
                        val response = interaction.deferEphemeralResponse()
                        try {
                            require(fileName == null || fileName.lowercase().endsWith(".json")) {
                                "Pilih fail .json yang diexport oleh Kirin Bot."
                            }
                            val payload = downloadConfig(url)
                            val count = configs.import(interaction.guildId.toString(), payload)
                            response.respond {
                                content = "Config berjaya diimport. " + count +
                                    " data store server dikemaskini; credential dan token tidak disentuh."
                            }
                        } catch (error: Exception) {
                            response.respond { content = "Config import gagal: " + safe(error.message ?: "URL atau format tidak sah.") }
                        }
                    }
                    else -> interaction.respondEphemeral {
                        content = "Gunakan /server config export atau /server config import file:<JSON>."
                    }
                }
                return true
            }
        }
        return false
    }

    private suspend fun createServerBackup(guildId: String): File = withContext(Dispatchers.IO) {
        val json = configs.export(guildId)
        val zip = File(appContext.cacheDir, "kirinbots-server-backup-" + guildId + "-" +
            System.currentTimeMillis() + ".zip")
        try {
            ZipOutputStream(FileOutputStream(zip)).use { output ->
                output.putNextEntry(ZipEntry(json.name))
                json.inputStream().use { input -> input.copyTo(output) }
                output.closeEntry()
            }
        } finally {
            json.delete()
        }
        zip
    }

    private suspend fun downloadConfig(raw: String): JSONObject = withContext(Dispatchers.IO) {
        val uri = runCatching { URI(raw) }.getOrNull()
            ?: throw IllegalArgumentException("URL tidak sah.")
        val host = uri.host?.lowercase()
            ?: throw IllegalArgumentException("URL tiada host.")
        require(uri.scheme.equals("https", true) && uri.userInfo == null && uri.port in setOf(-1, 443)) {
            "Import hanya menerima HTTPS URL awam."
        }
        require(!isPrivateHost(host)) { "Alamat localhost atau rangkaian peribadi tidak dibenarkan." }
        val request = Request.Builder()
            .url(raw)
            .header("Accept", "application/json")
            .get()
            .build()
        http.newCall(request).execute().use { response ->
            require(response.isSuccessful && response.request.url.scheme == "https") {
                "Tidak dapat memuat turun config JSON."
            }
            val bytes = response.body?.bytes() ?: throw IllegalArgumentException("Config kosong.")
            require(bytes.size in 1..MAX_CONFIG_BYTES) { "Config mesti tidak melebihi 2 MiB." }
            JSONObject(String(bytes, Charsets.UTF_8))
        }
    }

    private fun isPrivateHost(host: String): Boolean {
        if (host == "localhost" || host.endsWith(".localhost") || host.endsWith(".local") ||
            host.endsWith(".internal") || host.endsWith(".test") || host.endsWith(".invalid")
        ) return true
        if (host.matches(Regex("^(10\\.|127\\.|192\\.168\\.|169\\.254\\.).*"))) return true
        if (host.matches(Regex("^172\\.(1[6-9]|2[0-9]|3[01])\\..*"))) return true
        if (host == "0.0.0.0" || host == "::1") return true
        return false
    }

    private suspend fun upload(channelId: String, file: File, caption: String): Boolean =
        withContext(Dispatchers.IO) {
            val payload = JSONObject().put("content", caption.take(1800)).toString()
                .toRequestBody("application/json; charset=utf-8".toMediaType())
            val body = MultipartBody.Builder()
                .setType(MultipartBody.FORM)
                .addFormDataPart("payload_json", null, payload)
                .addFormDataPart(
                    "files[0]",
                    file.name,
                    file.readBytes().toRequestBody("application/octet-stream".toMediaType())
                )
                .build()
            val request = Request.Builder()
                .url(DISCORD_API + "/channels/" + channelId + "/messages")
                .header("Authorization", "Bot " + discordToken)
                .post(body)
                .build()
            http.newCall(request).execute().use { it.isSuccessful }
        }

    private fun formatUptime(seconds: Long): String {
        val days = seconds / 86400
        val hours = (seconds % 86400) / 3600
        val minutes = (seconds % 3600) / 60
        return listOfNotNull(
            days.takeIf { it > 0 }?.let { it.toString() + "d" },
            hours.takeIf { it > 0 }?.let { it.toString() + "h" },
            minutes.toString() + "m"
        ).joinToString(" ")
    }

    private fun formatBytes(bytes: Long): String =
        if (bytes < 1024L * 1024L) bytes.toString() + " B"
        else String.format(java.util.Locale.US, "%.1f MiB", bytes / 1024.0 / 1024.0)

    private fun safe(value: String): String = RuntimeEventMonitor.sanitize(value).take(180)

    private companion object {
        const val MAX_UPLOAD_BYTES = 8L * 1024L * 1024L
        const val MAX_CONFIG_BYTES = 2 * 1024 * 1024
        const val DISCORD_API = "https://discord.com/api/v10"
        val ROOTS = setOf("owner", "status", "changelog", "backup", "bot", "config")
    }
}
