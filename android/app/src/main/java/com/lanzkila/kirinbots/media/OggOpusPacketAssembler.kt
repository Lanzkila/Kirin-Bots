package com.lanzkila.kirinbots.media

import java.io.ByteArrayOutputStream

/**
 * Reassembles Ogg packets and exposes only Opus audio packets.
 *
 * Discord's voice sender expects raw Opus packets, not Ogg page/container bytes.
 * Ogg packets may span page boundaries, so the packet buffer is intentionally
 * retained between calls to [consumePage].
 */
internal class OggOpusPacketAssembler {
    private val packet = ByteArrayOutputStream()
    private var streamSerial: Long? = null
    private var expectedSequence: Long? = null
    private var sawOpusHead = false
    private var sawOpusTags = false
    private var audioPacketCount = 0L
    private var sawEndOfStream = false

    fun consumePage(header: ByteArray, lacing: ByteArray, body: ByteArray): List<ByteArray> {
        require(header.size == OGG_PAGE_HEADER_SIZE) { "Invalid Ogg page header size." }
        require(
            header[0] == 'O'.code.toByte() &&
                header[1] == 'g'.code.toByte() &&
                header[2] == 'g'.code.toByte() &&
                header[3] == 'S'.code.toByte()
        ) { "FFmpeg produced an invalid Ogg page capture pattern." }
        require(header[4].toInt() == 0) { "Unsupported Ogg bitstream version." }
        check(!sawEndOfStream) { "Ogg data appeared after the end-of-stream page." }

        val pageFlags = header[5].toInt() and 0xff
        val continued = (pageFlags and OGG_CONTINUED_PACKET) != 0
        require(continued == (packet.size() > 0)) {
            "Ogg packet continuation flag does not match the pending packet."
        }

        val serial = readUInt32LittleEndian(header, 14)
        val sequence = readUInt32LittleEndian(header, 18)
        if (streamSerial == null) {
            streamSerial = serial
            require(sequence == 0L) { "Ogg stream does not start at page sequence zero." }
            require((pageFlags and OGG_BEGINNING_OF_STREAM) != 0) {
                "Ogg stream is missing its beginning-of-stream flag."
            }
        } else {
            require(serial == streamSerial) { "Ogg logical stream serial changed unexpectedly." }
        }
        expectedSequence?.let {
            require(sequence == it) { "Ogg page sequence is discontinuous." }
        }
        expectedSequence = (sequence + 1L) and UINT32_MASK

        require((header[26].toInt() and 0xff) == lacing.size) {
            "Ogg page segment count does not match its lacing table."
        }
        val expectedBodyLength = lacing.sumOf { it.toInt() and 0xff }
        require(expectedBodyLength == body.size) { "Ogg page segment table does not match its payload." }

        val audioPackets = ArrayList<ByteArray>()
        var bodyOffset = 0
        for (lace in lacing) {
            val length = lace.toInt() and 0xff
            if (length > 0) packet.write(body, bodyOffset, length)
            bodyOffset += length

            if (length < 255) {
                val completed = packet.toByteArray()
                packet.reset()
                when {
                    !sawOpusHead -> {
                        require(completed.startsWith(OPUS_HEAD)) {
                            "Ogg stream is missing a valid OpusHead packet."
                        }
                        sawOpusHead = true
                    }
                    !sawOpusTags -> {
                        require(completed.startsWith(OPUS_TAGS)) {
                            "Ogg stream is missing a valid OpusTags packet."
                        }
                        sawOpusTags = true
                    }
                    completed.isNotEmpty() -> {
                        audioPackets += completed
                        audioPacketCount++
                    }
                }
            }
        }

        if ((pageFlags and OGG_END_OF_STREAM) != 0) sawEndOfStream = true
        return audioPackets
    }

    fun finish() {
        check(packet.size() == 0) { "Ogg stream ended with an incomplete Opus packet." }
        check(sawOpusHead && sawOpusTags) { "Ogg stream ended before its Opus headers were complete." }
        check(audioPacketCount > 0L) { "Ogg stream contains no Opus audio packets." }
        check(sawEndOfStream) { "Ogg stream ended without an end-of-stream page." }
    }

    private fun readUInt32LittleEndian(bytes: ByteArray, offset: Int): Long =
        (bytes[offset].toLong() and 0xffL) or
            ((bytes[offset + 1].toLong() and 0xffL) shl 8) or
            ((bytes[offset + 2].toLong() and 0xffL) shl 16) or
            ((bytes[offset + 3].toLong() and 0xffL) shl 24)

    private fun ByteArray.startsWith(prefix: ByteArray): Boolean =
        size >= prefix.size && prefix.indices.all { this[it] == prefix[it] }

    private companion object {
        const val OGG_PAGE_HEADER_SIZE = 27
        const val OGG_CONTINUED_PACKET = 0x01
        const val OGG_BEGINNING_OF_STREAM = 0x02
        const val OGG_END_OF_STREAM = 0x04
        const val UINT32_MASK = 0xffff_ffffL
        val OPUS_HEAD = "OpusHead".toByteArray(Charsets.US_ASCII)
        val OPUS_TAGS = "OpusTags".toByteArray(Charsets.US_ASCII)
    }
}
