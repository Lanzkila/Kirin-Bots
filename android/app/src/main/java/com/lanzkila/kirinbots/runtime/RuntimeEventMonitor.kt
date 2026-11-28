package com.lanzkila.kirinbots.runtime

import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import java.util.LinkedHashMap

enum class RuntimeLogSeverity(val label: String) {
    INFO("INFO"),
    WARNING("WARNING"),
    ERROR("ERROR"),
    FATAL("FATAL")
}

data class RuntimeLogEntry(
    val id: Long,
    val timestampMillis: Long,
    val severity: RuntimeLogSeverity,
    val source: String,
    val message: String,
    val diagnosticDetails: String? = null
)

/**
 * Single in-process event stream shared by the Home preview and the full Console.
 * Only sanitized, bounded entries are exposed to the UI.
 */
object RuntimeEventMonitor {
    private data class DuplicateState(val firstSeenAt: Long, val suppressedCount: Int)

    private val mutableEntries = MutableStateFlow<List<RuntimeLogEntry>>(emptyList())
    val entries: StateFlow<List<RuntimeLogEntry>> = mutableEntries.asStateFlow()

    private val duplicates = LinkedHashMap<String, DuplicateState>()
    private var nextId = 1L
    private var rateWindowStartedAt = 0L
    private var rateWindowCount = 0
    private var rateSuppressedCount = 0

    fun info(source: String, message: String) =
        publish(RuntimeLogSeverity.INFO, source, message, null)

    fun warning(source: String, message: String, error: Throwable? = null) =
        publish(RuntimeLogSeverity.WARNING, source, message, error)

    fun error(source: String, message: String, error: Throwable? = null) =
        publish(RuntimeLogSeverity.ERROR, source, message, error)

    fun fatal(source: String, message: String, error: Throwable? = null) =
        publish(RuntimeLogSeverity.FATAL, source, message, error)

    fun sanitize(value: String): String {
        var safe = value
        safe = safe.replace(
            Regex("""(?i)(authorization\s*[:=]\s*bearer\s+)[^\s,;]+"""),
            "$1[REDACTED]"
        )
        safe = safe.replace(
            Regex("""(?i)((?:token|bot[_ -]?token|access[_ -]?token|refresh[_ -]?token|client[_ -]?(?:id|secret)|api[_ -]?key|password|secret)\s*[:=]\s*)[^\s,;]+"""),
            "$1[REDACTED]"
        )
        safe = safe.replace(
            Regex("""\b\d{5,}:[A-Za-z0-9_-]{20,}\b"""),
            "[REDACTED_TOKEN]"
        )
        safe = safe.replace(
            Regex("""\b[A-Za-z0-9_-]{24,}\.[A-Za-z0-9_-]{6,}\.[A-Za-z0-9_-]{25,}\b"""),
            "[REDACTED_TOKEN]"
        )
        safe = safe.replace(
            Regex("""(?i)\bBearer\s+[A-Za-z0-9._~+/=-]+\b"""),
            "Bearer [REDACTED]"
        )
        safe = safe.replace(
            Regex("""(?i)(https?://)[^/\s:@]+:[^/\s@]+@"""),
            "$1[REDACTED]@"
        )
        return safe
    }

    @Synchronized
    private fun publish(
        severity: RuntimeLogSeverity,
        source: String,
        message: String,
        error: Throwable?
    ) {
        val now = System.currentTimeMillis()
        val safeSource = sanitize(source).replace(Regex("""[\r\n\t]+"""), " ").take(48)
        val safeMessage = sanitize(message).replace(Regex("""[\r\n\t]+"""), " ").take(320)
        if (safeMessage.isBlank()) return

        if (now - rateWindowStartedAt >= RATE_WINDOW_MS) {
            if (rateSuppressedCount > 0) {
                appendRaw(
                    RuntimeLogSeverity.WARNING,
                    "Runtime monitor",
                    "Rate limited " + rateSuppressedCount + " excessive events in the previous second.",
                    null,
                    now
                )
            }
            rateWindowStartedAt = now
            rateWindowCount = 0
            rateSuppressedCount = 0
        }
        if (rateWindowCount >= MAX_EVENTS_PER_SECOND) {
            rateSuppressedCount += 1
            return
        }
        rateWindowCount += 1

        val signature = severity.name + "|" + safeSource + "|" + safeMessage
        val previous = duplicates[signature]
        if (previous != null && now - previous.firstSeenAt < DEDUP_WINDOW_MS) {
            duplicates[signature] = previous.copy(suppressedCount = previous.suppressedCount + 1)
            return
        }

        val repeated = previous?.suppressedCount ?: 0
        duplicates[signature] = DuplicateState(now, 0)
        val staleKeys = duplicates.filterValues {
            now - it.firstSeenAt > DEDUP_RETENTION_MS
        }.keys.toList()
        staleKeys.forEach(duplicates::remove)

        val displayedMessage = if (repeated > 0) {
            safeMessage + " (repeated " + repeated + " additional times)"
        } else {
            safeMessage
        }
        val details = error?.let { diagnosticDetails(it) }
        appendRaw(severity, safeSource, displayedMessage, details, now)
    }

    private fun diagnosticDetails(error: Throwable): String {
        val output = StringBuilder()
        var current: Throwable? = error
        var depth = 0
        while (current != null && depth < 4) {
            if (depth > 0) output.append("Caused by: ")
            output.append(current.javaClass.name).append('\n')
            current.stackTrace.take(10).forEach { frame ->
                output.append("  at ").append(frame.toString()).append('\n')
            }
            val cause = current.cause
            current = if (cause === current) null else cause
            depth += 1
        }
        return sanitize(output.toString()).take(MAX_DIAGNOSTIC_CHARS)
    }

    private fun appendRaw(
        severity: RuntimeLogSeverity,
        source: String,
        message: String,
        details: String?,
        timestamp: Long
    ) {
        val entry = RuntimeLogEntry(
            id = nextId++,
            timestampMillis = timestamp,
            severity = severity,
            source = source,
            message = message,
            diagnosticDetails = details
        )
        mutableEntries.value = (mutableEntries.value + entry).takeLast(MAX_ENTRIES)
    }

    private const val MAX_ENTRIES = 500
    private const val MAX_EVENTS_PER_SECOND = 12
    private const val RATE_WINDOW_MS = 1_000L
    private const val DEDUP_WINDOW_MS = 30_000L
    private const val DEDUP_RETENTION_MS = 5 * 60_000L
    private const val MAX_DIAGNOSTIC_CHARS = 6_000
}
