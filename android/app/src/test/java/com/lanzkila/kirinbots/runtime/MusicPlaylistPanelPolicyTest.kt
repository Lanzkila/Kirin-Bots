package com.lanzkila.kirinbots.runtime

import org.junit.Assert.assertEquals
import org.junit.Assert.assertThrows
import org.junit.Test

class MusicPlaylistPanelPolicyTest {
    @Test
    fun createValidationTrimsNamesAndRejectsDuplicatesWithoutCaseSensitivity() {
        assertEquals(
            "Night Drive",
            MusicPlaylistPanelPolicy.validateCreateName(" Night Drive ", listOf("road mix", "Chill"))
        )
        assertThrows(IllegalArgumentException::class.java) {
            MusicPlaylistPanelPolicy.validateCreateName(" ROAD MIX ", listOf("Road Mix", "Chill"))
        }
        assertThrows(IllegalArgumentException::class.java) {
            MusicPlaylistPanelPolicy.validateCreateName(" ", emptyList())
        }
        assertThrows(IllegalArgumentException::class.java) {
            MusicPlaylistPanelPolicy.validateCreateName("A".repeat(51), emptyList())
        }
    }

    @Test
    fun libraryUsesFourItemsPerPageAndClampsRequestedPage() {
        assertEquals(1, MusicPlaylistPanelPolicy.pageCount(0, 4))
        assertEquals(1, MusicPlaylistPanelPolicy.pageCount(4, 4))
        assertEquals(2, MusicPlaylistPanelPolicy.pageCount(5, 4))
        assertEquals(3, MusicPlaylistPanelPolicy.pageCount(9, 4))
        assertEquals(0, MusicPlaylistPanelPolicy.clampPage(-3, 5, 4))
        assertEquals(1, MusicPlaylistPanelPolicy.clampPage(99, 5, 4))
    }

    @Test
    fun detailsUsesFiveTracksPerPage() {
        assertEquals(1, MusicPlaylistPanelPolicy.pageCount(5, 5))
        assertEquals(2, MusicPlaylistPanelPolicy.pageCount(6, 5))
        assertEquals(3, MusicPlaylistPanelPolicy.pageCount(15, 5))
    }

    @Test
    fun renameValidationAllowsSameNameAndRejectsDuplicates() {
        assertEquals(
            "Road Mix",
            MusicPlaylistPanelPolicy.validateRenameName(" Road Mix ", "road mix", listOf("Road Mix", "Chill"))
        )
        assertEquals(
            "Night Drive",
            MusicPlaylistPanelPolicy.validateRenameName(" Night Drive ", "Road Mix", listOf("Road Mix", "Chill"))
        )
        assertThrows(IllegalArgumentException::class.java) {
            MusicPlaylistPanelPolicy.validateRenameName("Chill", "Road Mix", listOf("Road Mix", "Chill"))
        }
        assertThrows(IllegalArgumentException::class.java) {
            MusicPlaylistPanelPolicy.validateRenameName(" ", "Road Mix", listOf("Road Mix"))
        }
    }

    @Test
    fun rejectsAnInvalidPageSize() {
        assertThrows(IllegalArgumentException::class.java) {
            MusicPlaylistPanelPolicy.pageCount(5, 0)
        }
    }

    @Test
    fun formatsKnownLiveAndEmptyDurations() {
        val tracks = listOf(
            MusicTrack("1", "https://example.test/1", "A", 3661.0),
            MusicTrack("2", "https://example.test/2", "B", 62.0),
            MusicTrack("3", "https://example.test/live", "Live", 0.0)
        )
        assertEquals("1:02:03 + 1 tidak diketahui", MusicPlaylistPanelPolicy.durationLabel(tracks))
        assertEquals("Masa tidak diketahui", MusicPlaylistPanelPolicy.durationLabel(listOf(tracks.last())))
        assertEquals("0:00", MusicPlaylistPanelPolicy.durationLabel(emptyList()))
    }
}
