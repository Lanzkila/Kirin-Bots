package com.lanzkila.kirinbots.runtime.feeds.providers.tumblr
import com.lanzkila.kirinbots.runtime.feeds.FeedDefinition
import com.lanzkila.kirinbots.runtime.feeds.shared.*
import java.net.URI

class TumblrProvider(http:PublicHttpsClient,reader:RssFeedReader):RssBackedProvider("tumblr",http,reader) {
 override suspend fun resolve(value:String):FeedDefinition {
  val u=checked(value.trim()); val uri=URI(u); val host=uri.host.lowercase(); val path=uri.path.trimEnd('/')
  val blog=host.endsWith(".tumblr.com")&&host!="www.tumblr.com"
  val feedPath=when {
   path=="/rss"||path.endsWith("/rss")->path
   path.isBlank()->"/rss"
   blog&&path.startsWith("/tagged/")->"$path/rss"
   else->throw IllegalArgumentException("URL Tumblr mesti berupa blog awam atau pautan RSS.")
  }
  val base="${uri.scheme}://${uri.rawAuthority}"
  val identity=base+(if(path=="/rss")"" else path)
  val feed=base+feedPath
  return FeedDefinition(type,identity,feed,feed)
 }
}
