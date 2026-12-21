package com.lanzkila.kirinbots.runtime

internal object MusicPlaylistPanelPolicy {
    fun validateCreateName(name: String, existingNames: Collection<String>): String {
        val displayName = name.trim()
        require(displayName.isNotBlank() && displayName.length <= 50) {
            "Nama playlist mesti 1 hingga 50 aksara."
        }
        require(existingNames.none { it.trim().equals(displayName, ignoreCase = true) }) {
            "Nama playlist itu sudah digunakan."
        }
        return displayName
    }

    fun pageCount(totalItems: Int, pageSize: Int): Int {
        require(pageSize > 0) { "pageSize mesti lebih besar daripada sifar." }
        return maxOf(1, (totalItems.coerceAtLeast(0) + pageSize - 1) / pageSize)
    }

    fun clampPage(requestedPage: Int, totalItems: Int, pageSize: Int): Int {
        val lastPage = pageCount(totalItems, pageSize) - 1
        return requestedPage.coerceIn(0, lastPage)
    }

    fun validateRenameName(
        newName: String,
        currentName: String,
        existingNames: Collection<String>
    ): String {
        val displayName = newName.trim()
        require(displayName.isNotBlank() && displayName.length <= 50) {
            "Nama playlist mesti 1 hingga 50 aksara."
        }
        val newKey = displayName.lowercase()
        val currentKey = currentName.trim().lowercase()
        require(newKey == currentKey || existingNames.none { it.trim().equals(displayName, ignoreCase = true) }) {
            "Nama playlist itu sudah digunakan."
        }
        return displayName
    }

    fun durationLabel(tracks: List<MusicTrack>): String {
        if (tracks.isEmpty()) return "0:00"
        var knownSeconds = 0L
        var unknownCount = 0
        tracks.forEach { track ->
            val duration = track.durationSeconds
            if (duration.isFinite() && duration > 0.0) {
                knownSeconds += duration.toLong().coerceAtLeast(0L)
            } else {
                unknownCount++
            }
        }
        if (knownSeconds <= 0L) return "Masa tidak diketahui"
        val hours = knownSeconds / 3600L
        val minutes = (knownSeconds % 3600L) / 60L
        val seconds = knownSeconds % 60L
        val duration = if (hours > 0L) {
            "%d:%02d:%02d".format(hours, minutes, seconds)
        } else {
            "%d:%02d".format(minutes, seconds)
        }
        return duration + if (unknownCount > 0) " + $unknownCount tidak diketahui" else ""
    }
}
