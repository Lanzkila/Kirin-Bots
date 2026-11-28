package com.lanzkila.kirinbots.media

import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Test

class OggOpusPacketAssemblerTest {
    @Test
    fun emitsRawAudioPacketsAndSkipsOpusContainerHeaders() {
        val head = "OpusHead".toByteArray(Charsets.US_ASCII) + byteArrayOf(1)
        val tags = "OpusTags".toByteArray(Charsets.US_ASCII)
        val audio = byteArrayOf(0xF8.toByte(), 0xFF.toByte(), 0xFE.toByte())
        val page = page(sequence = 0, flags = BOS or EOS, packets = listOf(head, tags, audio))

        val assembler = OggOpusPacketAssembler()
        val frames = assembler.consumePage(page.header, page.lacing, page.body)
        assembler.finish()

        assertEquals(1, frames.size)
        assertArrayEquals(audio, frames.single())
    }

    @Test
    fun reassemblesAnOpusPacketAcrossOggPages() {
        val head = "OpusHead".toByteArray(Charsets.US_ASCII) + byteArrayOf(1)
        val tags = "OpusTags".toByteArray(Charsets.US_ASCII)
        val audio = ByteArray(300) { (it and 0xff).toByte() }
        val firstPage = page(
            sequence = 0,
            flags = BOS,
            packets = listOf(head, tags),
            unfinishedPacketPart = audio.copyOfRange(0, 255)
        )
        val secondPage = page(
            sequence = 1,
            flags = CONTINUED or EOS,
            lacing = byteArrayOf(45),
            body = audio.copyOfRange(255, audio.size)
        )

        val assembler = OggOpusPacketAssembler()
        assertEquals(0, assembler.consumePage(firstPage.header, firstPage.lacing, firstPage.body).size)
        val frames = assembler.consumePage(secondPage.header, secondPage.lacing, secondPage.body)
        assembler.finish()

        assertEquals(1, frames.size)
        assertArrayEquals(audio, frames.single())
    }

    @Test(expected = IllegalArgumentException::class)
    fun rejectsDiscontinuousOggPageSequence() {
        val head = "OpusHead".toByteArray(Charsets.US_ASCII) + byteArrayOf(1)
        val tags = "OpusTags".toByteArray(Charsets.US_ASCII)
        val audio = byteArrayOf(0xF8.toByte())
        val first = page(sequence = 0, flags = BOS, packets = listOf(head, tags, audio))
        val skipped = page(sequence = 2, flags = EOS, packets = emptyList())

        val assembler = OggOpusPacketAssembler()
        assembler.consumePage(first.header, first.lacing, first.body)
        assembler.consumePage(skipped.header, skipped.lacing, skipped.body)
    }

    private data class OggPage(val header: ByteArray, val lacing: ByteArray, val body: ByteArray)

    private fun page(
        sequence: Int,
        flags: Int,
        packets: List<ByteArray> = emptyList(),
        unfinishedPacketPart: ByteArray? = null,
        lacing: ByteArray? = null,
        body: ByteArray? = null
    ): OggPage {
        val segments = mutableListOf<Byte>()
        val payload = ArrayList<Byte>()
        if (lacing != null && body != null) {
            segments += lacing.toList()
            payload += body.toList()
        } else {
            for (packet in packets) {
                var offset = 0
                while (packet.size - offset >= 255) {
                    segments += 255.toByte()
                    for (index in offset until offset + 255) payload += packet[index]
                    offset += 255
                }
                val remainder = packet.size - offset
                segments += remainder.toByte()
                for (index in offset until packet.size) payload += packet[index]
            }
            unfinishedPacketPart?.let { part ->
                require(part.size == 255)
                segments += 255.toByte()
                payload += part.toList()
            }
        }

        val laceBytes = segments.toByteArray()
        val bodyBytes = payload.toByteArray()
        val header = ByteArray(27).apply {
            this[0] = 'O'.code.toByte()
            this[1] = 'g'.code.toByte()
            this[2] = 'g'.code.toByte()
            this[3] = 'S'.code.toByte()
            this[4] = 0
            this[5] = flags.toByte()
            putUInt32LittleEndian(14, 42)
            putUInt32LittleEndian(18, sequence)
            this[26] = laceBytes.size.toByte()
        }
        return OggPage(header, laceBytes, bodyBytes)
    }

    private fun ByteArray.putUInt32LittleEndian(offset: Int, value: Int) {
        this[offset] = value.toByte()
        this[offset + 1] = (value ushr 8).toByte()
        this[offset + 2] = (value ushr 16).toByte()
        this[offset + 3] = (value ushr 24).toByte()
    }

    private companion object {
        const val BOS = 0x02
        const val EOS = 0x04
        const val CONTINUED = 0x01
    }
}
