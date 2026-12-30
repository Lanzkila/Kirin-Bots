package com.lanzkila.kirinbots.runtime

import android.net.Uri
import dev.kord.common.entity.Snowflake
import dev.kord.core.Kord
import dev.kord.core.behavior.interaction.respondEphemeral
import dev.kord.core.behavior.interaction.response.respond
import dev.kord.core.event.interaction.GuildChatInputCommandInteractionCreateEvent
import dev.kord.rest.builder.interaction.string
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import com.lanzkila.kirinbots.media.YtDlpEngine
import java.text.NumberFormat
import java.util.Locale

/** Read-only video metadata inspection port backed by the bundled Android yt-dlp bridge. */
class VideoCommandPort(context: android.content.Context) {
    private val engine = YtDlpEngine(context.applicationContext)

    suspend fun register(kord: Kord, guildId: Snowflake, existingNames: MutableSet<String>) {
        if ("video" in existingNames) return
        kord.createGuildChatInputCommand(guildId, "video", "Lihat maklumat video daripada link yang disokong yt-dlp") {
            string("link", "Link video daripada sumber yang disokong yt-dlp") {
                required = true
                maxLength = 2048
            }
        }
        existingNames += "video"
    }

    suspend fun handle(event: GuildChatInputCommandInteractionCreateEvent): Boolean {
        val interaction = event.interaction
        if (interaction.command.legacyFamilyRootName() != "video") return false
        val input = interaction.command.strings["link"].orEmpty().trim()
        if (input.isBlank()) {
            interaction.respondEphemeral { content = "Masukkan link video http:// atau https:// yang sah." }
            return true
        }

        val response = interaction.deferEphemeralResponse()
        try {
            val info = withContext(Dispatchers.IO) { engine.inspect(input) }
            val url = safeUrl(info.optString("url").ifBlank { input })
                ?: throw IllegalStateException("yt-dlp returned an invalid video link.")
            val title = clean(info.optString("title").ifBlank { "Video" }, 220)
            val source = clean(info.optString("extractor").ifBlank { Uri.parse(url).host ?: "Video" }, 90)
            val uploader = clean(info.optString("uploader").ifBlank { "Tidak diketahui" }, 140)
            val duration = info.optDouble("duration", Double.NaN)
                .takeIf { it.isFinite() && it > 0.0 }
                ?.let { formatDuration(it.toLong()) }
            val views = if (info.has("view_count") && !info.isNull("view_count")) {
                info.optLong("view_count", -1L).takeIf { it >= 0L }
                    ?.let { NumberFormat.getIntegerInstance(Locale.US).format(it) }
            } else null
            val live = info.optBoolean("is_live", false)
            val description = clean(info.optString("description"), 900)

            val content = buildString {
                appendLine(if (live) "🔴 **Kirin Video · LIVE**" else "🎬 **Kirin Video**")
                appendLine("**[" + markdown(title) + "](" + url + ")**")
                appendLine("Platform: **" + markdown(source) + "**")
                appendLine("Uploader: **" + markdown(uploader) + "**")
                if (live) appendLine("Status: **LIVE**")
                else if (duration != null) appendLine("Durasi: **" + duration + "**")
                if (views != null) appendLine("Tontonan: **" + views + "**")
                if (description.isNotBlank()) {
                    appendLine()
                    append(description.take(900))
                }
            }.take(1900)
            response.respond { this.content = content }
        } catch (error: Exception) {
            RuntimeEventMonitor.error("yt-dlp", "Video metadata inspection failed.", error)
            response.respond {
                content = "❌ Video tidak dapat diperiksa: " + clean(error.message ?: "Sumber tidak dapat dicapai.", 300)
            }
        }
        return true
    }

    private fun safeUrl(value: String): String? {
        if (value.length !in 9..2048) return null
        val uri = runCatching { Uri.parse(value) }.getOrNull() ?: return null
        val scheme = uri.scheme?.lowercase()
        if (scheme !in setOf("http", "https") || uri.host.isNullOrBlank() ||
            !uri.userInfo.isNullOrEmpty()
        ) return null
        return value
    }

    private fun clean(value: String, max: Int): String = value
        .replace(Regex("[\\u0000-\\u001F]"), " ")
        .replace(Regex("\\s+"), " ")
        .replace("@", "@\u200B")
        .trim()
        .take(max)

    private fun markdown(value: String): String = value
        .replace("\\", "\\\\")
        .replace("*", "\\*")
        .replace("_", "\\_")
        .replace("[", "\\[")
        .replace("]", "\\]")

    private fun formatDuration(seconds: Long): String {
        val safe = seconds.coerceAtLeast(0L)
        val hours = safe / 3600L
        val minutes = (safe % 3600L) / 60L
        val remainder = safe % 60L
        return if (hours > 0L) {
            "%d:%02d:%02d".format(Locale.ROOT, hours, minutes, remainder)
        } else {
            "%d:%02d".format(Locale.ROOT, minutes, remainder)
        }
    }
}
