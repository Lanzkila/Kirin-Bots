package com.lanzkila.kirinbots.media

import android.content.Context
import com.arthenica.ffmpegkit.FFmpegKit
import com.arthenica.ffmpegkit.FFmpegKitConfig
import com.arthenica.ffmpegkit.ReturnCode
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext

/**
 * Local prerequisites used by Discord server music playback:
 * yt-dlp resolves source audio; FFmpegKit encodes HTTP(S) audio as Opus.
 */
internal data class ServerMusicPlaybackSupport(
    val ytDlpVersion: String,
    val ffmpegVersion: String,
    val ffmpegKitApiVersion: String,
    val ytDlpAvailable: Boolean,
    val ffmpegExecutionAvailable: Boolean,
    val opusEncoderAvailable: Boolean,
    val httpProtocolAvailable: Boolean,
    val httpsProtocolAvailable: Boolean
) {
    val isReady: Boolean
        get() = ytDlpAvailable &&
            ffmpegExecutionAvailable &&
            opusEncoderAvailable &&
            httpProtocolAvailable &&
            httpsProtocolAvailable
}

internal fun hasFfmpegEncoder(output: String, encoderName: String): Boolean {
    if (output.isBlank() || encoderName.isBlank()) return false
    return output.lineSequence().any { line ->
        val fields = line.trim().split(Regex("\\s+"))
        fields.size >= 2 && fields[1].equals(encoderName, ignoreCase = true)
    }
}

internal fun hasFfmpegProtocol(output: String, protocolName: String): Boolean {
    if (output.isBlank() || protocolName.isBlank()) return false
    return output.lineSequence().any { line ->
        line.trim().equals(protocolName, ignoreCase = true)
    }
}

internal suspend fun inspectServerMusicPlaybackSupport(
    context: Context
): ServerMusicPlaybackSupport = withContext(Dispatchers.IO) {
    val appContext = context.applicationContext
    val ytDlpVersion = try {
        YtDlpRuntime.installedVersion(appContext)
    } catch (cancelled: kotlinx.coroutines.CancellationException) {
        throw cancelled
    } catch (error: Exception) {
        "Unavailable: " + (error.message ?: "yt-dlp runtime could not load")
    }
    val ytDlpAvailable = ytDlpVersion.isNotBlank() &&
        !ytDlpVersion.startsWith("Unavailable", ignoreCase = true)

    val versionSession = runCatching {
        FFmpegKit.executeWithArguments(arrayOf("-hide_banner", "-version"))
    }.getOrNull()
    val ffmpegExecutionAvailable = versionSession != null &&
        ReturnCode.isSuccess(versionSession.returnCode)
    val versionOutput = if (ffmpegExecutionAvailable) versionSession?.output.orEmpty() else ""
    val ffmpegVersion = parseFfmpegVersionOutput(versionOutput)
        ?: runCatching { FFmpegKitConfig.getFFmpegVersion() }
            .getOrNull()
            ?.takeIf { it.isNotBlank() }
        ?: "Unavailable"

    val encoderOutput = runCatching {
        val session = FFmpegKit.executeWithArguments(arrayOf("-hide_banner", "-encoders"))
        if (ReturnCode.isSuccess(session.returnCode)) session.output.orEmpty() else ""
    }.getOrDefault("")
    val protocolOutput = runCatching {
        val session = FFmpegKit.executeWithArguments(arrayOf("-hide_banner", "-protocols"))
        if (ReturnCode.isSuccess(session.returnCode)) session.output.orEmpty() else ""
    }.getOrDefault("")

    ServerMusicPlaybackSupport(
        ytDlpVersion = ytDlpVersion,
        ffmpegVersion = ffmpegVersion,
        ffmpegKitApiVersion = runCatching { FFmpegKitConfig.getVersion() }
            .getOrDefault("Unavailable"),
        ytDlpAvailable = ytDlpAvailable,
        ffmpegExecutionAvailable = ffmpegExecutionAvailable,
        opusEncoderAvailable = hasFfmpegEncoder(encoderOutput, "libopus"),
        httpProtocolAvailable = hasFfmpegProtocol(protocolOutput, "http"),
        httpsProtocolAvailable = hasFfmpegProtocol(protocolOutput, "https")
    )
}
