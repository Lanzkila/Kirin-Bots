package com.lanzkila.kirinbots.runtime

import okhttp3.Headers
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class RadioIcyMetadataTest {
    @Test
    fun parsesSplitMetadataBlocksAndTrackArtist() {
        val results = mutableListOf<RadioTrackMetadata?>()
        val parser = RadioIcyParser.parser(4) { results += it }
        val block = "StreamTitle='Artist - Song';".toByteArray()
        val metadataUnits = (block.size + 15) / 16
        val padded = byteArrayOf(metadataUnits.toByte()) + block +
            ByteArray(metadataUnits * 16 - block.size)
        val audioPrefix = byteArrayOf(1, 2, 3, 4)
        val payload = audioPrefix + padded

        parser.push(payload.copyOfRange(0, 6))
        parser.push(payload.copyOfRange(6, payload.size))

        assertEquals(1, results.size)
        assertEquals("Artist - Song", results.single()?.streamTitle)
        assertEquals("Artist", results.single()?.artist)
        assertEquals("Song", results.single()?.title)
    }

    @Test
    fun parsesSeveralBlocksAndEmptyMetadataWithoutLosingAlignment() {
        val results = mutableListOf<RadioTrackMetadata?>()
        val parser = RadioIcyParser.parser(2) { results += it }
        fun metadataBlock(text: String): ByteArray {
            val data = text.toByteArray()
            val units = (data.size + 15) / 16
            return byteArrayOf(units.toByte()) + data + ByteArray(units * 16 - data.size)
        }
        val first = metadataBlock("StreamTitle='A - One';")
        val empty = byteArrayOf(0)
        val second = metadataBlock("StreamTitle='B - Two';")
        parser.push(byteArrayOf(9, 9) + first + byteArrayOf(8, 8) + empty + byteArrayOf(7, 7) + second)

        assertEquals(2, results.size)
        assertEquals("A", results[0]?.artist)
        assertEquals("One", results[0]?.title)
        assertEquals("B", results[1]?.artist)
        assertEquals("Two", results[1]?.title)
    }

    @Test
    fun parsesQuotedAndEscapedTitlesAndRejectsMalformedBlocks() {
        val parsed = RadioIcyParser.parseMetadataBlock(
            """StreamTitle="Artist - A \"Quoted\" Song";""".toByteArray()
        )
        assertEquals("Artist", parsed?.artist)
        assertEquals("A \"Quoted\" Song", parsed?.title)
        assertNull(RadioIcyParser.parseMetadataBlock("Url='https://example.com';".toByteArray()))
        assertNull(RadioIcyParser.parseMetadataBlock("StreamTitle='';".toByteArray()))
    }

    @Test
    fun validatesIcyIntervalAndMetadataBlockBounds() {
        assertTrue(runCatching { RadioIcyParser.parser(0) {} }.isFailure)
        assertTrue(runCatching { RadioIcyParser.parser(RadioIcyParser.MAX_METADATA_INTERVAL + 1) {} }.isFailure)
        assertNull(RadioIcyParser.parseMetadataBlock(ByteArray(4097)))
    }

    @Test
    fun extractsStationHeadersAndBoundsBitrate() {
        val headers = Headers.Builder()
            .add("icy-name", "Kirin Radio")
            .add("icy-genre", "Pop")
            .add("icy-description", "Live music")
            .add("icy-br", "192")
            .build()
        val station = RadioIcyParser.stationInfo(headers)
        assertEquals("Kirin Radio", station?.name)
        assertEquals("Pop", station?.genre)
        assertEquals("Live music", station?.description)
        assertEquals(192, station?.bitrateKbps)

        val unsafeBitrate = Headers.Builder().add("icy-name", "Station").add("icy-br", "99999").build()
        assertEquals(0, RadioIcyParser.stationInfo(unsafeBitrate)?.bitrateKbps)
    }

    @Test
    fun matchesArtworkByNormalizedArtistAndTitleAndUpgradesSize() {
        val payload = """{
            "results": [{
                "artistName": "Beyoncé",
                "trackName": "Halo",
                "collectionName": "I Am... Sasha Fierce",
                "artworkUrl100": "https://is1-ssl.mzstatic.com/image/thumb/Music/100x100bb.jpg"
            }]
        }"""
        val artwork = RadioArtworkPolicy.fromItunesPayload(payload, "Beyonce", "Halo")
        assertEquals("https://is1-ssl.mzstatic.com/image/thumb/Music/600x600bb.jpg", artwork?.url)
        assertEquals("Beyoncé", artwork?.artist)
        assertEquals("Halo", artwork?.title)
        assertFalse(RadioArtworkPolicy.isTrustedArtworkUrl("http://is1-ssl.mzstatic.com/image.jpg"))
        assertFalse(RadioArtworkPolicy.isTrustedArtworkUrl("https://mzstatic.com.evil.test/image.jpg"))
        assertTrue(RadioArtworkPolicy.isTrustedArtworkUrl("https://is1-ssl.mzstatic.com/image.jpg"))
    }

    @Test
    fun rejectsFuzzyArtworkMatchesAndOversizedResponses() {
        val wrongTrack = """{"results":[{"artistName":"Artist","trackName":"Different Song","artworkUrl100":"https://is1-ssl.mzstatic.com/a.jpg"}]}"""
        assertNull(RadioArtworkPolicy.fromItunesPayload(wrongTrack, "Artist", "Song"))
        assertNull(
            RadioArtworkPolicy.fromItunesPayload(
                " ".repeat(RadioArtworkPolicy.MAX_ITUNES_RESPONSE_CHARS + 1),
                "Artist",
                "Song"
            )
        )
    }
}
