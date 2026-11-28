package com.lanzkila.kirinbots.runtime

import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.LinearGradient
import android.graphics.Paint
import android.graphics.RectF
import android.graphics.Shader
import kotlin.math.min

data class RankCardRow(
    val userId:String,
    val displayName:String,
    val xp:Long,
    val level:Int
)

/** Android Canvas renderer replacing the Windows @napi-rs/canvas rank card images. */
object RankCardRenderer {
    private const val WIDTH=960
    private const val HEIGHT=620

    fun renderRank(
        guildName:String,
        displayName:String,
        username:String,
        rank:Int?,
        stats:LevelUserStats,
        level:Int,
        current:Long,
        needed:Long,
        percent:Int,
        avatarBytes:ByteArray?
    ):ByteArray {
        val bitmap=Bitmap.createBitmap(WIDTH,HEIGHT,Bitmap.Config.ARGB_8888)
        val canvas=Canvas(bitmap)
        val paint=Paint(Paint.ANTI_ALIAS_FLAG)
        val background=LinearGradient(0f,0f,WIDTH.toFloat(),HEIGHT.toFloat(),
            intArrayOf(Color.rgb(25,28,43),Color.rgb(37,34,61),Color.rgb(19,25,39)),
            null,Shader.TileMode.CLAMP)
        paint.shader=background
        canvas.drawRect(0f,0f,WIDTH.toFloat(),HEIGHT.toFloat(),paint)
        paint.shader=null

        paint.shader=LinearGradient(0f,0f,WIDTH.toFloat(),150f,
            intArrayOf(Color.rgb(53,50,86),Color.rgb(82,58,108),Color.rgb(60,77,111)),
            null,Shader.TileMode.CLAMP)
        canvas.drawRect(0f,0f,WIDTH.toFloat(),150f,paint)
        paint.shader=null

        // Decorative diagonal lines.
        paint.color=Color.argb(26,210,190,255)
        paint.strokeWidth=2f
        for(x in -180..1100 step 115)canvas.drawLine(x.toFloat(),150f,(x+220).toFloat(),0f,paint)

        text(canvas,paint,"KIRIN RANK",42f,48f,26f,Color.rgb(211,194,255),true)
        text(canvas,paint,shorten(guildName,460f,paint,20f),918f,48f,22f,Color.rgb(220,216,238),false,Paint.Align.RIGHT)

        // Rounded avatar frame with fallback initials.
        val avatarRect=RectF(42f,94f,184f,236f)
        paint.color=Color.rgb(198,174,255)
        canvas.drawRoundRect(avatarRect,34f,34f,paint)
        val avatar=avatarBytes?.let{BitmapFactory.decodeByteArray(it,0,it.size)}
        if(avatar!=null){
            val save=canvas.save()
            val clip=RectF(49f,101f,177f,229f)
            val path=android.graphics.Path().apply{addRoundRect(clip,28f,28f,android.graphics.Path.Direction.CW)}
            canvas.clipPath(path)
            val scale=maxOf(clip.width()/avatar.width,clip.height()/avatar.height)
            val width=avatar.width*scale
            val heightPx=avatar.height*scale
            val dst=RectF(clip.centerX()-width/2f,clip.centerY()-heightPx/2f,clip.centerX()+width/2f,clip.centerY()+heightPx/2f)
            canvas.drawBitmap(avatar,null,dst,paint)
            canvas.restoreToCount(save)
            avatar.recycle()
        }else{
            paint.color=Color.rgb(80,65,112)
            canvas.drawRoundRect(RectF(49f,101f,177f,229f),28f,28f,paint)
            text(canvas,paint,initials(displayName),113f,185f,48f,Color.WHITE,true,Paint.Align.CENTER)
        }

        text(canvas,paint,shorten(displayName,680f,paint,46f),218f,176f,46f,Color.WHITE,true)
        text(canvas,paint,"@"+shorten(username,640f,paint,26f),220f,218f,26f,Color.rgb(183,181,210),false)

        panel(canvas,paint,42f,264f,876f,120f,Color.rgb(39,42,62))
        text(canvas,paint,"LEVEL",74f,304f,23f,Color.rgb(181,175,211),true)
        text(canvas,paint,"SERVER RANK",500f,304f,23f,Color.rgb(181,175,211),true)
        paint.color=Color.rgb(69,66,91)
        paint.strokeWidth=2f
        canvas.drawLine(462f,286f,462f,360f,paint)
        text(canvas,paint,level.toString(),74f,365f,63f,Color.rgb(207,188,255),true)
        text(canvas,paint,rank?.let{"#$it"}?:"—",500f,365f,63f,Color.WHITE,true)

        text(canvas,paint,"Progress to Level "+(level+1),42f,431f,30f,Color.WHITE,true)
        panel(canvas,paint,42f,455f,876f,18f,Color.rgb(58,54,81))
        val ratio=(percent.coerceIn(0,100)/100f)
        val progress=RectF(42f,455f,42f+876f*ratio,473f)
        paint.shader=LinearGradient(42f,455f,918f,455f,
            intArrayOf(Color.rgb(151,126,223),Color.rgb(210,192,255)),null,Shader.TileMode.CLAMP)
        canvas.drawRoundRect(progress,9f,9f,paint)
        paint.shader=null
        text(canvas,paint,percent.coerceIn(0,100).toString()+"%",918f,440f,24f,Color.rgb(207,188,255),true,Paint.Align.RIGHT)
        text(canvas,paint,format(current)+" / "+format(needed)+" XP",42f,526f,25f,Color.rgb(185,181,210),false)
        text(canvas,paint,format((stats.xp-current).coerceAtLeast(0L))+" XP total earned",918f,526f,25f,Color.WHITE,true,Paint.Align.RIGHT)

        panel(canvas,paint,42f,552f,276f,48f,Color.rgb(37,42,62))
        panel(canvas,paint,342f,552f,276f,48f,Color.rgb(37,42,62))
        panel(canvas,paint,642f,552f,276f,48f,Color.rgb(37,42,62))
        text(canvas,paint,"CHAT  "+format(stats.chatXp)+" XP",180f,583f,19f,Color.rgb(126,213,255),true,Paint.Align.CENTER)
        text(canvas,paint,"VOICE  "+format(stats.voiceXp)+" XP",480f,583f,19f,Color.rgb(129,228,187),true,Paint.Align.CENTER)
        text(canvas,paint,"TOTAL  "+format(stats.xp)+" XP",780f,583f,19f,Color.rgb(220,202,255),true,Paint.Align.CENTER)
        return png(bitmap)
    }

    fun renderLeaderboard(guildName:String,rows:List<RankCardRow>,page:Int,totalPages:Int):ByteArray{
        val rowHeight=66
        val height=175+maxOf(1,rows.size)*rowHeight+52
        val bitmap=Bitmap.createBitmap(900,height,Bitmap.Config.ARGB_8888)
        val canvas=Canvas(bitmap)
        val paint=Paint(Paint.ANTI_ALIAS_FLAG)
        paint.color=Color.rgb(25,27,34)
        canvas.drawRect(0f,0f,900f,height.toFloat(),paint)
        paint.color=Color.rgb(153,119,231)
        canvas.drawRect(0f,0f,9f,height.toFloat(),paint)
        text(canvas,paint,shorten(guildName,650f,paint,34f),38f,52f,34f,Color.WHITE,true)
        text(canvas,paint,"SERVER SCORE  ·  ALL-TIME RANKINGS",38f,88f,19f,Color.rgb(181,183,195),true)
        text(canvas,paint,"PAGE "+page+" / "+totalPages,860f,88f,18f,Color.rgb(200,186,255),true,Paint.Align.RIGHT)
        panel(canvas,paint,30f,112f,840f,34f,Color.rgb(38,40,50))
        text(canvas,paint,"SERVER RANKINGS",47f,136f,15f,Color.rgb(160,162,175),true)
        rows.forEachIndexed{index,row->
            val y=160f+index*rowHeight
            panel(canvas,paint,30f,y,840f,56f,if(index==0&&page==1)Color.rgb(74,63,92) else Color.rgb(48,50,62))
            paint.color=when(index){0->Color.rgb(244,214,78);1->Color.rgb(213,218,228);2->Color.rgb(218,151,105);else->Color.rgb(230,231,238)}
            canvas.drawCircle(62f,y+28f,20f,paint)
            text(canvas,paint,(index+1+((page-1)*10)).toString(),62f,y+34f,17f,Color.rgb(26,27,35),true,Paint.Align.CENTER)
            text(canvas,paint,shorten(row.displayName,440f,paint,21f),100f,y+35f,21f,Color.WHITE,true)
            text(canvas,paint,"Lv."+row.level,650f,y+35f,18f,Color.rgb(211,210,223),true,Paint.Align.RIGHT)
            text(canvas,paint,format(row.xp)+" XP",840f,y+35f,21f,Color.WHITE,true,Paint.Align.RIGHT)
        }
        text(canvas,paint,"KIRIN SERVER SCORE",32f,height-15f,14f,Color.rgb(142,144,157),true)
        return png(bitmap)
    }

    private fun panel(canvas:Canvas,paint:Paint,left:Float,top:Float,right:Float,bottom:Float,color:Int){
        paint.shader=null;paint.color=color
        canvas.drawRoundRect(RectF(left,top,right,bottom),16f,16f,paint)
    }

    private fun text(
        canvas:Canvas,paint:Paint,value:String,x:Float,y:Float,size:Float,color:Int,bold:Boolean,
        align:Paint.Align=Paint.Align.LEFT
    ){
        paint.shader=null;paint.color=color;paint.textSize=size
        paint.typeface=if(bold)android.graphics.Typeface.create("sans-serif",android.graphics.Typeface.BOLD)
            else android.graphics.Typeface.create("sans-serif",android.graphics.Typeface.NORMAL)
        paint.textAlign=align;paint.style=Paint.Style.FILL
        canvas.drawText(value,x,y,paint)
    }

    private fun shorten(value:String,maxWidth:Float,paint:Paint,size:Float):String{
        val safe=value.replace(Regex("[\\\\u0000-\\\\u001f]")," ").replace(Regex("\\\\s+")," ").trim().ifBlank{"Unknown"}
        paint.textSize=size
        if(paint.measureText(safe)<=maxWidth)return safe
        var result=safe
        while(result.isNotEmpty()&&paint.measureText(result+"…")>maxWidth)result=result.dropLast(1)
        return result+"…"
    }

    private fun initials(value:String)=value.trim().split(Regex("\\\\s+"))
        .mapNotNull{it.firstOrNull()?.toString()}.take(2).joinToString("").uppercase().ifBlank{"K!"}

    private fun format(value:Long)=java.text.NumberFormat.getIntegerInstance(java.util.Locale.US).format(value.coerceAtLeast(0L))

    private fun png(bitmap:Bitmap):ByteArray{
        val output=java.io.ByteArrayOutputStream()
        bitmap.compress(Bitmap.CompressFormat.PNG,100,output)
        bitmap.recycle()
        return output.toByteArray()
    }
}
