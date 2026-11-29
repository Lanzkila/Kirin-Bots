package com.lanzkila.kirinbots.runtime

import android.util.Log
import android.util.Xml
import dev.kord.common.entity.Permission
import dev.kord.common.entity.Snowflake
import dev.kord.core.Kord
import dev.kord.core.behavior.interaction.respondEphemeral
import dev.kord.core.behavior.interaction.response.respond
import dev.kord.core.entity.interaction.SubCommand
import dev.kord.core.event.interaction.GuildChatInputCommandInteractionCreateEvent
import dev.kord.rest.builder.interaction.subCommand
import dev.kord.rest.builder.interaction.role
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.withContext
import okhttp3.OkHttpClient
import okhttp3.Request
import org.xmlpull.v1.XmlPullParser
import org.json.JSONArray
import org.json.JSONObject
import java.io.StringReader
import java.time.Instant
import java.time.ZonedDateTime
import java.time.format.DateTimeFormatter
import java.util.concurrent.TimeUnit

/** MyAnimeList RSS news reader with 48-hour catch-up and per-server cursor. */
class MalNewsPort(context: android.content.Context) {
    private val store = MalNewsDataStore(context.applicationContext)
    private val syncClient = MalNewsSyncClient(context.applicationContext)
    private var lastLocalPollAt = 0L
    private val http = OkHttpClient.Builder()
        .callTimeout(FETCH_TIMEOUT_MS, TimeUnit.MILLISECONDS)
        .connectTimeout(10, TimeUnit.SECONDS)
        .readTimeout(12, TimeUnit.SECONDS)
        .build()

    @Volatile private var polling = false

    suspend fun register(kord: Kord, guildId: Snowflake, existingNames: MutableSet<String>) {
        if ("malnews" in existingNames) return
        kord.createGuildChatInputCommand(guildId, "malnews", "Urus berita MyAnimeList RSS") {
            subCommand("setchannel", "Tetapkan channel berita kepada channel semasa")
            subCommand("removechannel", "Matikan MyAnimeList News")
            subCommand("setrole", "Tetapkan role ping untuk berita MAL") {
                role("role", "Role notifikasi") { required = true }
            }
            subCommand("removerole", "Buang role ping berita MAL")
            subCommand("status", "Semak channel dan artikel terakhir")
            subCommand("sync", "Sync tetapan dan snapshot berita antara platform")
            subCommand("test", "Hantar artikel terbaru sebagai ujian")
        }
        existingNames += "malnews"
    }

    suspend fun handle(
        event: GuildChatInputCommandInteractionCreateEvent,
        kord: Kord,
        notifications: NotificationCommandPort
    ): Boolean {
        if (event.interaction.command.rootName != "malnews") return false
        val sub = (event.interaction.command as? SubCommand)?.name
        val guildId = event.interaction.guildId.toString()
        when (sub) {
            "setchannel" -> {
                if (!requireManageGuild(event)) return true
                store.setChannel(guildId, event.interaction.channelId.toString())
                store.updateCursor(guildId, "baseline_pending", 0L)
                syncClient.pushGuild(guildId)
                event.interaction.respondEphemeral {
                    content = "✅ Channel MAL News disimpan. Artikel semasa akan dijadikan baseline; berita baharu diperiksa setiap 10 minit."
                }
            }
            "setrole" -> {
                if (!requireManageGuild(event)) return true
                val roleId = event.interaction.command.roles["role"]?.id?.toString()
                if (roleId == null) {
                    event.interaction.respondEphemeral { content = "Pilih role yang sah." }
                } else {
                    store.setRole(guildId, roleId)
                    syncClient.pushGuild(guildId)
                    event.interaction.respondEphemeral { content = "✅ Role ping MAL disimpan: <@&$roleId>." }
                }
            }
            "removerole" -> {
                if (!requireManageGuild(event)) return true
                store.setRole(guildId, null)
                syncClient.pushGuild(guildId)
                event.interaction.respondEphemeral { content = "✅ Role ping MAL dibuang." }
            }
            "removechannel" -> {
                if (!requireManageGuild(event)) return true
                store.setChannel(guildId, null)
                syncClient.pushGuild(guildId)
                event.interaction.respondEphemeral { content = "✅ MyAnimeList News dimatikan. Cursor terakhir dikekalkan." }
            }
            "status" -> {
                val settings = store.settings(guildId)
                event.interaction.respondEphemeral {
                    content = "**MAL News channel:** " + (settings.channelId?.let { "<#$it>" } ?: "belum ditetapkan") +
                        "\n**Role ping:** " + (settings.roleId?.let { "<@&$it>" } ?: "tiada") +
                        "\n**Artikel terakhir:** " + (settings.lastGuid?.takeIf { it != "baseline_pending" } ?: "belum direkod") +
                        "\n**Catch-up:** 48 jam · **Poll:** 10 minit."
                }
            }
            "sync" -> {
                if (!requireManageGuild(event)) return true
                val response = event.interaction.deferEphemeralResponse()
                val result = runCatching { syncClient.syncNow() }.getOrNull()
                response.respond {
                    content = if (result == null) {
                        "⚠️ Cloud Sync gagal atau belum dikonfigurasi. Semak Settings → Cloud Sync dan sambungan internet."
                    } else {
                        val loadedAt = result.fetchedAt?.div(1000L)?.let { "<t:$it:R>" } ?: "belum ada snapshot"
                        "✅ Cloud Sync selesai. Data server: **${result.crossPlatformGuilds}** · MAL News server: **${result.syncedGuilds}** · Snapshot: **$loadedAt** · Artikel: **${result.articleCount}**." +
                            if (result.crossPlatformErrors.isNotEmpty()) {
                                " ⚠️ Ralat data: **${result.crossPlatformErrors.size}**."
                            } else {
                                ""
                            }
                    }
                }
            }
            "test" -> {
                if (!requireManageGuild(event)) return true
                val channelId = store.settings(guildId).channelId
                if (channelId == null) {
                    event.interaction.respondEphemeral { content = "Tetapkan channel dahulu melalui /malnews setchannel." }
                    return true
                }
                val response = event.interaction.deferEphemeralResponse()
                val article = runCatching { latestForDelivery().firstOrNull() }.getOrNull()
                if (article == null) {
                    response.respond { content = "❌ Feed MyAnimeList kosong atau tidak dapat dicapai." }
                    return true
                }
                val result = notifications.sendOrQueue(
                    kord, guildId, channelId, "mal", formatMessage(article, test = true),
                    store.settings(guildId).roleId?.let(::listOf).orEmpty()
                )
                response.respond {
                    content = when {
                        result.sent -> "✅ Kad berita ujian dihantar."
                        result.queued -> "✅ Kad berita dimasukkan ke notification queue."
                        else -> "⚠️ Artikel gagal dihantar dan gagal disimpan."
                    }
                }
            }
            else -> event.interaction.respondEphemeral {
                content = "Gunakan /malnews setchannel, removechannel, setrole, removerole, status, sync atau test."
            }
        }
        return true
    }

    suspend fun poll(kord: Kord, notifications: NotificationCommandPort) {
        if (polling) return
        polling = true
        try {
            val cloudConfigured = syncClient.hasConfiguration()
            // If Cloud Sync is configured but auto sync is paused, do not fall back
            // to an independent RSS fetch. Manual /malnews sync remains available.
            if (cloudConfigured && !syncClient.autoSyncEnabled()) return
            if (!cloudConfigured && System.currentTimeMillis() - lastLocalPollAt < POLL_INTERVAL_MS) return
            if (!cloudConfigured) lastLocalPollAt = System.currentTimeMillis()
            if (cloudConfigured) syncClient.synchronizeGuildSettings()
            if (store.guildIds().isEmpty()) return
            val items = latestForDelivery()
            if (items.isEmpty()) return
            val newest = items.first()
            val newestId = itemId(newest)
            val newestTime = newest.publishedAt ?: System.currentTimeMillis()

            for (guildId in store.guildIds()) {
                val settings = store.settings(guildId)
                val channelId = settings.channelId ?: continue
                if (settings.lastGuid == null || settings.lastGuid == "baseline_pending") {
                    store.updateCursor(guildId, newestId, newestTime)
                    syncClient.pushGuild(guildId)
                    continue
                }

                val position = items.indexOfFirst { itemId(it) == settings.lastGuid }
                val candidates = if (position >= 0) {
                    items.take(position)
                } else {
                    val lastSeen = settings.lastSeenAt ?: 0L
                    items.filter { (it.publishedAt ?: 0L) > lastSeen }
                }

                val cutoff = System.currentTimeMillis() - CATCHUP_WINDOW_MS
                val fresh = candidates
                    .filter { it.publishedAt != null && it.publishedAt >= cutoff }
                    .sortedBy { it.publishedAt }

                if (fresh.isEmpty()) {
                    if (settings.lastGuid != newestId && (newestTime < cutoff || position < 0)) {
                        store.updateCursor(guildId, newestId, newestTime)
                        syncClient.pushGuild(guildId)
                    }
                    continue
                }

                for (article in fresh.take(MAX_PER_POLL)) {
                    val link = safeArticleLink(article.link) ?: continue
                    val result = notifications.sendOrQueue(
                        kord, guildId, channelId, "mal", formatMessage(article.copy(link = link)),
                        settings.roleId?.let(::listOf).orEmpty()
                    )
                    if (result.sent || result.queued) {
                        store.updateCursor(guildId, itemId(article), article.publishedAt ?: newestTime)
                        syncClient.pushGuild(guildId)
                        delay(SEND_SPACING_MS)
                    } else {
                        break
                    }
                }
            }
        } catch (error: Exception) {
            RuntimeEventMonitor.warning("MyAnimeList", "RSS feed poll failed.", error)
        } finally {
            polling = false
        }
    }

    private suspend fun latestForDelivery(): List<MalNewsArticle> {
        if (!syncClient.hasConfiguration()) return latest()
        val shared = syncClient.sharedFeed {
            JSONArray().apply {
                latest().forEach { article ->
                    put(JSONObject()
                        .put("title", article.title)
                        .put("link", article.link)
                        .put("guid", article.guid)
                        .put("description", article.description)
                        .put("publishedAt", article.publishedAt))
                }
            }
        }
        return buildList {
            for (index in 0 until shared.length()) {
                val item = shared.optJSONObject(index) ?: continue
                val title = item.optString("title")
                val link = item.optString("link")
                val guid = item.optString("guid").ifBlank { link }
                if (title.isBlank() || link.isBlank() || guid.isBlank()) continue
                add(MalNewsArticle(
                    title = title,
                    link = link,
                    guid = guid,
                    description = item.optString("description"),
                    publishedAt = item.optLong("publishedAt").takeIf { it > 0L }
                ))
            }
        }.sortedByDescending { it.publishedAt ?: 0L }
    }

    private suspend fun latest(): List<MalNewsArticle> = withContext(Dispatchers.IO) {
        val request = Request.Builder()
            .url(FEED_URL)
            .header("Accept", "application/rss+xml, application/xml, text/xml")
            .header("User-Agent", "KirinBots-Android/0.8 (MAL RSS reader)")
            .get()
            .build()
        val xml = http.newCall(request).execute().use { response ->
            val body = response.body?.string().orEmpty()
            if (!response.isSuccessful) throw IllegalStateException("MyAnimeList RSS HTTP " + response.code)
            body
        }
        parseRss(xml).sortedByDescending { it.publishedAt ?: 0L }
    }

    private fun parseRss(xml: String): List<MalNewsArticle> {
        val parser = Xml.newPullParser()
        parser.setFeature(XmlPullParser.FEATURE_PROCESS_DOCDECL, false)
        parser.setInput(StringReader(xml))
        val result = mutableListOf<MalNewsArticle>()
        var current: MutableMap<String, String>? = null
        var event = parser.eventType

        while (event != XmlPullParser.END_DOCUMENT) {
            when (event) {
                XmlPullParser.START_TAG -> {
                    val tag = parser.name?.lowercase().orEmpty()
                    if (tag == "item") {
                        current = linkedMapOf()
                    } else if (current != null && tag in RSS_FIELDS) {
                        val text = runCatching { parser.nextText() }.getOrDefault("")
                        current[tag] = text
                    }
                }
                XmlPullParser.END_TAG -> {
                    if (parser.name.equals("item", ignoreCase = true)) {
                        val data = current
                        if (data != null) {
                            val title = data["title"].orEmpty().trim()
                            val link = data["link"].orEmpty().trim()
                            val guid = data["guid"].orEmpty().trim().ifBlank { link }
                            val description = cleanHtml(data["description"].orEmpty())
                            val published = parseDate(data["pubdate"].orEmpty())
                            if (title.isNotBlank() && link.isNotBlank() && guid.isNotBlank()) {
                                result += MalNewsArticle(title, link, guid, description, published)
                            }
                        }
                        current = null
                    }
                }
            }
            event = parser.next()
        }
        return result
    }

    private fun parseDate(value: String): Long? {
        if (value.isBlank()) return null
        return runCatching {
            ZonedDateTime.parse(value, DateTimeFormatter.RFC_1123_DATE_TIME).toInstant().toEpochMilli()
        }.recoverCatching {
            Instant.parse(value).toEpochMilli()
        }.getOrNull()
    }

    private fun cleanHtml(value: String): String = value
        .replace(Regex("(?is)<script\\b[^>]*>.*?</script>"), " ")
        .replace(Regex("(?is)<style\\b[^>]*>.*?</style>"), " ")
        .replace(Regex("(?i)<br\\s*/?>|</p>"), "\n")
        .replace(Regex("<[^>]+>"), " ")
        .replace("&amp;", "&")
        .replace("&quot;", "\"")
        .replace("&#039;", "'")
        .replace("&nbsp;", " ")
        .replace(Regex("[\\u0000-\\u001f]"), " ")
        .replace(Regex("\\s+"), " ")
        .trim()
        .replace("@", "@\u200B")

    private fun safeArticleLink(value: String): String? {
        val uri = runCatching { android.net.Uri.parse(value) }.getOrNull() ?: return null
        val host = uri.host?.lowercase()
        val segments = uri.pathSegments
        val id = if (segments.size >= 2 && segments[0] == "news" && segments[1].all { it.isDigit() }) {
            segments[1]
        } else {
            null
        }
        if (uri.scheme != "https" || host !in setOf("myanimelist.net", "www.myanimelist.net") || id == null) return null
        return "https://myanimelist.net/news/" + id
    }

    private fun itemId(item: MalNewsArticle): String = item.guid.ifBlank { item.link }

    private fun formatMessage(article: MalNewsArticle, test: Boolean = false): String {
        val timestamp = article.publishedAt?.div(1000L)
        val date = timestamp?.let { "<t:$it:F> · <t:$it:R>" } ?: "Tarikh tidak diketahui"
        return (if (test) "🧪 **MyAnimeList News · TEST**\n" else "📰 **MyAnimeList News**\n") +
            "**" + article.title.take(220).replace("@", "@\u200B") + "**\n" +
            article.description.take(650) .ifBlank { "Buka artikel untuk membaca berita penuh." } +
            "\n\n" + date + "\n" + article.link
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

    private data class MalNewsArticle(
        val title: String,
        val link: String,
        val guid: String,
        val description: String,
        val publishedAt: Long?
    )

    private companion object {
        const val TAG = "KirinBotsMALNews"
        const val FEED_URL = "https://myanimelist.net/rss/news.xml"
        const val FETCH_TIMEOUT_MS = 15_000L
        const val CATCHUP_WINDOW_MS = 48L * 60L * 60L * 1000L
        const val POLL_INTERVAL_MS = 10L * 60L * 1000L
        const val SEND_SPACING_MS = 750L
        const val MAX_PER_POLL = 10
        val RSS_FIELDS = setOf("title", "link", "guid", "pubdate", "description")
    }
}
