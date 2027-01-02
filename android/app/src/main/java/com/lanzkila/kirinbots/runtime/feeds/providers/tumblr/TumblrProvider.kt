package com.lanzkila.kirinbots.runtime.feeds.providers.tumblr
import com.lanzkila.kirinbots.runtime.feeds.FeedDefinition
import com.lanzkila.kirinbots.runtime.feeds.shared.*
import java.net.URI
class TumblrProvider(http:PublicHttpsClient,reader:RssFeedReader):RssBackedProvider("tumblr",http,reader) {
 override suspend fun resolve(value:String):FeedDefinition {
  val u=checked(value.trim()); val uri=URI(u); val host=uri.host.lowercase(); val path=uri.path.trimEnd('/')
  require(host.endsWith(".tumblr.com") && host!="www.tumblr.com") { "URL Tumblr mesti berupa blog awam seperti https://nama.tumblr.com." }
  require(path.isBlank() || path.startsWith("/tagged/") || path=="/rss") { "URL Tumblr mesti berupa blog atau halaman tag awam." }
  val base="${uri.scheme}://${uri.rawAuthority}"
  val feedPath=when { path=="/rss"->"/rss"; path.startsWith("/tagged/")->"$path/rss"; else->"/rss" }
  return FeedDefinition(type,base,u,"$base$feedPath")
 }
}
