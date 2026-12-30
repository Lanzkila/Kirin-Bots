package com.lanzkila.kirinbots.runtime

import android.util.Log
import dev.kord.common.entity.Permission
import dev.kord.common.entity.Snowflake
import dev.kord.core.Kord
import dev.kord.core.behavior.interaction.respondEphemeral
import dev.kord.core.behavior.interaction.response.respond
import dev.kord.core.entity.interaction.SubCommand
import dev.kord.core.event.interaction.GuildChatInputCommandInteractionCreateEvent
import dev.kord.rest.builder.interaction.ChatInputCreateBuilder
import dev.kord.rest.builder.interaction.integer
import dev.kord.rest.builder.interaction.role
import dev.kord.rest.builder.interaction.string
import dev.kord.rest.builder.interaction.subCommand
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import org.json.JSONObject
import java.util.concurrent.TimeUnit

/** AniList airing feed, server subscriptions and 48-hour catch-up. */
class AniListFeedPort(context:android.content.Context){
    private val store=AniListFeedDataStore(context.applicationContext)
    private val http=OkHttpClient.Builder()
        .callTimeout(18,TimeUnit.SECONDS)
        .connectTimeout(10,TimeUnit.SECONDS)
        .readTimeout(15,TimeUnit.SECONDS)
        .build()

    suspend fun register(kord:Kord,guildId:Snowflake,existingNames:MutableSet<String>){
        if("anilist" in existingNames)return
        kord.createGuildChatInputCommand(guildId,"anilist","Urus AniList feed dan subscription server"){
            subCommand("setchannel","Tetapkan channel feed; guna channel semasa")
            subCommand("removechannel","Hentikan feed server")
            subCommand("add","Langgan anime melalui AniList ID"){
                integer("id","AniList anime ID"){required=true;minValue=1L;maxValue=2147483647L}
            }
            subCommand("remove","Buang subscription AniList"){
                integer("id","AniList anime ID"){required=true;minValue=1L;maxValue=2147483647L}
            }
            subCommand("list","Lihat subscription server")
            subCommand("clear","Buang semua subscription")
            subCommand("test","Hantar contoh feed ke channel semasa")
            subCommand("setrole","Tetapkan role ping untuk feed AniList"){
                role("role","Role notifikasi"){required=true}
            }
            subCommand("removerole","Buang role ping AniList")
            subCommand("follow","Ikut anime untuk reminder peribadi"){
                integer("id","AniList anime ID"){required=true;minValue=1L;maxValue=2147483647L}
            }
            subCommand("unfollow","Buang reminder peribadi"){
                integer("id","AniList anime ID"){required=true;minValue=1L;maxValue=2147483647L}
            }
            subCommand("mylist","Lihat reminder anime peribadi")
            subCommand("seasonal","Senarai anime mengikut musim"){
                string("season","Musim; kosong = semasa"){required=false
                    choice("Winter","WINTER");choice("Spring","SPRING");choice("Summer","SUMMER");choice("Fall","FALL")}
                integer("year","Tahun; kosong = semasa"){required=false;minValue=1940L;maxValue=2100L}
            }
            subCommand("schedule","Jadual anime untuk satu musim"){
                string("season","Musim; kosong = semasa"){required=false
                    choice("Winter","WINTER");choice("Spring","SPRING");choice("Summer","SUMMER");choice("Fall","FALL")}
                integer("year","Tahun; kosong = semasa"){required=false;minValue=1940L;maxValue=2100L}
            }
            subCommand("studio","Cari studio anime"){
                string("name","Nama studio"){required=true;minLength=2;maxLength=100}
            }
            subCommand("manga","Cari maklumat manga"){
                string("name","Nama manga"){required=true;minLength=2;maxLength=100}
            }
            subCommand("staff","Cari seiyuu atau staff anime"){
                string("name","Nama staff"){required=true;minLength=2;maxLength=100}
            }
            subCommand("trending","Lihat anime atau manga trending"){
                string("type","Jenis media"){required=true;choice("Anime","ANIME");choice("Manga","MANGA")}
            }
        }
        existingNames+="anilist"
    }

    suspend fun handle(
        event:GuildChatInputCommandInteractionCreateEvent,
        kord:Kord,
        notifications:NotificationCommandPort
    ):Boolean{
        val interaction=event.interaction
        if(interaction.command.legacyFamilyRootName()!="anilist")return false
        val sub=interaction.command.legacyFamilySubCommandName()
        val guildId=interaction.guildId.toString()
        when(sub){
            "setchannel"->{
                if(!requireManageGuild(event))return true
                store.setChannel(guildId,interaction.channelId.toString())
                interaction.respondEphemeral{content="✅ AniList feed ditetapkan ke channel semasa."}
            }
            "setrole"->{
                if(!requireManageGuild(event))return true
                val roleId=interaction.command.roles["role"]?.id?.toString()
                if(roleId.isNullOrBlank())interaction.respondEphemeral{content="Pilih role yang sah."}
                else{
                    store.setRole(guildId,roleId)
                    interaction.respondEphemeral{content="✅ Role ping AniList disimpan: <@&"+roleId+">."}
                }
            }
            "removerole"->{
                if(!requireManageGuild(event))return true
                store.setRole(guildId,null)
                interaction.respondEphemeral{content="✅ Role ping AniList dibuang."}
            }
            "follow"->{
                val id=interaction.command.integers["id"]?.toInt()?:0
                if(id<=0){interaction.respondEphemeral{content="AniList ID tidak sah."};return true}
                val response=interaction.deferEphemeralResponse()
                try{
                    val media=findAnime(id)
                    if(media==null || media.optBoolean("isAdult",true) || media.optString("countryOfOrigin")!="JP"){
                        response.respond{content="❌ Reminder hanya menyokong anime Jepun bukan kandungan dewasa."}
                    }else{
                        val mediaTitle=mediaTitle(media)
                        val added=store.addUserReminder(guildId,interaction.user.id.toString(),
                            AniListUserReminder(id,mediaTitle,interaction.channelId.toString(),System.currentTimeMillis()))
                        response.respond{content=if(added)"✅ Reminder peribadi untuk **"+mediaTitle+"** disimpan dalam <#"+interaction.channelId+">."
                            else "ℹ️ Anime itu sudah ada dalam reminder kamu."}
                    }
                }catch(error:Exception){
                    response.respond{content="❌ AniList tidak dapat dihubungi sekarang. Cuba lagi sebentar."}
                    RuntimeEventMonitor.warning("AniList reminders","Could not create a personal reminder.",error)
                }
            }
            "unfollow"->{
                val id=interaction.command.integers["id"]?.toInt()?:0
                val removed=store.removeUserReminder(guildId,interaction.user.id.toString(),id)
                interaction.respondEphemeral{content=if(removed)"✅ Reminder anime dibuang." else "❌ Anime itu tiada dalam reminder kamu."}
            }
            "mylist"->{
                val list=store.settings(guildId).userSubscriptions[interaction.user.id.toString()].orEmpty()
                val body=list.mapIndexed{index,item->(index+1).toString()+". **"+item.title+"** — AniList `"+item.mediaId+"` • <#"+item.channelId+">"}
                    .joinToString("\n").ifBlank{"Belum ada reminder. Gunakan /anilist feed follow."}
                interaction.respondEphemeral{content=("🌸 **Reminder anime kamu**\n"+body).take(1900)}
            }
            "seasonal","schedule","studio","manga","staff","trending"->{
                val response=interaction.deferEphemeralResponse()
                val text=runCatching{explore(sub.orEmpty(),interaction.command.strings["name"],interaction.command.strings["type"],
                    interaction.command.strings["season"],interaction.command.integers["year"]?.toInt())}
                    .getOrElse{error->
                        RuntimeEventMonitor.warning("AniList discovery","AniList explore request failed.",error)
                        "❌ Data AniList belum dapat dimuatkan. Cuba lagi sebentar."
                    }
                response.respond{content=text.take(1900)}
            }
            "removechannel"->{
                if(!requireManageGuild(event))return true
                store.setChannel(guildId,null)
                interaction.respondEphemeral{content="✅ AniList feed server dimatikan. Subscription disimpan."}
            }
            "add"->{
                if(!requireManageGuild(event))return true
                val id=interaction.command.integers["id"]?.toInt()?:0
                if(id<=0){interaction.respondEphemeral{content="AniList ID tidak sah."};return true}
                val added=store.addSubscription(guildId,id)
                interaction.respondEphemeral{
                    content=if(added)"✅ AniList ID **"+id+"** ditambah. Feed channel perlu ditetapkan dengan `/anilist feed setchannel`."
                    else "ℹ️ AniList ID itu sudah ada dalam senarai."
                }
            }
            "remove"->{
                if(!requireManageGuild(event))return true
                val id=interaction.command.integers["id"]?.toInt()?:0
                val removed=store.removeSubscription(guildId,id)
                interaction.respondEphemeral{content=if(removed)"✅ AniList ID **"+id+"** dibuang." else "ID itu tiada dalam senarai."}
            }
            "list"->{
                val settings=store.settings(guildId)
                val list=settings.subscriptions.sorted().joinToString(", ").ifBlank{"Semua anime Jepun bukan dewasa"}
                interaction.respondEphemeral{
                    content="## AniList server feed\nChannel: "+(settings.channelId?.let{"<#$it>"}?:"Belum ditetapkan")+
                        "\nRole ping: "+(settings.roleId?.let{"<@&"+it+">"}?:"tiada")+
                        "\nSubscription: "+list+"\nReminder peribadi: "+settings.userSubscriptions.values.sumOf{it.size}+
                        "\nCatch-up: **48 jam**."
                }
            }
            "clear"->{
                if(!requireManageGuild(event))return true
                val count=store.clearSubscriptions(guildId)
                interaction.respondEphemeral{content="✅ "+count+" subscription dibuang. Channel feed dikekalkan; senarai kosong menghantar semua anime Jepun bukan dewasa."}
            }
            "test"->{
                if(!requireManageGuild(event))return true
                val settings=store.settings(guildId)
                val result=notifications.sendOrQueue(
                    kord,guildId,interaction.channelId.toString(),"anilist",
                    (settings.roleId?.let{"<@&"+it+">\n"}?:"")+"📺 **AniList Feed · TEST**\nFeed test daripada KirinBots Android. Data sebenar menggunakan catch-up 48 jam.",
                    settings.roleId?.let{listOf(it)}.orEmpty()
                )
                interaction.respondEphemeral{
                    content=when{
                        result.sent->"✅ Contoh feed dihantar."
                        result.queued->"✅ Contoh feed dimasukkan ke notification queue."
                        else->"⚠️ Feed test gagal dihantar dan disimpan."
                    }
                }
            }
            else->interaction.respondEphemeral{content="Gunakan setchannel, removechannel, add, remove, list, clear atau test."}
        }
        return true
    }

    suspend fun poll(kord:Kord,notifications:NotificationCommandPort){
        val schedules=try{recentSchedules()}catch(error:Exception){
            RuntimeEventMonitor.warning("AniList", "Airing feed poll failed.", error)
            return
        }
        if(schedules.isEmpty())return
        for(guildId in store.guildIds()){
            val settings=store.settings(guildId)
            val channelId=settings.channelId
            if(channelId!=null){
                var sentCount=0
                for(item in schedules){
                    if(sentCount>=MAX_NOTICES_PER_GUILD)break
                    val media=item.optJSONObject("media")?:continue
                    if(media.optBoolean("isAdult",true)||media.optString("countryOfOrigin")!="JP")continue
                    val mediaId=media.optInt("id",0)
                    if(mediaId<=0)continue
                    if(settings.subscriptions.isNotEmpty()&&mediaId !in settings.subscriptions)continue
                    val scheduleId=item.optInt("id",0).toString()
                    if(scheduleId=="0"||store.isSent(guildId,scheduleId))continue
                    val title=media.optJSONObject("title")
                    val english=title?.optString("english").orEmpty()
                    val romaji=title?.optString("romaji").orEmpty()
                    val label=when{
                        english.isNotBlank()&&romaji.isNotBlank()&&english!=romaji->english+" · "+romaji
                        english.isNotBlank()->english
                        romaji.isNotBlank()->romaji
                        else->"AniList #"+mediaId
                    }.replace("@","@\u200B")
                    val episode=item.optInt("episode",0)
                    val total=media.optInt("episodes",0).takeIf{it>0}?.toString()?:"?"
                    val airing=item.optLong("airingAt",0L)
                    val url=media.optString("siteUrl","https://anilist.co/anime/"+mediaId+"/")
                    val message=(settings.roleId?.let{"<@&"+it+">\n"}?:"")+"📺 **AniList Feed · Episod baharu**\n**"+label+"**\n"+
                        "Episod: **"+episode+" / "+total+"**\n"+
                        "Tayang: <t:"+airing+":F> (<t:"+airing+":R>)\n"+url
                    val result=notifications.sendOrQueue(kord,guildId,channelId,"anilist",message,
                        settings.roleId?.let{listOf(it)}.orEmpty())
                    if(result.sent||result.queued){
                        store.markSent(guildId,scheduleId)
                        sentCount++
                        val finalEpisode=media.optInt("episodes",0)>0&&episode>=media.optInt("episodes")
                        if(finalEpisode&&mediaId in settings.subscriptions)store.removeSubscription(guildId,mediaId)
                    }
                }
            }

            // Personal reminders are delivered to the channel where each member followed the anime.
            for((userId,reminders) in settings.userSubscriptions){
                for(item in schedules){
                    val media=item.optJSONObject("media")?:continue
                    val mediaId=media.optInt("id",0)
                    val reminder=reminders.firstOrNull{it.mediaId==mediaId}?:continue
                    val scheduleId=item.optInt("id",0).toString()
                    if(scheduleId=="0"||store.isUserScheduleSent(guildId,userId,scheduleId))continue
                    if(media.optBoolean("isAdult",true)||media.optString("countryOfOrigin")!="JP")continue
                    val episode=item.optInt("episode",0)
                    val airing=item.optLong("airingAt",0L)
                    val label=mediaTitle(media).replace("@","@\u200B")
                    val text="🔔 <@"+userId+"> **AniList Reminder · Episod baharu**\n"+
                        "**"+label+"** · Episod **"+episode+"**\n"+
                        "Tayang: <t:"+airing+":F> (<t:"+airing+":R>)\n"+
                        media.optString("siteUrl","https://anilist.co/anime/"+mediaId+"/")
                    val result=notifications.sendOrQueue(kord,guildId,reminder.channelId,"anilist-reminder",text,
                        allowedUserIds=listOf(userId))
                    if(result.sent||result.queued){
                        store.markUserScheduleSent(guildId,userId,scheduleId)
                        val total=media.optInt("episodes",0)
                        if(total>0&&episode>=total)store.removeUserReminder(guildId,userId,mediaId)
                    }
                }
            }
        }
    }


    private suspend fun findAnime(id:Int):JSONObject?{
        val query="query(\$id:Int!){Media(id:\$id,type:ANIME){id type isAdult countryOfOrigin siteUrl title{english romaji}}}"
        return graph(query,JSONObject().put("id",id)).optJSONObject("Media")
    }

    private fun mediaTitle(media:JSONObject):String{
        val title=media.optJSONObject("title")
        val english=title?.optString("english").orEmpty()
        val romaji=title?.optString("romaji").orEmpty()
        return when{
            english.isNotBlank()&&romaji.isNotBlank()&&english!=romaji->english+" · "+romaji
            english.isNotBlank()->english
            romaji.isNotBlank()->romaji
            else->"AniList #"+media.optInt("id")
        }
    }

    private suspend fun explore(kind:String,name:String?,type:String?,seasonArg:String?,yearArg:Int?):String{
        val calendar=java.util.Calendar.getInstance(java.util.TimeZone.getTimeZone("UTC"))
        val year=yearArg?:calendar.get(java.util.Calendar.YEAR)
        val month=calendar.get(java.util.Calendar.MONTH)+1
        val currentSeason=when(month){in 1..3->"WINTER";in 4..6->"SPRING";in 7..9->"SUMMER";else->"FALL"}
        val season=seasonArg?.takeIf{it in setOf("WINTER","SPRING","SUMMER","FALL")}?:currentSeason
        val variables=JSONObject().put("season",season).put("year",year)
        val query=when(kind){
            "seasonal"->"query(\$season:MediaSeason!,\$year:Int!){Page(page:1,perPage:50){media(type:ANIME,season:\$season,seasonYear:\$year,countryOfOrigin:\"JP\",isAdult:false,sort:POPULARITY_DESC){id format status episodes averageScore siteUrl title{english romaji} nextAiringEpisode{airingAt episode}}}}"
            "schedule"->"query(\$season:MediaSeason!,\$year:Int!){Page(page:1,perPage:50){media(type:ANIME,season:\$season,seasonYear:\$year,countryOfOrigin:\"JP\",isAdult:false,sort:POPULARITY_DESC){id format siteUrl title{english romaji} nextAiringEpisode{airingAt episode} airingSchedule(notYetAired:true,page:1,perPage:1){nodes{airingAt episode}}}}}"
            "studio"->"query(\$name:String!){Studio(search:\$name){id name siteUrl favourites media(page:1,perPage:20,sort:POPULARITY_DESC,isMain:true){nodes{id isAdult format season seasonYear siteUrl title{english romaji}}}}}"
            "manga"->"query(\$name:String!){Media(search:\$name,type:MANGA,isAdult:false){id format status chapters volumes averageScore siteUrl description(asHtml:false) genres title{english romaji} startDate{year month day}}}"
            "staff"->"query(\$name:String!){Staff(search:\$name){id siteUrl name{full native} languageV2 primaryOccupations description(asHtml:false) staffMedia(page:1,perPage:8,sort:POPULARITY_DESC){nodes{id isAdult siteUrl title{english romaji}}}}}"
            else->"query(\$type:MediaType!){Page(page:1,perPage:15){media(type:\$type,isAdult:false,sort:TRENDING_DESC){id format status episodes chapters averageScore trending siteUrl title{english romaji}}}}"
        }
        if(kind=="studio"||kind=="manga"||kind=="staff")variables.put("name",name.orEmpty())
        if(kind=="trending")variables.put("type",if(type=="MANGA")"MANGA" else "ANIME")
        val data=graph(query,variables)
        return when(kind){
            "seasonal","schedule"->{
                val rows=data.optJSONObject("Page")?.optJSONArray("media")?:org.json.JSONArray()
                buildString{
                    append(if(kind=="seasonal")"🌸 **AniList Seasonal · "+season+" "+year+"**\\n" else "📅 **AniList Schedule · "+season+" "+year+"**\\n")
                    for(i in 0 until minOf(rows.length(),10)){
                        val media=rows.optJSONObject(i)?:continue
                        val airing=media.optJSONObject("nextAiringEpisode")
                            ?:media.optJSONObject("airingSchedule")?.optJSONArray("nodes")?.optJSONObject(0)
                        append(i+1).append(". **").append(mediaTitle(media).replace("@","@\\u200B")).append("**\\n")
                        append(media.optString("format")).append(" · ").append(media.optString("status"))
                        if(media.optInt("averageScore")>0)append(" · Score ").append(media.optInt("averageScore")).append("%")
                        if(airing!=null&&airing.optLong("airingAt")>0)append(" · Ep ").append(airing.optInt("episode")).append(" <t:").append(airing.optLong("airingAt")).append(":R>")
                        append("\\n").append(media.optString("siteUrl")).append("\\n\\n")
                    }
                    if(rows.length()==0)append("Tiada data dijumpai untuk season ini.")
                    append("\\n-# Memaparkan maksimum 10 hasil teratas AniList.")
                }
            }
            "studio"->{
                val studio=data.optJSONObject("Studio")?:return "❌ Studio tidak dijumpai."
                val nodes=studio.optJSONObject("media")?.optJSONArray("nodes")?:org.json.JSONArray()
                buildString{
                    append("🏢 **").append(studio.optString("name")).append("**\\n")
                    append("Studio ID: ").append(studio.optInt("id")).append(" · Favourites: ").append(studio.optInt("favourites")).append("\\n")
                    append(studio.optString("siteUrl")).append("\\n\\n**Anime popular**\\n")
                    for(i in 0 until minOf(nodes.length(),10)){
                        val media=nodes.optJSONObject(i)?:continue
                        if(media.optBoolean("isAdult"))continue
                        append("• ").append(mediaTitle(media)).append(" — ").append(media.optString("siteUrl")).append("\\n")
                    }
                }
            }
            "manga"->{
                val media=data.optJSONObject("Media")?:return "❌ Manga tidak dijumpai."
                buildString{
                    append("📚 **").append(mediaTitle(media)).append("**\\n")
                    append(media.optString("format")).append(" · ").append(media.optString("status"))
                    append(" · Score ").append(media.optInt("averageScore").takeIf{it>0}?.let{it.toString()+"%"}?:"—").append("\\n")
                    append("Chapter: ").append(media.optInt("chapters").takeIf{it>0}?.toString()?:"—")
                    append(" · Volume: ").append(media.optInt("volumes").takeIf{it>0}?.toString()?:"—").append("\\n")
                    val genres=media.optJSONArray("genres")?:org.json.JSONArray()
                    if(genres.length()>0)append("Genre: ").append((0 until minOf(genres.length(),8)).joinToString(" · "){genres.optString(it)}).append("\\n")
                    append(stripHtml(media.optString("description")).take(700)).append("\\n").append(media.optString("siteUrl"))
                }
            }
            "staff"->{
                val staff=data.optJSONObject("Staff")?:return "❌ Staff/seiyuu tidak dijumpai."
                val works=staff.optJSONObject("staffMedia")?.optJSONArray("nodes")?:org.json.JSONArray()
                buildString{
                    append("🎙️ **").append(staff.optJSONObject("name")?.optString("full").orEmpty()).append("**\\n")
                    append("Native: ").append(staff.optJSONObject("name")?.optString("native").orEmpty()).append("\\n")
                    append("Language: ").append(staff.optString("languageV2")).append("\\n")
                    append("Occupation: ").append(jsonArrayText(staff.optJSONArray("primaryOccupations"))).append("\\n\\n")
                    append(stripHtml(staff.optString("description")).take(500)).append("\\n\\n**Popular works**\\n")
                    for(i in 0 until minOf(works.length(),6)){
                        val media=works.optJSONObject(i)?:continue
                        if(media.optBoolean("isAdult"))continue
                        append("• ").append(mediaTitle(media)).append(" — ").append(media.optString("siteUrl")).append("\\n")
                    }
                    append(staff.optString("siteUrl"))
                }
            }
            else->{
                val rows=data.optJSONObject("Page")?.optJSONArray("media")?:org.json.JSONArray()
                buildString{
                    append("🔥 **AniList Trending · ").append(if(type=="MANGA")"Manga" else "Anime").append("**\\n")
                    for(i in 0 until minOf(rows.length(),12)){
                        val media=rows.optJSONObject(i)?:continue
                        append(i+1).append(". **").append(mediaTitle(media)).append("**\\n")
                        append(media.optString("format")).append(" · Score ")
                        append(media.optInt("averageScore").takeIf{it>0}?.let{it.toString()+"%"}?:"—")
                        append(" · Trending ").append(media.optInt("trending")).append("\\n")
                        append(media.optString("siteUrl")).append("\\n\\n")
                    }
                }
            }
        }
    }

    private suspend fun graph(query:String,variables:JSONObject):JSONObject=withContext(Dispatchers.IO){
        val payload=JSONObject().put("query",query).put("variables",variables)
        val request=Request.Builder().url(API).header("Accept","application/json")
            .post(payload.toString().toRequestBody(JSON_MEDIA)).build()
        http.newCall(request).execute().use{response->
            val raw=response.body?.string().orEmpty()
            val json=JSONObject(raw.ifBlank{"{}"})
            if(!response.isSuccessful||json.has("errors"))throw IllegalStateException("AniList HTTP "+response.code)
            json.optJSONObject("data")?:JSONObject()
        }
    }

    private fun stripHtml(value:String):String = value
        .replace(Regex("(?i)<br\\s*/?>"), " ")
        .replace(Regex("<[^>]+>"), " ")
        .replace("&amp;", "&")
        .replace("&quot;", "\"")
        .replace("&#039;", "'")
        .replace(Regex("\\s+"), " ")
        .trim()

    private fun jsonArrayText(array:org.json.JSONArray?):String =
        array?.let{(0 until it.length()).joinToString(", "){index->it.optString(index)}}.orEmpty().ifBlank{"—"}

    private suspend fun recentSchedules(): List<JSONObject> = withContext(Dispatchers.IO) {
        val now = System.currentTimeMillis() / 1000L
        val from = now - CATCHUP_SECONDS
        val to = now + 60L
        val query = """
            query(${'$'}page:Int!,${'$'}from:Int!,${'$'}to:Int!){
              Page(page:${'$'}page,perPage:50){
                pageInfo{hasNextPage}
                airingSchedules(airingAt_greater:${'$'}from,airingAt_lesser:${'$'}to,sort:TIME){
                  id airingAt episode
                  media{id type isAdult countryOfOrigin episodes siteUrl title{english romaji}}
                }
              }
            }
        """.trimIndent()

        val result = mutableListOf<JSONObject>()
        for (pageNumber in 1..5) {
            val payload = JSONObject()
                .put("query", query)
                .put("variables", JSONObject().put("page", pageNumber).put("from", from).put("to", to))
            val request = Request.Builder()
                .url(API)
                .header("Accept", "application/json")
                .post(payload.toString().toRequestBody(JSON_MEDIA))
                .build()

            val hasNextPage = http.newCall(request).execute().use { response ->
                val body = JSONObject(response.body?.string().orEmpty().ifBlank { "{}" })
                if (!response.isSuccessful || body.has("errors")) {
                    throw IllegalStateException("AniList GraphQL HTTP " + response.code)
                }
                val pageData = body.optJSONObject("data")?.optJSONObject("Page")
                    ?: throw IllegalStateException("AniList response has no Page data.")
                val schedules = pageData.optJSONArray("airingSchedules")
                    ?: throw IllegalStateException("AniList response has no airingSchedules.")
                for (index in 0 until schedules.length()) {
                    val item = schedules.optJSONObject(index) ?: continue
                    val airing = item.optLong("airingAt", 0L)
                    if (airing in from..to) result += item
                }
                pageData.optJSONObject("pageInfo")?.optBoolean("hasNextPage", false) == true
            }
            if (!hasNextPage) break
        }
        result
    }

    private suspend fun requireManageGuild(event:GuildChatInputCommandInteractionCreateEvent):Boolean{
        val guild=event.interaction.getGuild()
        val member=runCatching{guild.getMember(event.interaction.user.id)}.getOrNull()
        if(member==null||Permission.ManageGuild !in member.getPermissions()){
            event.interaction.respondEphemeral{content="❌ Perintah ini memerlukan permission **Manage Server**."}
            return false
        }
        return true
    }

    private companion object{
        const val TAG="KirinBotsAniList"
        const val API="https://graphql.anilist.co"
        const val CATCHUP_SECONDS=48L*60L*60L
        const val MAX_NOTICES_PER_GUILD=15
        val JSON_MEDIA="application/json; charset=utf-8".toMediaType()
    }
}
