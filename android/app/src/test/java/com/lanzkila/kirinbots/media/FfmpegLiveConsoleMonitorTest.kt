package com.lanzkila.kirinbots.media

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class FfmpegLiveConsoleMonitorTest {
    @Test
    fun tracksProgressAndCompletionForOneSession() {
        val taskId = FfmpegLiveConsoleMonitor.begin("Live audio stream")
        FfmpegLiveConsoleMonitor.progress(
            taskId = taskId,
            mediaTimeMillis = 92_000L,
            processedBytes = 1_572_864L,
            speed = 1.25
        )

        val running = FfmpegLiveConsoleMonitor.snapshot.value.tasks.last { it.id == taskId }
        assertEquals("RUNNING", running.status)
        assertEquals(92_000L, running.mediaTimeMillis)
        assertEquals(1_572_864L, running.processedBytes)
        assertEquals(1.25, running.speed, 0.001)

        FfmpegLiveConsoleMonitor.finish(taskId, true, "FFmpeg completed successfully.")
        val completed = FfmpegLiveConsoleMonitor.snapshot.value.tasks.last { it.id == taskId }
        assertEquals("COMPLETED", completed.status)
        assertFalse(completed.result.isNullOrBlank())
    }

    @Test
    fun recoveredProgressiveStreamIsNotLeftMarkedAsFailed() {
        val taskId = FfmpegLiveConsoleMonitor.begin("Progressive stream test")
        FfmpegLiveConsoleMonitor.finish(taskId, false, "FFmpeg exit code 1")
        FfmpegLiveConsoleMonitor.markRecovered(taskId, "Downloaded fallback played successfully.")

        val recovered = FfmpegLiveConsoleMonitor.snapshot.value.tasks.last { it.id == taskId }
        assertEquals("RECOVERED", recovered.status)
        assertEquals("Downloaded fallback played successfully.", recovered.result)
    }

    @Test
    fun urlRedactionIsIdempotentAndDoesNotCreateMarkdownLinks() {
        val original = "Opening https://media.example.test/videoplayback?signature=private-value&token=secret"
        val once = FfmpegLiveConsoleMonitor.sanitizeText(original)
        val twice = FfmpegLiveConsoleMonitor.sanitizeText(once)

        assertEquals(once, twice)
        assertTrue(once.contains("https://media.example.test/URL_REDACTED"))
        assertFalse(once.contains("[URL"))
        assertFalse(once.contains("private-value"))
        assertFalse(once.contains("token=secret"))
    }

    @Test
    fun redactsSignedUrlsBeforeConsoleAndClipboardExport() {
        val taskId = FfmpegLiveConsoleMonitor.begin("URL redaction test")
        FfmpegLiveConsoleMonitor.log(
            taskId,
            "Opening https://media.example.test/videoplayback?signature=private-value&token=secret"
        )

        val line = FfmpegLiveConsoleMonitor.snapshot.value.lines.last { it.taskId == taskId }
        assertTrue(line.message.contains("media.example.test"))
        assertTrue(line.message.contains("/URL_REDACTED"))
        assertFalse(line.message.contains("[URL"))
        assertFalse(line.message.contains("private-value"))
        assertFalse(line.message.contains("token=secret"))
    }
}
