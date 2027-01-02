package com.lanzkila.kirinbots.runtime.feeds.providers.bluesky
import com.lanzkila.kirinbots.runtime.feeds.FeedDefinition
import com.lanzkila.kirinbots.runtime.feeds.shared.*
import java.net.URI
class BlueskyProvider(http:PublicHttpsClient,reader:RssFeedReader):RssBackedProvider("bluesky",http,reader) {
 override suspend fun resolve(value:String):FeedDefinition {
  val u=checked(value.trim()); val uri=URI(u)
  require(uri.host.equals("bsky.app",true)) { "Untuk source Bluesky, masukkan link profil bsky.app." }
  val handle=PROFILE.matchEntire(uri.path.trimEnd('/'))?.groupValues?.get(1)?.lowercase()
   ?.takeIf { value -> value.split('.').all { LABEL.matches(it) } }
   ?: throw IllegalArgumentException("URL Bluesky mesti berupa profil seperti https://bsky.app/profile/nama.bsky.social.")
  val canonical="https://bsky.app/profile/$handle"
  return FeedDefinition(type,handle,canonical,"$canonical/rss")
 }
 companion object {
  private val PROFILE=Regex("^/profile/([A-Za-z0-9.-]{1,253})/?$")
  private val LABEL=Regex("^[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?$")
 }
}
