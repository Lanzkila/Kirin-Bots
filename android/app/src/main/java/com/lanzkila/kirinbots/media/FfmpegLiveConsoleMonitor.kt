package com.lanzkila.kirinbots.media

import com.lanzkila.kirinbots.runtime.RuntimeEventMonitor
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import java.util.concurrent.atomic.AtomicLong

data class FfmpegLiveTask(
    val id: Long,
    val title: String,
    val startedAtMillis: Long,
    val updatedAtMillis: Long,
    val status: String = "RUNNING",
    val mediaTimeMillis: Long = 0L,
    val processedBytes: Long = 0L,
    val speed: Double = 0.0,
    val result: String? = null
)

data class FfmpegLiveLogLine(
    val id: Long,
    val taskId: Long,
    val taskTitle: String,
    val timestampMillis: Long,
    val level: String,
    val message: String
)

data class FfmpegLiveConsoleSnapshot(
    val tasks: List<FfmpegLiveTask> = emptyList(),
    val lines: List<FfmpegLiveLogLine> = emptyList()
)

/**
 * Session-scoped FFmpeg output and statistics for the Console popup.
 * URLs and credential-like values are redacted before they can be displayed or copied.
 */
object FfmpegLiveConsoleMonitor {
    private val taskIds = AtomicLong(1L)
    private val lineIds = AtomicLong(1L)
    private val mutableSnapshot = MutableStateFlow(FfmpegLiveConsoleSnapshot())
    val snapshot: StateFlow<FfmpegLiveConsoleSnapshot> = mutableSnapshot.asStateFlow()

    @Synchronized
    fun begin(title: String): Long {
        val now = System.currentTimeMillis()
        val id = taskIds.getAndIncrement()
        val safeTitle = sanitizeText(title).take(100).ifBlank { "FFmpeg task" }
        val task = FfmpegLiveTask(
            id = id,
            title = safeTitle,
            startedAtMillis = now,
            updatedAtMillis = now
        )
        val current = mutableSnapshot.value
        mutableSnapshot.value = current.copy(tasks = (current.tasks + task).takeLast(MAX_TASKS))
        append(id, "INFO", safeTitle + " started.", now)
        return id
    }

    @Synchronized
    fun log(taskId: Long, rawMessage: String, level: String? = null) {
        val chunks = rawMessage.lineSequence()
            .map { it.trim().trim('\u0000', '\r', '\n') }
            .filter { it.isNotBlank() }
            .toList()
        if (chunks.isEmpty()) return

        val current = mutableSnapshot.value
        if (current.tasks.none { it.id == taskId }) return
        val now = System.currentTimeMillis()
        var nextLines = current.lines
        chunks.forEach { chunk ->
            val safe = sanitizeText(chunk).take(MAX_LINE_CHARS)
            if (safe.isNotBlank()) {
                val resolvedLevel = level ?: when {
                    safe.contains("error", ignoreCase = true) -> "ERROR"
                    safe.contains("warning", ignoreCase = true) -> "WARNING"
                    else -> "INFO"
                }
                val taskTitle = current.tasks.firstOrNull { it.id == taskId }?.title.orEmpty()
                nextLines = (nextLines + FfmpegLiveLogLine(
                    id = lineIds.getAndIncrement(),
                    taskId = taskId,
                    taskTitle = taskTitle,
                    timestampMillis = now,
                    level = resolvedLevel,
                    message = safe
                )).takeLast(MAX_LINES)
            }
        }
        mutableSnapshot.value = current.copy(
            lines = nextLines,
            tasks = current.tasks.map {
                if (it.id == taskId) it.copy(updatedAtMillis = now) else it
            }
        )
    }

    @Synchronized
    fun progress(taskId: Long, mediaTimeMillis: Long, processedBytes: Long, speed: Double) {
        val now = System.currentTimeMillis()
        val current = mutableSnapshot.value
        if (current.tasks.none { it.id == taskId && it.status == "RUNNING" }) return
        mutableSnapshot.value = current.copy(
            tasks = current.tasks.map { task ->
                if (task.id == taskId) task.copy(
                    updatedAtMillis = now,
                    mediaTimeMillis = mediaTimeMillis.coerceAtLeast(0L),
                    processedBytes = processedBytes.coerceAtLeast(0L),
                    speed = speed.takeIf { it.isFinite() && it > 0.0 } ?: 0.0
                ) else task
            }
        )
    }

    @Synchronized
    fun finish(taskId: Long, success: Boolean, message: String) {
        val now = System.currentTimeMillis()
        val current = mutableSnapshot.value
        val task = current.tasks.firstOrNull { it.id == taskId } ?: return
        if (task.status != "RUNNING") return
        val status = when {
            success -> "COMPLETED"
            message.contains("cancel", ignoreCase = true) -> "CANCELLED"
            else -> "FAILED"
        }
        val safeMessage = sanitizeText(message).take(MAX_LINE_CHARS)
        mutableSnapshot.value = current.copy(
            tasks = current.tasks.map {
                if (it.id == taskId) it.copy(
                    updatedAtMillis = now,
                    status = status,
                    result = safeMessage
                ) else it
            }
        )
        append(taskId, if (success) "INFO" else "ERROR", safeMessage.ifBlank { status }, now)
    }

    fun sanitizeText(value: String): String {
        var safe = RuntimeEventMonitor.sanitize(value)
        safe = URL_PATTERN.replace(safe) { match ->
            val raw = match.value.trimEnd(',', '.', ')', ']', '}', ';')
            val schemeEnd = raw.indexOf("://")
            val scheme = if (schemeEnd > 0) raw.substring(0, schemeEnd) else "https"
            val authorityStart = if (schemeEnd > 0) schemeEnd + 3 else 0
            val host = raw.substring(authorityStart)
                .takeWhile { it != '/' && it != '?' && it != '#' }
                .ifBlank { "remote-host" }
            val suffix = if (match.value.length > raw.length) {
                match.value.substring(raw.length)
            } else {
                ""
            }
            // A stable marker makes repeated log/export passes idempotent.
            "$scheme://$host$URL_REDACTION_PATH$suffix"
        }
        return safe.replace(Regex("""(?im)^(Cookie|Authorization|Proxy-Authorization):\s*.*$""")) {
            it.groupValues[1] + ": [redacted]"
        }
    }

    @Synchronized
    fun markRecovered(taskId: Long, message: String) {
        val now = System.currentTimeMillis()
        val current = mutableSnapshot.value
        val task = current.tasks.firstOrNull { it.id == taskId } ?: return
        if (task.status != "FAILED") return
        val safeMessage = sanitizeText(message).take(MAX_LINE_CHARS)
        mutableSnapshot.value = current.copy(
            tasks = current.tasks.map {
                if (it.id == taskId) it.copy(
                    updatedAtMillis = now,
                    status = "RECOVERED",
                    result = safeMessage
                ) else it
            }
        )
        append(taskId, "WARNING", safeMessage, now)
    }

    @Synchronized
    private fun append(taskId: Long, level: String, message: String, timestamp: Long) {
        val current = mutableSnapshot.value
        val safe = sanitizeText(message).take(MAX_LINE_CHARS)
        if (safe.isBlank()) return
        val taskTitle = current.tasks.firstOrNull { it.id == taskId }?.title.orEmpty()
        mutableSnapshot.value = current.copy(
            lines = (current.lines + FfmpegLiveLogLine(
                id = lineIds.getAndIncrement(),
                taskId = taskId,
                taskTitle = taskTitle,
                timestampMillis = timestamp,
                level = level,
                message = safe
            )).takeLast(MAX_LINES)
        )
    }

    private const val URL_REDACTION_PATH = "/URL_REDACTED"
    private val URL_PATTERN = Regex("""https?://[^\s"'<>]+""", RegexOption.IGNORE_CASE)
    private const val MAX_TASKS = 12
    private const val MAX_LINES = 400
    private const val MAX_LINE_CHARS = 600
}
