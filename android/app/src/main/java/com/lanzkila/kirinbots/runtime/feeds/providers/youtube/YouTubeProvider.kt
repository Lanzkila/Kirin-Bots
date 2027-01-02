package com.lanzkila.kirinbots.runtime.feeds.providers.youtube
import com.lanzkila.kirinbots.runtime.feeds.*
import com.lanzkila.kirinbots.runtime.feeds.shared.*
import java.net.URI
class YouTubeProvider(http:PublicHttpsClient,reader:RssFeedReader):RssBackedProvider("youtube",http,reader) {
 override suspend fun resolve(value:String):FeedDefinition {
  val u=checked(value.trim()); val uri=URI(u)
  require(uri.host.lowercase() in HOSTS) { "Untuk source YouTube, masukkan URL channel YouTube." }
  val p=uri.path.trim('/').split('/').filter(String::isNotBlank)
  val id=when {
   p.size>=2 && p[0]=="channel" && CHANNEL.matches(p[1])->p[1]
   p.firstOrNull()?.startsWith("@")==true || p.firstOrNull() in setOf("c","user") -> {
    val page=http.getText(u,"text/html","Mozilla/5.0 (compatible; KirinBot/2.x)")
    val finalHost=runCatching { URI(page.finalUrl).host?.lowercase() }.getOrNull()
    require(finalHost in HOSTS) { "Redirect URL YouTube tidak sah." }
    CHANNEL_PATTERNS.firstNotNullOfOrNull { it.find(page.body)?.groupValues?.get(1) }
   }
   else->null
  } ?: throw IllegalArgumentException("Channel ID YouTube tidak dapat dikenal pasti. Gunakan pautan /channel/UC... jika nama channel gagal dikesan.")
  return FeedDefinition(type,id,u,"https://www.youtube.com/feeds/videos.xml?channel_id=$id")
 }
 override suspend fun fetch(feed:FeedSubscription):List<FeedItem> = super.fetch(feed).map { item ->
  val id=VIDEO_ID.find(item.link)?.groupValues?.get(1)
  item.copy(author=item.author.ifBlank { feed.source },imageUrl=id?.let { "https://i.ytimg.com/vi/$it/hqdefault.jpg" } ?: item.imageUrl)
 }
 companion object {
  private val HOSTS=setOf("youtube.com","www.youtube.com","m.youtube.com")
  private val CHANNEL=Regex("^UC[A-Za-z0-9_-]{22}$")
  private val CHANNEL_PATTERNS=listOf(
   Regex(""""channelId"\s*:\s*"(UC[A-Za-z0-9_-]{22})""""),
   Regex(""""externalId"\s*:\s*"(UC[A-Za-z0-9_-]{22})""""),
   Regex("""<meta[^>]*itemprop=["']channelId["'][^>]*content=["'](UC[A-Za-z0-9_-]{22})["']""",RegexOption.IGNORE_CASE),
   Regex("""<meta[^>]*content=["'](UC[A-Za-z0-9_-]{22})["'][^>]*itemprop=["']channelId["']""",RegexOption.IGNORE_CASE)
  )
  private val VIDEO_ID=Regex("(?:[?&]v=|youtu\\.be/)([A-Za-z0-9_-]{11})")
 }
}
