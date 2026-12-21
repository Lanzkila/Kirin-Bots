package com.lanzkila.kirinbots.runtime

import java.security.MessageDigest

/**
 * Keeps Android queue titles compact while retaining a stable identity for
 * private full-title actions.
 */
internal object MusicQueueTitlePolicy {
    const val PREVIEW_LIMIT = 56

    fun needsReveal(title: String): Boolean =
        title.codePointCount(0, title.length) > PREVIEW_LIMIT

    fun preview(title: String): String {
        val codePoints = title.codePoints().toArray()
        if (codePoints.size <= PREVIEW_LIMIT) return title

        return String(codePoints, 0, PREVIEW_LIMIT - 1).trimEnd() + "…"
    }

    fun fingerprint(track: MusicTrack): String {
        val fields = listOf(
            track.id,
            track.url,
            track.title,
            track.requestId.orEmpty(),
            track.requesterId.orEmpty()
        )
        val payload = buildString {
            fields.forEach { field ->
                append(field.length).append(':').append(field)
            }
        }
        val digest = MessageDigest.getInstance("SHA-256")
            .digest(payload.toByteArray(Charsets.UTF_8))

        return digest.take(10).joinToString("") { byte ->
            (byte.toInt() and 0xff).toString(16).padStart(2, '0')
        }
    }

    fun escapeMarkdown(value: String): String = buildString(value.length) {
        value.forEach { character ->
            when (character) {
                '\n', '\r' -> append(' ')
                '@' -> append("@\u200B")
                '\\', '\u0060', '*', '_', '~', '|', '>', '[', ']', '(', ')' -> {
                    append('\\')
                    append(character)
                }
                else -> append(character)
            }
        }
    }
}
