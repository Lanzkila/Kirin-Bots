package com.lanzkila.kirinbots.runtime

import android.content.Context
import dev.kord.common.entity.Snowflake
import dev.kord.core.Kord
import dev.kord.core.behavior.interaction.respondEphemeral
import dev.kord.core.entity.interaction.SubCommand
import dev.kord.core.event.interaction.GuildChatInputCommandInteractionCreateEvent
import dev.kord.rest.builder.interaction.integer
import dev.kord.rest.builder.interaction.string
import dev.kord.rest.builder.interaction.subCommand
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import kotlinx.coroutines.withContext
import okhttp3.OkHttpClient
import okhttp3.Request
import org.json.JSONObject
import java.util.concurrent.TimeUnit

/** Global /bot presence parity with Node.js. Owner lookup fails closed and is cached briefly. */
class PresenceCommandPort(
    context: Context,
    private val botToken: String,
    private val manager: DiscordPresenceManager
) {
    private val store = PresenceSettingsStore(context.applicationContext)
    private val http = OkHttpClient.Builder()
        .callTimeout(8, TimeUnit.SECONDS)
        .connectTimeout(4, TimeUnit.SECONDS)
        .readTimeout(4, TimeUnit.SECONDS)
        .followRedirects(false)
        .followSslRedirects(false)
        .build()
    private val ownerMutex = Mutex()

    @Volatile private var cachedOwnerIds: Set<String> = emptySet()
    @Volatile private var ownerCacheExpiresAtMillis = 0L

    suspend fun register(kord: Kord, guildId: Snowflake, existingNames: MutableSet<String>) {
        if ("presence" in existingNames) return
        kord.createGuildChatInputCommand(
            guildId,
            "presence",
            "Tetapkan Discord Activity bot (global semua server)"
        ) {
            subCommand("set", "Tetapkan satu Activity manual") {
                string("type", "Jenis Activity") {
                    required = true
                    choice("Playing", "playing")
                    choice("Listening", "listening")
                    choice("Watching", "watching")
                    choice("Competing", "competing")
                }
                string("text", "Teks yang dipaparkan di bawah nama bot") {
                    required = true
                    minLength = 1
                    maxLength = PresencePolicy.MAX_ACTIVITY_LENGTH
                }
            }
            subCommand("auto", "Hidup atau matikan Auto Presence") {
                string("state", "Keadaan Auto") {
                    required = true
                    choice("ON", "on")
                    choice("OFF", "off")
                }
                integer("interval", "Sela pertukaran idle (30–3600 saat)") {
                    minValue = PresencePolicy.MIN_INTERVAL_SECONDS.toLong()
                    maxValue = PresencePolicy.MAX_INTERVAL_SECONDS.toLong()
                }
            }
            subCommand("status", "Lihat Presence bot sekarang")
            subCommand("reset", "Kembalikan Activity kepada Playing /bot help")
        }
        existingNames += "presence"
    }

    suspend fun handle(event: GuildChatInputCommandInteractionCreateEvent): Boolean {
        val interaction = event.interaction
        if (interaction.command.legacyFamilyRootName() != "presence") return false
        if (!isBotOwner(interaction.user.id.toString())) {
            interaction.respondEphemeral {
                content = "Command /bot presence hanya boleh digunakan oleh pemilik bot."
            }
            return true
        }

        when (interaction.command.legacyFamilySubCommandName()) {
            "set" -> {
                val type = interaction.command.strings["type"].orEmpty()
                val text = interaction.command.strings["text"].orEmpty()
                val activityType = PresenceActivityType.entries.firstOrNull {
                    it.name.equals(type, ignoreCase = true)
                }
                if (activityType == null) {
                    interaction.respondEphemeral { content = "Jenis Activity tidak sah." }
                    return true
                }
                try {
                    store.saveManual(activityType, text)
                    manager.refresh()
                    interaction.respondEphemeral {
                        content = "Presence manual ditetapkan: " + activityType.label +
                            " · " + safeInline(text) +
                            ". Auto rotation dimatikan. Tetapan ini global untuk bot."
                    }
                } catch (error: IllegalArgumentException) {
                    interaction.respondEphemeral {
                        content = safe(error.message ?: "Teks Activity tidak sah.")
                    }
                }
                return true
            }
            "auto" -> {
                val enabled = interaction.command.strings["state"].equals("on", ignoreCase = true)
                val interval = interaction.command.integers["interval"]?.toInt()
                    ?: store.load().intervalSeconds
                try {
                    store.setAuto(enabled, interval)
                    manager.refresh()
                    interaction.respondEphemeral {
                        content = if (enabled) {
                            "Auto Presence ON. Activity idle bertukar setiap $interval saat. " +
                                "Semasa muzik, Voice reconnect atau aktiviti chat, Activity mengikut keadaan sebenar. " +
                                "Tetapan ini global untuk bot."
                        } else {
                            "Auto Presence OFF. Bot kembali menggunakan Activity manual yang terakhir disimpan."
                        }
                    }
                } catch (error: IllegalArgumentException) {
                    interaction.respondEphemeral {
                        content = safe(error.message ?: "Sela Auto Presence tidak sah.")
                    }
                }
                return true
            }
            "status" -> {
                val config = store.load()
                val runtime = BotPresenceUiState.snapshot.value
                val modeLabel = when {
                    config.mode == PresenceMode.MANUAL -> "Manual"
                    runtime.source == "runtime" -> "Auto • " + runtime.runtimeState.name
                    runtime.source == "chat" -> "Auto • Chat • " + runtime.runtimeState.name
                    else -> "Auto • Idle rotation"
                }
                val effective = if (runtime.running) runtime.effective else config.manual
                val rotation = PresencePolicy.AUTO_ACTIVITIES.joinToString(" → ") {
                    it.type.label + ": " + safeInline(it.text)
                }
                val intervalText = if (config.mode == PresenceMode.AUTO) {
                    "Auto rotation: " + config.intervalSeconds + " saat"
                } else {
                    "Auto rotation: OFF"
                }
                interaction.respondEphemeral {
                    content = "Discord Presence • Global Bot\n" +
                        "Mode: $modeLabel\n" +
                        "Activity semasa: " + effective.type.label + " · " +
                        safeInline(effective.text) + "\n" +
                        intervalText + "\n" +
                        "Manual tersimpan: " + config.manual.type.label + " · " +
                        safeInline(config.manual.text) + "\n" +
                        "Rotation idle: $rotation"
                }
                return true
            }
            "reset" -> {
                store.reset()
                manager.refresh()
                interaction.respondEphemeral {
                    content = "Presence direset kepada Playing /bot help. Auto rotation dimatikan."
                }
                return true
            }
            else -> {
                interaction.respondEphemeral { content = "Subcommand Presence tidak dikenali." }
                return true
            }
        }
    }

    private suspend fun isBotOwner(userId: String): Boolean {
        if (!userId.matches(SNOWFLAKE_PATTERN)) return false
        if (System.currentTimeMillis() < ownerCacheExpiresAtMillis) {
            return userId in cachedOwnerIds
        }
        return ownerMutex.withLock {
            if (System.currentTimeMillis() < ownerCacheExpiresAtMillis) {
                return@withLock userId in cachedOwnerIds
            }
            try {
                val request = Request.Builder()
                    .url(APPLICATION_ENDPOINT)
                    .header("Authorization", "Bot " + botToken)
                    .header("Accept", "application/json")
                    .get()
                    .build()
                val ownerIds = withContext(Dispatchers.IO) {
                    http.newCall(request).execute().use { response ->
                        if (!response.isSuccessful) {
                            throw IllegalStateException("Discord application owner lookup failed.")
                        }
                        val body = response.body?.string()
                            ?: throw IllegalStateException("Discord returned an empty application record.")
                        require(body.length <= MAX_APPLICATION_JSON_CHARS) {
                            "Discord application record exceeded the expected size."
                        }
                        PresenceOwnerPolicy.ownerIds(body)
                    }
                }
                cachedOwnerIds = ownerIds
                ownerCacheExpiresAtMillis = System.currentTimeMillis() + OWNER_CACHE_TTL_MILLIS
                userId in ownerIds
            } catch (error: Exception) {
                RuntimeEventMonitor.warning(
                    "Discord Presence",
                    "Bot owner could not be verified; global Presence control was denied.",
                    error
                )
                false
            }
        }
    }

    private fun safe(value: String): String =
        RuntimeEventMonitor.sanitize(value).replace("@", "@\u200B").take(240)

    private fun safeInline(value: String): String =
        safe(value).replace("\u0060", "'").replace("\n", " ").replace("\r", " ")

    private companion object {
        const val APPLICATION_ENDPOINT = "https://discord.com/api/v10/oauth2/applications/@me"
        const val MAX_APPLICATION_JSON_CHARS = 256 * 1024
        const val OWNER_CACHE_TTL_MILLIS = 10 * 60 * 1000L
        val SNOWFLAKE_PATTERN = Regex("^[0-9]{17,20}$")
    }
}

internal object PresenceOwnerPolicy {
    fun ownerIds(applicationJson: String): Set<String> {
        require(applicationJson.length <= 256 * 1024) {
            "Discord application payload is too large."
        }
        val application = JSONObject(applicationJson)
        val result = linkedSetOf<String>()
        application.optJSONObject("owner")
            ?.optString("id")
            ?.takeIf { it.matches(SNOWFLAKE_PATTERN) }
            ?.let(result::add)

        val team = application.optJSONObject("team")
        team?.optString("owner_user_id")
            ?.takeIf { it.matches(SNOWFLAKE_PATTERN) }
            ?.let(result::add)

        val members = team?.optJSONArray("members")
        if (members != null) {
            for (index in 0 until members.length()) {
                val member = members.optJSONObject(index) ?: continue
                val memberId = member.optJSONObject("user")?.optString("id")
                    ?.takeIf { it.matches(SNOWFLAKE_PATTERN) }
                    ?: member.optString("id").takeIf { it.matches(SNOWFLAKE_PATTERN) }
                if (memberId != null) result += memberId
            }
        }
        return result
    }

    private val SNOWFLAKE_PATTERN = Regex("^[0-9]{17,20}$")
}
