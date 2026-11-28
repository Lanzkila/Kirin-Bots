package com.lanzkila.kirinbots.runtime

import dev.kord.common.Color
import dev.kord.common.entity.Permission
import dev.kord.core.Kord
import dev.kord.core.behavior.channel.createMessage
import dev.kord.core.entity.channel.TextChannel
import dev.kord.core.event.message.MessageCreateEvent
import dev.kord.rest.builder.component.ActionRowBuilder
import dev.kord.rest.builder.component.MessageComponentBuilder
import dev.kord.rest.builder.message.EmbedBuilder
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import okhttp3.OkHttpClient
import okhttp3.Request
import java.io.ByteArrayOutputStream
import java.net.URI
import java.nio.charset.StandardCharsets
import java.util.Locale
import java.util.concurrent.TimeUnit
import kotlin.time.Clock

internal enum class AutoLinkKind {
    COSPLAY,
    MANGA,
    HENTAI_ANIME,
    STEAM_WORKSHOP,
    GAMEMAPS;

    val isAdult: Boolean
        get() = this == COSPLAY || this == MANGA || this == HENTAI_ANIME

    val isL4d2: Boolean
        get() = this == STEAM_WORKSHOP || this == GAMEMAPS
}

internal data class AutoLinkTarget(
    val kind: AutoLinkKind,
    val uri: URI
)

private data class LinkPageMetadata(
    val title: String = "",
    val description: String = "",
    val image: String? = null
)

/**
 * Automatic link embeds ported from Kirin-Bots Windows to the on-device Kord runtime.
 *
 * This module is deliberately separate from VideoCommandPort: the existing /video
 * command and its metadata behavior are not used or modified by automatic publishing.
 */
class AutoLinkPublisherPort {
    private val http = OkHttpClient.Builder()
        .callTimeout(7, TimeUnit.SECONDS)
        .connectTimeout(5, TimeUnit.SECONDS)
        .readTimeout(7, TimeUnit.SECONDS)
        .followRedirects(false)
        .followSslRedirects(false)
        .build()

    suspend fun onMessage(event: MessageCreateEvent, kord: Kord): Boolean {
        if (event.guildId == null) return false

        val message = event.message
        if (message.author?.isBot != false || message.webhookId != null) return false

        val urls = extractUrls(message.content)
        if (urls.isEmpty()) return false

        val channel = runCatching { message.getChannel() as? TextChannel }.getOrNull() ?: return false
        val targets = urls.mapNotNull(::classifyUrl)
        val target = targets.firstOrNull { candidate ->
            when {
                candidate.kind.isAdult -> channel.isNsfw
                candidate.kind.isL4d2 -> isL4d2ChannelName(channel.name)
                else -> false
            }
        } ?: return false

        val permissions = runCatching { channel.getEffectivePermissions(kord.selfId) }.getOrNull()
            ?: return false
        if (Permission.ViewChannel !in permissions ||
            Permission.SendMessages !in permissions ||
            Permission.EmbedLinks !in permissions
        ) return false

        val metadata = loadPageMetadata(target.uri)
        val card = when {
            target.kind.isAdult -> adultCard(target, metadata)
            target.kind.isL4d2 -> l4d2Card(target, metadata)
            else -> return false
        }

        channel.createMessage {
            embeds = mutableListOf(card.first)
            components = mutableListOf<MessageComponentBuilder>(
                ActionRowBuilder().apply {
                    linkButton(target.uri.toASCIIString()) {
                        label = card.second
                    }
                }
            )
        }
        RuntimeEventMonitor.info("Auto link publisher", "Published " + target.kind.name + " link embed.")
        return true
    }

    private suspend fun loadPageMetadata(uri: URI): LinkPageMetadata = withContext(Dispatchers.IO) {
        try {
            val request = Request.Builder()
                .url(uri.toASCIIString())
                .header("User-Agent", "KirinBots-LinkPreview/1.0")
                .header("Accept", "text/html,application/xhtml+xml")
                .get()
                .build()

            http.newCall(request).execute().use { response ->
                if (!response.isSuccessful) return@withContext LinkPageMetadata()
                val body = response.body ?: return@withContext LinkPageMetadata()
                val mediaType = body.contentType()?.toString().orEmpty()
                if (!mediaType.contains("text/html", true) &&
                    !mediaType.contains("application/xhtml+xml", true)
                ) return@withContext LinkPageMetadata()

                val html = readHead(body.byteStream())
                if (html.isBlank()) return@withContext LinkPageMetadata()

                val title = metaContent(html, "og:title")
                    ?: TITLE_PATTERN.find(html)?.groupValues?.getOrNull(1)
                    ?.let(::decodeHtml)
                    .orEmpty()
                val description = metaContent(html, "og:description")
                    ?: metaContent(html, "description")
                    ?: ""
                val image = metaContent(html, "og:image")
                    ?.let { resolveImageUrl(uri, it) }

                LinkPageMetadata(
                    title = stripTags(title).trim().take(250),
                    description = stripTags(decodeHtml(description)).trim().take(900),
                    image = image
                )
            }
        } catch (_: Exception) {
            LinkPageMetadata()
        }
    }

    private fun readHead(input: java.io.InputStream): String {
        input.use { stream ->
            val output = ByteArrayOutputStream()
            val buffer = ByteArray(8 * 1024)
            while (output.size() < MAX_HTML_BYTES) {
                val remaining = MAX_HTML_BYTES - output.size()
                val read = stream.read(buffer, 0, minOf(buffer.size, remaining))
                if (read <= 0) break
                output.write(buffer, 0, read)
                val text = output.toString(StandardCharsets.UTF_8.name())
                if (HEAD_END_PATTERN.containsMatchIn(text)) return text
            }
            return output.toString(StandardCharsets.UTF_8.name())
        }
    }

    private fun adultCard(target: AutoLinkTarget, metadata: LinkPageMetadata): Pair<EmbedBuilder, String> {
        val label = when (target.kind) {
            AutoLinkKind.COSPLAY -> "COSPLAY"
            AutoLinkKind.MANGA -> "MANGA"
            AutoLinkKind.HENTAI_ANIME -> "HENTAI ANIME"
            else -> "ADULT COLLECTION"
        }
        val color = when (target.kind) {
            AutoLinkKind.COSPLAY -> 0xD66BA0
            AutoLinkKind.MANGA -> 0x9B7AE6
            AutoLinkKind.HENTAI_ANIME -> 0xB84B9B
            else -> 0x9B7AE6
        }
        val title = metadata.title.ifBlank { target.uri.host + target.uri.path.orEmpty() }
        val embed = EmbedBuilder().apply {
            this.color = Color(color)
            this.title = title.take(250)
            url = target.uri.toASCIIString()
            description = metadata.description.ifBlank { "Sumber asal dibuka melalui pautan di bawah." }
            author { name = "KIRIN • ADULT COLLECTION • 18+" }
            footer { text = "KirinBots • 18+ Age-Restricted Channel • " + label }
            timestamp = Clock.System.now()
            metadata.image?.let { image = it }
        }
        val button = when (target.kind) {
            AutoLinkKind.COSPLAY -> "Open Cosplay"
            AutoLinkKind.MANGA -> "Open Manga"
            AutoLinkKind.HENTAI_ANIME -> "Open Hentai Anime"
            else -> "Open Source"
        }
        return embed to button
    }

    private fun l4d2Card(target: AutoLinkTarget, metadata: LinkPageMetadata): Pair<EmbedBuilder, String> {
        val source = if (target.kind == AutoLinkKind.STEAM_WORKSHOP) "Steam Workshop" else "GameMaps"
        val title = metadata.title.ifBlank {
            if (target.kind == AutoLinkKind.STEAM_WORKSHOP) "Steam Workshop Item" else "GameMaps Download"
        }
        val searchable = (title + " " + metadata.description + " " + target.uri.path.orEmpty())
            .lowercase(Locale.ROOT)
        val isMap = MAP_HINTS.containsMatchIn(searchable)
        val contentType = if (isMap) "MAP / CAMPAIGN" else "ADD-ON"
        val embed = EmbedBuilder().apply {
            color = Color(if (isMap) 0xE67E22 else 0x5865F2)
            this.title = title.take(250)
            url = target.uri.toASCIIString()
            description = metadata.description.ifBlank {
                "Left 4 Dead 2 community content. Buka sumber asal untuk maklumat lanjut."
            }
            author {
                name = "KIRIN • LEFT 4 DEAD 2 • " +
                    if (target.kind == AutoLinkKind.STEAM_WORKSHOP) "STEAM WORKSHOP" else "GAMEMAPS"
            }
            field {
                name = "CONTENT TYPE"
                value = contentType
                inline = true
            }
            field {
                name = "SOURCE"
                value = source
                inline = true
            }
            footer { text = "KirinBots • Left 4 Dead 2 Community" }
            timestamp = Clock.System.now()
            metadata.image?.let { image = it }
        }
        return embed to if (isMap) "View Map" else "Open Add-on"
    }

    companion object {
        private const val MAX_HTML_BYTES = 512 * 1024
        private val URL_PATTERN = Regex("""https?://[^\s<>]+""", RegexOption.IGNORE_CASE)
        private val TRAILING_URL_PUNCTUATION = Regex("""[)\]}>.,!?]+$""")
        private val HEAD_END_PATTERN = Regex("""</head\s*>""", RegexOption.IGNORE_CASE)
        private val META_TAG_PATTERN = Regex("""<meta\b[^>]*>""", setOf(RegexOption.IGNORE_CASE, RegexOption.DOT_MATCHES_ALL))
        private val TITLE_PATTERN = Regex("""<title\b[^>]*>([\s\S]*?)</title\s*>""", RegexOption.IGNORE_CASE)
        private val ATTRIBUTE_PATTERN = Regex(
            """(?:^|\s)([a-zA-Z_:][-a-zA-Z0-9_:.]*)\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s>]+))""",
            RegexOption.IGNORE_CASE
        )
        private val MAP_HINTS = Regex(
            """campaign|map|mission|survival|map pack|level""",
            RegexOption.IGNORE_CASE
        )
        private val L4D2_CHANNEL_PATTERN = Regex(
            """l4d2|left[-_ ]?4[-_ ]?dead""",
            RegexOption.IGNORE_CASE
        )

        private val ADULT_DOMAINS = mapOf(
            AutoLinkKind.COSPLAY to setOf("cosplaytele.com"),
            AutoLinkKind.MANGA to setOf("hentainexus.com", "hentaifox.com"),
            AutoLinkKind.HENTAI_ANIME to setOf("hentaimama.io", "hentaimama.com", "oppai.stream")
        )

        private val L4D2_DOMAINS = setOf("steamcommunity.com", "gamemaps.com")

        internal fun extractUrls(content: String): List<String> =
            URL_PATTERN.findAll(content)
                .map { it.value.replace(TRAILING_URL_PUNCTUATION, "") }
                .filter(String::isNotBlank)
                .distinct()
                .take(5)
                .toList()

        internal fun isL4d2ChannelName(name: String): Boolean =
            L4D2_CHANNEL_PATTERN.containsMatchIn(name.lowercase(Locale.ROOT))

        internal fun classifyUrl(raw: String): AutoLinkTarget? {
            val uri = parseHttpUri(raw) ?: return null
            val host = uri.host.lowercase(Locale.ROOT).removeSuffix(".")

            for ((kind, domains) in ADULT_DOMAINS) {
                if (hostMatches(host, domains)) return AutoLinkTarget(kind, uri)
            }

            if (hostMatches(host, setOf("steamcommunity.com"))) {
                val validWorkshopPath = uri.path.orEmpty().contains("/sharedfiles/filedetails/")
                val hasItemId = uri.rawQuery.orEmpty().split("&").any { part ->
                    val separator = part.indexOf('=')
                    separator > 0 &&
                        part.substring(0, separator).equals("id", ignoreCase = true) &&
                        part.substring(separator + 1).matches(Regex("""\d+"""))
                }
                return if (validWorkshopPath && hasItemId) {
                    AutoLinkTarget(AutoLinkKind.STEAM_WORKSHOP, uri)
                } else null
            }

            if (hostMatches(host, setOf("gamemaps.com"))) {
                return AutoLinkTarget(AutoLinkKind.GAMEMAPS, uri)
            }
            return null
        }

        private fun hostMatches(host: String, domains: Set<String>): Boolean =
            domains.any { domain -> host == domain || host.endsWith("." + domain) }

        private fun parseHttpUri(raw: String): URI? {
            if (raw.length !in 9..2048) return null
            val uri = runCatching { URI(raw.trim()) }.getOrNull() ?: return null
            val scheme = uri.scheme?.lowercase(Locale.ROOT)
            if (scheme !in setOf("http", "https") || uri.host.isNullOrBlank() || uri.rawUserInfo != null) {
                return null
            }
            return uri
        }

        private fun resolveImageUrl(page: URI, rawImage: String): String? {
            val resolved = runCatching { page.resolve(URI(rawImage.trim())) }.getOrNull() ?: return null
            val scheme = resolved.scheme?.lowercase(Locale.ROOT)
            if (scheme !in setOf("http", "https") || resolved.host.isNullOrBlank() || resolved.rawUserInfo != null) {
                return null
            }
            return resolved.toASCIIString().takeIf { it.length <= 2048 }
        }

        private fun metaContent(html: String, key: String): String? {
            for (tag in META_TAG_PATTERN.findAll(html)) {
                val attributes = ATTRIBUTE_PATTERN.findAll(tag.value).associate { match ->
                    val value = match.groupValues.drop(2).firstOrNull(String::isNotEmpty).orEmpty()
                    match.groupValues[1].lowercase(Locale.ROOT) to value
                }
                val property = attributes["property"] ?: attributes["name"] ?: continue
                if (property.equals(key, ignoreCase = true)) {
                    return decodeHtml(attributes["content"].orEmpty())
                }
            }
            return null
        }

        private fun decodeHtml(value: String): String {
            val named = value
                .replace("&amp;", "&", ignoreCase = true)
                .replace("&quot;", "\"", ignoreCase = true)
                .replace("&#39;", "'", ignoreCase = true)
                .replace("&#x27;", "'", ignoreCase = true)
                .replace("&lt;", "<", ignoreCase = true)
                .replace("&gt;", ">", ignoreCase = true)
                .replace("&nbsp;", " ", ignoreCase = true)
            return NUMERIC_ENTITY_PATTERN.replace(named) { match ->
                val token = match.groupValues[1]
                val codePoint = runCatching {
                    if (token.startsWith("#x", ignoreCase = true)) {
                        token.substring(2).toInt(16)
                    } else {
                        token.substring(1).toInt()
                    }
                }.getOrNull()
                if (codePoint == null || !Character.isValidCodePoint(codePoint)) match.value
                else String(Character.toChars(codePoint))
            }
        }

        private fun stripTags(value: String): String =
            TAG_PATTERN.replace(value, " ").replace(WHITESPACE_PATTERN, " ").trim()

        private val NUMERIC_ENTITY_PATTERN = Regex("""&(#x[0-9a-f]+|#\d+);""", RegexOption.IGNORE_CASE)
        private val TAG_PATTERN = Regex("""<[^>]+>""")
        private val WHITESPACE_PATTERN = Regex("""\s+""")
    }
}
