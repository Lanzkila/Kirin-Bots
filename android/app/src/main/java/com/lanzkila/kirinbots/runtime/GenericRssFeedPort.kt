package com.lanzkila.kirinbots.runtime

import android.util.AtomicFile
import android.util.Xml
import dev.kord.common.entity.ChannelType
import dev.kord.common.entity.Permission
import dev.kord.common.entity.Snowflake
import dev.kord.core.Kord
import dev.kord.core.behavior.interaction.respondEphemeral
import dev.kord.core.entity.interaction.SubCommand
import dev.kord.core.event.interaction.GuildChatInputCommandInteractionCreateEvent
import dev.kord.rest.builder.interaction.ChatInputCreateBuilder
import dev.kord.rest.builder.interaction.channel
import dev.kord.rest.builder.interaction.integer
import dev.kord.rest.builder.interaction.role
import dev.kord.rest.builder.interaction.string
import dev.kord.rest.builder.interaction.subCommand
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.withContext
import okhttp3.OkHttpClient
import okhttp3.Request
import org.json.JSONArray
import org.json.JSONObject
import org.xmlpull.v1.XmlPullParser
import java.io.File
import java.io.FileOutputStream
import java.io.StringReader
import java.net.URI
import java.time.Instant
import java.time.ZonedDateTime
import java.time.format.DateTimeFormatter
import java.util.concurrent.TimeUnit

private data class RssSource(
    val id: Int,
    val url: String,
    val channelId: String,
    val roleId: String?,
    val lastKey: String?,
    val lastSeenAt: Long?
)

/** Generic HTTPS RSS/Atom feeds, including RSSHub endpoints, with a 48-hour catch-up window. */
class GenericRssFeedPort(context: android.content.Context) {
    private val file = AtomicFile(File(context.applicationContext.filesDir, "rss-feed-data.json"))
    private val http = OkHttpClient.Builder()
        .callTimeout(20, TimeUnit.SECONDS)
        .connectTimeout(8, TimeUnit.SECONDS)
        .readTimeout(15, TimeUnit.SECONDS)
        .followRedirects(false)
        .followSslRedirects(false)
        .build()

    suspend fun register(kord: Kord, guildId: Snowflake, existingNames: MutableSet<String>) {
        if ("notify" in existingNames) return
        kord.createGuildChatInputCommand(guildId, "notify", "Urus sumber RSS / RSSHub dan notifikasi feed") {
            subCommand("add", "Tambah sumber RSS atau Atom") {
                string("type", "Jenis feed") {
                    required = true
                    choice("RSS / RSSHub / TikTok RSS", "rss")
                }
                string("source", "URL HTTPS RSS/Atom") { required = true; maxLength = 1500 }
                channel("channel", "Channel notifikasi") {
                    required = true
                    channelTypes = listOf(ChannelType.GuildText)
                }
                role("role", "Role ping pilihan") { required = false }
            }
            subCommand("list", "Lihat semua sumber RSS server")
            subCommand("remove", "Buang sumber RSS") {
                integer("id", "ID daripada /notify rss list") { required = true; minValue = 1L }
            }
        }
        existingNames += "notify"
    }

    suspend fun handle(event: GuildChatInputCommandInteractionCreateEvent): Boolean {
        if (event.interaction.command.legacyFamilyRootName() != "notify") return false
        val interaction = event.interaction
        val guildId = interaction.guildId.toString()
        when (interaction.command.legacyFamilySubCommandName()) {
            "add" -> {
                if (!requireManageGuild(event)) return true
                if (interaction.command.strings["type"] != "rss") {
                    interaction.respondEphemeral { content = "Jenis ini belum disokong oleh reader RSS Android." }
                    return true
                }
                val url = validateFeedUrl(interaction.command.strings["source"]?.trim().orEmpty())
                if (url == null) {
                    interaction.respondEphemeral { content = "URL feed tidak sah. Gunakan URL HTTPS awam tanpa localhost atau username/password." }
                    return true
                }
                val channelId = interaction.command.channels["channel"]?.id?.toString()
                if (channelId.isNullOrBlank()) {
                    interaction.respondEphemeral { content = "Pilih channel teks yang sah." }
                    return true
                }
                val roleId = interaction.command.roles["role"]?.id?.toString()
                val result = addSource(guildId, url, channelId, roleId)
                interaction.respondEphemeral {
                    content = when (result) {
                        null -> "Had 20 sumber RSS telah dicapai."
                        0 -> "URL feed itu sudah dilanggan."
                        else -> "RSS feed ditambah dengan ID #$result. Artikel semasa dijadikan baseline."
                    }
                }
            }
            "list" -> {
                val summary = sources(guildId).joinToString("\n") {
                    "**#${it.id}** · <#${it.channelId}> · " +
                        (it.roleId?.let { role -> "<@&$role>" } ?: "tiada ping") + "\n${it.url}"
                }.ifBlank { "Belum ada RSS feed. Gunakan /notify rss add." }
                interaction.respondEphemeral { content = "## RSS / RSSHub Sources\n$summary".take(1900) }
            }
            "remove" -> {
                if (!requireManageGuild(event)) return true
                val id = interaction.command.integers["id"]?.toInt() ?: 0
                val removed = removeSource(guildId, id)
                interaction.respondEphemeral { content = if (removed) "RSS source #$id dibuang." else "RSS source tidak dijumpai." }
            }
            else -> interaction.respondEphemeral { content = "Gunakan /notify rss add, /notify rss list atau /notify rss remove." }
        }
        return true
    }

    suspend fun poll(kord: Kord, notifications: NotificationCommandPort) {
        for (guildId in guildIds()) {
            for (source in sources(guildId)) {
                try {
                    val items = fetchItems(source.url)
                    val newest = items.firstOrNull() ?: continue
                    if (source.lastKey.isNullOrBlank()) {
                        updateCursor(guildId, source.id, newest.key, newest.publishedAt ?: System.currentTimeMillis())
                        continue
                    }
                    val position = items.indexOfFirst { it.key == source.lastKey }
                    val candidates = if (position >= 0) {
                        items.take(position)
                    } else {
                        items.filter { (it.publishedAt ?: 0L) > (source.lastSeenAt ?: 0L) }
                    }
                    val cutoff = System.currentTimeMillis() - CATCHUP_WINDOW_MS
                    val fresh = candidates.filter { it.publishedAt != null && it.publishedAt >= cutoff }
                        .sortedBy { it.publishedAt }
                    if (fresh.isEmpty()) {
                        if (source.lastKey != newest.key) {
                            updateCursor(guildId, source.id, newest.key, newest.publishedAt ?: System.currentTimeMillis())
                        }
                        continue
                    }
                    for (item in fresh.take(MAX_PER_POLL)) {
                        val message = buildString {
                            source.roleId?.let { append("<@&").append(it).append(">\n") }
                            append("📰 **RSS Feed · Artikel baharu**\n**")
                            append(item.title.take(220)).append("**\n")
                            if (item.description.isNotBlank()) append(item.description.take(500)).append("\n")
                            item.publishedAt?.div(1000L)?.let { append("Diterbitkan: <t:").append(it).append(":F> · <t:").append(it).append(":R>\n") }
                            append(item.link)
                        }
                        val result = notifications.sendOrQueue(
                            kord, guildId, source.channelId, "rss", message,
                            source.roleId?.let(::listOf).orEmpty()
                        )
                        if (!result.sent && !result.queued) break
                        updateCursor(guildId, source.id, item.key, item.publishedAt ?: System.currentTimeMillis())
                        delay(SEND_SPACING_MS)
                    }
                } catch (error: Exception) {
                    RuntimeEventMonitor.warning("RSS feeds", "A configured RSS feed could not be polled.", error)
                }
            }
        }
    }

    private fun validateFeedUrl(raw: String): String? {
        if (raw.length !in 12..1500) return null
        val uri = runCatching { URI(raw) }.getOrNull() ?: return null
        val host = uri.host?.lowercase()?.removePrefix("www.") ?: return null
        if (!uri.scheme.equals("https", true) || uri.userInfo != null || uri.port !in setOf(-1, 443)) return null
        if (host == "localhost" || host.endsWith(".localhost") || host.endsWith(".local") || host.endsWith(".internal")) return null
        if (host.matches(Regex("^(10\\.|127\\.|192\\.168\\.|169\\.254\\.).*"))) return null
        if (host.matches(Regex("^172\\.(1[6-9]|2[0-9]|3[01])\\..*"))) return null
        return uri.toASCIIString().takeIf { it.length <= 1500 }
    }

    private suspend fun fetchItems(url: String): List<RssItem> = withContext(Dispatchers.IO) {
        val request = Request.Builder()
            .url(url)
            .header("Accept", "application/rss+xml, application/atom+xml, application/xml, text/xml")
            .header("User-Agent", "KirinBots-Android/0.8 (RSS reader)")
            .get()
            .build()
        val xml = http.newCall(request).execute().use { response ->
            if (!response.isSuccessful || response.request.url.scheme != "https") throw IllegalStateException("RSS HTTP " + response.code)
            val body = response.body?.string().orEmpty()
            if (body.length > MAX_FEED_CHARS) throw IllegalStateException("RSS feed terlalu besar.")
            body
        }
        parseFeed(xml)
    }

    private fun parseFeed(xml: String): List<RssItem> {
        val parser = Xml.newPullParser()
        parser.setFeature(XmlPullParser.FEATURE_PROCESS_DOCDECL, false)
        parser.setInput(StringReader(xml))
        val items = mutableListOf<RssItem>()
        var current: MutableMap<String, String>? = null
        var inAuthor = false
        var event = parser.eventType
        while (event != XmlPullParser.END_DOCUMENT) {
            when (event) {
                XmlPullParser.START_TAG -> {
                    val tag = parser.name?.lowercase().orEmpty()
                    if (tag == "item" || tag == "entry") current = linkedMapOf()
                    else if (tag == "author" && current != null) inAuthor = true
                    else if (tag == "link" && current != null) {
                        val href = parser.getAttributeValue(null, "href")
                        val rel = parser.getAttributeValue(null, "rel")
                        if (!href.isNullOrBlank() && (rel.isNullOrBlank() || rel == "alternate")) current["link"] = href
                    } else if (current != null && tag in FIELDS) {
                        val value = runCatching { parser.nextText() }.getOrDefault("")
                        if (tag == "name" && inAuthor) current["author"] = value else current[tag] = value
                    }
                }
                XmlPullParser.END_TAG -> {
                    val tag = parser.name?.lowercase().orEmpty()
                    if (tag == "author") inAuthor = false
                    if ((tag == "item" || tag == "entry") && current != null) {
                        val data = current
                        val link = safeItemLink(data["link"].orEmpty())
                        val title = clean(data["title"].orEmpty(), 220)
                        val key = data["id"].orEmpty().ifBlank { data["guid"].orEmpty() }.ifBlank { link.orEmpty() }
                        if (title.isNotBlank() && link != null && key.isNotBlank()) {
                            items += RssItem(
                                key.take(500), title,
                                clean(data["description"].orEmpty().ifBlank { data["summary"].orEmpty() }.ifBlank { data["content"].orEmpty() }, 500),
                                link,
                                parseDate(data["pubdate"].orEmpty().ifBlank { data["published"].orEmpty().ifBlank { data["updated"].orEmpty() } })
                            )
                        }
                        current = null
                    }
                }
            }
            event = parser.next()
        }
        return items.sortedByDescending { it.publishedAt ?: 0L }.take(MAX_ITEMS)
    }

    private fun safeItemLink(value: String): String? {
        val uri = runCatching { URI(value) }.getOrNull() ?: return null
        if (!uri.scheme.equals("https", true) || uri.host.isNullOrBlank() || uri.userInfo != null) return null
        return uri.toASCIIString().takeIf { it.length <= 2048 }
    }

    private fun clean(value: String, max: Int): String = value
        .replace(Regex("(?is)<script\\b[^>]*>.*?</script>"), " ")
        .replace(Regex("(?is)<style\\b[^>]*>.*?</style>"), " ")
        .replace(Regex("(?i)<br\\s*/?>|</p>"), " ")
        .replace(Regex("<[^>]+>"), " ")
        .replace("&amp;", "&").replace("&quot;", "\"").replace("&#039;", "'").replace("&nbsp;", " ")
        .replace(Regex("[\\u0000-\\u001f]"), " ")
        .replace(Regex("\\s+"), " ").replace("@", "@\\u200B").trim().take(max)

    private fun parseDate(value: String): Long? {
        if (value.isBlank()) return null
        return runCatching { Instant.parse(value).toEpochMilli() }
            .recoverCatching { ZonedDateTime.parse(value, DateTimeFormatter.RFC_1123_DATE_TIME).toInstant().toEpochMilli() }
            .getOrNull()
    }

    private fun addSource(guildId: String, url: String, channelId: String, roleId: String?): Int? =
        synchronized(LOCK) {
            val root = readRoot()
            val guilds = root.optJSONObject("guilds") ?: JSONObject().also { root.put("guilds", it) }
            val guild = guilds.optJSONObject(guildId) ?: JSONObject().also { guilds.put(guildId, it) }
            val list = guild.optJSONArray("sources") ?: JSONArray().also { guild.put("sources", it) }
            if ((0 until list.length()).any { list.optJSONObject(it)?.optString("url") == url }) return@synchronized 0
            if (list.length() >= MAX_SOURCES) return@synchronized null
            var id = 1
            for (i in 0 until list.length()) id = maxOf(id, list.optJSONObject(i)?.optInt("id", 0)?.plus(1) ?: id)
            list.put(JSONObject().put("id", id).put("url", url).put("channelId", channelId)
                .put("roleId", roleId).put("lastKey", JSONObject.NULL).put("lastSeenAt", 0L))
            writeRoot(root)
            id
        }

    private fun removeSource(guildId: String, id: Int): Boolean = synchronized(LOCK) {
        val root = readRoot()
        val guild = root.optJSONObject("guilds")?.optJSONObject(guildId) ?: return@synchronized false
        val list = guild.optJSONArray("sources") ?: return@synchronized false
        val next = JSONArray()
        var removed = false
        for (i in 0 until list.length()) {
            val item = list.optJSONObject(i) ?: continue
            if (item.optInt("id") == id && !removed) removed = true else next.put(item)
        }
        if (removed) {
            guild.put("sources", next)
            writeRoot(root)
        }
        removed
    }

    private fun sources(guildId: String): List<RssSource> = synchronized(LOCK) {
        val array = readRoot().optJSONObject("guilds")?.optJSONObject(guildId)?.optJSONArray("sources") ?: JSONArray()
        buildList {
            for (i in 0 until array.length()) {
                val item = array.optJSONObject(i) ?: continue
                val url = item.optString("url")
                val channel = item.optString("channelId")
                if (url.isBlank() || channel.isBlank()) continue
                add(RssSource(
                    item.optInt("id"), url, channel,
                    item.optString("roleId").takeIf { it.isNotBlank() && it != "null" },
                    item.optString("lastKey").takeIf { it.isNotBlank() && it != "null" },
                    item.optLong("lastSeenAt").takeIf { it > 0L }
                ))
            }
        }
    }

    private fun guildIds(): List<String> = synchronized(LOCK) {
        val guilds = readRoot().optJSONObject("guilds") ?: return@synchronized emptyList()
        val keys = guilds.keys()
        buildList { while (keys.hasNext()) add(keys.next()) }
    }

    private fun updateCursor(guildId: String, id: Int, key: String, publishedAt: Long) = synchronized(LOCK) {
        val root = readRoot()
        val sources = root.optJSONObject("guilds")?.optJSONObject(guildId)?.optJSONArray("sources")
            ?: return@synchronized
        for (index in 0 until sources.length()) {
            val item = sources.optJSONObject(index) ?: continue
            if (item.optInt("id") == id) {
                item.put("lastKey", key).put("lastSeenAt", publishedAt)
                writeRoot(root)
                return@synchronized
            }
        }
    }

    private suspend fun requireManageGuild(event: GuildChatInputCommandInteractionCreateEvent): Boolean {
        val guild = event.interaction.getGuild()
        val member = runCatching { guild.getMember(event.interaction.user.id) }.getOrNull()
        if (member == null || Permission.ManageGuild !in member.getPermissions()) {
            event.interaction.respondEphemeral { content = "❌ Perintah ini memerlukan permission Manage Server." }
            return false
        }
        return true
    }

    private fun readRoot(): JSONObject = runCatching {
        file.openRead().bufferedReader(Charsets.UTF_8).use { JSONObject(it.readText()) }
    }.getOrElse { JSONObject().put("guilds", JSONObject()) }

    private fun writeRoot(root: JSONObject) {
        var output: FileOutputStream? = null
        try {
            output = file.startWrite()
            output.write(root.toString().toByteArray(Charsets.UTF_8))
            output.fd.sync()
            file.finishWrite(output)
        } catch (error: Exception) {
            output?.let(file::failWrite)
            throw error
        }
    }

    private data class RssItem(val key: String, val title: String, val description: String, val link: String, val publishedAt: Long?)

    private companion object {
        val LOCK = Any()
        const val CATCHUP_WINDOW_MS = 48L * 60L * 60L * 1000L
        const val SEND_SPACING_MS = 650L
        const val MAX_SOURCES = 20
        const val MAX_PER_POLL = 8
        const val MAX_ITEMS = 40
        const val MAX_FEED_CHARS = 2_000_000
        val FIELDS = setOf("title", "id", "guid", "pubdate", "published", "updated", "description", "summary", "content")
    }
}
