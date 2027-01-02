package com.lanzkila.kirinbots.runtime.feeds.providers.medium
import com.lanzkila.kirinbots.runtime.feeds.FeedDefinition
import com.lanzkila.kirinbots.runtime.feeds.shared.*
import java.net.URI

class MediumProvider(http:PublicHttpsClient,reader:RssFeedReader):RssBackedProvider("medium",http,reader) {
 override suspend fun resolve(value:String):FeedDefinition {
  val u=checked(value.trim());val uri=URI(u);val host=uri.host.lowercase();val path=uri.path.trimEnd('/')
  val isMediumHost=host=="medium.com"||host=="www.medium.com"||host.endsWith(".medium.com")
  val feedPath=when {
   path=="/feed"||path.startsWith("/feed/")->path
   path.startsWith("/@")->"/feed$path"
   path.startsWith("/tag/")->"/feed$path"
   path.isNotBlank() && path!="/p"->"/feed$path"
   path.isBlank()&&!isMediumHost->"/feed"
   path.isBlank()&&host.endsWith(".medium.com")->"/feed"
   else->throw IllegalArgumentException("Masukkan URL profil, publication atau topic Medium.")
  }
  val base="${uri.scheme}://${uri.rawAuthority}"
  val identity=if(isMediumHost)base+path else base
  val feed=base+feedPath
  return FeedDefinition(type,identity,feed,feed)
 }
}
