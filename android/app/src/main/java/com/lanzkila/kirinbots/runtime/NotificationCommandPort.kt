package com.lanzkila.kirinbots.runtime

import android.util.Log
import dev.kord.common.entity.Permission
import dev.kord.common.entity.Snowflake
import dev.kord.core.Kord
import dev.kord.core.behavior.channel.createMessage
import dev.kord.core.behavior.interaction.respondEphemeral
import dev.kord.core.entity.channel.GuildMessageChannel
import dev.kord.core.entity.interaction.SubCommand
import dev.kord.core.event.interaction.GuildChatInputCommandInteractionCreateEvent
import dev.kord.rest.builder.interaction.ChatInputCreateBuilder
import dev.kord.rest.builder.interaction.string
import dev.kord.rest.builder.interaction.subCommand
import dev.kord.rest.builder.message.allowedMentions
import java.time.LocalTime
import java.time.ZoneId
import java.time.format.DateTimeFormatter

/** Android-local notification queue, quiet hours and delivery retry port. */
class NotificationCommandPort(context: android.content.Context) {
    private val store = NotificationDataStore(context.applicationContext)

    suspend fun register(kord: Kord, guildId: Snowflake, existingNames: MutableSet<String>) {
        suspend fun add(name: String, description: String, builder: ChatInputCreateBuilder.() -> Unit = {}) {
            if (name !in existingNames) {
                kord.createGuildChatInputCommand(guildId, name, description, builder)
                existingNames += name
            }
        }
        add("quiet", "Tetapkan waktu senyap untuk notifikasi") {
            subCommand("status", "Lihat status Quiet Hours dan queue")
            subCommand("set", "Simpan masa mula, tamat dan timezone") {
                string("start", "Masa mula HH:MM") { required = true; minLength = 5; maxLength = 5 }
                string("end", "Masa tamat HH:MM") { required = true; minLength = 5; maxLength = 5 }
                string("timezone", "Timezone IANA; default Asia/Kuala_Lumpur") {
                    required = false
                    maxLength = 64
                }
            }
            subCommand("off", "Matikan Quiet Hours")
            subCommand("flush", "Paksa hantar notifikasi tertunda")
        }
        add("notiftest", "Hantar atau queue contoh notifikasi") {
            string("source", "Sumber contoh") {
                required = true
                choice("AniList", "anilist")
                choice("MyAnimeList", "mal")
                choice("YouTube", "youtube")
                choice("Twitch", "twitch")
                choice("GitHub", "github")
                choice("TikTok", "tiktok")
                choice("Instagram", "instagram")
                choice("Bluesky", "bluesky")
                choice("Mastodon", "mastodon")
                choice("Medium", "medium")
                choice("Tumblr", "tumblr")
                choice("Substack", "substack")
                choice("RSS / Atom", "rss")
                choice("Telegram", "telegram")
            }
        }
        add("sources", "Semak status notification queue")
    }

    suspend fun handle(event: GuildChatInputCommandInteractionCreateEvent, kord: Kord): Boolean {
        val interaction = event.interaction
        val command = interaction.command
        val guildId = interaction.guildId.toString()

        when (command.legacyFamilyRootName()) {
            "quiet" -> {
                when (command.legacyFamilySubCommandName()) {
                    "status" -> {
                        val quiet = store.quietHours(guildId)
                        interaction.respondEphemeral {
                            content = "🌙 **Quiet Hours: " + (if (quiet.enabled) "ON" else "OFF") + "**\n" +
                                "Masa: `" + quiet.start + " → " + quiet.end + "` (" + quiet.timeZone + ")\n" +
                                "Queue: **" + store.pendingCount(guildId) + "** pending · retention 48 jam."
                        }
                    }
                    "set" -> {
                        if (!requireManageGuild(event)) return true
                        val start = parseTime(command.strings["start"])
                        val end = parseTime(command.strings["end"])
                        if (start == null || end == null || start == end) {
                            interaction.respondEphemeral {
                                content = "Masa tidak sah. Gunakan HH:MM antara 00:00–23:59 dan masa mula/tamat mesti berbeza."
                            }
                            return true
                        }
                        val previous = store.quietHours(guildId)
                        val zoneName = command.strings["timezone"]?.trim()?.takeIf { it.isNotEmpty() }
                            ?: previous.timeZone
                        val zone = runCatching { ZoneId.of(zoneName) }.getOrNull()
                        if (zone == null) {
                            interaction.respondEphemeral {
                                content = "Timezone tidak sah. Contoh: `Asia/Kuala_Lumpur`, `Asia/Tokyo`, `UTC`."
                            }
                            return true
                        }
                        store.setQuietHours(guildId, NotificationQuietHours(true, start, end, zone.id))
                        interaction.respondEphemeral {
                            content = "✅ Quiet Hours disimpan: `" + start + " → " + end + "` (" + zone.id + ").\n" +
                                "Notifikasi akan disimpan dan dihantar semula selepas waktu senyap tamat."
                        }
                    }
                    "off" -> {
                        if (!requireManageGuild(event)) return true
                        val previous = store.quietHours(guildId)
                        store.setQuietHours(guildId, previous.copy(enabled = false))
                        interaction.respondEphemeral {
                            content = "✅ Quiet Hours dimatikan. Queue akan dihantar pada pusingan seterusnya."
                        }
                    }
                    "flush" -> {
                        if (!requireManageGuild(event)) return true
                        val result = flushGuild(kord, guildId)
                        interaction.respondEphemeral {
                            content = "✅ Force flush: **" + result.sent + "** dihantar · **" +
                                result.failed + "** gagal · **" + result.expired + "** expired."
                        }
                    }
                    else -> interaction.respondEphemeral {
                        content = "Gunakan /notify quiet status, /notify quiet set, /notify quiet off atau /notify quiet flush."
                    }
                }
                return true
            }

            "notiftest" -> {
                val source = command.strings["source"] ?: "rss"
                val testMessage = "🔔 **Notification Test · " + source.uppercase() + "**\n" +
                    "Mesej ujian KirinBots Android · " + java.time.Instant.now().toString()
                val result = sendOrQueue(kord, guildId, interaction.channelId.toString(), source, testMessage)
                interaction.respondEphemeral {
                    content = when {
                        result.queued -> "✅ Test dimasukkan ke queue Quiet Hours (luput selepas 48 jam)."
                        result.sent -> "✅ Test notification dihantar."
                        else -> "⚠️ Gagal hantar dan gagal simpan ke queue. Semak permission channel dan storan."
                    }
                }
                return true
            }

            "sources" -> {
                val count = store.pendingCount(guildId)
                val log = store.recentLog(guildId, 8).joinToString("\n")
                    .ifBlank { "Belum ada rekod notifikasi." }
                interaction.respondEphemeral {
                    content = "## Notification Queue\nPending: **" + count + "** · retention **48 jam**\n\n" + log
                }
                return true
            }
        }
        return false
    }

    fun isQuietHoursActive(guildId: String): Boolean = isQuiet(store.quietHours(guildId))

    suspend fun sendOrQueue(
        kord: Kord,
        guildId: String,
        channelId: String,
        source: String,
        content: String,
        allowedRoleIds: List<String> = emptyList(),
        allowedUserIds: List<String> = emptyList()
    ): DeliveryResult {
        val roleIds = allowedRoleIds.filter { ROLE_ID_PATTERN.matches(it) }.distinct().take(MAX_ALLOWED_ROLE_PINGS)
        val userIds = allowedUserIds.filter { ROLE_ID_PATTERN.matches(it) }.distinct().take(MAX_ALLOWED_USER_PINGS)
        if (isQuiet(store.quietHours(guildId))) {
            val item = store.enqueue(guildId, channelId, source, content, allowedRoleIds = roleIds, allowedUserIds = userIds)
            return DeliveryResult(false, item != null)
        }
        if (sendNow(kord, guildId, channelId, content, roleIds, userIds)) {
            store.logExternal(guildId, source, "sent", channelId)
            return DeliveryResult(true, false)
        }
        val item = store.enqueue(guildId, channelId, source, content, allowedRoleIds = roleIds, allowedUserIds = userIds)
        return DeliveryResult(false, item != null)
    }

    suspend fun poll(kord: Kord) {
        val expired = store.expire()
        if (expired > 0) Log.i(TAG, "Expired " + expired + " notification queue item(s) after 48 hours.")
        for (guildId in store.guildIds()) {
            if (isQuiet(store.quietHours(guildId))) continue
            flushGuild(kord, guildId)
        }
    }

    private suspend fun flushGuild(kord: Kord, guildId: String): FlushResult {
        val expired = store.expire()
        val due = store.pending(guildId).take(MAX_SEND_PER_FLUSH)
        var sent = 0
        var failed = 0
        for (item in due) {
            if (sendNow(kord, item.guildId, item.channelId, item.content, item.allowedRoleIds, item.allowedUserIds)) {
                store.remove(item.id, "restored")
                sent++
                kotlinx.coroutines.delay(350)
            } else {
                store.markFailure(item.id, "Channel unavailable or message send failed.")
                failed++
            }
        }
        return FlushResult(sent, failed, expired)
    }

    private suspend fun sendNow(
        kord: Kord,
        guildId: String,
        channelId: String,
        content: String,
        allowedRoleIds: List<String> = emptyList(),
        allowedUserIds: List<String> = emptyList()
    ): Boolean = runCatching {
        val guild = kord.getGuild(Snowflake(guildId))
        val channel = guild.getChannel(Snowflake(channelId)) as? GuildMessageChannel
            ?: return@runCatching false
        val safeRoleIds = allowedRoleIds.filter { ROLE_ID_PATTERN.matches(it) }.distinct().take(MAX_ALLOWED_ROLE_PINGS)
        val safeUserIds = allowedUserIds.filter { ROLE_ID_PATTERN.matches(it) }.distinct().take(MAX_ALLOWED_USER_PINGS)
        channel.createMessage {
            this.content = content.take(4000)
            allowedMentions {
                safeRoleIds.forEach { roles.add(Snowflake(it)) }
                safeUserIds.forEach { users.add(Snowflake(it)) }
            }
        }
    }.isSuccess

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

    private fun isQuiet(quiet: NotificationQuietHours): Boolean {
        if (!quiet.enabled) return false
        val zone = runCatching { ZoneId.of(quiet.timeZone) }.getOrNull() ?: return false
        val now = java.time.ZonedDateTime.now(zone).toLocalTime()
        val start = parseTime(quiet.start)?.let(LocalTime::parse) ?: return false
        val end = parseTime(quiet.end)?.let(LocalTime::parse) ?: return false
        return when {
            start == end -> true
            start < end -> !now.isBefore(start) && now.isBefore(end)
            else -> !now.isBefore(start) || now.isBefore(end)
        }
    }

    private fun parseTime(value: String?): String? {
        val raw = value?.trim() ?: return null
        if (!TIME_PATTERN.matches(raw)) return null
        return runCatching {
            LocalTime.parse(raw, DateTimeFormatter.ofPattern("HH:mm"))
                .format(DateTimeFormatter.ofPattern("HH:mm"))
        }.getOrNull()
    }

    data class DeliveryResult(val sent: Boolean, val queued: Boolean)
    data class FlushResult(val sent: Int, val failed: Int, val expired: Int)

    private companion object {
        const val TAG = "KirinBotsNotify"
        const val MAX_SEND_PER_FLUSH = 30
        const val MAX_ALLOWED_ROLE_PINGS = 5
        const val MAX_ALLOWED_USER_PINGS = 10
        val ROLE_ID_PATTERN = Regex("^[0-9]{17,20}$")
        val TIME_PATTERN = Regex("^(?:[01]\\d|2[0-3]):[0-5]\\d$")
    }
}
