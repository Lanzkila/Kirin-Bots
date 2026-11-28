package com.lanzkila.kirinbots.runtime

internal data class MusicEqualizerPreset(
    val name: String,
    val bass: Int,
    val mid: Int,
    val treble: Int
)

internal object MusicEqualizerPresets {
    private val presets = mapOf(
        "flat" to MusicEqualizerPreset("flat", 0, 0, 0),
        "reset" to MusicEqualizerPreset("flat", 0, 0, 0),
        "bass" to MusicEqualizerPreset("bass", 6, 0, -1),
        "vocal" to MusicEqualizerPreset("vocal", -2, 5, 1),
        "bright" to MusicEqualizerPreset("bright", -1, 1, 5),
        "treble" to MusicEqualizerPreset("bright", -1, 1, 5),
        "vshape" to MusicEqualizerPreset("vshape", 5, -2, 5)
    )

    fun find(name: String?): MusicEqualizerPreset? = presets[name.orEmpty().trim().lowercase()]

    fun supportedNames(): List<String> = listOf("flat", "bass", "vocal", "bright", "vshape")
}
