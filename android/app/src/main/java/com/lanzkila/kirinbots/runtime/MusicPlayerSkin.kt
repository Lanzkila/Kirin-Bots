package com.lanzkila.kirinbots.runtime

/** Player accent settings shared by prefix commands, persistence and Discord embeds. */
internal data class MusicPlayerSkinSelection(
    val color: String,
    val mode: String
)

internal object MusicPlayerSkin {
    const val DEFAULT_COLOR = "#5865F2"
    private val rgbColors = listOf(
        0xFF5C8A,
        0xFFB347,
        0xF5E663,
        0x59D98E,
        0x45C8FF,
        0xB16CFF
    )

    fun parse(value: String?): MusicPlayerSkinSelection {
        val raw = value.orEmpty().trim()
        if (raw.isEmpty() || raw.equals("rgb", ignoreCase = true) || raw.equals("default", ignoreCase = true)) {
            // Windows Kirin-Bots maps blank/default/rgb to its rotating RGB palette.
            return MusicPlayerSkinSelection(DEFAULT_COLOR, "rgb")
        }
        val match = HEX.matchEntire(raw)
            ?: throw IllegalArgumentException("Gunakan HEX 6 digit seperti #7C5CFF, atau rgb/default untuk palet RGB berputar.")
        return MusicPlayerSkinSelection("#" + match.groupValues[1].uppercase(), "static")
    }

    fun fromStored(color: String?, mode: String?): MusicPlayerSkinSelection {
        val storedColor = color.orEmpty().trim()
        val storedMode = mode.orEmpty().lowercase()
        if (storedMode == "rgb") return MusicPlayerSkinSelection(DEFAULT_COLOR, "rgb")
        if (storedMode != "static") return MusicPlayerSkinSelection(DEFAULT_COLOR, "rgb")
        return runCatching { parse(storedColor) }
            .getOrElse { MusicPlayerSkinSelection(DEFAULT_COLOR, "rgb") }
    }

    fun label(selection: MusicPlayerSkinSelection): String =
        if (selection.mode == "rgb") "RGB" else selection.color

    fun colorInt(color: String?, mode: String?, accentIndex: Int): Int {
        val selection = fromStored(color, mode)
        if (selection.mode == "rgb") return rgbColors[Math.floorMod(accentIndex, rgbColors.size)]
        return selection.color.removePrefix("#").toInt(16)
    }

    fun nextAccentIndex(current: Int): Int = Math.floorMod(current + 1, rgbColors.size)

    private val HEX = Regex("^#?([0-9A-Fa-f]{6})$")
}
