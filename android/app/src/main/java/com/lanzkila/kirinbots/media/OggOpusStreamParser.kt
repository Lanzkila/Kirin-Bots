package com.lanzkila.kirinbots.media

import java.io.ByteArrayOutputStream

/**
 * Incrementally decodes complete Ogg pages from a byte stream and emits only
 * raw Opus packets. Pending memory is bounded to less than one maximum Ogg page.
 */
internal class OggOpusStreamParser(
    private val onFirstPage: () -> Unit,
    private val onFrame: suspend (ByteArray) -> Unit
) {
    private val assembler = OggOpusPacketAssembler()
    private val pending = ByteArrayOutputStream(MAX_OGG_PAGE_SIZE)
    private var firstPageReported = false
    private var frameCount = 0L

    suspend fun consume(bytes: ByteArray, length: Int) {
        require(length in 0..bytes.size) { "Invalid Ogg stream input length." }
        if (length == 0) return
        pending.write(bytes, 0, length)
        parseAvailablePages()
    }

    suspend fun finish(): Long {
        parseAvailablePages()
        check(pending.size() == 0) { "Ogg stream ended in an incomplete page." }
        assembler.finish()
        check(frameCount > 0L) { "FFmpeg did not produce any Opus audio frames." }
        return frameCount
    }

    private suspend fun parseAvailablePages() {
        val data = pending.toByteArray()
        var offset = 0

        while (data.size - offset >= OGG_PAGE_HEADER_SIZE) {
            val remaining = data.size - offset
            check(
                data[offset] == 'O'.code.toByte() &&
                    data[offset + 1] == 'g'.code.toByte() &&
                    data[offset + 2] == 'g'.code.toByte() &&
                    data[offset + 3] == 'S'.code.toByte()
            ) { "FFmpeg produced an invalid Ogg page." }

            val segmentCount = data[offset + 26].toInt() and 0xff
            val headerLength = OGG_PAGE_HEADER_SIZE + segmentCount
            if (remaining < headerLength) break

            val lacingStart = offset + OGG_PAGE_HEADER_SIZE
            val lacingEnd = offset + headerLength
            val bodyLength = (lacingStart until lacingEnd)
                .sumOf { data[it].toInt() and 0xff }
            val pageLength = headerLength + bodyLength
            if (remaining < pageLength) break

            val header = data.copyOfRange(offset, offset + OGG_PAGE_HEADER_SIZE)
            val lacing = data.copyOfRange(lacingStart, lacingEnd)
            val body = data.copyOfRange(lacingEnd, offset + pageLength)

            if (!firstPageReported) {
                firstPageReported = true
                onFirstPage()
            }

            val packets = assembler.consumePage(header, lacing, body)
            for (packet in packets) {
                onFrame(packet)
                frameCount += 1L
            }
            offset += pageLength
        }

        if (offset > 0) {
            pending.reset()
            pending.write(data, offset, data.size - offset)
        }
        check(pending.size() <= MAX_OGG_PAGE_SIZE) {
            "Ogg input exceeded the maximum page buffer size."
        }
    }

    private companion object {
        const val OGG_PAGE_HEADER_SIZE = 27
        const val MAX_OGG_PAGE_SIZE = OGG_PAGE_HEADER_SIZE + 255 + (255 * 255)
    }
}
