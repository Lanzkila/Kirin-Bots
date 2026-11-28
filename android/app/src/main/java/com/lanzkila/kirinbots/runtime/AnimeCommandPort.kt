package com.lanzkila.kirinbots.runtime

import android.net.Uri
import dev.kord.core.Kord
import dev.kord.core.behavior.interaction.respondEphemeral
import dev.kord.core.behavior.interaction.response.respond
import dev.kord.core.event.interaction.GuildChatInputCommandInteractionCreateEvent
import dev.kord.rest.builder.interaction.ChatInputCreateBuilder
import dev.kord.rest.builder.interaction.string
import dev.kord.rest.builder.interaction.integer
import dev.kord.rest.builder.interaction.subCommand
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import kotlinx.coroutines.withContext
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import org.json.JSONArray
import org.json.JSONObject
import java.util.concurrent.TimeUnit

/** Public AniList and Jikan read-only anime lookup port. */
class AnimeCommandPort(context:android.content.Context) {
    private val watchlistStore=AnimeWatchlistDataStore(context.applicationContext)
    private val http = OkHttpClient.Builder()
        .callTimeout(18, TimeUnit.SECONDS)
        .connectTimeout(10, TimeUnit.SECONDS)
        .readTimeout(15, TimeUnit.SECONDS)
        .build()
    private val jikanMutex = Mutex()
    @Volatile private var lastJikanRequestAt = 0L

    suspend fun register(kord: Kord, guildId: dev.kord.common.entity.Snowflake, existingNames: MutableSet<String>) {
        suspend fun add(name: String, description: String, builder: ChatInputCreateBuilder.() -> Unit = {}) {
            if (name !in existingNames) {
                kord.createGuildChatInputCommand(guildId, name, description, builder)
                existingNames += name
            }
        }
        add("anime", "Cari anime daripada AniList") {
            string("name", "Nama anime") { required = true; minLength = 2; maxLength = 100 }
        }
        add("animecompare", "Banding skor AniList dan MyAnimeList") {
            string("name", "Nama anime") { required = true; minLength = 2; maxLength = 100 }
        }
        add("countdown", "Kira masa sebelum episod anime seterusnya") {
            string("name", "Nama anime") { required = true; minLength = 2; maxLength = 100 }
        }
        add("character", "Cari watak anime daripada AniList") {
            string("name", "Nama watak") { required = true; minLength = 2; maxLength = 100 }
        }
        add("seiyuu", "Cari voice actor / seiyuu daripada AniList") {
            string("name", "Nama seiyuu atau staff") { required = true; minLength = 2; maxLength = 100 }
        }
        add("animerandom", "Cadangkan anime rawak daripada AniList") {
            string("genre", "Genre pilihan (pilihan)") { required = false; maxLength = 40 }
            integer("min_score", "Skor minimum 0 hingga 100 (default 60)") {
                required = false
                minValue = 0L
                maxValue = 100L
            }
            string("status", "Status anime (pilihan)") {
                required = false
                choice("Airing","RELEASING")
                choice("Finished","FINISHED")
                choice("Not yet released","NOT_YET_RELEASED")
                choice("Cancelled","CANCELLED")
            }
        }
        add("animeairing", "Lihat anime yang akan airing") {
            integer("hours", "Dalam berapa jam (1 hingga 168)") {
                required = false
                minValue = 1L
                maxValue = 168L
            }
        }
        add("watchlist", "Urus watchlist AniList peribadi") {
            subCommand("add", "Tambah anime ke watchlist") {
                integer("id", "AniList anime ID") { required = true; minValue = 1L }
                string("status", "Status watchlist") {
                    required = false
                    choice("Plan to Watch","PLANNING")
                    choice("Watching","WATCHING")
                    choice("Completed","COMPLETED")
                    choice("Paused","PAUSED")
                    choice("Dropped","DROPPED")
                }
            }
            subCommand("remove", "Buang anime daripada watchlist") {
                integer("id", "AniList anime ID") { required = true; minValue = 1L }
            }
            subCommand("status", "Tukar status anime") {
                integer("id", "AniList anime ID") { required = true; minValue = 1L }
                string("status", "Status baru") {
                    required = true
                    choice("Plan to Watch","PLANNING")
                    choice("Watching","WATCHING")
                    choice("Completed","COMPLETED")
                    choice("Paused","PAUSED")
                    choice("Dropped","DROPPED")
                }
            }
            subCommand("list", "Lihat watchlist peribadi")
        }
    }

    suspend fun handle(event: GuildChatInputCommandInteractionCreateEvent): Boolean {
        val command = event.interaction.command
        val name = command.rootName
        if (name !in COMMANDS) return false
        if(name=="animerandom"){
            val response=event.interaction.deferEphemeralResponse()
            val resultText=runCatching{
                randomAnime(command.strings["genre"],command.integers["min_score"]?.toInt()?:60,command.strings["status"])
            }.getOrElse{error->"❌ Anime rawak tidak dapat dimuatkan: "+safe(error.message?:"AniList API unavailable")}
            response.respond{content=resultText.take(1900)}
            return true
        }
        if(name=="animeairing"){
            val response=event.interaction.deferEphemeralResponse()
            val airingText=runCatching{animeAiring(command.integers["hours"]?.toInt()?:24)}
                .getOrElse{error->"❌ Jadual anime tidak dapat dimuatkan: "+safe(error.message?:"AniList API unavailable")}
            response.respond{content=airingText.take(1900)}
            return true
        }
        if(name=="watchlist")return handleWatchlist(event)
        val search = command.strings["name"]?.trim().orEmpty()
        if (search.length !in 2..100) {
            event.interaction.respondEphemeral { content = "Masukkan nama antara 2 hingga 100 aksara." }
            return true
        }

        val response = event.interaction.deferEphemeralResponse()
        try {
            val result = when (name) {
                "anime" -> animeSearch(search)
                "countdown" -> countdown(search)
                "animecompare" -> compare(search)
                "character" -> character(search)
                "seiyuu" -> seiyuu(search)
                else -> return false
            }
            response.respond {
                content = result.take(1900)
            }
        } catch (error: Exception) {
            response.respond {
                content = "Data anime belum dapat dimuatkan: " + safe(error.message ?: "API tidak tersedia") +
                    "\nCuba semula sebentar lagi."

            }
        }
        return true
    }

    private suspend fun handleWatchlist(event:GuildChatInputCommandInteractionCreateEvent):Boolean{
        val interaction=event.interaction
        val userId=interaction.user.id.toString()
        val sub=(interaction.command as? dev.kord.core.entity.interaction.SubCommand)?.name
        when(sub){
            "add"->{
                val id=interaction.command.integers["id"]?.toInt()?:0
                val status=interaction.command.strings["status"]?: "PLANNING"
                val response=interaction.deferEphemeralResponse()
                try{
                    val media=animeById(id)
                    if(media==null||media.optBoolean("isAdult",true)){
                        response.respond{content="❌ ID itu bukan anime yang boleh disimpan."}
                    }else{
                        val item=AnimeWatchItem(
                            id, title(media), media.optString("siteUrl"), status,
                            media.optInt("averageScore"),System.currentTimeMillis(),System.currentTimeMillis()
                        )
                        val added=watchlistStore.add(userId,item)
                        response.respond{
                            content=if(added)"✅ **"+item.title+"** ditambah sebagai **"+statusLabel(item.status)+"**."
                            else "❌ Anime itu sudah ada atau watchlist sudah mencapai 100 item."
                        }
                    }
                }catch(error:Exception){
                    response.respond{content="❌ AniList tidak dapat dihubungi sekarang."}
                }
            }
            "remove"->{
                val id=interaction.command.integers["id"]?.toInt()?:0
                val removed=watchlistStore.remove(userId,id)
                interaction.respondEphemeral{content=if(removed)"✅ Anime dibuang daripada watchlist." else "❌ Anime itu tiada dalam watchlist."}
            }
            "status"->{
                val id=interaction.command.integers["id"]?.toInt()?:0
                val status=interaction.command.strings["status"].orEmpty()
                val item=watchlistStore.update(userId,id,status)
                interaction.respondEphemeral{content=if(item!=null)"✅ **"+item.title+"** → **"+statusLabel(item.status)+"**."
                    else "❌ Anime tidak dijumpai atau status tidak sah."}
            }
            "list"->{
                val list=watchlistStore.list(userId)
                val text=list.take(25).mapIndexed{index,item->
                    (index+1).toString()+". **"+item.title+"** · "+statusLabel(item.status)+" · AniList #"+item.id
                }.joinToString("\n").ifBlank{"Watchlist masih kosong."}
                interaction.respondEphemeral{content=("📺 **Anime Watchlist** ("+list.size+")\n"+text).take(1900)}
            }
            else->interaction.respondEphemeral{content="Gunakan /watchlist add, remove, status atau list."}
        }
        return true
    }

    private suspend fun animeById(id:Int):JSONObject?{
        if(id<=0)return null
        val query="query(\$id:Int!){Media(id:\$id,type:ANIME){id type isAdult averageScore siteUrl title{english romaji} }}"
        return aniList(query,JSONObject().put("id",id)).optJSONObject("Media")
    }

    private suspend fun randomAnime(genre:String?,minimumScore:Int,status:String?):String{
        val score=minimumScore.coerceIn(0,100)
        val query="""
            query(\$genre:String,\$score:Int,\$status:MediaStatus){
              Page(page:1,perPage:50){
                media(type:ANIME,isAdult:false,genre: \$genre,averageScore_greater: \$score,status: \$status,sort:POPULARITY_DESC){
                  id episodes averageScore popularity format status siteUrl genres
                  title{english romaji}
                  nextAiringEpisode{airingAt episode}
                }
              }
            }
        """.trimIndent()
        val items=aniList(query,JSONObject().put("genre",genre?.takeIf{it.isNotBlank()})
            .put("score",score).put("status",status?.takeIf{it.isNotBlank()}))
            .optJSONObject("Page")?.optJSONArray("media")?:JSONArray()
        val eligible=(0 until items.length()).mapNotNull{items.optJSONObject(it)}
            .filter{!it.optBoolean("isAdult",true)}
        if(eligible.isEmpty())return "❌ Tiada anime yang sesuai dengan filter itu."
        val pool=eligible.take(40)
        val chosen=pool.random()
        val genres=chosen.optJSONArray("genres")?:JSONArray()
        val genreText=(0 until minOf(genres.length(),6)).joinToString(", "){genres.optString(it)}.ifBlank{"—"}
        return "🎲 **Anime Rawak AniList**\n**"+safe(title(chosen))+"**\n"+
            chosen.optString("format")+" · "+chosen.optString("status")+" · "+(chosen.optInt("episodes").takeIf{it>0}?.toString()?:"?")+" episod\n"+
            "Score: "+(chosen.optInt("averageScore").takeIf{it>0}?.toString()+"%"?:"—")+"\n"+
            "Genre: "+safe(genreText)+"\n"+chosen.optString("siteUrl")
    }

    private suspend fun animeAiring(hours:Int):String{
        val range=hours.coerceIn(1,168)
        val now=System.currentTimeMillis()/1000L
        val from=now-60L
        val to=now+range.toLong()*3600L
        val query="""
            query(\$from:Int!,\$to:Int!){
              Page(page:1,perPage:50){
                airingSchedules(airingAt_greater: \$from,airingAt_lesser: \$to,sort:TIME){
                  id airingAt episode
                  media{id isAdult countryOfOrigin episodes siteUrl title{english romaji}}
                }
              }
            }
        """.trimIndent()
        val rows=aniList(query,JSONObject().put("from",from).put("to",to))
            .optJSONObject("Page")?.optJSONArray("airingSchedules")?:JSONArray()
        val schedules=(0 until rows.length()).mapNotNull{rows.optJSONObject(it)}
            .filter{entry->
                val media=entry.optJSONObject("media")
                media!=null && !media.optBoolean("isAdult",true) &&
                    media.optString("countryOfOrigin")=="JP" && entry.optLong("airingAt")>=from
            }.sortedBy{it.optLong("airingAt")}
        if(schedules.isEmpty())return "📅 Tiada anime Jepun bukan dewasa dijadualkan dalam "+range+" jam akan datang."
        return buildString{
            append("📅 **Anime Airing · ").append(range).append(" jam**\n")
            for((index,entry) in schedules.take(15).withIndex()){
                val media=entry.optJSONObject("media")?:continue
                append(index+1).append(". **").append(safe(title(media))).append("**\n")
                append("Episod ").append(entry.optInt("episode")).append(" · <t:").append(entry.optLong("airingAt")).append(":R>\n")
                append(media.optString("siteUrl")).append("\n\n")
            }
        }
    }

    private fun statusLabel(value:String)=when(value){
        "WATCHING"->"Watching"
        "COMPLETED"->"Completed"
        "PAUSED"->"Paused"
        "DROPPED"->"Dropped"
        else->"Plan to Watch"
    }

    private suspend fun animeSearch(search: String): String {
        val media = searchMedia(search)
        if (media.length() == 0) return "❌ Anime tidak dijumpai di AniList."
        return buildString {
            append("## 🌸 Carian AniList\n")
            for (i in 0 until minOf(media.length(), 5)) {
                val item = media.optJSONObject(i) ?: continue
                append(formatAnime(item))
                append("\n")
            }
            append("\n-# Data: AniList · hasil carian bukan jaminan tajuk yang sama untuk sequel/remake.")
        }
    }

    private suspend fun countdown(search: String): String {
        val media = searchMedia(search).optJSONObject(0)
            ?: return "❌ Anime tidak dijumpai di AniList."
        val next = media.optJSONObject("nextAiringEpisode")
            ?: return "ℹ️ **" + title(media) + "** belum mempunyai jadual episod seterusnya di AniList."
        val timestamp = next.optLong("airingAt", 0L)
        val episode = next.optInt("episode", 0)
        if (timestamp <= 0L) return "ℹ️ Jadual episod seterusnya belum tersedia."
        val now = System.currentTimeMillis() / 1000L
        val remaining = timestamp - now
        val timing = if (remaining <= 0L) {
            "Dijadualkan kurang daripada seminit lalu atau baru sahaja ditayangkan."
        } else {
            val days = remaining / 86400L
            val hours = (remaining % 86400L) / 3600L
            val minutes = (remaining % 3600L) / 60L
            buildString {
                if (days > 0) append(days).append(" hari ")
                if (hours > 0) append(hours).append(" jam ")
                append(minutes).append(" minit lagi")
            }
        }
        return "## ⏳ Anime Countdown\n**" + title(media) + "**\n" +
            "Episod: **" + episode + "**\n" +
            "Masa tayangan: <t:" + timestamp + ":F> (<t:" + timestamp + ":R>)\n" +
            timing + "\n" + media.optString("siteUrl")
    }

    private suspend fun compare(search: String): String {
        val ani = runCatching { searchMedia(search).optJSONObject(0) }.getOrNull()
        val malId = ani?.optInt("idMal", 0) ?: 0
        val mal = if (malId > 0) {
            runCatching { jikanGet("https://api.jikan.moe/v4/anime/" + malId + "/full") }
                .getOrNull()?.optJSONObject("data")
        } else {
            runCatching { jikanSearch(search).optJSONObject(0) }.getOrNull()
        }
        if (ani == null && mal == null) {
            return "❌ Anime tidak dijumpai pada AniList atau MyAnimeList."
        }
        val heading = ani?.let(::title)
            ?: mal?.optString("title_english")?.takeIf { it.isNotBlank() }
            ?: mal?.optString("title").orEmpty().ifBlank { search }
        val aniScore = ani?.optInt("averageScore", 0)?.takeIf { it > 0 }?.let { "$it / 100" } ?: "—"
        val malScore = mal?.optDouble("score", 0.0)?.takeIf { it > 0 }?.let { "%.2f / 10".format(java.util.Locale.US, it) } ?: "—"
        val aniPopularity = ani?.optInt("popularity", 0)?.takeIf { it > 0 }?.toString() ?: "—"
        val malMembers = mal?.optInt("members", 0)?.takeIf { it > 0 }?.toString() ?: "—"
        val aniLink = ani?.optString("siteUrl").orEmpty()
        val malLink = mal?.optString("url").orEmpty()
        return "## ⚖️ AniList × MyAnimeList\n**" + safe(heading) + "**\n" +
            "**AniList:** " + aniScore + " · Popularity " + aniPopularity + "\n" +
            "**MyAnimeList:** " + malScore + " · Members " + malMembers + "\n" +
            "Episodes: " + (ani?.optInt("episodes")?.takeIf { it > 0 } ?: mal?.optInt("episodes")?.takeIf { it > 0 } ?: "—") + "\n" +
            listOfNotNull(aniLink.takeIf { it.isNotBlank() }, malLink.takeIf { it.isNotBlank() }).joinToString("\n") +
            "\n-# Skor menggunakan skala asal masing-masing platform. Jikan ialah API komuniti tidak rasmi untuk data MAL."
    }

    private suspend fun character(search: String): String {
        val query = """
            query($search: String!) {
              Character(search: $search) {
                id name { full native } favourites description(asHtml: false)
                media(page: 1, perPage: 5, sort: POPULARITY_DESC) {
                  nodes { title { english romaji } siteUrl type isAdult }
                }
              }
            }
        """.trimIndent()
        val item = aniList(query, JSONObject().put("search", search)).optJSONObject("Character")
            ?: return "❌ Watak tidak dijumpai."
        val name = item.optJSONObject("name")
        val works = item.optJSONObject("media")?.optJSONArray("nodes") ?: JSONArray()
        val titles = (0 until minOf(works.length(), 5)).mapNotNull { index ->
            val work = works.optJSONObject(index) ?: return@mapNotNull null
            if (work.optBoolean("isAdult", false)) return@mapNotNull null
            val t = work.optJSONObject("title")
            val label = t?.optString("english")?.takeIf { it.isNotBlank() }
                ?: t?.optString("romaji").orEmpty()
            if (label.isBlank()) null else "• " + safe(label) + " — " + work.optString("siteUrl")
        }.joinToString("\n")
        return "## 👤 Character · " + safe(name?.optString("full").orEmpty()) + "\n" +
            "Native: " + safe(name?.optString("native").orEmpty().ifBlank { "—" }) + "\n" +
            "Favourites: " + item.optInt("favourites") + "\n\n" +
            safe(stripMarkup(item.optString("description")).take(850)) + "\n\n" +
            "**Popular works**\n" + titles.ifBlank { "Belum tersedia." } +
            "\nhttps://anilist.co/character/" + item.optInt("id") + "/"
    }

    private suspend fun seiyuu(search: String): String {
        val query = """
            query($search: String!) {
              Staff(search: $search) {
                id name { full native } primaryOccupations favourites description(asHtml: false)
                staffMedia(page: 1, perPage: 5, sort: POPULARITY_DESC) {
                  nodes { title { english romaji } siteUrl type isAdult }
                }
              }
            }
        """.trimIndent()
        val item = aniList(query, JSONObject().put("search", search)).optJSONObject("Staff")
            ?: return "❌ Seiyuu/staff tidak dijumpai."
        val name = item.optJSONObject("name")
        val works = item.optJSONObject("staffMedia")?.optJSONArray("nodes") ?: JSONArray()
        val titles = (0 until minOf(works.length(), 5)).mapNotNull { index ->
            val work = works.optJSONObject(index) ?: return@mapNotNull null
            if (work.optBoolean("isAdult", false)) return@mapNotNull null
            val t = work.optJSONObject("title")
            val label = t?.optString("english")?.takeIf { it.isNotBlank() }
                ?: t?.optString("romaji").orEmpty()
            if (label.isBlank()) null else "• " + safe(label) + " — " + work.optString("siteUrl")
        }.joinToString("\n")
        return "## 🎙️ Seiyuu / Staff · " + safe(name?.optString("full").orEmpty()) + "\n" +
            "Native: " + safe(name?.optString("native").orEmpty().ifBlank { "—" }) + "\n" +
            "Occupation: " + safe(item.optJSONArray("primaryOccupations")?.join(", ") ?: "—") + "\n" +
            "Favourites: " + item.optInt("favourites") + "\n\n" +
            safe(stripMarkup(item.optString("description")).take(850)) + "\n\n" +
            "**Popular works**\n" + titles.ifBlank { "Belum tersedia." } +
            "\nhttps://anilist.co/staff/" + item.optInt("id") + "/"
    }

    private suspend fun searchMedia(search: String): JSONArray {
        val query = """
            query($search: String!) {
              Page(page: 1, perPage: 5) {
                media(search: $search, type: ANIME, isAdult: false, sort: SEARCH_MATCH) {
                  id idMal episodes averageScore popularity status format siteUrl
                  title { english romaji native }
                  nextAiringEpisode { airingAt episode }
                }
              }
            }
        """.trimIndent()
        return aniList(query, JSONObject().put("search", search))
            .optJSONObject("Page")?.optJSONArray("media") ?: JSONArray()
    }

    private suspend fun aniList(query: String, variables: JSONObject): JSONObject =
        withContext(Dispatchers.IO) {
            val payload = JSONObject().put("query", query).put("variables", variables)
            val request = Request.Builder()
                .url(ANILIST_API)
                .header("Accept", "application/json")
                .post(payload.toString().toRequestBody(JSON_MEDIA))
                .build()
            http.newCall(request).execute().use { response ->
                val raw = response.body?.string().orEmpty()
                val json = JSONObject(raw.ifBlank { "{}" })
                if (!response.isSuccessful || json.has("errors")) {
                    throw IllegalStateException(json.optJSONArray("errors")?.optJSONObject(0)?.optString("message")
                        ?: "AniList HTTP " + response.code)
                }
                json.optJSONObject("data") ?: JSONObject()
            }
        }

    private suspend fun jikanSearch(search: String): JSONArray {
        val url = Uri.parse(JIKAN_API + "/anime")
            .buildUpon()
            .appendQueryParameter("q", search)
            .appendQueryParameter("limit", "1")
            .appendQueryParameter("sfw", "true")
            .build().toString()
        return jikanGet(url).optJSONArray("data") ?: JSONArray()
    }

    private suspend fun jikanGet(url: String): JSONObject = jikanMutex.withLock {
        val wait = JIKAN_MIN_INTERVAL_MS - (System.currentTimeMillis() - lastJikanRequestAt)
        if (wait > 0L) delay(wait)
        val result = withContext(Dispatchers.IO) {
            val request = Request.Builder()
                .url(url)
                .header("Accept", "application/json")
                .header("User-Agent", "KirinBots-Android/0.8")
                .get()
                .build()
            http.newCall(request).execute().use { response ->
                val raw = response.body?.string().orEmpty()
                if (!response.isSuccessful) {
                    throw IllegalStateException("Jikan HTTP " + response.code + " (rate limit/API sementara).")
                }
                JSONObject(raw.ifBlank { "{}" })
            }
        }
        lastJikanRequestAt = System.currentTimeMillis()
        result
    }

    private fun formatAnime(item: JSONObject): String {
        val next = item.optJSONObject("nextAiringEpisode")
        val nextText = if (next != null && next.optLong("airingAt") > 0L) {
            " · Next Ep " + next.optInt("episode") + " <t:" + next.optLong("airingAt") + ":R>"
        } else ""
        val score = item.optInt("averageScore").takeIf { it > 0 }?.let { "$it%" } ?: "—"
        val episodes = item.optInt("episodes").takeIf { it > 0 }?.toString() ?: "?"
        return "**" + safe(title(item)) + "**\n" +
            item.optString("format", "ANIME") + " · " + item.optString("status", "Unknown") +
            " · " + episodes + " eps · Score " + score + nextText + "\n" +
            item.optString("siteUrl") + "\n"
    }

    private fun title(item: JSONObject): String {
        val title = item.optJSONObject("title")
        val english = title?.optString("english").orEmpty()
        val romaji = title?.optString("romaji").orEmpty()
        return when {
            english.isNotBlank() && romaji.isNotBlank() && english != romaji -> english + " · " + romaji
            english.isNotBlank() -> english
            romaji.isNotBlank() -> romaji
            else -> "AniList #" + item.optInt("id")
        }
    }

    private fun stripMarkup(value: String): String =
        value.replace(Regex("(?i)<br\\\\s*/?>"), "\n")
            .replace(Regex("<[^>]+>"), "")
            .replace("&amp;", "&")
            .replace("&quot;", "\"")
            .replace("&#039;", "'")
            .trim()

    private fun safe(value: String): String =
        value.replace("@everyone", "@\u200Beveryone")
            .replace("@here", "@\u200Bhere")
            .replace("@", "@\u200B")
            .take(1000)

    private companion object {
        const val ANILIST_API = "https://graphql.anilist.co"
        const val JIKAN_API = "https://api.jikan.moe/v4"
        const val JIKAN_MIN_INTERVAL_MS = 1_100L
        val JSON_MEDIA = "application/json; charset=utf-8".toMediaType()
        val COMMANDS = setOf("anime", "animecompare", "countdown", "character", "seiyuu", "animerandom", "animeairing", "watchlist")
    }
}
