package com.lanzkila.kirinbots.runtime

import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.LinearGradient
import android.graphics.Paint
import android.graphics.Path
import android.graphics.RectF
import android.graphics.Shader
import android.graphics.Typeface
import kotlin.math.max

data class RankCardRow(
    val userId: String,
    val displayName: String,
    val xp: Long,
    val level: Int,
    val avatarBytes: ByteArray? = null
)

/** Native Android Canvas implementation of the Windows Kirin rank and leaderboard cards. */
object RankCardRenderer {
    private const val RANK_WIDTH = 880
    private const val RANK_HEIGHT = 636
    private const val BOARD_WIDTH = 820
    private const val ACCENT = 0xff9980e3.toInt()

    fun renderRank(
        guildName: String,
        displayName: String,
        username: String,
        rank: Int?,
        stats: LevelUserStats,
        level: Int,
        current: Long,
        needed: Long,
        percent: Int,
        avatarBytes: ByteArray?,
        rewardName: String? = null
    ): ByteArray {
        val bitmap = Bitmap.createBitmap(RANK_WIDTH, RANK_HEIGHT, Bitmap.Config.ARGB_8888)
        val canvas = Canvas(bitmap)
        val paint = Paint(Paint.ANTI_ALIAS_FLAG)
        val purple = Color.rgb(199, 182, 255)
        val muted = Color.rgb(177, 179, 203)
        val ink = Color.rgb(240, 239, 249)

        canvas.drawColor(Color.rgb(28, 32, 48))
        paint.shader = LinearGradient(
            0f, 0f, RANK_WIDTH.toFloat(), 150f,
            intArrayOf(Color.rgb(48, 50, 81), Color.rgb(57, 48, 84), Color.rgb(91, 63, 120)),
            null, Shader.TileMode.CLAMP
        )
        canvas.drawRect(0f, 0f, RANK_WIDTH.toFloat(), 150f, paint)
        paint.shader = null
        paint.color = Color.argb(38, 196, 167, 242)
        paint.strokeWidth = 1.5f
        for (x in -180..1080 step 115) canvas.drawLine(x.toFloat(), 150f, (x + 220).toFloat(), 0f, paint)
        paint.style = Paint.Style.STROKE
        paint.color = Color.argb(34, 196, 167, 242)
        canvas.drawOval(RectF(640f, -110f, 900f, 140f), paint)
        canvas.drawOval(RectF(615f, -138f, 925f, 168f), paint)
        paint.style = Paint.Style.FILL

        text(canvas, paint, "KIRIN RANK", 40f, 49f, 25f, purple, true)
        text(canvas, paint, fit(guildName, 480f, paint, 25f), 840f, 49f, 25f, Color.rgb(221, 211, 240), false, Paint.Align.RIGHT)

        if (!rewardName.isNullOrBlank()) {
            val tierLabel = fit("Tier · $rewardName", 570f, paint, 23f)
            panel(canvas, paint, 198f, 107f, minOf(810f, 213f + paint.measureText(tierLabel)), 143f, Color.rgb(40, 36, 61), 12f)
            text(canvas, paint, tierLabel, 213f, 133f, 23f, purple, true)
        }

        // Avatar frame and fallback initials.
        panel(canvas, paint, 33f, 103f, 179f, 249f, Color.rgb(28, 32, 48), 39f)
        val rim = LinearGradient(40f, 110f, 172f, 242f,
            intArrayOf(Color.rgb(207, 187, 255), Color.rgb(157, 115, 216), Color.rgb(81, 66, 102)),
            null, Shader.TileMode.CLAMP)
        paint.shader = rim
        panel(canvas, paint, 40f, 110f, 172f, 242f, Color.WHITE, 33f)
        paint.shader = null
        val avatarRect = RectF(45f, 115f, 167f, 237f)
        val avatar = avatarBytes?.let { BitmapFactory.decodeByteArray(it, 0, it.size) }
        if (avatar != null) {
            drawImageCover(canvas, paint, avatar, avatarRect, 29f)
            avatar.recycle()
        } else {
            panel(canvas, paint, 45f, 115f, 167f, 237f, Color.rgb(64, 59, 97), 29f)
            text(canvas, paint, initials(displayName), 106f, 194f, 46f, Color.rgb(246, 239, 255), true, Paint.Align.CENTER)
        }

        text(canvas, paint, fit(displayName, 620f, paint, 44f), 198f, 193f, 44f, ink, true)
        text(canvas, paint, fit("@$username", 620f, paint, 28f), 200f, 231f, 28f, muted, false)

        panel(canvas, paint, 40f, 269f, 840f, 395f, Color.rgb(36, 41, 59), 20f)
        text(canvas, paint, "LEVEL", 69f, 308f, 27f, muted, false)
        text(canvas, paint, "RANK SERVER", 478f, 308f, 27f, muted, false)
        paint.color = Color.rgb(55, 59, 81)
        paint.strokeWidth = 1.5f
        canvas.drawLine(440f, 290f, 440f, 373f, paint)
        text(canvas, paint, level.toString(), 68f, 371f, 65f, purple, true)
        text(canvas, paint, rank?.let { "#$it" } ?: "—", 478f, 371f, 65f, ink, true)

        text(canvas, paint, "Menuju Level ${level + 1}", 40f, 441f, 31f, ink, true)
        panel(canvas, paint, 752f, 410f, 840f, 450f, Color.rgb(57, 48, 79), 8f)
        text(canvas, paint, "${percent.coerceIn(0, 100)}%", 796f, 439f, 28f, purple, true, Paint.Align.CENTER)
        panel(canvas, paint, 40f, 464f, 840f, 480f, Color.rgb(59, 54, 84), 8f)
        val ratio = if (needed <= 0L) 0f else (current.toDouble() / needed.toDouble()).toFloat().coerceIn(0f, 1f)
        if (ratio > 0f) {
            val progressShader = LinearGradient(40f, 0f, 840f, 0f,
                intArrayOf(Color.rgb(153, 128, 227), purple), null, Shader.TileMode.CLAMP)
            paint.shader = progressShader
            canvas.drawRoundRect(RectF(40f, 464f, 40f + 800f * ratio, 480f), 8f, 8f, paint)
            paint.shader = null
        }
        text(canvas, paint, "${format(current)} / ${format(needed)} XP", 40f, 522f, 29f, muted, false)
        val nextXp = (level + 1L) * (level + 1L) * 100L
        text(canvas, paint, "${format((nextXp - stats.xp).coerceAtLeast(0L))} XP lagi", 840f, 522f, 29f, muted, false, Paint.Align.RIGHT)
        paint.color = Color.rgb(55, 59, 81)
        paint.strokeWidth = 1.5f
        canvas.drawLine(40f, 553f, 840f, 553f, paint)
        text(canvas, paint, "Jumlah terkumpul", 40f, 604f, 28f, muted, false)
        text(canvas, paint, "${format(stats.xp)} XP", 840f, 604f, 32f, ink, true, Paint.Align.RIGHT)
        return png(bitmap)
    }

    fun renderLeaderboard(
        guildName: String,
        rows: List<RankCardRow>,
        page: Int,
        totalPages: Int,
        requesterRank: Int?,
        requesterXp: Long,
        requesterId: String,
        memberCount: Int,
        guildIconBytes: ByteArray? = null
    ): ByteArray {
        val height = 230 + max(1, rows.size) * 76 + 68
        val bitmap = Bitmap.createBitmap(BOARD_WIDTH, height, Bitmap.Config.ARGB_8888)
        val canvas = Canvas(bitmap)
        val paint = Paint(Paint.ANTI_ALIAS_FLAG)
        val accent = ACCENT
        canvas.drawColor(Color.rgb(27, 28, 32))
        paint.color = accent
        canvas.drawRect(0f, 0f, 8f, height.toFloat(), paint)

        text(canvas, paint, fit(guildName, 535f, paint, 37f), 36f, 52f, 37f, Color.rgb(244, 244, 246), true)
        text(canvas, paint, "Server Score  |  All-time Rankings", 36f, 88f, 20f, Color.rgb(185, 187, 195), true)

        val guildIcon = guildIconBytes?.let { BitmapFactory.decodeByteArray(it, 0, it.size) }
        val iconRect = RectF(702f, 26f, 786f, 110f)
        panel(canvas, paint, iconRect.left, iconRect.top, iconRect.right, iconRect.bottom, Color.rgb(43, 45, 51), 12f)
        if (guildIcon != null) {
            drawImageCover(canvas, paint, guildIcon, RectF(702f, 26f, 786f, 110f), 12f)
            guildIcon.recycle()
        } else {
            text(canvas, paint, initials(guildName), 744f, 78f, 27f, Color.rgb(169, 172, 182), true, Paint.Align.CENTER)
        }

        text(canvas, paint, "YOUR RANK", 36f, 133f, 23f, Color.WHITE, true)
        text(canvas, paint,
            requesterRank?.let { "You are rank #$it on this server" } ?: "You do not have a server rank yet",
            36f, 161f, 20f, Color.rgb(215, 216, 222), true)
        text(canvas, paint,
            if (requesterRank != null) "with a total of ${format(requesterXp)} Server Score"
            else "Chat or join voice to start earning Server Score",
            36f, 188f, 20f, Color.rgb(231, 232, 236), false)

        panel(canvas, paint, 30f, 201f, 790f, 230f, Color.rgb(37, 39, 45), 7f)
        text(canvas, paint, "SERVER RANKINGS", 44f, 221f, 13f, Color.rgb(155, 158, 168), true)
        text(canvas, paint, "PAGE $page/$totalPages", 776f, 221f, 13f, Color.rgb(155, 158, 168), true, Paint.Align.RIGHT)

        rows.forEachIndexed { index, row ->
            val absoluteRank = ((page - 1) * 10) + index + 1
            val y = 244f + index * 76f
            val rankColor = when (absoluteRank) {
                1 -> Color.rgb(244, 214, 78)
                2 -> Color.rgb(213, 217, 224)
                3 -> Color.rgb(216, 148, 97)
                else -> Color.rgb(240, 241, 243)
            }
            panel(canvas, paint, 30f, y, 790f, y + 65f,
                if (row.userId == requesterId) Color.rgb(86, 89, 99) else Color.rgb(74, 77, 85), 9f)
            if (row.userId == requesterId) {
                val outline = Paint(Paint.ANTI_ALIAS_FLAG).apply {
                    color = ACCENT
                    style = Paint.Style.STROKE
                    strokeWidth = 2f
                }
                canvas.drawRoundRect(RectF(30f, y, 790f, y + 65f), 9f, 9f, outline)
            }
            val avatarRect = RectF(37f, y + 7f, 88f, y + 58f)
            val avatar = row.avatarBytes?.let { BitmapFactory.decodeByteArray(it, 0, it.size) }
            if (avatar != null) {
                drawImageCover(canvas, paint, avatar, avatarRect, 8f)
                avatar.recycle()
            } else {
                panel(canvas, paint, avatarRect.left, avatarRect.top, avatarRect.right, avatarRect.bottom, Color.rgb(52, 54, 60), 8f)
                text(canvas, paint, initials(row.displayName), avatarRect.centerX(), y + 40f, 17f, Color.WHITE, true, Paint.Align.CENTER)
            }
            text(canvas, paint, "#$absoluteRank", 103f, y + 41f, 22f, rankColor, true)
            text(canvas, paint, fit(row.displayName, 350f, paint, 22f), 164f, y + 41f, 22f, Color.WHITE, true)
            text(canvas, paint, "Lv.${row.level}", 627f, y + 40f, 18f, Color.rgb(216, 218, 224), true, Paint.Align.RIGHT)
            text(canvas, paint, format(row.xp), 772f, y + 40f, 21f, Color.WHITE, true, Paint.Align.RIGHT)
        }

        val footerY = 244f + max(1, rows.size) * 76f + 22f
        text(canvas, paint, "KIRIN SERVER SCORE", 32f, footerY + 18f, 13f, Color.rgb(142, 145, 155), true)
        text(canvas, paint, "$memberCount ranked members", 790f, footerY + 18f, 13f, Color.rgb(185, 187, 195), false, Paint.Align.RIGHT)
        return png(bitmap)
    }

    private fun drawImageCover(canvas: Canvas, paint: Paint, image: Bitmap, bounds: RectF, radius: Float) {
        val save = canvas.save()
        val path = Path().apply {
            addRoundRect(bounds, radius, radius, Path.Direction.CW)
        }
        canvas.clipPath(path)
        val scale = max(bounds.width() / image.width, bounds.height() / image.height)
        val width = image.width * scale
        val height = image.height * scale
        val dst = RectF(
            bounds.centerX() - width / 2f,
            bounds.centerY() - height / 2f,
            bounds.centerX() + width / 2f,
            bounds.centerY() + height / 2f
        )
        canvas.drawBitmap(image, null, dst, paint)
        canvas.restoreToCount(save)
    }

    private fun panel(canvas: Canvas, paint: Paint, left: Float, top: Float, right: Float, bottom: Float, color: Int, radius: Float) {
        paint.shader = null
        paint.style = Paint.Style.FILL
        paint.color = color
        canvas.drawRoundRect(RectF(left, top, right, bottom), radius, radius, paint)
    }

    private fun text(
        canvas: Canvas,
        paint: Paint,
        value: String,
        x: Float,
        y: Float,
        size: Float,
        color: Int,
        bold: Boolean,
        align: Paint.Align = Paint.Align.LEFT
    ) {
        paint.shader = null
        paint.color = color
        paint.textSize = size
        paint.typeface = Typeface.create("sans-serif", if (bold) Typeface.BOLD else Typeface.NORMAL)
        paint.textAlign = align
        paint.style = Paint.Style.FILL
        canvas.drawText(value, x, y, paint)
    }

    private fun fit(value: String, maxWidth: Float, paint: Paint, size: Float): String {
        val safe = value.replace(Regex("[\\u0000-\\u001f\\u007f]"), " ")
            .replace(Regex("\\s+"), " ").trim().ifBlank { "Unknown" }
        paint.textSize = size
        if (paint.measureText(safe) <= maxWidth) return safe
        var result = safe
        while (result.length > 1 && paint.measureText("$result…") > maxWidth) result = result.dropLast(1)
        return "$result…"
    }

    private fun initials(value: String): String = value.trim().split(Regex("\\s+"))
        .mapNotNull { it.firstOrNull()?.toString() }.take(2).joinToString("").uppercase().ifBlank { "K!" }

    private fun format(value: Long): String =
        java.text.NumberFormat.getIntegerInstance(java.util.Locale.US).format(value.coerceAtLeast(0L))

    private fun png(bitmap: Bitmap): ByteArray {
        val output = java.io.ByteArrayOutputStream()
        bitmap.compress(Bitmap.CompressFormat.PNG, 100, output)
        bitmap.recycle()
        return output.toByteArray()
    }
}
