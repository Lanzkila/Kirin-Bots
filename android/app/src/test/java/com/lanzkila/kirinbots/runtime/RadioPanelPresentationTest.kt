package com.lanzkila.kirinbots.runtime

import org.junit.Assert.assertFalse
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class RadioPanelPresentationTest {
    @Test
    fun controlActionsFitOneDiscordActionRowInNodePythonOrder() {
        assertEquals(
            listOf("pause", "volume_down", "volume_up", "mute", "stop"),
            RadioPanelPresentation.controlActions
        )
        assertEquals(5, RadioPanelPresentation.controlActions.size)
        assertFalse(RadioPanelPresentation.controlActions.contains("reconnect"))
    }

    @Test
    fun endedPanelKeepsLastDetectedTrack() {
        val metadata = RadioPanelMetadata(
            status = "listening",
            currentTrack = RadioTrackMetadata(
                streamTitle = "Artist - Song",
                artist = "Artist",
                title = "Song"
            )
        )

        assertEquals("SESSION ENDED", RadioPanelPresentation.statusText("live", true))
        assertEquals("Artist — Song", RadioPanelPresentation.currentTrackText(metadata, true))
    }

    @Test
    fun endedPanelUsesExplicitFallbackWhenNoTrackWasDetected() {
        assertEquals(
            "Tiada metadata lagu direkodkan.",
            RadioPanelPresentation.currentTrackText(null, true)
        )
        assertEquals(
            "Mencari metadata ICY…",
            RadioPanelPresentation.currentTrackText(RadioPanelMetadata(status = "checking"), false)
        )
    }

    @Test
    fun endedPanelKeepsStationAndDisconnectedVoiceContext() {
        val description = RadioPanelPresentation.endedDescription(
            "Kirin FM",
            "12345678901234567"
        )

        assertTrue(description.contains("Kirin FM"))
        assertTrue(description.contains("Sesi radio tamat"))
        assertTrue(description.contains("Radio dihentikan dan sesi audio ditutup."))
        assertTrue(description.contains("Terputus dari <#12345678901234567>"))
    }

    @Test
    fun artworkIsPreservedOnlyForTrustedAppleStaticMediaUrls() {
        val trusted = RadioPanelMetadata(
            artwork = RadioArtwork(
                url = "https://is1-ssl.mzstatic.com/image/600x600bb.jpg",
                album = "Album",
                artist = "Artist",
                title = "Song"
            )
        )
        val untrusted = RadioPanelMetadata(
            artwork = RadioArtwork(
                url = "https://example.com/cover.jpg",
                album = "Album",
                artist = "Artist",
                title = "Song"
            )
        )

        assertEquals("https://is1-ssl.mzstatic.com/image/600x600bb.jpg", RadioPanelPresentation.artworkUrl(trusted))
        assertNull(RadioPanelPresentation.artworkUrl(untrusted))
    }
}
