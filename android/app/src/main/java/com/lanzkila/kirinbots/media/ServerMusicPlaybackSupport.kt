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
    // Previous constructor property retained: val httpsProtocolAvailable: Boolean
    val httpsProtocolAvailable: Boolean,
    val tlsBackendSummary: String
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

/**
 * Reports TLS libraries explicitly enabled in FFmpeg's configure summary.
 * This is diagnostic metadata only; the registered "https" protocol remains
 * the runtime capability gate used by [ServerMusicPlaybackSupport.isReady].
 */
internal fun detectFfmpegTlsBackends(output: String): String {
    if (output.isBlank()) return "Not reported"

    val labels = mapOf(
        "openssl" to "OpenSSL",
        "gnutls" to "GnuTLS",
        "mbedtls" to "mbedTLS"
    )
    val enabled = Regex("""--enable-(openssl|gnutls|mbedtls)\b""")
        .findAll(output)
        .mapNotNull { match -> labels[match.groupValues[1].lowercase()] }
        .distinct()
        .toList()

    return enabled.takeIf { it.isNotEmpty() }?.joinToString(", ") ?: "No TLS backend flag reported"
}

internal suspend fun inspectServerMusicPlaybackSupport(
    context: Context
): ServerMusicPlaybackSupport = withContext(Dispatchers.IO) {
    val appContext = context.applicationContext
    val ytDlpVersion = try {
        YtDlpEngine(appContext).installedVersion()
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

    val buildConfigurationOutput = runCatching {
        val session = FFmpegKit.executeWithArguments(arrayOf("-hide_banner", "-buildconf"))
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
        // Previous assignment retained: httpsProtocolAvailable = hasFfmpegProtocol(protocolOutput, "https")
        httpsProtocolAvailable = hasFfmpegProtocol(protocolOutput, "https"),
        tlsBackendSummary = detectFfmpegTlsBackends(buildConfigurationOutput)
    )
}
