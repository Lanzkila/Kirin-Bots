package com.lanzkila.kirinbots.media

// import android.content.Context // Used only by the disabled named-pipe implementation.
// import android.system.ErrnoException // Used only by the disabled named-pipe implementation.
// import android.system.Os // Used only by the disabled named-pipe implementation.
// import android.system.OsConstants // Used only by the disabled named-pipe implementation.
// import android.system.StructPollfd // Used only by the disabled named-pipe implementation.
import com.arthenica.ffmpegkit.FFmpegKit
import com.arthenica.ffmpegkit.FFmpegKitConfig
import com.arthenica.ffmpegkit.ReturnCode
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
// import kotlinx.coroutines.currentCoroutineContext // Used only by the disabled named-pipe implementation.
// import kotlinx.coroutines.ensureActive // Used only by the disabled named-pipe implementation.
import kotlinx.coroutines.delay // Used by the restored v0.3.16 file-polling stream.
import kotlinx.coroutines.withContext
// import java.io.FileDescriptor // Used only by the disabled named-pipe implementation.
import java.io.RandomAccessFile // Used by the restored v0.3.16 file-polling stream.
import java.io.File
// import java.util.concurrent.atomic.AtomicBoolean // Used only by the disabled named-pipe implementation.


internal fun parseFfmpegVersionOutput(output: String): String? =
    Regex("(?im)^\\s*ffmpeg\\s+version\\s+([^\\s]+)")
        .find(output)?.groupValues?.get(1)


/**
 * Android FFmpegKit bridge. Every argument is quoted separately.
 * Pass app-owned input/output paths rather than arbitrary shell command strings.
 */
class FfmpegEngine {
    suspend fun execute(
        arguments: List<String>,
        taskLabel: String = "FFmpeg command"
    ): String = withContext(Dispatchers.IO) {
        require(arguments.isNotEmpty()) { "FFmpeg arguments cannot be empty." }
        val taskId = FfmpegLiveConsoleMonitor.begin(taskLabel)
        val completed = CompletableDeferred<com.arthenica.ffmpegkit.FFmpegSession>()
        val session = try {
            FFmpegKit.executeWithArgumentsAsync(
                arguments.toTypedArray(),
                { finished ->
                    val success = ReturnCode.isSuccess(finished.returnCode)
                    val result = "FFmpeg exit code " + finished.returnCode
                    FfmpegLiveConsoleMonitor.finish(taskId, success, result)
                    completed.complete(finished)
                },
                { log -> FfmpegLiveConsoleMonitor.log(taskId, log.message) },
                { statistics ->
                    FfmpegLiveConsoleMonitor.progress(
                        taskId,
                        statistics.time.toLong(),
                        statistics.size.toLong(),
                        statistics.speed.toDouble()
                    )
                }
            )
        } catch (error: Exception) {
            FfmpegLiveConsoleMonitor.finish(
                taskId,
                false,
                error.message ?: "FFmpeg could not start."
            )
            throw error
        }

        try {
            val finished = completed.await()
            if (!ReturnCode.isSuccess(finished.returnCode)) {
                val details = finished.failStackTrace ?: finished.output ?: "FFmpeg failed."
                throw IllegalStateException(details.takeLast(1200))
            }
            finished.output.orEmpty()
        } catch (cancelled: CancellationException) {
            FFmpegKit.cancel(session.sessionId)
            FfmpegLiveConsoleMonitor.finish(taskId, false, "FFmpeg command cancelled.")
            throw cancelled
        } catch (error: Exception) {
            FfmpegLiveConsoleMonitor.log(taskId, error.message ?: "FFmpeg command failed.", "ERROR")
            throw error
        } finally {
            if (!completed.isCompleted) {
                FFmpegKit.cancel(session.sessionId)
                FfmpegLiveConsoleMonitor.finish(taskId, false, "FFmpeg command cancelled.")
            }
        }
    }

    /**
     * Mux separately downloaded video and audio streams. Prefer MP4 with AAC audio;
     * fall back to Matroska stream-copy when the source video codec is unsuitable for MP4.
     */
    suspend fun mergeVideoAudio(video: File, audio: File, outputMp4: File): File = withContext(Dispatchers.IO) {
        require(video.isFile && video.length() > 0L) { "Video stream is missing or empty." }
        require(audio.isFile && audio.length() > 0L) { "Audio stream is missing or empty." }
        val outputDirectory = outputMp4.parentFile
            ?: throw IllegalArgumentException("Output directory is required.")
        if (!outputDirectory.exists() && !outputDirectory.mkdirs()) {
            throw IllegalStateException("Could not create the media output directory.")
        }

        try {
            execute(
                listOf(
                    "-y", "-hide_banner", "-loglevel", "error",
                    "-i", video.absolutePath,
                    "-i", audio.absolutePath,
                    "-map", "0:v:0",
                    "-map", "1:a:0",
                    "-c:v", "copy",
                    "-c:a", "aac",
                    "-b:a", "192k",
                    "-movflags", "+faststart",
                    outputMp4.absolutePath
                ),
                taskLabel = "Merge video/audio to MP4"
            )
            if (outputMp4.isFile && outputMp4.length() > 0L) return@withContext outputMp4
        } catch (cancelled: CancellationException) {
            throw cancelled
        } catch (_: Exception) {
            // The source codec/container combination may not be supported by MP4.
        }
        outputMp4.delete()

        val outputMkv = File(outputDirectory, outputMp4.nameWithoutExtension + ".mkv")
        try {
            execute(
                listOf(
                    "-y", "-hide_banner", "-loglevel", "error",
                    "-i", video.absolutePath,
                    "-i", audio.absolutePath,
                    "-map", "0:v:0",
                    "-map", "1:a:0",
                    "-c", "copy",
                    "-f", "matroska",
                    outputMkv.absolutePath
                ),
                taskLabel = "Merge video/audio to MKV"
            )
            check(outputMkv.isFile && outputMkv.length() > 0L) {
                "Matroska muxer produced no output."
            }
            outputMkv
        } catch (error: Exception) {
            outputMkv.delete()
            throw IllegalStateException(
                "FFmpeg could not merge the video/audio streams into MP4 or MKV.",
                error
            )
        }
    }

    /**
     * Stream a direct yt-dlp audio URL through FFmpeg to an Ogg/Opus file while
     * tailing completed Ogg packets. The caller receives Opus frames as soon as
     * FFmpeg writes them, instead of waiting for a complete source download.
     */
    // Legacy cache-file polling implementation retained for rollback/reference.
    // The Discord music player now calls streamOpusFromUrlViaPipe below.
    suspend fun streamOpusFromUrl(
        inputUrl: String,
        output: File,
        headers: Map<String, String> = emptyMap(),
        bitrate: String = "128k",
        filters: List<String> = emptyList(),
        seekSeconds: Long = 0L,
        onTaskStarted: (Long) -> Unit = {},
        onFfmpegSessionStarted: () -> Unit = {},
        onFirstOggPage: () -> Unit = {},
        onFrame: suspend (ByteArray) -> Unit
    ): Long = withContext(Dispatchers.IO) {
        val uri = android.net.Uri.parse(inputUrl)
        require(uri.scheme in setOf("https", "http") && !uri.host.isNullOrBlank()) {
            "Direct audio URL is invalid."
        }
        require(bitrate.matches(Regex("\\d{2,3}k"))) { "Unsupported Opus bitrate." }
        MusicAudioFilters.requireSupported(filters)

        output.parentFile?.mkdirs()
        output.delete()
        val arguments = mutableListOf(
            "-y", "-hide_banner", "-loglevel", "error",
            "-reconnect", "1",
            "-reconnect_streamed", "1",
            "-reconnect_delay_max", "5",
            "-rw_timeout", "15000000"
        )
        val cleanHeaders = headers.entries.mapNotNull { (rawName, rawValue) ->
            val name = rawName.trim()
            val value = rawValue.trim()
            val validName = name.matches(Regex("^[A-Za-z0-9-]{1,80}$"))
            val validValue = value.length <= 4096 && '\r' !in value && '\n' !in value
            if (validName && validValue && value.isNotEmpty()) "$name: $value" else null
        }
        if (seekSeconds > 0L) arguments += listOf("-ss", seekSeconds.coerceAtMost(86_400L).toString())
        if (cleanHeaders.isNotEmpty()) {
            arguments += listOf("-headers", cleanHeaders.joinToString("\r\n", postfix = "\r\n"))
        }
        arguments += listOf(
            "-i", inputUrl,
            "-vn", "-map_metadata", "-1",
            "-c:a", "libopus",
            "-application", "audio",
            "-frame_duration", "20",
            "-b:a", bitrate,
            "-ar", "48000",
            "-ac", "2"
        )
        if (filters.isNotEmpty()) arguments += listOf("-af", filters.joinToString(","))
        arguments += listOf("-flush_packets", "1", "-f", "ogg", output.absolutePath)

        val taskId = FfmpegLiveConsoleMonitor.begin("Live audio download / Opus stream")
        onTaskStarted(taskId)
        val completed = CompletableDeferred<com.arthenica.ffmpegkit.FFmpegSession>()
        val session = try {
            FFmpegKit.executeWithArgumentsAsync(
                arguments.toTypedArray(),
                { finished ->
                    FfmpegLiveConsoleMonitor.finish(
                        taskId,
                        ReturnCode.isSuccess(finished.returnCode),
                        "FFmpeg exit code " + finished.returnCode
                    )
                    completed.complete(finished)
                },
                { log -> FfmpegLiveConsoleMonitor.log(taskId, log.message) },
                { statistics ->
                    FfmpegLiveConsoleMonitor.progress(
                        taskId,
                        statistics.time.toLong(),
                        statistics.size.toLong(),
                        statistics.speed.toDouble()
                    )
                }
            )
        } catch (error: Exception) {
            FfmpegLiveConsoleMonitor.finish(
                taskId,
                false,
                error.message ?: "FFmpeg live stream could not start."
            )
            throw error
        }
        var frameCount = 0L
        try {
            onFfmpegSessionStarted()
            while (!output.isFile && !completed.isCompleted) delay(15)
            if (!output.isFile) {
                val finished = completed.await()
                val reason = if (ReturnCode.isSuccess(finished.returnCode)) {
                    "FFmpeg completed without creating the streaming audio output."
                } else {
                    "FFmpeg failed before creating the streaming audio output."
                }
                throw IllegalStateException(formatStreamFailure(finished, reason))
            }
            val assembler = OggOpusPacketAssembler()
            RandomAccessFile(output, "r").use { input ->
                var pageOffset = 0L
                var firstOggPageReported = false
                while (true) {
                    val available = output.length() - pageOffset
                    if (available < 27L) {
                        if (completed.isCompleted) {
                            if (available > 0L) throw IllegalStateException("Ogg stream ended in an incomplete page header.")
                            break
                        }
                        delay(15)
                        continue
                    }

                    input.seek(pageOffset)
                    val pageHeader = ByteArray(27)
                    input.readFully(pageHeader)
                    check(
                        pageHeader[0] == 'O'.code.toByte() &&
                            pageHeader[1] == 'g'.code.toByte() &&
                            pageHeader[2] == 'g'.code.toByte() &&
                            pageHeader[3] == 'S'.code.toByte()
                    ) { "FFmpeg produced an invalid Ogg page." }
                    val segmentCount = pageHeader[26].toInt() and 0xff
                    val headerLength = 27L + segmentCount
                    if (output.length() - pageOffset < headerLength) {
                        if (completed.isCompleted) throw IllegalStateException("Ogg stream ended in an incomplete segment table.")
                        delay(15)
                        continue
                    }

                    val lacing = ByteArray(segmentCount)
                    input.readFully(lacing)
                    val bodyLength = lacing.sumOf { it.toInt() and 0xff }
                    val pageLength = headerLength + bodyLength
                    if (output.length() - pageOffset < pageLength) {
                        if (completed.isCompleted) throw IllegalStateException("Ogg stream ended in an incomplete audio page.")
                        delay(15)
                        continue
                    }

                    val body = ByteArray(bodyLength)
                    input.readFully(body)
                    pageOffset += pageLength
                    if (!firstOggPageReported) {
                        firstOggPageReported = true
                        onFirstOggPage()
                    }
                    for (opusPacket in assembler.consumePage(pageHeader, lacing, body)) {
                        onFrame(opusPacket)
                        frameCount += 1
                    }
                }
            }

            val finished = completed.await()
            if (!ReturnCode.isSuccess(finished.returnCode)) {
                throw IllegalStateException(
                    formatStreamFailure(finished, "FFmpeg failed while streaming audio.")
                )
            }
            assembler.finish()
            check(frameCount > 0L) { "FFmpeg did not produce any Opus audio frames." }
            frameCount
        } catch (cancelled: CancellationException) {
            FFmpegKit.cancel(session.sessionId)
            FfmpegLiveConsoleMonitor.finish(taskId, false, "FFmpeg live stream cancelled.")
            throw cancelled
        } catch (error: Exception) {
            FfmpegLiveConsoleMonitor.log(taskId, error.message ?: "FFmpeg live stream failed.", "ERROR")
            throw error
        } finally {
            if (!completed.isCompleted) {
                FFmpegKit.cancel(session.sessionId)
                FfmpegLiveConsoleMonitor.finish(taskId, false, "FFmpeg live stream cancelled.")
            }
        }
    }

//     /**
//      * Stream Ogg/Opus through FFmpegKit's app-owned named pipe.
//      *
//      * Unlike the legacy cache-file tailer above, this path does not wait for
//      * file growth or poll file offsets. A non-blocking FIFO reader preserves
//      * bounded memory and lets the producer apply backpressure through the pipe.
//      */
//     suspend fun streamOpusFromUrlViaPipe(
//         context: Context,
//         inputUrl: String,
//         headers: Map<String, String> = emptyMap(),
//         bitrate: String = "128k",
//         filters: List<String> = emptyList(),
//         seekSeconds: Long = 0L,
//         onTaskStarted: (Long) -> Unit = {},
//         onFfmpegSessionStarted: () -> Unit = {},
//         onFirstOggPage: () -> Unit = {},
//         onFrame: suspend (ByteArray) -> Unit
//     ): Long = withContext(Dispatchers.IO) {
//         val uri = android.net.Uri.parse(inputUrl)
//         require(uri.scheme in setOf("https", "http") && !uri.host.isNullOrBlank()) {
//             "Direct audio URL is invalid."
//         }
//         require(bitrate.matches(Regex("\\d{2,3}k"))) { "Unsupported Opus bitrate." }
//         MusicAudioFilters.requireSupported(filters)
//
//         val pipePath = FFmpegKitConfig.registerNewFFmpegPipe(context.applicationContext)
//             ?: throw IllegalStateException("FFmpegKit could not register an audio output pipe.")
//         var pipeDescriptor: FileDescriptor? = null
//         var taskId: Long? = null
//         var session: com.arthenica.ffmpegkit.FFmpegSession? = null
//         val completed = CompletableDeferred<com.arthenica.ffmpegkit.FFmpegSession>()
//         val monitorFinished = AtomicBoolean(false)
//         var finishMonitor: ((Boolean, String) -> Unit)? = null
//
//         try {
//             // Previous reader-only open retained: Os.open(pipePath, OsConstants.O_RDONLY or OsConstants.O_NONBLOCK, 0)
//             // Keep both FIFO ends open locally to avoid POLLHUP before FFmpeg connects.
//             pipeDescriptor = Os.open(
//                 pipePath,
//                 OsConstants.O_RDWR or OsConstants.O_NONBLOCK,
//                 0
//             )
//
//             val cleanHeaders = headers.entries.mapNotNull { (rawName, rawValue) ->
//                 val name = rawName.trim()
//                 val value = rawValue.trim()
//                 val validName = name.matches(Regex("^[A-Za-z0-9-]{1,80}$"))
//                 val validValue = value.length <= 4096 && '\r' !in value && '\n' !in value
//                 if (validName && validValue && value.isNotEmpty()) "$name: $value" else null
//             }
//             val arguments = mutableListOf(
//                 "-y", "-hide_banner", "-loglevel", "error",
//                 "-reconnect", "1",
//                 "-reconnect_streamed", "1",
//                 "-reconnect_delay_max", "5",
//                 "-rw_timeout", "15000000"
//             )
//             if (seekSeconds > 0L) {
//                 arguments += listOf("-ss", seekSeconds.coerceAtMost(86_400L).toString())
//             }
//             if (cleanHeaders.isNotEmpty()) {
//                 arguments += listOf("-headers", cleanHeaders.joinToString("\r\n", postfix = "\r\n"))
//             }
//             arguments += listOf(
//                 "-i", inputUrl,
//                 "-vn", "-map_metadata", "-1",
//                 "-c:a", "libopus",
//                 "-application", "audio",
//                 "-frame_duration", "20",
//                 "-b:a", bitrate,
//                 "-ar", "48000",
//                 "-ac", "2"
//             )
//             if (filters.isNotEmpty()) arguments += listOf("-af", filters.joinToString(","))
//             // Previous output argument order retained: -page_duration was set before -f.
//             // Ogg defaults to one-second pages; use 100 ms pages for lower first-audio latency.
//             arguments += listOf(
//                 "-f", "ogg",
//                 "-page_duration", "100000",
//                 "-flush_packets", "1",
//                 pipePath
//             )
//
//             val activeTaskId = FfmpegLiveConsoleMonitor.begin("Progressive audio / Opus pipe")
//             taskId = activeTaskId
//             finishMonitor = { success, message ->
//                 if (monitorFinished.compareAndSet(false, true)) {
//                     runCatching {
//                         FfmpegLiveConsoleMonitor.finish(activeTaskId, success, message)
//                     }
//                 }
//             }
//             onTaskStarted(activeTaskId)
//
//             session = FFmpegKit.executeWithArgumentsAsync(
//                 arguments.toTypedArray(),
//                 { finished ->
//                     finishMonitor?.invoke(
//                         ReturnCode.isSuccess(finished.returnCode),
//                         "FFmpeg exit code " + finished.returnCode
//                     )
//                     completed.complete(finished)
//                 },
//                 { log -> FfmpegLiveConsoleMonitor.log(activeTaskId, log.message) },
//                 { statistics ->
//                     FfmpegLiveConsoleMonitor.progress(
//                         activeTaskId,
//                         statistics.time.toLong(),
//                         statistics.size.toLong(),
//                         statistics.speed.toDouble()
//                     )
//                 }
//             )
//             onFfmpegSessionStarted()
//
//             val parser = OggOpusStreamParser(
//                 onFirstPage = onFirstOggPage,
//                 onFrame = onFrame
//             )
//             val descriptor = checkNotNull(pipeDescriptor)
//             val readBuffer = ByteArray(16 * 1024)
//
//             // Previous non-blocking read/poll loop retained for rollback:
//             // while (true) {
//             //     val bytesRead = try {
//             //         Os.read(descriptor, readBuffer, 0, readBuffer.size)
//             //     } catch (error: ErrnoException) {
//             //         when (error.errno) {
//             //             OsConstants.EINTR -> continue
//             //             OsConstants.EAGAIN -> {
//             //                 if (completed.isCompleted) break
//             //                 delay(5)
//             //                 continue
//             //             }
//             //             else -> throw IllegalStateException(
//             //                 "Could not read the FFmpeg audio output pipe.",
//             //                 error
//             //             )
//             //         }
//             //     }
//             //
//             //     if (bytesRead > 0) {
//             //         parser.consume(readBuffer, bytesRead)
//             //     } else if (completed.isCompleted) {
//             //         break
//             //     } else {
//             //         delay(5)
//             //     }
//             // }
//
//             val pollDescriptor = StructPollfd().apply {
//                 fd = descriptor
//                 events = (
//                     OsConstants.POLLIN or
//                         OsConstants.POLLERR or
//                         OsConstants.POLLHUP
//                     ).toShort()
//             }
//             while (true) {
//                 currentCoroutineContext().ensureActive()
//                 val pollResult = try {
//                     Os.poll(arrayOf(pollDescriptor), PIPE_POLL_TIMEOUT_MS)
//                 } catch (error: ErrnoException) {
//                     if (error.errno == OsConstants.EINTR) continue
//                     throw IllegalStateException("Could not poll the FFmpeg audio output pipe.", error)
//                 }
//
//                 if (pollResult == 0) {
//                     if (completed.isCompleted) break
//                     continue
//                 }
//
//                 val readyEvents = pollDescriptor.revents.toInt()
//                 pollDescriptor.revents = 0
//                 if ((readyEvents and OsConstants.POLLERR) != 0) {
//                     throw IllegalStateException("FFmpeg audio output pipe reported a polling error.")
//                 }
//                 if ((readyEvents and OsConstants.POLLHUP) != 0 &&
//                     (readyEvents and OsConstants.POLLIN) == 0
//                 ) {
//                     if (completed.isCompleted) break
//                     throw IllegalStateException("FFmpeg audio output pipe closed before the FFmpeg session completed.")
//                 }
//                 if ((readyEvents and OsConstants.POLLIN) != 0) {
//                     val bytesRead = try {
//                         Os.read(descriptor, readBuffer, 0, readBuffer.size)
//                     } catch (error: ErrnoException) {
//                         when (error.errno) {
//                             OsConstants.EINTR, OsConstants.EAGAIN -> 0
//                             else -> throw IllegalStateException(
//                                 "Could not read the FFmpeg audio output pipe.",
//                                 error
//                             )
//                         }
//                     }
//                     if (bytesRead > 0) parser.consume(readBuffer, bytesRead)
//                 }
//
//                 if (completed.isCompleted && (readyEvents and OsConstants.POLLIN) == 0) {
//                     break
//                 }
//             }
//
//             val finished = completed.await()
//             if (!ReturnCode.isSuccess(finished.returnCode)) {
//                 throw IllegalStateException(
//                     formatStreamFailure(finished, "FFmpeg failed while streaming audio through a pipe.")
//                 )
//             }
//             parser.finish()
//         } catch (cancelled: CancellationException) {
//             throw cancelled
//         } catch (error: Exception) {
//             taskId?.let {
//                 if (session != null) {
//                     FfmpegLiveConsoleMonitor.log(
//                         it,
//                         error.message ?: "FFmpeg audio pipe stream failed.",
//                         "ERROR"
//                     )
//                 }
//             }
//             finishMonitor?.invoke(
//                 false,
//                 error.message ?: "FFmpeg audio pipe stream failed."
//             )
//             throw error
//         } finally {
//             session
//                 ?.takeIf { !completed.isCompleted }
//                 ?.let { activeSession ->
//                     runCatching { FFmpegKit.cancel(activeSession.sessionId) }
//                     finishMonitor?.invoke(false, "FFmpeg audio pipe stream cancelled.")
//                 }
//             pipeDescriptor?.let { descriptor ->
//                 runCatching { Os.close(descriptor) }
//             }
//             runCatching { FFmpegKitConfig.closeFFmpegPipe(pipePath) }
//         }
//     }

    suspend fun convertToMp3(input: File, output: File, bitrate: String = "192k") {
        require(input.isFile) { "Input media file does not exist." }
        require(bitrate.matches(Regex("\\d{2,3}k"))) { "Unsupported MP3 bitrate." }
        output.parentFile?.mkdirs()
        execute(
            listOf(
                "-y",
                "-i", input.absolutePath,
                "-vn",
                "-codec:a", "libmp3lame",
                "-b:a", bitrate,
                output.absolutePath
            ),
            taskLabel = "Convert audio to MP3"
        )
        check(output.isFile && output.length() > 0L) {
            "FFmpeg did not create the output file."
        }
    }


    suspend fun convertToOpusOgg(
        input: File,
        output: File,
        bitrate: String = "128k",
        filters: List<String> = emptyList(),
        seekSeconds: Long = 0L
    ) {
        require(input.isFile) { "Input audio file does not exist." }
        require(bitrate.matches(Regex("\\d{2,3}k"))) { "Unsupported Opus bitrate." }
        MusicAudioFilters.requireSupported(filters)
        output.parentFile?.mkdirs()
        val arguments = mutableListOf("-y", "-hide_banner", "-loglevel", "error")
        if (seekSeconds > 0L) {
            arguments += listOf("-ss", seekSeconds.coerceAtMost(86_400L).toString())
        }
        arguments += listOf(
            "-i", input.absolutePath,
            "-vn", "-map_metadata", "-1",
            "-c:a", "libopus",
            "-application", "audio",
            "-frame_duration", "20",
            "-b:a", bitrate,
            "-ar", "48000",
            "-ac", "2"
        )
        if (filters.isNotEmpty()) {
            arguments += listOf("-af", filters.joinToString(","))
        }
        arguments += listOf("-f", "ogg", output.absolutePath)
        execute(arguments, taskLabel = "Convert audio to Opus")
        check(output.isFile && output.length() > 0L) {
            "FFmpeg did not create an Opus/Ogg output file."
        }
    }

    private companion object {
        const val PIPE_POLL_TIMEOUT_MS = 100
    }

    private fun formatStreamFailure(
        session: com.arthenica.ffmpegkit.FFmpegSession,
        reason: String
    ): String {
        val rawDiagnostics = listOfNotNull(
            session.failStackTrace?.takeIf { it.isNotBlank() },
            session.output?.takeIf { it.isNotBlank() }
        ).distinct().joinToString("\n")
        val safeDiagnostics = FfmpegLiveConsoleMonitor.sanitizeText(rawDiagnostics)
            .takeLast(1200)
            .ifBlank { "No FFmpeg diagnostic output was returned." }
        val protocolDetails = if (rawDiagnostics.contains("Protocol not found", ignoreCase = true)) {
            inspectNetworkProtocols()
        } else {
            ""
        }
        return buildString {
            append(reason)
            append(" (FFmpeg exit code ")
            append(session.returnCode)
            append("). ")
            append(safeDiagnostics)
            if (protocolDetails.isNotBlank()) {
                append(" ")
                append(protocolDetails)
            }
        }.take(1800)
    }

    private fun inspectNetworkProtocols(): String = runCatching {
        val check = FFmpegKit.executeWithArguments(arrayOf("-protocols"))
        val output = check.output.orEmpty()
        val httpAvailable = output.lineSequence().any { it.trim() == "http" }
        val httpsAvailable = output.lineSequence().any { it.trim() == "https" }
        val buildConfiguration = runCatching {
            FFmpegKit.executeWithArguments(arrayOf("-buildconf")).output.orEmpty()
        }.getOrDefault("")
        val tlsFlags = listOf("gnutls", "openssl", "mbedtls")
            .filter { library ->
                buildConfiguration.contains("--enable-$library", ignoreCase = true)
            }
        "Loaded FFmpegKit " + com.arthenica.ffmpegkit.FFmpegKitConfig.getVersion() +
            " (FFmpeg " + com.arthenica.ffmpegkit.FFmpegKitConfig.getFFmpegVersion() + "); " +
            "declared artifact=dev.ffmpegkit-maintained:ffmpeg-kit-full:8.1.9; TLS build flags=" +
            (tlsFlags.takeIf { it.isNotEmpty() }?.joinToString(",") ?: "none found") + "; " +
            "registered protocols: HTTP=" + httpAvailable + ", HTTPS=" + httpsAvailable + "."
    }.getOrElse { error ->
        "Could not inspect FFmpeg protocols: " +
            FfmpegLiveConsoleMonitor.sanitizeText(error.message ?: "unknown error").take(180)
    }
}
