package com.lanzkila.kirinbots.runtime

import android.content.Context
import dev.kord.common.Color
import dev.kord.common.entity.Snowflake
import dev.kord.core.Kord
import dev.kord.core.behavior.channel.MessageChannelBehavior
import dev.kord.core.behavior.channel.createMessage
import dev.kord.core.behavior.interaction.respondEphemeral
import dev.kord.core.behavior.interaction.respondPublic
import dev.kord.core.event.interaction.GuildChatInputCommandInteractionCreateEvent
import dev.kord.core.event.message.MessageCreateEvent
import dev.kord.rest.builder.interaction.string
import dev.kord.rest.builder.message.actionRow
import dev.kord.rest.builder.message.embed
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import org.json.JSONArray
import org.json.JSONObject
import java.util.Locale
import com.lanzkila.kirinbots.media.YtDlpEngine

/** YouTube-only preview. It sends Discord's canonical preview URL, not media playback. */
class YouTubeCommandPort(context: Context) {
    private val engine = YtDlpEngine(context.applicationContext)

    suspend fun register(kord: Kord, guildId: Snowflake, existingNames: MutableSet<String>) {
        if ("yt" in existingNames) return
        kord.createGuildChatInputCommand(guildId, "yt", "Tonton YouTube melalui player preview Discord") {
            string("link", "Pautan satu video YouTube") {
                required = true
                maxLength = 2048
            }
        }
        existingNames += "yt"
    }

    suspend fun handle(event: GuildChatInputCommandInteractionCreateEvent): Boolean {
        val interaction = event.interaction
        if (interaction.command.legacyFamilyRootName() != "yt") return false
        val parsed = try {
            YouTubeLinkPolicy.parse(interaction.command.strings["link"].orEmpty())
        } catch (error: IllegalArgumentException) {
            interaction.respondEphemeral { content = safe(error.message ?: "Pautan YouTube tidak sah.") }
            return true
        }

        interaction.respondPublic { content = parsed.canonicalUrl }
        val metadata = inspectOrFallback(parsed)
        sendMetadataPanel(event.kord, interaction.channelId, parsed, metadata)
        return true
    }

    suspend fun handleMessage(event: MessageCreateEvent, prefix: String): Boolean {
        val message = event.message
        if (message.author?.isBot != false || event.guildId == null) return false
        val command = MusicPrefixCommands.parse(message.content, prefix) ?: return false
        if (command.name != "youtube") return false

        val parsed = try {
            YouTubeLinkPolicy.parse(command.argument.orEmpty())
        } catch (error: IllegalArgumentException) {
            message.channel.createMessage(safe(error.message ?: "Gunakan " + prefix + "yt <link YouTube>."))
            return true
        }

        message.channel.createMessage(parsed.canonicalUrl)
        sendMetadataPanel(event.kord, message.channelId, parsed, inspectOrFallback(parsed))
        return true
    }

    private suspend fun inspectOrFallback(parsed: ParsedYouTubeLink): JSONObject =
        withContext(Dispatchers.IO) {
            try {
                engine.inspect(parsed.canonicalUrl)
            } catch (cancelled: CancellationException) {
                throw cancelled
            } catch (error: Exception) {
                RuntimeEventMonitor.warning(
                    "YouTube",
                    "Metadata lookup failed; the native Discord preview will still be sent.",
                    error
                )
                JSONObject()
            }
        }

    private suspend fun sendMetadataPanel(
        kord: Kord,
        channelId: Snowflake,
        parsed: ParsedYouTubeLink,
        metadata: JSONObject
    ) {
        val channel = kord.getChannel(channelId) as? MessageChannelBehavior ?: return
        val title = safe(metadata.optString("title").ifBlank { "YouTube Video" }).take(256)
        val uploader = safe(
            metadata.optString("channel").ifBlank {
                metadata.optString("uploader").ifBlank { "Channel YouTube" }
            }
        ).take(256)
        val description = safe(metadata.optString("description").ifBlank {
            "Gunakan player preview YouTube yang dipaparkan oleh Discord untuk menonton video."
        }).take(900)
        val live = metadata.optBoolean("is_live", parsed.isLivePath) ||
            metadata.optString("live_status").equals("is_live", ignoreCase = true)
        val duration = if (live) "LIVE" else formatDuration(metadata.optDouble("duration", Double.NaN))
        val thumbnailUrl = "https://i.ytimg.com/vi/" + parsed.videoId + "/hqdefault.jpg"

        try {
            channel.createMessage {
                embed {
                    color = Color(0x5865F2)
                    author { name = "KIRIN VIDEO PLAYER" }
                    this.title = title
                    url = parsed.canonicalUrl
                    this.description = description
                    thumbnail { url = thumbnailUrl }
                    field {
                        name = "CHANNEL"
                        value = uploader.ifBlank { "Channel YouTube" }
                        inline = true
                    }
                    field {
                        name = "DURASI"
                        value = duration
                        inline = true
                    }
                    field {
                        name = "RESOLUSI SUMBER"
                        value = highestResolution(metadata)
                        inline = true
                    }
                    field {
                        name = "PLAYER"
                        value = "YouTube · Discord native preview"
                        inline = false
                    }
                    footer { text = "Kirin-Bots · YouTube Video Player" }
                }
                actionRow {
                    linkButton(parsed.canonicalUrl) {
                        label = "BUKA YOUTUBE"
                    }
                }
            }
        } catch (cancelled: CancellationException) {
            throw cancelled
        } catch (error: Exception) {
            RuntimeEventMonitor.warning(
                "YouTube",
                "Native preview URL was sent, but the metadata panel could not be posted.",
                error
            )
        }
    }

    private fun highestResolution(metadata: JSONObject): String {
        val formats: JSONArray = metadata.optJSONArray("formats") ?: return "Auto"
        var height = 0
        for (index in 0 until formats.length()) {
            val format = formats.optJSONObject(index) ?: continue
            val candidate = format.optInt("height", 0)
            if (candidate in 144..4320) height = maxOf(height, candidate)
        }
        return if (height > 0) height.toString() + "p maksimum sumber" else "Auto"
    }

    private fun formatDuration(rawSeconds: Double): String {
        if (!rawSeconds.isFinite() || rawSeconds <= 0.0) return "Tidak tersedia"
        val total = rawSeconds.toLong().coerceAtLeast(0L)
        val hours = total / 3600L
        val minutes = (total % 3600L) / 60L
        val seconds = total % 60L
        return if (hours > 0L) {
            String.format(Locale.ROOT, "%d:%02d:%02d", hours, minutes, seconds)
        } else {
            String.format(Locale.ROOT, "%d:%02d", minutes, seconds)
        }
    }

    private fun safe(value: String): String =
        RuntimeEventMonitor.sanitize(value).replace("@", "@\u200B").trim().take(900)
}
