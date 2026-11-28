package com.lanzkila.kirinbots.runtime

/** Maps the original short Kirin-Bots music slash aliases to Android handlers. */
internal object MusicCommandAliases {
    private val aliases = mapOf(
        "j" to "join",
        "p" to "play",
        "u" to "pause",
        "r" to "resume",
        "k" to "skip",
        "s" to "stop",
        "q" to "queue",
        "l" to "loop",
        "n" to "nowplaying"
    )

    fun canonical(name: String): String = aliases[name.lowercase()] ?: name
}
