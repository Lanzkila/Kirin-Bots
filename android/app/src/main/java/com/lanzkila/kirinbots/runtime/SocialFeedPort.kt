package com.lanzkila.kirinbots.runtime

import android.util.Log
import android.util.Xml
import dev.kord.common.entity.ChannelType
import dev.kord.common.entity.Permission
import dev.kord.common.entity.Snowflake
import dev.kord.core.Kord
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
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.withContext
import okhttp3.FormBody
import okhttp3.OkHttpClient
import okhttp3.Request
import org.json.JSONObject
import org.xmlpull.v1.XmlPullParser
import java.io.StringReader
import java.net.URI
import java.time.Instant
import java.time.OffsetDateTime
import java.time.ZonedDateTime
import java.time.format.DateTimeFormatter
import java.util.UUID
import java.util.concurrent.TimeUnit

/** Android-native YouTube, Twitch LIVE and GitHub release feeds with durable catch-up. */
class SocialFeedPort(context: android.content.Context) {
    private val store = SocialFeedDataStore(context.applicationContext)
    private val notificationFeed = UnifiedNotificationDataStore(context.applicationContext)
    private val twitchCredentials = TwitchCredentialsStore(context.applicationContext)
    @Volatile private var twitchAccessToken: String? = null
    @Volatile private var twitchAccessTokenClientId: String? = null
    @Volatile private var twitchAccessTokenUntil = 0L
    private val http = OkHttpClient.Builder()
        .callTimeout(20, TimeUnit.SECONDS)
        .connectTimeout(10, TimeUnit.SECONDS)
        .readTimeout(15, TimeUnit.SECONDS)
        .build()

    private val polling = java.util.concurrent.atomic.AtomicBoolean(false)

    suspend fun register(kord: Kord, guildId: Snowflake, existingNames: MutableSet<String>) {
        if ("social" in existingNames) return
        kord.createGuildChatInputCommand(guildId, "social", "Notifikasi YouTube, Twitch dan GitHub melalui link") {
            subCommand("add", "Tambah channel YouTube, profil Twitch atau repository GitHub") {
                string("link", "Link channel YouTube, profil Twitch atau repository GitHub") {
                    required = true
                    maxLength = 500
                }
                channel("channel", "Channel notifikasi") {
                    required = true
                    channelTypes = listOf(ChannelType.GuildText)
                }
                role("role", "Role yang akan di-ping apabila feed ini dikemas kini") { required = false }
            }
            subCommand("list", "Lihat semua sumber sosial")
            subCommand("remove", "Buang sumber sosial") {
                integer("id", "ID daripada /notify social list") {
                    required = true
                    minValue = 1L
                    maxValue = MAX_SOURCES.toLong()
                }
            }
            subCommand("test", "Uji sumber sosial") {
                integer("id", "ID daripada /notify social list") {
                    required = true
                    minValue = 1L
                    maxValue = MAX_SOURCES.toLong()
                }
            }
        }
        existingNames += "social"
    }

    suspend fun handle(
        event: GuildChatInputCommandInteractionCreateEvent,
        kord: Kord,
        notifications: NotificationCommandPort
    ): Boolean {
        val interaction = event.interaction
        if (interaction.command.legacyFamilyRootName() != "social") return false
        val guildId = interaction.guildId.toString()
        val sub = interaction.command.legacyFamilySubCommandName()

        when (sub) {
            "list" -> {
                val sources = store.sources(guildId)
                val description = sources.mapIndexed { index, source ->
                    val label = when (source.type) { TYPE_YOUTUBE -> "YouTube"; TYPE_GITHUB -> "GitHub"; else -> "Twitch" }
                    (index + 1).toString() + ". **" + label + "** — " + source.url +
                        " → <#" + source.channelId + ">" +
                        (source.lastError?.let { "\n   ⚠️ " + it.take(120) } ?: "")
                }.joinToString("\n").take(1800).ifBlank { "Tiada sumber sosial." }
                interaction.respondEphemeral {
                    content = "## Social Feeds\n$description\n\nCatch-up: **48 jam** · Poll: **5 minit**."
                }
                return true
            }

            "add" -> {
                if (!requireManageGuild(event)) return true
                val response = interaction.deferEphemeralResponse()
                try {
                    val rawLink = interaction.command.strings["link"].orEmpty()
                    val parsed = parseLink(rawLink)
                    val resolvedSource = when (parsed.type) {
                        TYPE_YOUTUBE -> resolveYouTubeChannel(parsed.url)
                        else -> parsed.source
                    }
                    val canonicalUrl = when (parsed.type) {
                        TYPE_YOUTUBE -> "https://www.youtube.com/channel/" + resolvedSource
                        TYPE_TWITCH -> "https://www.twitch.tv/" + resolvedSource
                        else -> "https://github.com/" + resolvedSource
                    }
                    val channelId = interaction.command.channels["channel"]?.id?.toString()
                    if (channelId.isNullOrBlank()) {
                        response.respond { content = "Pilih text channel Discord yang sah." }
                        return true
                    }
                    val guild = interaction.getGuild()
                    val targetChannel = runCatching {
                        guild.getChannel(Snowflake(channelId)) as? GuildMessageChannel
                    }.getOrNull()
                    if (targetChannel == null) {
                        response.respond { content = "Channel tujuan tidak dapat dicapai atau bukan text channel." }
                        return true
                    }

                    val candidate = SocialFeedSource(
                        id = UUID.randomUUID().toString(),
                        type = parsed.type,
                        source = resolvedSource,
                        url = canonicalUrl,
                        channelId = channelId,
                        roleId = interaction.command.roles["role"]?.id?.toString()
                    )
                    val newest = fetchItems(candidate).firstOrNull()
                    if (newest == null && parsed.type != TYPE_TWITCH) {
                        response.respond { content = "Feed kosong. Tiada sumber ditambah." }
                        return true
                    }
                    val now = System.currentTimeMillis()
                    val baseline = candidate.copy(
                        lastKey = newest?.key ?: "offline",
                        lastSeenAt = newest?.publishedAt ?: now,
                        lastCheckedAt = now
                    )
                    if (!store.add(guildId, baseline)) {
                        response.respond {
                            content = "Sumber itu sudah ditambah atau had **$MAX_SOURCES** sumber bagi server telah dicapai."
                        }
                    } else {
                        response.respond {
                            content = "✅ **" + parsed.type.uppercase() + "** berjaya ditambah ke <#$channelId>. Kandungan lama dijadikan baseline dan tidak dihantar."
                        }
                    }
                } catch (error: Exception) {
                    RuntimeEventMonitor.warning("Social feeds", "Could not add a social feed subscription.", error)
                    response.respond { content = "❌ " + safeText(error.message ?: "Link tidak sah atau feed tidak dapat dicapai.", 240) }
                }
                return true
            }

            "remove" -> {
                if (!requireManageGuild(event)) return true
                val id = interaction.command.integers["id"]?.toInt() ?: 0
                val removed = store.removeAt(guildId, id)
                interaction.respondEphemeral {
                    content = removed?.let { "✅ Sumber **" + it.url + "** dibuang." } ?: "ID sumber tidak dijumpai."
                }
                return true
            }

            "test" -> {
                if (!requireManageGuild(event)) return true
                val id = interaction.command.integers["id"]?.toInt() ?: 0
                val source = store.sourceAt(guildId, id)
                if (source == null) {
                    interaction.respondEphemeral { content = "ID sumber tidak dijumpai." }
                    return true
                }
                val response = interaction.deferEphemeralResponse()
                try {
                    val item = fetchItems(source).firstOrNull()
                    if (item == null) {
                        val message = if (source.type == TYPE_TWITCH) {
                            "Channel Twitch sedang offline; tiada kad LIVE untuk diuji."
                        } else {
                            "Feed kosong; tiada notifikasi ujian dihantar."
                        }
                        response.respond { content = message }
                        return true
                    }
                    val result = notifications.sendOrQueue(
                        kord, guildId, source.channelId, "social", formatMessage(source, item, test = true),
                        source.roleId?.let(::listOf).orEmpty()
                    )
                    response.respond {
                        content = when {
                            result.sent -> "✅ Notifikasi ujian dihantar ke <#" + source.channelId + ">."
                            result.queued -> "✅ Notifikasi ujian dimasukkan ke queue Quiet Hours."
                            else -> "⚠️ Gagal menghantar dan menyimpan notifikasi ujian."
                        }
                    }
                } catch (error: Exception) {
                    RuntimeEventMonitor.warning("Social feeds", "Social feed test delivery failed.", error)
                    response.respond { content = "❌ " + safeText(error.message ?: "Feed tidak dapat dicapai.", 240) }
                }
                return true
            }

            else -> interaction.respondEphemeral {
                content = "Gunakan /notify social add, /notify social list, /notify social remove atau /notify social test."
            }
        }
        return true
    }

    suspend fun poll(kord: Kord, notifications: NotificationCommandPort) {
        if (!polling.compareAndSet(false, true)) return
        try {
            val cutoff = System.currentTimeMillis() - CATCHUP_WINDOW_MS
            for (guildId in store.guildIds()) {
                for (source in store.sources(guildId)) {
                    try {
                        val items = fetchItems(source)
                        val checkedAt = System.currentTimeMillis()
                        store.updateState(guildId, source.id, lastCheckedAt = checkedAt)
                        val newest = items.firstOrNull() ?: continue

                        if (source.lastKey.isNullOrBlank()) {
                            store.updateState(
                                guildId, source.id, newest.key, newest.publishedAt ?: checkedAt, checkedAt
                            )
                            continue
                        }

                        val position = items.indexOfFirst { it.key == source.lastKey }
                        val candidates = if (position >= 0) {
                            items.take(position)
                        } else {
                            val lastSeen = source.lastSeenAt ?: 0L
                            items.filter { (it.publishedAt ?: 0L) > lastSeen }
                        }
                        val fresh = candidates
                            .filter { it.publishedAt != null && it.publishedAt >= cutoff }
                            .sortedBy { it.publishedAt }

                        if (fresh.isEmpty()) {
                            if (source.lastKey != newest.key) {
                                store.updateState(
                                    guildId, source.id, newest.key,
                                    newest.publishedAt ?: checkedAt, checkedAt
                                )
                            }
                            continue
                        }

                        var delivered = 0
                        for (item in fresh.take(MAX_PER_POLL)) {
                            val result = notifications.sendOrQueue(
                                kord, guildId, source.channelId, "social",
                                formatMessage(source, item),
                                source.roleId?.let(::listOf).orEmpty()
                            )
                            if (!result.sent && !result.queued) break
                            runCatching {
                                notificationFeed.record(
                                    platform = source.type,
                                    title = item.title,
                                    body = item.description,
                                    source = item.author,
                                    url = item.link,
                                    imageUrl = item.imageUrl,
                                    publishedAt = item.publishedAt,
                                    key = item.key,
                                    guildId = guildId.toString(),
                                    channelId = source.channelId,
                                    queued = result.queued
                                )
                            }.onFailure { error ->
                                Log.w(TAG, "Could not persist a social notification card.", error)
                            }
                            store.updateState(
                                guildId, source.id, item.key,
                                item.publishedAt ?: checkedAt, System.currentTimeMillis()
                            )
                            delivered++
                            delay(SEND_SPACING_MS)
                        }
                        if (delivered == 0 && fresh.isNotEmpty()) {
                            Log.w(TAG, "No social feed item was delivered for guild $guildId.")
                        }
                    } catch (error: Exception) {
                        store.updateState(
                            guildId, source.id,
                            lastCheckedAt = System.currentTimeMillis(),
                            lastError = error.message ?: error.javaClass.simpleName
                        )
                        RuntimeEventMonitor.warning("Social feeds", "A subscribed social feed could not be polled.", error)
                    }
                }
            }
        } finally {
            polling.set(false)
        }
    }

    private fun parseLink(input: String): ParsedSource {
        require(input.length in 1..500) { "Masukkan link YouTube atau GitHub yang sah." }
        val uri = runCatching { URI(input.trim()) }.getOrNull()
            ?: throw IllegalArgumentException("Masukkan link penuh yang bermula dengan https://")
        val host = uri.host?.lowercase()?.removePrefix("www.")
            ?: throw IllegalArgumentException("Host link tidak sah.")
        require(uri.scheme.equals("https", ignoreCase = true) && uri.userInfo == null) {
            "Hanya link HTTPS disokong."
        }

        if (host in YOUTUBE_HOSTS) {
            val path = uri.path.orEmpty()
            val isChannelPath = path.startsWith("/channel/") || path.startsWith("/@") ||
                path.startsWith("/c/") || path.startsWith("/user/")
            require(isChannelPath) {
                "Gunakan link profil/channel YouTube, bukan link video, playlist atau Shorts."
            }
            return ParsedSource(TYPE_YOUTUBE, "", "https://www.youtube.com" + path.trimEnd('/'))
        }

        if (host == "github.com") {
            val parts = uri.path.orEmpty().trim('/').split('/').filter(String::isNotBlank)
            require(parts.size >= 2) { "Masukkan link repository GitHub, bukan link profil." }
            val owner = parts[0]
            val repository = parts[1].removeSuffix(".git")
            require(OWNER_PATTERN.matches(owner) && REPOSITORY_PATTERN.matches(repository)) {
                "Nama owner atau repository GitHub tidak sah."
            }
            val source = "$owner/$repository"
            return ParsedSource(TYPE_GITHUB, source, "https://github.com/$source")
        }

        if (host == "twitch.tv" || host == "m.twitch.tv") {
            val login = uri.path.orEmpty().trim('/').split('/').firstOrNull().orEmpty().lowercase()
            require(TWITCH_LOGIN_PATTERN.matches(login) &&
                login !in setOf("directory", "downloads", "jobs", "p")) {
                "Masukkan link profil Twitch yang sah, bukan halaman directory atau video."
            }
            return ParsedSource(TYPE_TWITCH, login, "https://www.twitch.tv/" + login)
        }
        throw IllegalArgumentException("Link yang disokong ialah channel YouTube, profil Twitch dan repository GitHub.")
    }

    private suspend fun resolveYouTubeChannel(url: String): String = withContext(Dispatchers.IO) {
        val uri = URI(url)
        val direct = Regex("^/channel/(UC[\\w-]+)$").find(uri.path.orEmpty())?.groupValues?.get(1)
        if (direct != null) return@withContext direct

        val html = fetchText(url, "text/html")
        val id = Regex("\"channelId\"\\s*:\\s*\"(UC[\\w-]+)\"")
            .find(html)?.groupValues?.get(1)
            ?: Regex("<meta[^>]+itemprop=[\"']channelId[\"'][^>]+content=[\"'](UC[\\w-]+)[\"']", RegexOption.IGNORE_CASE)
                .find(html)?.groupValues?.get(1)
        id ?: throw IllegalArgumentException("Channel ID YouTube tidak dapat dikesan daripada link itu.")
    }

    private suspend fun fetchItems(source: SocialFeedSource): List<SocialFeedItem> = withContext(Dispatchers.IO) {
        if (source.type == TYPE_TWITCH) return@withContext fetchTwitchItems(source.source)
        val feedUrl = when (source.type) {
            TYPE_YOUTUBE -> "https://www.youtube.com/feeds/videos.xml?channel_id=" +
                java.net.URLEncoder.encode(source.source, "UTF-8")
            TYPE_GITHUB -> "https://github.com/" + source.source + "/releases.atom"
            else -> throw IllegalArgumentException("Jenis feed tidak disokong.")
        }
        val xml = fetchText(feedUrl, "application/atom+xml, application/rss+xml, application/xml, text/xml")
        parseFeed(xml, source)
    }

    private fun fetchTwitchItems(login: String): List<SocialFeedItem> {
        val credentials = twitchCredentials.readCredentials()
            ?: throw IllegalStateException("Simpan Twitch Client ID dan Client Secret dalam KirinBots Settings dahulu.")
        val now = System.currentTimeMillis()
        var token = twitchAccessToken
        if (token.isNullOrBlank() || now >= twitchAccessTokenUntil || twitchAccessTokenClientId != credentials.clientId) {
            val tokenRequest = Request.Builder()
                .url("https://id.twitch.tv/oauth2/token")
                .post(
                    FormBody.Builder()
                        .add("client_id", credentials.clientId)
                        .add("client_secret", credentials.clientSecret)
                        .add("grant_type", "client_credentials")
                        .build()
                )
                .build()
            val tokenPayload = http.newCall(tokenRequest).execute().use { response ->
                val body = JSONObject(response.body?.string().orEmpty().ifBlank { "{}" })
                if (!response.isSuccessful || body.optString("access_token").isBlank()) {
                    throw IllegalStateException("Twitch OAuth gagal (HTTP " + response.code + "). Semak Client ID/Secret.")
                }
                body
            }
            token = tokenPayload.optString("access_token")
            val lifetime = tokenPayload.optLong("expires_in", 3600L).coerceAtLeast(120L)
            twitchAccessToken = token
            twitchAccessTokenClientId = credentials.clientId
            twitchAccessTokenUntil = System.currentTimeMillis() + (lifetime - 60L).coerceAtLeast(60L) * 1000L
        }

        val request = Request.Builder()
            .url("https://api.twitch.tv/helix/streams?user_login=" +
                java.net.URLEncoder.encode(login, "UTF-8"))
            .header("Client-Id", credentials.clientId)
            .header("Authorization", "Bearer " + token)
            .get()
            .build()
        val payload = http.newCall(request).execute().use { response ->
            val body = JSONObject(response.body?.string().orEmpty().ifBlank { "{}" })
            if (!response.isSuccessful) {
                throw IllegalStateException("Twitch Helix API gagal (HTTP " + response.code + ").")
            }
            body
        }
        val live = payload.optJSONArray("data")?.optJSONObject(0) ?: return emptyList()
        val id = live.optString("id").takeIf { it.isNotBlank() } ?: return emptyList()
        val title = live.optString("title").ifBlank { "Live stream" }
        val author = live.optString("user_name").ifBlank { login }
        val game = live.optString("game_name").ifBlank { "Streaming" }
        val viewers = live.optInt("viewer_count", 0).coerceAtLeast(0)
        val started = parseDate(live.optString("started_at"))
        return listOf(
            SocialFeedItem(
                key = id,
                title = title,
                author = author,
                link = "https://www.twitch.tv/" + login,
                description = game + " · " + viewers + " penonton",
                publishedAt = started,
                imageUrl = live.optString("thumbnail_url").takeIf { it.startsWith("https://") }
                    ?.replace("{width}", "440")?.replace("{height}", "248")
            )
        )
    }

    private fun fetchText(url: String, accept: String): String {
        val request = Request.Builder()
            .url(url)
            .header("Accept", accept)
            .header("User-Agent", "KirinBots-Android/0.8 (social feed reader)")
            .get()
            .build()
        return http.newCall(request).execute().use { response ->
            val body = response.body?.string().orEmpty()
            if (!response.isSuccessful) {
                throw IllegalStateException("Feed HTTP " + response.code)
            }
            if (body.length > MAX_FEED_CHARS) throw IllegalStateException("Feed terlalu besar untuk diproses.")
            body
        }
    }

    private fun cleanText(value: String): String = android.text.Html
        .fromHtml(value, android.text.Html.FROM_HTML_MODE_LEGACY)
        .toString()
        .replace(Regex("[\\u0000-\\u0008\\u000B\\u000C\\u000E-\\u001F]"), " ")
        .replace(Regex("\\s+"), " ")
        .replace("@", "@\u200B")
        .trim()

    private fun parseFeed(xml: String, source: SocialFeedSource): List<SocialFeedItem> {
        val parser = Xml.newPullParser()
        parser.setFeature(XmlPullParser.FEATURE_PROCESS_DOCDECL, false)
        parser.setInput(StringReader(xml))
        val result = mutableListOf<SocialFeedItem>()
        var current: MutableMap<String, String>? = null
        var inAuthor = false
        var event = parser.eventType

        while (event != XmlPullParser.END_DOCUMENT) {
            when (event) {
                XmlPullParser.START_TAG -> {
                    val tag = parser.name?.lowercase().orEmpty()
                    if (tag == "entry" || tag == "item") {
                        current = linkedMapOf()
                    } else if (tag == "author" && current != null) {
                        inAuthor = true
                    } else if (tag == "link" && current != null) {
                        val href = parser.getAttributeValue(null, "href")
                        val rel = parser.getAttributeValue(null, "rel")
                        if (!href.isNullOrBlank() && (rel.isNullOrBlank() || rel == "alternate")) {
                            current["link"] = href
                        }
                    } else if (current != null && tag in FEED_FIELDS) {
                        val value = runCatching { parser.nextText() }.getOrDefault("")
                        if (tag == "name" && inAuthor) current["author"] = value
                        else current[tag] = value
                    }
                }
                XmlPullParser.END_TAG -> {
                    val tag = parser.name?.lowercase().orEmpty()
                    if (tag == "author") {
                        inAuthor = false
                    } else if ((tag == "entry" || tag == "item") && current != null) {
                        val data = current
                        val title = cleanText(data["title"].orEmpty())
                        val rawLink = data["link"].orEmpty().ifBlank { data["guid"].orEmpty() }
                        val link = safeItemLink(rawLink, source.type)
                        val key = data["id"].orEmpty().ifBlank { data["guid"].orEmpty() }.ifBlank { link.orEmpty() }
                        if (title.isNotBlank() && link != null && key.isNotBlank()) {
                            result += SocialFeedItem(
                                key = key.take(500),
                                title = title.take(220),
                                author = cleanText(data["author"].orEmpty()).ifBlank { source.source }.take(160),
                                link = link,
                                description = cleanText(data["summary"].orEmpty().ifBlank {
                                    data["description"].orEmpty().ifBlank { data["content"].orEmpty() }
                                }).take(600),
                                publishedAt = parseDate(
                                    data["published"].orEmpty().ifBlank {
                                        data["updated"].orEmpty().ifBlank { data["pubdate"].orEmpty() }
                                    }
                                ),
                                imageUrl = if (source.type == TYPE_YOUTUBE) youtubeThumbnail(link) else null
                            )
                        }
                        current = null
                    }
                }
            }
            event = parser.next()
        }
        return result.sortedByDescending { it.publishedAt ?: 0L }.take(MAX_FEED_ITEMS)
    }

    private fun safeItemLink(value: String, type: String): String? {
        val uri = runCatching { URI(value) }.getOrNull() ?: return null
        val host = uri.host?.lowercase()?.removePrefix("www.") ?: return null
        if (!uri.scheme.equals("https", true) || uri.userInfo != null || value.length > 2048) return null
        return when (type) {
            TYPE_YOUTUBE -> value.takeIf { host == "youtube.com" || host == "m.youtube.com" || host == "youtu.be" }
            TYPE_GITHUB -> value.takeIf { host == "github.com" }
            TYPE_TWITCH -> value.takeIf { host == "twitch.tv" || host == "m.twitch.tv" }
            else -> null
        }
    }

    private fun youtubeThumbnail(link: String): String? {
        val videoId = Regex("""(?:[?&]v=|youtu\.be/)([A-Za-z0-9_-]{11})""")
            .find(link)?.groupValues?.get(1)
            ?: return null
        return "https://i.ytimg.com/vi/" + videoId + "/hqdefault.jpg"
    }

    private fun parseDate(value: String): Long? {
        val raw = value.trim()
        if (raw.isBlank()) return null
        return runCatching { Instant.parse(raw).toEpochMilli() }
            .recoverCatching { OffsetDateTime.parse(raw).toInstant().toEpochMilli() }
            .recoverCatching { ZonedDateTime.parse(raw, DateTimeFormatter.RFC_1123_DATE_TIME).toInstant().toEpochMilli() }
            .getOrNull()
    }

    private fun formatMessage(
        source: SocialFeedSource,
        item: SocialFeedItem,
        test: Boolean = false
    ): String {
        val label = when (source.type) {
            TYPE_YOUTUBE -> "YouTube"
            TYPE_GITHUB -> "GitHub"
            else -> "Twitch"
        }
        val event = when (source.type) {
            TYPE_YOUTUBE -> "Video baharu"
            TYPE_GITHUB -> "Release baharu"
            else -> "Live bermula"
        }
        val published = item.publishedAt?.div(1000L)?.let { "<t:$it:F> · <t:$it:R>" } ?: "Tarikh tidak tersedia"
        return buildString {
            source.roleId?.takeIf { DISCORD_ID.matches(it) }?.let { append("<@&" + it + ">\n") }
            append(when (source.type) {
                TYPE_YOUTUBE -> "▶️ "
                TYPE_GITHUB -> "📦 "
                else -> "🔴 "
            })
            append("**" + label + " · ")
            append(if (test) "UJIAN" else event)
            appendLine("**")
            appendLine("**" + safeText(item.title, 220) + "**")
            appendLine(safeText(item.author, 160))
            if (item.description.isNotBlank()) appendLine(safeText(item.description, 500))
            appendLine("Diterbitkan: $published")
            append(item.link)
        }
    }

    private fun safeText(value: String, max: Int): String = value
        .replace(Regex("(?is)<script\\b[^>]*>.*?</script>"), " ")
        .replace(Regex("(?is)<style\\b[^>]*>.*?</style>"), " ")
        .replace(Regex("<[^>]+>"), " ")
        .replace("&amp;", "&")
        .replace("&quot;", "\"")
        .replace("&#039;", "'")
        .replace("&nbsp;", " ")
        .replace(Regex("[\\u0000-\\u001f]"), " ")
        .replace(Regex("\\s+"), " ")
        .replace("@", "@\u200B")
        .trim()
        .take(max)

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

    private data class ParsedSource(val type: String, val source: String, val url: String)

    private data class SocialFeedItem(
        val key: String,
        val title: String,
        val author: String,
        val link: String,
        val description: String,
        val publishedAt: Long?,
        val imageUrl: String? = null
    )

    private companion object {
        const val TAG = "KirinBotsSocial"
        const val TYPE_YOUTUBE = "youtube"
        const val TYPE_GITHUB = "github"
        const val TYPE_TWITCH = "twitch"
        const val MAX_SOURCES = 20
        const val MAX_PER_POLL = 10
        const val MAX_FEED_ITEMS = 25
        const val MAX_FEED_CHARS = 2_000_000
        const val CATCHUP_WINDOW_MS = 48L * 60L * 60L * 1000L
        const val SEND_SPACING_MS = 750L
        val YOUTUBE_HOSTS = setOf("youtube.com", "m.youtube.com")
        val TWITCH_LOGIN_PATTERN = Regex("^[a-z0-9_]{3,25}$")
        val DISCORD_ID = Regex("^[0-9]{17,20}$")
        val OWNER_PATTERN = Regex("^[A-Za-z0-9](?:[A-Za-z0-9-]{0,37}[A-Za-z0-9])?$")
        val REPOSITORY_PATTERN = Regex("^[A-Za-z0-9_.-]{1,100}$")
        val FEED_FIELDS = setOf("title", "id", "guid", "published", "updated", "summary", "description", "content", "pubdate", "name")
    }
}
