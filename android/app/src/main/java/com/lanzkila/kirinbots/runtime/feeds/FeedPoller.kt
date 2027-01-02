package com.lanzkila.kirinbots.runtime.feeds
import com.lanzkila.kirinbots.runtime.NotificationCommandPort
import com.lanzkila.kirinbots.runtime.UnifiedNotificationDataStore
import com.lanzkila.kirinbots.runtime.feeds.storage.FeedSubscriptionStore
import dev.kord.core.Kord
import kotlinx.coroutines.delay
import java.util.concurrent.atomic.AtomicBoolean
class FeedPoller(private val store:FeedSubscriptionStore,private val providers:FeedProviderRegistry,private val history:UnifiedNotificationDataStore) {
 private val polling=AtomicBoolean(false)
 suspend fun poll(kord:Kord,notifications:NotificationCommandPort) {
  if(!polling.compareAndSet(false,true))return
  try { for(guild in store.guildIds()) for(initial in store.subscriptions(guild)) {
   try { if(initial.type=="tiktok")pollTikTok(kord,notifications,guild,initial) else pollStandard(kord,notifications,guild,initial) }
   catch(error:Exception) { store.updateError(guild,initial.id,System.currentTimeMillis(),error.message?:error.javaClass.simpleName) }
  } } finally { polling.set(false) }
 }
 private suspend fun pollStandard(kord:Kord,n:NotificationCommandPort,guild:String,feed:FeedSubscription) {
  val items=providers.fetch(feed).sortedByDescending { it.publishedAt?:0L }; val now=System.currentTimeMillis()
  if(items.isEmpty()){
   val offline=if(feed.type=="twitch")feed.copy(lastKey="offline",lastSeenAt=now,lastCheckedAt=now,lastError=null)
    else feed.copy(lastCheckedAt=now,lastError=null)
   store.update(offline);return
  }
  val newest=items.first()
  if(feed.lastKey.isNullOrBlank()&&feed.lastSeenAt==null){
   store.update(feed.copy(lastKey=newest.key,lastSeenAt=newest.publishedAt?:now,lastCheckedAt=now,lastError=null));return
  }
  if(feed.type=="twitch"&&feed.lastKey=="offline"){
   if((newest.publishedAt?:0L)>(feed.lastSeenAt?:0L)){
    if(deliver(kord,n,guild,feed,newest)){
     store.update(feed.copy(lastKey=newest.key,lastSeenAt=newest.publishedAt?:now,lastCheckedAt=now,lastError=null))
    }
   } else store.update(feed.copy(lastKey=newest.key,lastSeenAt=newest.publishedAt?:now,lastCheckedAt=now,lastError=null))
   return
  }
  val pos=items.indexOfFirst { it.key==feed.lastKey }
  val candidates=if(pos>=0)items.take(pos) else items.filter {(it.publishedAt?:0L)>(feed.lastSeenAt?:0L)}
  val fresh=candidates.filter {(it.publishedAt?:0L)>=now-CATCHUP}.sortedBy { it.publishedAt?:0L }.take(MAX_PER_POLL)
  var current=feed
  for(item in fresh){ if(!deliver(kord,n,guild,current,item)){break}; current=current.copy(lastKey=item.key,lastSeenAt=item.publishedAt?:now);store.update(current);delay(SPACING) }
  if(fresh.isEmpty()&&newest.key!=feed.lastKey)current=current.copy(lastKey=newest.key,lastSeenAt=newest.publishedAt?:now)
  store.update(current.copy(lastCheckedAt=now,lastError=null))
 }
 private suspend fun pollTikTok(kord:Kord,n:NotificationCommandPort,guild:String,feed:FeedSubscription) {
  val snap=providers.tiktokSnapshot(feed);val now=System.currentTimeMillis();var current=feed
  val newest=snap.videos.maxByOrNull { it.publishedAt?:0L }
  if(newest!=null){
   val candidates=if(feed.lastVideoKey.isNullOrBlank()){
    if(feed.lastVideoSeenAt==null){
     current=current.copy(lastVideoKey=newest.key,lastVideoSeenAt=newest.publishedAt?:now)
     emptyList()
    } else snap.videos.filter {(it.publishedAt?:0L)>(feed.lastVideoSeenAt?:0L)}
   } else {
    val pos=snap.videos.indexOfFirst { it.key==feed.lastVideoKey }
    if(pos>=0)snap.videos.take(pos) else snap.videos.filter {(it.publishedAt?:0L)>(feed.lastVideoSeenAt?:0L)}
   }
   val fresh=candidates.filter {(it.publishedAt?:0L)>=now-CATCHUP}.sortedBy { it.publishedAt?:0L }.take(MAX_PER_POLL)
   for(item in fresh){if(!deliver(kord,n,guild,current,item))break;current=current.copy(lastVideoKey=item.key,lastVideoSeenAt=item.publishedAt?:now);store.update(current);delay(SPACING)}
   if(candidates.isEmpty()&&newest.key!=current.lastVideoKey)current=current.copy(lastVideoKey=newest.key,lastVideoSeenAt=newest.publishedAt?:now)
  }
  val live=snap.live
  if(live!=null){
   val status=live.liveStatus
   if(current.lastLiveStatus.isNullOrBlank())current=current.copy(lastLiveStatus=status,lastLiveKey=live.key)
   else if(!status.isNullOrBlank()&&status!=current.lastLiveStatus){
    val event=live.copy(title=if(status=="live")"TikTok LIVE bermula" else "TikTok LIVE tamat")
    if(deliver(kord,n,guild,current,event)){current=current.copy(lastLiveStatus=status,lastLiveKey=live.key);store.update(current);delay(SPACING)}
   } else if(status=="live"&&current.lastLiveKey!=live.key){
    if(deliver(kord,n,guild,current,live.copy(title="TikTok LIVE bermula"))){current=current.copy(lastLiveStatus=status,lastLiveKey=live.key);store.update(current);delay(SPACING)}
   }
  }
  current=current.copy(lastCheckedAt=now,lastError=snap.errors.joinToString("; ").takeIf { it.isNotBlank() });store.update(current)
 }
 private suspend fun deliver(kord:Kord,n:NotificationCommandPort,guild:String,feed:FeedSubscription,item:FeedItem):Boolean{
  val icon=when(feed.type){"youtube"->"▶️";"twitch"->"🔴";"github"->"📦";"tiktok"->"🎵";"instagram"->"📷";"bluesky"->"🦋";"mastodon"->"🐘";"medium"->"✍️";"tumblr"->"🌀";"substack"->"📰";else->"🔗"}
  val title=clean(item.title,260);val author=clean(item.author.ifBlank { feed.source },180);val body=clean(item.description,700)
  val time=item.publishedAt?.takeIf { it>0L }?.div(1000L)?.let {"<t:$it:F> · <t:$it:R>"}?:"Tarikh tidak tersedia"
  val message=buildString{appendLine("$icon **${feed.type.uppercase()} · Kemas kini baharu**");appendLine("**$title**");appendLine(author);if(body.isNotBlank())appendLine(body);appendLine("Diterbitkan: $time");append(item.link)}.take(3900)
  val roles=feed.roleId?.takeIf { ROLE.matches(it) }?.let(::listOf).orEmpty()
  val content=if(roles.isEmpty())message else roles.joinToString(" ") { "<@&$it>" }+"\n"+message
  val result=n.sendOrQueue(kord,guild,feed.channelId,feed.type,content,roles)
  if(!result.sent&&!result.queued)return false
  history.record(platform=feed.type,title=item.title,body=item.description,source=feed.source,url=item.link,imageUrl=item.imageUrl,publishedAt=item.publishedAt,key=item.key,guildId=guild,channelId=feed.channelId,queued=result.queued)
  return true
 }
 private fun clean(value:String,max:Int)=value.replace(Regex("(?is)<script\\b[^>]*>.*?</script>")," ").replace(Regex("<[^>]+>")," ").replace("@","@\u200B").replace(Regex("\\s+")," ").trim().take(max)
 companion object{private const val MAX_PER_POLL=10;private const val CATCHUP=7L*24*60*60*1000;private const val SPACING=750L;private val ROLE=Regex("^[0-9]{17,20}$")}
}