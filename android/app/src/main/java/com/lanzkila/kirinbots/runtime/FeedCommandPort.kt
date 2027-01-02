package com.lanzkila.kirinbots.runtime
import android.content.Context
import dev.kord.common.entity.Permission
import dev.kord.common.entity.Snowflake
import dev.kord.core.Kord
import dev.kord.core.behavior.interaction.respondEphemeral
import dev.kord.core.behavior.interaction.response.respond
import dev.kord.core.event.interaction.GuildChatInputCommandInteractionCreateEvent
import dev.kord.rest.builder.interaction.integer
import dev.kord.rest.builder.interaction.role
import dev.kord.rest.builder.interaction.string
import dev.kord.rest.builder.interaction.subCommand
import com.lanzkila.kirinbots.runtime.feeds.*
import com.lanzkila.kirinbots.runtime.feeds.storage.FeedSubscriptionStore
import java.util.UUID
/** Unified Android /notify add/list/remove/test port; invoked text channel is the delivery target. */
class FeedCommandPort(context:Context) {
 private val store=FeedSubscriptionStore(context.applicationContext)
 private val providers=FeedProviderRegistry(context.applicationContext)
 private val history=UnifiedNotificationDataStore(context.applicationContext)
 private val poller=FeedPoller(store,providers,history)
 suspend fun register(kord:Kord,guildId:Snowflake,existingNames:MutableSet<String>) {
  if("feedsetup" in existingNames)return
  kord.createGuildChatInputCommand(guildId,"feedsetup","Temporary definitions for unified notify feed commands") {
   subCommand("add","Subscribe to a public source in this Discord channel") {
    string("source","Provider for this feed") {
     required=true
     choice("YouTube","youtube");choice("Twitch","twitch");choice("GitHub","github");choice("TikTok","tiktok")
     choice("Instagram","instagram");choice("Bluesky","bluesky");choice("Mastodon","mastodon")
     choice("Medium","medium");choice("Tumblr","tumblr");choice("Substack","substack");choice("RSS / Atom","rss")
    }
    string("url","Public profile, repository or RSS URL") { required=true;minLength=8;maxLength=2048 }
    role("role","Optional role to ping on new items") { required=false }
   }
   subCommand("list","List the feed subscriptions for this server")
   subCommand("remove","Remove a feed subscription") {
    integer("id","Subscription number shown by notify list") { required=true;minValue=1L;maxValue=50L }
   }
   subCommand("test","Send the latest item from a subscribed feed") {
    integer("id","Subscription number shown by notify list") { required=true;minValue=1L;maxValue=50L }
   }
  }
  existingNames+="feedsetup"
 }
 suspend fun handle(event:GuildChatInputCommandInteractionCreateEvent,kord:Kord,notifications:NotificationCommandPort):Boolean {
  val command=event.interaction.command
  if(command.legacyFamilyRootName()!="notify")return false
  val sub=command.legacyFamilySubCommandName()
  if(sub !in setOf("add","list","remove","test"))return false
  val interaction=event.interaction;val guildId=interaction.guildId.toString()
  when(sub) {
   "add"->{
    if(!requireManageGuild(event))return true
    val type=command.strings["source"]?.lowercase().orEmpty()
    val value=command.strings["url"]?.trim().orEmpty()
    if(type !in providers.types()||value.isBlank()){interaction.respondEphemeral{content="Pilih Source dan masukkan URL HTTPS awam."};return true}
    val response=interaction.deferEphemeralResponse()
    try {
     val definition=providers.resolve(type,value);val channelId=interaction.channelId.toString()
     var subscription=FeedSubscription(UUID.randomUUID().toString(),definition.type,definition.source,definition.url,definition.feedUrl,channelId,
      roleId=command.roles["role"]?.id?.toString())
     val now=System.currentTimeMillis()
     if(type=="tiktok") {
      val snap=providers.tiktokSnapshot(subscription);val newest=snap.videos.maxByOrNull { it.publishedAt?:0L }
      subscription=subscription.copy(lastVideoKey=newest?.key,lastVideoSeenAt=newest?.publishedAt?:now,
       lastLiveStatus=snap.live?.liveStatus,lastLiveKey=snap.live?.key,lastCheckedAt=now)
     } else {
      val items=providers.fetch(subscription);val newest=items.firstOrNull()
      subscription=subscription.copy(lastKey=newest?.key?:if(type=="twitch")"offline" else null,lastSeenAt=newest?.publishedAt?:now,lastCheckedAt=now)
     }
     if(!store.add(guildId,subscription))response.respond{content="Source itu sudah dilanggan dalam channel ini, atau had 50 sumber server telah dicapai."}
     else response.respond{content="✅ **${type.uppercase()}** ditambah ke feed dalam <#$channelId>. Item semasa dijadikan baseline; notifikasi baharu akan dihantar ke channel ini."}
    } catch(error:Exception) {
     response.respond{content="❌ Feed tidak dapat ditambah: ${(error.message?:error.javaClass.simpleName).take(500)}"}
    }
   }
   "list"->{
    val rows=store.subscriptions(guildId)
    val lines=rows.mapIndexed { index,feed ->
     val role=feed.roleId?.let { " · <@&$it>" } ?: ""
     "**#${index+1} · ${feed.type.uppercase()}** · <#${feed.channelId}>$role\n${feed.url}"
    }
    interaction.respondEphemeral{content=("## Notification Feeds\n"+lines.joinToString("\n")).take(1900).ifBlank{"Belum ada feed. Gunakan /notify add."}}
   }
   "remove"->{
    if(!requireManageGuild(event))return true
    val id=command.integers["id"]?.toInt()?:0;val removed=store.remove(guildId,id)
    interaction.respondEphemeral{content=if(removed!=null)"Feed #$id (${removed.type.uppercase()}) dibuang." else "ID feed tidak dijumpai."}
   }
   "test"->{
    val id=command.integers["id"]?.toInt()?:0;val feed=store.subscriptions(guildId).getOrNull(id-1)
    if(feed==null){interaction.respondEphemeral{content="ID feed tidak dijumpai."};return true}
    val response=interaction.deferEphemeralResponse()
    try {
     val items=if(feed.type=="tiktok"){
      val snap=providers.tiktokSnapshot(feed)
      listOfNotNull(snap.videos.firstOrNull(),snap.live)
     }else providers.fetch(feed).firstOrNull()?.let(::listOf).orEmpty()
     if(items.isEmpty())response.respond{content="Feed tiada item terkini untuk ujian (Twitch mungkin sedang offline)."}
     else {
      var accepted=0
      for(item in items)if(sendTest(kord,notifications,guildId,feed,item))accepted++
      response.respond{content=if(accepted==items.size)"✅ $accepted notifikasi ujian dihantar atau dimasukkan ke queue." else "⚠️ $accepted/${items.size} notifikasi ujian dihantar atau dimasukkan ke queue."}
     }
    } catch(error:Exception){response.respond{content="❌ Feed test gagal: ${(error.message?:error.javaClass.simpleName).take(400)}"}}
   }
  }
  return true
 }
 suspend fun poll(kord:Kord,notifications:NotificationCommandPort)=poller.poll(kord,notifications)
 private suspend fun sendTest(kord:Kord,notifications:NotificationCommandPort,guild:String,feed:FeedSubscription,item:FeedItem):Boolean {
  val content="🔔 **${feed.type.uppercase()} · UJIAN**\n**${item.title.take(250)}**\n${item.author.take(180)}\n${item.link}"
  val role=feed.roleId?.takeIf { ROLE_ID.matches(it) }?.let(::listOf).orEmpty()
  val message=if(role.isEmpty())content else role.joinToString(" ") { "<@&$it>" }+"\n"+content
  val result=notifications.sendOrQueue(kord,guild,feed.channelId,feed.type,message,role)
  if(result.sent||result.queued)history.record(platform=feed.type,title=item.title,body=item.description,source=feed.source,url=item.link,
   imageUrl=item.imageUrl,publishedAt=item.publishedAt,key="test:${item.key}",guildId=guild,channelId=feed.channelId,queued=result.queued)
  return result.sent||result.queued
 }
 private suspend fun requireManageGuild(event:GuildChatInputCommandInteractionCreateEvent):Boolean {
  val guild=event.interaction.getGuild();val member=runCatching{guild.getMember(event.interaction.user.id)}.getOrNull()
  if(member==null||Permission.ManageGuild !in member.getPermissions()){event.interaction.respondEphemeral{content="❌ Perintah ini memerlukan permission **Manage Server**."};return false}
  return true
 }
 companion object{private val ROLE_ID=Regex("^[0-9]{17,20}$")}
}