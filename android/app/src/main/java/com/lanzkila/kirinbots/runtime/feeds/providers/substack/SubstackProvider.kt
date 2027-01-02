package com.lanzkila.kirinbots.runtime.feeds.providers.substack
import com.lanzkila.kirinbots.runtime.feeds.FeedDefinition
import com.lanzkila.kirinbots.runtime.feeds.shared.*
import java.net.URI

class SubstackProvider(http:PublicHttpsClient,reader:RssFeedReader):RssBackedProvider("substack",http,reader) {
 override suspend fun resolve(value:String):FeedDefinition {
  val u=checked(value.trim()); val uri=URI(u); val host=uri.host.lowercase()
  val path=uri.path.trimEnd('/')
  val publication=host.endsWith(".substack.com")&&host!="substack.com"
  require(publication||path.isBlank()||path=="/feed") {
   "URL Substack mesti berupa publication seperti https://nama.substack.com atau domain custom publication."
  }
  val feed="${uri.scheme}://${uri.rawAuthority}/feed"
  return FeedDefinition(type,uri.scheme+"://"+uri.rawAuthority,feed,feed)
 }
}
