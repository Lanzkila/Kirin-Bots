package com.lanzkila.kirinbots.runtime

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class MusicEqualizerPresetsTest {
    @Test
    fun matchesWindowsPresetValues() {
        assertEquals(MusicEqualizerPreset("flat", 0, 0, 0), MusicEqualizerPresets.find("flat"))
        assertEquals(MusicEqualizerPreset("bass", 6, 0, -1), MusicEqualizerPresets.find("bass"))
        assertEquals(MusicEqualizerPreset("vocal", -2, 5, 1), MusicEqualizerPresets.find("vocal"))
        assertEquals(MusicEqualizerPreset("bright", -1, 1, 5), MusicEqualizerPresets.find("bright"))
        assertEquals(MusicEqualizerPreset("vshape", 5, -2, 5), MusicEqualizerPresets.find("vshape"))
    }

    @Test
    fun supportsLegacyTrebleAliasAndCaseInsensitiveLookup() {
        assertEquals(MusicEqualizerPresets.find("bright"), MusicEqualizerPresets.find("TREBLE"))
        assertEquals(MusicEqualizerPresets.find("vshape"), MusicEqualizerPresets.find(" VShape "))
    }

    @Test
    fun rejectsUnknownPresetNames() {
        assertNull(MusicEqualizerPresets.find("rock"))
        assertNull(MusicEqualizerPresets.find(null))
    }
}
