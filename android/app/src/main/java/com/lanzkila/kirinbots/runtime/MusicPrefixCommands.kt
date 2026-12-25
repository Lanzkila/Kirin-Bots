package com.lanzkila.kirinbots.runtime

internal data class ParsedMusicPrefixCommand(
    val name: String,
    val argument: String?
)

/** Text-prefix parser and aliases copied from the stable Kirin-Bots command map. */
internal object MusicPrefixCommands {
    const val DEFAULT_PREFIX = "~"

    private val aliases = mapOf(
        "j" to "join", "join" to "join",
        "p" to "playdirect", "play" to "playselect", "ps" to "playselect",
        "pl" to "playlist", "playlist" to "playlist",
        "u" to "pause", "pause" to "pause",
        "r" to "resume", "resume" to "resume",
        "k" to "skip", "skip" to "skip",
        "s" to "stop", "stop" to "stop",
        "q" to "queue", "queue" to "queue",
        "l" to "loop", "loop" to "loop",
        "n" to "nowplaying", "nowplaying" to "nowplaying",
        "b" to "back", "back" to "back",
        "shuffle" to "shuffle", "autoplay" to "autoplay",
        "v" to "volume", "volume" to "volume",
        "history" to "history", "hist" to "history",
        "fav" to "favorites", "favorite" to "favorites", "favorites" to "favorites",
        "dj" to "dj", "voteskip" to "voteskip",
        "filter" to "filter", "247" to "247",
        "mystats" to "mystats", "musicstats" to "musicstats", "mstats" to "musicstats",
        "equalizer" to "equalizer", "eq" to "equalizer",
        "karaoke" to "karaoke",
        "skin" to "skin", "playercolor" to "skin", "color" to "skin",
        "lyrics" to "lyrics", "lyric" to "lyrics", "lirik" to "lyrics",
        "yt" to "youtube", "youtube" to "youtube",
        "calc" to "utility_calc", "currency" to "utility_currency",
        "unit" to "utility_unit", "percent" to "utility_percent",
        "time" to "utility_time", "bmi" to "utility_bmi", "random" to "utility_random"
    )

    fun isValidPrefix(value: String): Boolean =
        value.length in 1..3 &&
            value.none { it.isLetterOrDigit() || it.isWhitespace() || it in "/@#<>`" }

    fun parse(content: String, prefix: String): ParsedMusicPrefixCommand? {
        if (!isValidPrefix(prefix)) return null
        val trimmed = content.trim()
        if (!trimmed.startsWith(prefix)) return null
        val remainder = trimmed.substring(prefix.length).trimStart()
        if (remainder.isBlank()) return null
        val match = COMMAND.matchEntire(remainder) ?: return null
        val rawName = match.groupValues[1].lowercase()
        val name = aliases[rawName] ?: return null
        return ParsedMusicPrefixCommand(name, match.groups[2]?.value?.trim()?.takeIf { it.isNotBlank() })
    }

    fun prefixChange(content: String, currentPrefix: String): String? {
        if (!isValidPrefix(currentPrefix)) return null
        val trimmed = content.trim()
        if (!trimmed.startsWith(currentPrefix)) return null
        val rest = trimmed.substring(currentPrefix.length)
        val match = CHANGE.matchEntire(rest) ?: return null
        return match.groupValues[1].takeIf(::isValidPrefix)
    }

    private val COMMAND = Regex("^([a-z0-9]+)(?:\\s+([\\s\\S]+))?$", RegexOption.IGNORE_CASE)
    private val CHANGE = Regex("^\\s+ke\\s+(\\S{1,3})$", RegexOption.IGNORE_CASE)
}
