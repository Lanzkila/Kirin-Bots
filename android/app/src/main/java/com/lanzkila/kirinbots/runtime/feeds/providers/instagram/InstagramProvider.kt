package com.lanzkila.kirinbots.runtime.feeds.providers.instagram
import com.lanzkila.kirinbots.runtime.feeds.*
import com.lanzkila.kirinbots.runtime.feeds.shared.*
import java.net.URI
class InstagramProvider(http:PublicHttpsClient,reader:RssFeedReader):RssBackedProvider("instagram",http,reader) {
 override suspend fun resolve(value:String):FeedDefinition {
  val u=checked(value.trim()); val uri=URI(u)
  require(uri.host.lowercase() in setOf("instagram.com","www.instagram.com")) { "Untuk source Instagram, masukkan link profil awam Instagram." }
  val user=uri.path.trim('/').takeIf { PROFILE.matches(it) && it.lowercase() !in RESERVED }
   ?: throw IllegalArgumentException("URL Instagram mesti berupa profil awam seperti https://www.instagram.com/nama.")
  return FeedDefinition(type,user,"https://www.instagram.com/$user/","https://rsshub.app/picnob/user/$user")
 }
 override suspend fun fetch(feed:FeedSubscription):List<FeedItem> {
  val first=runCatching { reader.read(feed.feedUrl,"@${feed.source}") }.getOrDefault(emptyList())
  if(first.isNotEmpty()) return first
  val fallback=reader.read("https://rsshub.app/picuki/profile/${feed.source}","@${feed.source}")
  if(fallback.isEmpty()) throw IllegalStateException("Instagram tidak dapat dibaca melalui feed awam.")
  return fallback
 }
 companion object {
  private val PROFILE=Regex("^[A-Za-z0-9._]{1,30}$")
  private val RESERVED=setOf("about","accounts","api","developer","direct","explore","legal","p","press","reel","reels","stories","web")
 }
}
