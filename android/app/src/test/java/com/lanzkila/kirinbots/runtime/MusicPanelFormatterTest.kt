package com.lanzkila.kirinbots.runtime

import org.junit.Assert.assertEquals
import org.junit.Test

class MusicPanelFormatterTest {
    @Test
    fun trackMetadataMatchesWindowsPanelFormatting() {
        assertEquals(
            "-# [🕒](https://discord.com/assets/741452e67010d534.svg) Tempoh lagu: **4:54** • " +
                "[🔊](https://discord.com/assets/6446faea65f88f9b.svg) 70% • " +
                "[📜](https://discord.com/assets/9b50a2e1be3cd515.svg) 0 lagu • Direct Link",
            MusicPanelFormatter.trackMetadata(
                duration = "4:54",
                volumePercent = 70,
                queueCount = 0,
                source = "Direct Link"
            )
        )
    }

    @Test
    fun liveTrackAndMissingSourceUseSafeLabels() {
        assertEquals(
            "-# [🕒](https://discord.com/assets/741452e67010d534.svg) Tempoh lagu: **LIVE** • " +
                "[🔊](https://discord.com/assets/6446faea65f88f9b.svg) 100% • " +
                "[📜](https://discord.com/assets/9b50a2e1be3cd515.svg) 2 lagu • Music",
            MusicPanelFormatter.trackMetadata(
                duration = " ",
                volumePercent = 100,
                queueCount = 2,
                source = " "
            )
        )
    }

    @Test
    fun voiceStatusMatchesWindowsPanelFormatting() {
        assertEquals(
            "[🔈](https://discord.com/assets/3da910354aae5c93.svg) **<#123456789012345678>** • Bersambung",
            MusicPanelFormatter.voiceStatus("<#123456789012345678>", "Bersambung")
        )
    }

    @Test
    fun blankVoiceValuesUseSafeFallbacks() {
        assertEquals(
            "[🔈](https://discord.com/assets/3da910354aae5c93.svg) **Voice channel** • Terputus",
            MusicPanelFormatter.voiceStatus(" ", "")
        )
    }
}
