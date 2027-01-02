package com.lanzkila.kirinbots.runtime.feeds.providers.twitch
import com.lanzkila.kirinbots.runtime.TwitchCredentialsStore
import com.lanzkila.kirinbots.runtime.feeds.*
import com.lanzkila.kirinbots.runtime.feeds.shared.PublicHttpsClient
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import okhttp3.FormBody
import okhttp3.OkHttpClient
import okhttp3.Request
import org.json.JSONObject
import java.net.URI
import java.time.Instant
import java.util.concurrent.TimeUnit
class TwitchProvider(context:android.content.Context):FeedProvider {
 override val type="twitch"
 private val credentials=TwitchCredentialsStore(context.applicationContext)
 private val http=OkHttpClient.Builder().callTimeout(12,TimeUnit.SECONDS).connectTimeout(5,TimeUnit.SECONDS).readTimeout(8,TimeUnit.SECONDS).build()
 @Volatile private var accessToken:String?=null
 @Volatile private var tokenUntil=0L
 @Volatile private var tokenClientId:String?=null
 override suspend fun resolve(value:String):FeedDefinition {
  val u=PublicHttpsClient.validatePublicHttps(value.trim()); val uri=URI(u)
  require(uri.host.lowercase() in setOf("twitch.tv","www.twitch.tv","m.twitch.tv")) { "Untuk source Twitch, masukkan URL channel Twitch." }
  val parts=uri.path.trim('/').split('/').filter(String::isNotBlank)
  val login=parts.singleOrNull().orEmpty().lowercase()
  require(LOGIN.matches(login)&&login !in RESERVED) { "URL Twitch mesti berupa pautan channel seperti https://www.twitch.tv/nama." }
  val canonical="https://www.twitch.tv/$login"
  return FeedDefinition(type,login,canonical,canonical)
 }
 override suspend fun fetch(feed:FeedSubscription):List<FeedItem> = withContext(Dispatchers.IO) {
  val config=credentials.readCredentials() ?: throw IllegalStateException("Simpan Twitch Client ID dan Client Secret dalam KirinBots Settings dahulu.")
  val token=validToken(config.clientId,config.clientSecret)
  val request=Request.Builder().url("https://api.twitch.tv/helix/streams?user_login=${feed.source}")
   .header("Client-Id",config.clientId).header("Authorization","Bearer $token").get().build()
  val payload=http.newCall(request).execute().use { response ->
   val json=JSONObject(response.body?.string().orEmpty().ifBlank { "{}" })
   if(!response.isSuccessful)throw IllegalStateException("Twitch Helix API gagal (HTTP ${response.code}).")
   json
  }
  val live=payload.optJSONArray("data")?.optJSONObject(0) ?: return@withContext emptyList()
  val id=live.optString("id"); if(id.isBlank())return@withContext emptyList()
  val image=live.optString("thumbnail_url").takeIf { it.startsWith("https://") }?.replace("{width}","1280")?.replace("{height}","720")
  listOf(FeedItem(id,live.optString("title").ifBlank { "Sedang LIVE" },live.optString("user_name").ifBlank { feed.source },
   live.optString("game_name").ifBlank { "Streaming" }+" · "+live.optInt("viewer_count",0).coerceAtLeast(0)+" penonton",
   "https://www.twitch.tv/${feed.source}",runCatching { Instant.parse(live.optString("started_at")).toEpochMilli() }.getOrNull(),image))
 }
 private fun validToken(clientId:String,secret:String):String {
  if(!accessToken.isNullOrBlank()&&System.currentTimeMillis()<tokenUntil&&tokenClientId==clientId)return accessToken!!
  val request=Request.Builder().url("https://id.twitch.tv/oauth2/token").post(FormBody.Builder()
   .add("client_id",clientId).add("client_secret",secret).add("grant_type","client_credentials").build()).build()
  val payload=http.newCall(request).execute().use { response ->
   val json=JSONObject(response.body?.string().orEmpty().ifBlank { "{}" })
   if(!response.isSuccessful||json.optString("access_token").isBlank())throw IllegalStateException("Twitch OAuth gagal (HTTP ${response.code}). Semak Client ID/Secret.")
   json
  }
  val lifetime=payload.optLong("expires_in",3600L).coerceAtLeast(120L)
  accessToken=payload.optString("access_token");tokenClientId=clientId
  tokenUntil=System.currentTimeMillis()+(lifetime-60L).coerceAtLeast(60L)*1000L
  return accessToken!!
 }
 companion object { private val LOGIN=Regex("^[a-z0-9_]{1,25}$");private val RESERVED=setOf("directory","downloads","jobs","p","videos","clip") }
}
