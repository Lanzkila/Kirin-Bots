package com.lanzkila.kirinbots.runtime

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertThrows
import org.junit.Test

class MusicPlayerSkinTest {
    @Test
    fun blankDefaultAndRgbSelectionsMatchWindowsRotatingPaletteSemantics() {
        val rgb = MusicPlayerSkinSelection(MusicPlayerSkin.DEFAULT_COLOR, "rgb")
        assertEquals(rgb, MusicPlayerSkin.parse(null))
        assertEquals(rgb, MusicPlayerSkin.parse(""))
        assertEquals(rgb, MusicPlayerSkin.parse("default"))
        assertEquals(rgb, MusicPlayerSkin.parse("RGB"))
    }

    @Test
    fun explicitHexIncludingDefaultBlueRemainsStatic() {
        assertEquals(
            MusicPlayerSkinSelection(MusicPlayerSkin.DEFAULT_COLOR, "static"),
            MusicPlayerSkin.parse(MusicPlayerSkin.DEFAULT_COLOR)
        )
    }

    @Test
    fun acceptsHexColorsWithOrWithoutHash() {
        assertEquals(MusicPlayerSkinSelection("#7C5CFF", "static"), MusicPlayerSkin.parse("#7c5cff"))
        assertEquals(MusicPlayerSkinSelection("#12AB34", "static"), MusicPlayerSkin.parse("12ab34"))
    }

    @Test
    fun rejectsInvalidHexColors() {
        listOf("#123", "red", "1234567", "#GG0000", "12 3456").forEach { value ->
            assertThrows(IllegalArgumentException::class.java) {
                MusicPlayerSkin.parse(value)
            }
        }
    }

    @Test
    fun storedUnknownValuesFallBackToRgbSafely() {
        assertEquals(
            MusicPlayerSkinSelection(MusicPlayerSkin.DEFAULT_COLOR, "rgb"),
            MusicPlayerSkin.fromStored("not-a-color", "static")
        )
        assertEquals(
            MusicPlayerSkinSelection(MusicPlayerSkin.DEFAULT_COLOR, "rgb"),
            MusicPlayerSkin.fromStored("#AABBCC", "unknown")
        )
    }

    @Test
    fun rgbPaletteMatchesTheFourteenColorWindowsOrderAndWraps() {
        val expected = listOf(
            0xFF5C8A, // Pink
            0xFFB347, // Orange
            0xF5E663, // Yellow
            0x59D98E, // Green
            0x45C8FF, // Cyan
            0xB16CFF, // Violet
            0xFF6B6B, // Red
            0xFF8A65, // Coral
            0xA3E635, // Lime
            0x2DD4BF, // Turquoise
            0x3B82F6, // Blue
            0x6366F1, // Indigo
            0x8B5CF6, // Purple
            0xE879F9  // Magenta
        )
        assertEquals(expected, expected.indices.map { MusicPlayerSkin.colorInt(null, "rgb", it) })
        assertEquals(expected.first(), MusicPlayerSkin.colorInt(null, "rgb", expected.size))
        assertEquals(expected.last(), MusicPlayerSkin.colorInt(null, "rgb", -1))
        assertEquals(6, MusicPlayerSkin.nextAccentIndex(5))
        assertEquals(0, MusicPlayerSkin.nextAccentIndex(13))
        assertEquals(0x7C5CFF, MusicPlayerSkin.colorInt("#7C5CFF", "static", 2))
    }

    @Test
    fun prefixSkinAliasesResolveToSkinCommandAndBareSkinHasNoArgument() {
        listOf("skin", "color", "playercolor").forEach { alias ->
            assertEquals("skin", MusicPrefixCommands.parse("~$alias #7C5CFF", "~")?.name)
        }
        val query = MusicPrefixCommands.parse("~skin", "~")
        assertEquals("skin", query?.name)
        assertEquals(null, query?.argument)
        assertEquals("RGB", MusicPlayerSkin.label(MusicPlayerSkin.parse("default")))
    }
}
