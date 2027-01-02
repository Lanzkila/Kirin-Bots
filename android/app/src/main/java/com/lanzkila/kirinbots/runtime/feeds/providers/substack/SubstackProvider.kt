package com.lanzkila.kirinbots.runtime.feeds.providers.substack
import com.lanzkila.kirinbots.runtime.feeds.FeedDefinition
import com.lanzkila.kirinbots.runtime.feeds.shared.*
import java.net.URI
class SubstackProvider(http:PublicHttpsClient,reader:RssFeedReader):RssBackedProvider("substack",http,reader) {
 override suspend fun resolve(value:String):FeedDefinition {
  val u=checked(value.trim()); val uri=URI(u)
  require(uri.host.lowercase().endsWith(".substack.com") && uri.host.lowercase()!="substack.com") { "URL Substack mesti berupa publication seperti https://nama.substack.com." }
  val base="${uri.scheme}://${uri.rawAuthority}"
  return FeedDefinition(type,base,base,"$base/feed")
 }
}
