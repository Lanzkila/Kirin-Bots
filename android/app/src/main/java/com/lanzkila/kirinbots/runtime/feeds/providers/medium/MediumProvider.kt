package com.lanzkila.kirinbots.runtime.feeds.providers.medium
import com.lanzkila.kirinbots.runtime.feeds.FeedDefinition
import com.lanzkila.kirinbots.runtime.feeds.shared.*
import java.net.URI
class MediumProvider(http:PublicHttpsClient,reader:RssFeedReader):RssBackedProvider("medium",http,reader) {
 override suspend fun resolve(value:String):FeedDefinition {
  val u=checked(value.trim()); val uri=URI(u); val path=uri.path.trimEnd('/')
  val feedPath=when {
   path=="/feed" || path.startsWith("/feed/")->path
   path.startsWith("/@") || path.startsWith("/tag/") || path.isNotBlank()->"/feed$path"
   uri.host.lowercase().endsWith(".medium.com")->"/feed"
   !uri.host.lowercase().let { it=="medium.com"||it=="www.medium.com" } && path.isBlank()->"/feed"
   else->throw IllegalArgumentException("Masukkan URL profil, publication atau topic Medium.")
  }
  val base="${uri.scheme}://${uri.rawAuthority}"; val source="$base$path"
  return FeedDefinition(type,source,source,"$base$feedPath")
 }
}
