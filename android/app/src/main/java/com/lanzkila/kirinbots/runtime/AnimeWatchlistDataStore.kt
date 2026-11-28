package com.lanzkila.kirinbots.runtime

import android.content.Context
import android.util.AtomicFile
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.io.FileOutputStream

data class AnimeWatchItem(
    val id:Int,
    val title:String,
    val url:String,
    val status:String,
    val averageScore:Int,
    val savedAt:Long,
    val updatedAt:Long
)

/** Per-Discord-user AniList watchlists stored in app-private JSON. */
class AnimeWatchlistDataStore(context:Context){
    private val file=AtomicFile(File(context.applicationContext.filesDir,"anime-watchlist-data.json"))

    fun list(userId:String):List<AnimeWatchItem> = synchronized(LOCK){
        val array=readRoot().optJSONObject("users")?.optJSONArray(userId)?:JSONArray()
        buildList{
            for(index in 0 until array.length()){
                val item=array.optJSONObject(index)?:continue
                val id=item.optInt("id",0)
                if(id<=0)continue
                add(AnimeWatchItem(
                    id,item.optString("title","AniList #"+id),item.optString("url"),
                    normalizeStatus(item.optString("status")),item.optInt("averageScore"),
                    item.optLong("savedAt"),item.optLong("updatedAt")
                ))
            }
        }.sortedByDescending{it.updatedAt}
    }

    fun add(userId:String,item:AnimeWatchItem):Boolean=synchronized(LOCK){
        if(!VALID_ID.matches(userId)||item.id<=0)return@synchronized false
        val root=readRoot()
        val users=root.optJSONObject("users")?:JSONObject().also{root.put("users",it)}
        val array=users.optJSONArray(userId)?:JSONArray().also{users.put(userId,it)}
        if((0 until array.length()).any{array.optJSONObject(it)?.optInt("id")==item.id})return@synchronized false
        if(array.length()>=MAX_ITEMS)return@synchronized false
        array.put(toJson(item))
        writeRoot(root)
        true
    }

    fun remove(userId:String,id:Int):Boolean=synchronized(LOCK){
        val root=readRoot()
        val users=root.optJSONObject("users")?:return@synchronized false
        val array=users.optJSONArray(userId)?:return@synchronized false
        val next=JSONArray()
        var removed=false
        for(index in 0 until array.length()){
            val item=array.optJSONObject(index)?:continue
            if(item.optInt("id")==id&&!removed)removed=true else next.put(item)
        }
        if(removed){users.put(userId,next);writeRoot(root)}
        removed
    }

    fun update(userId:String,id:Int,status:String):AnimeWatchItem?=synchronized(LOCK){
        val normalized=normalizeStatus(status)
        if(normalized !in STATUSES)return@synchronized null
        val root=readRoot()
        val users=root.optJSONObject("users")?:return@synchronized null
        val array=users.optJSONArray(userId)?:return@synchronized null
        var updated:AnimeWatchItem?=null
        for(index in 0 until array.length()){
            val item=array.optJSONObject(index)?:continue
            if(item.optInt("id")==id){
                item.put("status",normalized).put("updatedAt",System.currentTimeMillis())
                updated=AnimeWatchItem(id,item.optString("title"),item.optString("url"),normalized,item.optInt("averageScore"),item.optLong("savedAt"),item.optLong("updatedAt"))
                break
            }
        }
        if(updated!=null)writeRoot(root)
        updated
    }

    private fun toJson(item:AnimeWatchItem)=JSONObject()
        .put("id",item.id).put("title",item.title.take(200)).put("url",item.url.take(500))
        .put("status",normalizeStatus(item.status)).put("averageScore",item.averageScore)
        .put("savedAt",item.savedAt).put("updatedAt",item.updatedAt)

    private fun readRoot():JSONObject=runCatching{
        file.openRead().bufferedReader(Charsets.UTF_8).use{JSONObject(it.readText())}
    }.getOrElse{JSONObject().put("users",JSONObject())}

    private fun writeRoot(root:JSONObject){
        var output:FileOutputStream?=null
        try{
            output=file.startWrite()
            output.write(root.toString().toByteArray(Charsets.UTF_8))
            output.fd.sync()
            file.finishWrite(output)
        }catch(error:Exception){
            output?.let(file::failWrite)
            throw error
        }
    }

    private fun normalizeStatus(status:String)=status.uppercase().takeIf{it in STATUSES}?: "PLANNING"

    private companion object{
        val LOCK=Any()
        val VALID_ID=Regex("^[0-9]{17,20}$")
        val STATUSES=setOf("PLANNING","WATCHING","COMPLETED","PAUSED","DROPPED")
        const val MAX_ITEMS=100
    }
}
