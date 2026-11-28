package com.lanzkila.kirinbots.media

import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class MusicAudioFiltersTest {
    @Test
    fun acceptsEveryVolumeValueThePlayerCanGenerate() {
        for (percent in 10..150) {
            val filter = MusicAudioFilters.volumeFilter(percent)
            assertTrue("$percent% should create a supported filter: $filter", MusicAudioFilters.isSupported(filter))
        }
    }

    @Test
    fun clampsTheSupportedVolumeSyntaxToThePlayerRange() {
        assertTrue(MusicAudioFilters.isSupported("volume=0.1"))
        assertTrue(MusicAudioFilters.isSupported("volume=0.7"))
        assertTrue(MusicAudioFilters.isSupported("volume=1"))
        assertTrue(MusicAudioFilters.isSupported("volume=1.0"))
        assertTrue(MusicAudioFilters.isSupported("volume=1.5"))
        assertFalse(MusicAudioFilters.isSupported("volume=0.0"))
        assertFalse(MusicAudioFilters.isSupported("volume=1.6"))
        assertFalse(MusicAudioFilters.isSupported("volume=2.0"))
        assertFalse(MusicAudioFilters.isSupported("volume=-0.5"))
    }

    @Test
    fun acceptsSupportedPresetsAndEqualizerGains() {
        listOf(
            "bass=g=8:f=110:w=0.6",
            "asetrate=48000*1.15,aresample=48000,atempo=0.869565",
            "asetrate=48000*0.85,aresample=48000,atempo=1.17647",
            "pan=stereo|c0=c0-c1|c1=c1-c0",
            "equalizer=f=100:t=o:w=2:g=-12",
            "equalizer=f=1000:t=o:w=2:g=5",
            "equalizer=f=10000:t=o:w=2:g=12"
        ).forEach { assertTrue("$it should be accepted", MusicAudioFilters.isSupported(it)) }
    }

    @Test
    fun rejectsUnsupportedOrInjectedFilters() {
        listOf(
            "volume=1.6",
            "volume=0.7; rm -rf /",
            "equalizer=f=999:t=o:w=2:g=2",
            "anoisesuppress=0.5"
        ).forEach { assertFalse("$it should be rejected", MusicAudioFilters.isSupported(it)) }
    }

    @Test(expected = IllegalArgumentException::class)
    fun rejectsVolumeOutsideTheUserFacingRange() {
        MusicAudioFilters.volumeFilter(151)
    }
}
