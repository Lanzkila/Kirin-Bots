package com.lanzkila.kirinbots.media

import java.io.ByteArrayOutputStream
import org.junit.Assert.assertEquals
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class OggOpusStreamParserTest {
    @Test
    fun parsesPagesFromArbitrarilyChunkedInput() = kotlinx.coroutines.runBlocking {
        val audioFrame = byteArrayOf(0xF8.toByte(), 0xFF.toByte(), 0xFE.toByte())
        val page = buildPage(
            sequence = 0,
            flags = OGG_BEGINNING_OF_STREAM or OGG_END_OF_STREAM,
            packets = listOf(
                "OpusHead".toByteArray() + byteArrayOf(1, 2, 0, 0),
                "OpusTags".toByteArray(),
                audioFrame
            )
        )
        val emitted = mutableListOf<ByteArray>()
        var firstPageCount = 0
        val parser = OggOpusStreamParser(
            onFirstPage = { firstPageCount += 1 },
            onFrame = { emitted += it }
        )

        var offset = 0
        val chunkSizes = intArrayOf(1, 4, 13, 7, 29, 3, 61)
        var chunkIndex = 0
        while (offset < page.size) {
            val length = minOf(chunkSizes[chunkIndex % chunkSizes.size], page.size - offset)
            parser.consume(page.copyOfRange(offset, offset + length), length)
            offset += length
            chunkIndex += 1
        }

        assertEquals(1L, parser.finish())
        assertEquals(1, firstPageCount)
        assertEquals(1, emitted.size)
        assertArrayEquals(audioFrame, emitted.single())
    }

    @Test
    fun reassemblesAnOpusPacketAcrossOggPageBoundaries() = kotlinx.coroutines.runBlocking {
        val audioFrame = ByteArray(300) { index -> (index % 251).toByte() }
        val firstPage = buildPage(
            sequence = 0,
            flags = OGG_BEGINNING_OF_STREAM,
            packets = listOf(
                "OpusHead".toByteArray() + byteArrayOf(1, 2, 0, 0),
                "OpusTags".toByteArray()
            ),
            unfinishedPacket = audioFrame.copyOfRange(0, 255)
        )
        val secondPage = buildPage(
            sequence = 1,
            flags = OGG_CONTINUED_PACKET or OGG_END_OF_STREAM,
            continuedLacing = byteArrayOf(45),
            continuedBody = audioFrame.copyOfRange(255, 300)
        )
        val stream = firstPage + secondPage
        val emitted = mutableListOf<ByteArray>()
        var firstPageCount = 0
        val parser = OggOpusStreamParser(
            onFirstPage = { firstPageCount += 1 },
            onFrame = { emitted += it }
        )

        var offset = 0
        while (offset < stream.size) {
            val length = minOf(37, stream.size - offset)
            parser.consume(stream.copyOfRange(offset, offset + length), length)
            offset += length
        }

        assertEquals(1L, parser.finish())
        assertEquals(1, firstPageCount)
        assertEquals(1, emitted.size)
        assertArrayEquals(audioFrame, emitted.single())
    }

    @Test
    fun rejectsAnIncompleteOggPageAtEndOfStream() = kotlinx.coroutines.runBlocking {
        val page = buildPage(
            sequence = 0,
            flags = OGG_BEGINNING_OF_STREAM or OGG_END_OF_STREAM,
            packets = listOf("OpusHead".toByteArray(), "OpusTags".toByteArray(), byteArrayOf(1))
        )
        val parser = OggOpusStreamParser(onFirstPage = {}, onFrame = {})
        val partialLength = 13
        parser.consume(page.copyOfRange(0, partialLength), partialLength)

        var rejected = false
        try {
            parser.finish()
        } catch (_: IllegalStateException) {
            rejected = true
        }
        assertTrue(rejected)
    }

    @Test
    fun rejectsInvalidPageCapturePattern() = kotlinx.coroutines.runBlocking {
        val parser = OggOpusStreamParser(onFirstPage = {}, onFrame = {})
        val invalidHeader = ByteArray(27)
        var rejected = false
        try {
            parser.consume(invalidHeader, invalidHeader.size)
        } catch (_: IllegalStateException) {
            rejected = true
        }
        assertTrue(rejected)
    }

    private fun buildPage(
        sequence: Int,
        flags: Int,
        packets: List<ByteArray> = emptyList(),
        unfinishedPacket: ByteArray? = null,
        continuedLacing: ByteArray = byteArrayOf(),
        continuedBody: ByteArray = byteArrayOf()
    ): ByteArray {
        val lacing = ArrayList<Byte>()
        val body = ByteArrayOutputStream()

        for (packet in packets) {
            var offset = 0
            while (packet.size - offset >= 255) {
                lacing += 255.toByte()
                body.write(packet, offset, 255)
                offset += 255
            }
            val remaining = packet.size - offset
            lacing += remaining.toByte()
            if (remaining > 0) body.write(packet, offset, remaining)
        }

        unfinishedPacket?.let { packet ->
            require(packet.isNotEmpty() && packet.size % 255 == 0)
            var offset = 0
            while (offset < packet.size) {
                lacing += 255.toByte()
                body.write(packet, offset, 255)
                offset += 255
            }
        }

        lacing.addAll(continuedLacing.toList())
        body.write(continuedBody)

        val header = ByteArray(27)
        header[0] = 'O'.code.toByte()
        header[1] = 'g'.code.toByte()
        header[2] = 'g'.code.toByte()
        header[3] = 'S'.code.toByte()
        header[4] = 0
        header[5] = flags.toByte()
        writeUInt32LittleEndian(header, 14, 17)
        writeUInt32LittleEndian(header, 18, sequence)
        header[26] = lacing.size.toByte()
        return header + lacing.toByteArray() + body.toByteArray()
    }

    private fun writeUInt32LittleEndian(target: ByteArray, offset: Int, value: Int) {
        target[offset] = value.toByte()
        target[offset + 1] = (value ushr 8).toByte()
        target[offset + 2] = (value ushr 16).toByte()
        target[offset + 3] = (value ushr 24).toByte()
    }

    private companion object {
        const val OGG_BEGINNING_OF_STREAM = 0x02
        const val OGG_CONTINUED_PACKET = 0x01
        const val OGG_END_OF_STREAM = 0x04
    }
}
