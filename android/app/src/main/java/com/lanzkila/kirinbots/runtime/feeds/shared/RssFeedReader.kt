package com.lanzkila.kirinbots.runtime.feeds.shared

import android.text.Html
import android.util.Xml
import com.lanzkila.kirinbots.runtime.feeds.FeedItem
import org.xmlpull.v1.XmlPullParser
import java.io.StringReader
import java.time.Instant
import java.time.OffsetDateTime
import java.time.ZonedDateTime
import java.time.format.DateTimeFormatter

class RssFeedReader(private val http: PublicHttpsClient) {
    suspend fun read(url: String, fallbackAuthor: String = ""): List<FeedItem> {
        val page = http.getText(url)
        return parse(page.body, fallbackAuthor)
    }

    fun parse(xml: String, fallbackAuthor: String = ""): List<FeedItem> {
        require(xml.length <= MAX_XML_CHARS) { "Feed XML terlalu besar." }
        val parser = Xml.newPullParser()
        parser.setFeature(XmlPullParser.FEATURE_PROCESS_DOCDECL, false)
        parser.setInput(StringReader(xml))
        val items = mutableListOf<FeedItem>()
        var current: MutableMap<String, String>? = null
        var authorDepth = false
        var event = parser.eventType
        while (event != XmlPullParser.END_DOCUMENT && items.size < MAX_ITEMS) {
            when (event) {
                XmlPullParser.START_TAG -> {
                    val tag = parser.name.orEmpty().lowercase()
                    if (tag == "item" || tag == "entry") {
                        current = linkedMapOf()
                        authorDepth = false
                    } else if (current != null) {
                        when (tag) {
                            "author" -> authorDepth = true
                            "link" -> {
                                val href = parser.getAttributeValue(null, "href")
                                val rel = parser.getAttributeValue(null, "rel")
                                if (!href.isNullOrBlank() && (rel.isNullOrBlank() || rel == "alternate")) {
                                    current["link"] = href
                                } else if (href.isNullOrBlank()) {
                                    val value = runCatching { parser.nextText() }.getOrDefault("")
                                    if (value.isNotBlank()) current["link"] = value
                                }
                            }
                            "enclosure", "thumbnail", "content" -> {
                                val image = parser.getAttributeValue(null, "url")
                                    ?: parser.getAttributeValue(null, "href")
                                if (!image.isNullOrBlank() && current["image"].isNullOrBlank()) {
                                    current["image"] = image
                                }
                            }
                            "name" -> {
                                if (authorDepth) current["author"] = runCatching { parser.nextText() }.getOrDefault("")
                            }
                            "title", "id", "guid", "pubdate", "published", "updated",
                            "date", "summary", "description", "content:encoded", "encoded" -> {
                                val value = runCatching { parser.nextText() }.getOrDefault("")
                                val key = if (tag == "encoded") "content" else tag
                                if (value.isNotBlank()) current[key] = value
                            }
                        }
                    }
                }
                XmlPullParser.END_TAG -> {
                    val tag = parser.name.orEmpty().lowercase()
                    if (tag == "author") authorDepth = false
                    if ((tag == "item" || tag == "entry") && current != null) {
                        val data = current
                        val link = PublicHttpsClient.safeLink(data["link"] ?: data["guid"] ?: data["id"])
                        val rawTitle = data["title"].orEmpty().ifBlank {
                            data["description"].orEmpty().ifBlank { data["summary"].orEmpty() }
                        }
                        val title = clean(rawTitle, 320)
                        val key = data["guid"].orEmpty().ifBlank { data["id"].orEmpty() }
                            .ifBlank { link.orEmpty() }
                        if (title.isNotBlank() && link != null && key.isNotBlank()) {
                            items += FeedItem(
                                key = key.take(500),
                                title = title,
                                author = clean(data["author"].orEmpty().ifBlank { fallbackAuthor }, 180),
                                description = clean(
                                    data["content"].orEmpty().ifBlank {
                                        data["description"].orEmpty().ifBlank { data["summary"].orEmpty() }
                                    }, 1200
                                ),
                                link = link,
                                publishedAt = parseDate(
                                    data["published"].orEmpty().ifBlank {
                                        data["updated"].orEmpty().ifBlank { data["pubdate"].orEmpty().ifBlank { data["date"].orEmpty() } }
                                    }
                                ),
                                imageUrl = PublicHttpsClient.safeLink(data["image"])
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

    private fun clean(value: String, max: Int): String = Html.fromHtml(
        value.replace(Regex("(?is)<script\\b[^>]*>.*?</script>"), " ")
            .replace(Regex("(?is)<style\\b[^>]*>.*?</style>"), " "),
        Html.FROM_HTML_MODE_LEGACY
    ).toString()
        .replace(Regex("[\\u0000-\\u001f\\u007f]"), " ")
        .replace(Regex("\\s+"), " ")
        .replace("@", "@\u200B")
        .trim()
        .take(max)

    private fun parseDate(value: String): Long? {
        if (value.isBlank()) return null
        return runCatching { Instant.parse(value).toEpochMilli() }
            .recoverCatching { OffsetDateTime.parse(value).toInstant().toEpochMilli() }
            .recoverCatching { ZonedDateTime.parse(value, DateTimeFormatter.RFC_1123_DATE_TIME).toInstant().toEpochMilli() }
            .getOrNull()
    }

    companion object {
        private const val MAX_ITEMS = 40
        private const val MAX_XML_CHARS = 2 * 1024 * 1024
    }
}
