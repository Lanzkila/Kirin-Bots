package com.lanzkila.kirinbots.runtime.feeds.providers.tiktok
import com.lanzkila.kirinbots.runtime.feeds.*
import com.lanzkila.kirinbots.runtime.feeds.shared.*
import java.net.URI
import kotlinx.coroutines.async
import kotlinx.coroutines.coroutineScope
class TikTokProvider(private val reader:RssFeedReader):TikTokFeedProvider {
 override val type="tiktok"
 override suspend fun resolve(value:String):FeedDefinition {
  val u=PublicHttpsClient.validatePublicHttps(value.trim()); val uri=URI(u)
  require(uri.host.lowercase() in setOf("tiktok.com","www.tiktok.com","m.tiktok.com")) { "Untuk source TikTok, masukkan link profil TikTok awam." }
  val user=PROFILE.matchEntire(uri.path)?.groupValues?.get(1)
   ?:throw IllegalArgumentException("Masukkan link profil TikTok seperti https://www.tiktok.com/@nama, bukan pautan video.")
  val canonical="https://www.tiktok.com/@$user"
  return FeedDefinition(type,user,canonical,videoFeed(user))
 }
 override suspend fun fetchSnapshot(feed:FeedSubscription):TikTokSnapshot=coroutineScope {
  val user=feed.source.removePrefix("@")
  val videos=async { reader.read(videoFeed(user),"@$user").filter { isTikTokVideoLink(it.link) } }
  val live=async {
   val item=reader.read(liveFeed(user),"@$user").firstOrNull() ?: throw IllegalStateException("Feed TikTok LIVE kosong.")
   val suffix=Regex(":(\\d+)$").find(item.key)?.groupValues?.get(1); val title=item.title.lowercase()
   val status=when { suffix=="2"||title.contains("going live now")||title.contains("is live")->"live"; suffix=="4"||title.contains("not live currently")||title.contains("is not live")->"offline"; else->throw IllegalStateException("Status TikTok LIVE tidak dikenali daripada RSSHub.") }
   val parsed=runCatching { URI(item.link) }.getOrNull()
   val link=if(parsed?.host?.lowercase() in setOf("tiktok.com","www.tiktok.com","m.tiktok.com") && parsed?.scheme=="https") item.link else "https://www.tiktok.com/@$user/live"
   item.copy(key=item.key.ifBlank { "$user:$status:${item.publishedAt ?: 0L}" },title=if(status=="live") item.title else "Siaran LIVE telah tamat",
    description=if(status=="live") "Creator sedang bersiaran secara langsung di TikTok." else "Creator kini tidak lagi bersiaran secara langsung.",link=link,liveStatus=status)
  }
  val videoItems=runCatching { videos.await() }.getOrDefault(emptyList())
  val liveItem=runCatching { live.await() }.getOrNull()
  val errors=buildList { if(videoItems.isEmpty())add("Video TikTok tidak dapat dibaca."); if(liveItem==null)add("Status TikTok LIVE tidak dapat dibaca.") }
  if(videoItems.isEmpty()&&liveItem==null) throw IllegalStateException(errors.joinToString(" "))
  TikTokSnapshot(videoItems,liveItem,errors)
 }
 private fun videoFeed(user:String)="https://rsshub.app/tiktok/user/@$user"
 private fun liveFeed(user:String)="https://rsshub.app/tiktok/live/@$user"
 private fun isTikTokVideoLink(value:String):Boolean {
  val uri=runCatching { URI(value) }.getOrNull() ?: return false
  return uri.scheme.equals("https",true) &&
   uri.host?.lowercase() in setOf("tiktok.com","www.tiktok.com","m.tiktok.com") &&
   uri.rawUserInfo==null && uri.port==-1
 }
 companion object { private val PROFILE=Regex("^/@([A-Za-z0-9._]{2,24})/?$") }
}
