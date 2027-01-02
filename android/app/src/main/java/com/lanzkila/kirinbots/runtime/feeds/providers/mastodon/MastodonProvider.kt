package com.lanzkila.kirinbots.runtime.feeds.providers.mastodon
import com.lanzkila.kirinbots.runtime.feeds.FeedDefinition
import com.lanzkila.kirinbots.runtime.feeds.shared.*
import java.net.URI
class MastodonProvider(http:PublicHttpsClient,reader:RssFeedReader):RssBackedProvider("mastodon",http,reader) {
 override suspend fun resolve(value:String):FeedDefinition {
  val u=checked(value.trim()); val uri=URI(u)
  val user=PROFILE.matchEntire(uri.path.trimEnd('/'))?.groupValues?.get(1)
   ?: throw IllegalArgumentException("URL Mastodon mesti pautan profil awam seperti https://mastodon.social/@nama.")
  val base="${uri.scheme}://${uri.rawAuthority}"; val canonical="$base/@$user"
  return FeedDefinition(type,canonical,canonical,"$base/users/$user.rss")
 }
 companion object { private val PROFILE=Regex("^/(?:@|users/)([A-Za-z0-9_.-]{1,64})(?:\\\\.rss)?$") }
}
