package com.lanzkila.kirinbots.runtime

import android.content.Context
import android.util.AtomicFile
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.io.FileOutputStream

data class MusicPlaylist(
    val name: String,
    val savedAt: Long,
    val tracks: List<MusicTrack>
)

data class MusicTrack(
    val id: String,
    val url: String,
    val title: String,
    val durationSeconds: Double,
    val thumbnail: String? = null,
    val author: String = "Unknown",
    val source: String = "YouTube Audio",
    val album: String? = null,
    val year: String? = null,
    val bitrate: Int? = null,
    val requesterId: String? = null,
    val requestId: String? = null
)

data class MusicSettings(
    val djMode: Boolean = false,
    val djRoleId: String? = null,
    val idleMinutes: Int = 5,
    val requestChannelId: String? = null,
    val twentyFourSeven: Boolean = false,
    val voteSkip: Boolean = false,
    val filter: String = "off",
    val karaokeMode: Boolean = false,
    val bass: Int = 0,
    val mid: Int = 0,
    val treble: Int = 0,
    val volume: Int = 70,
    val prefix: String = "~",
    val playerColor: String = MusicPlayerSkin.DEFAULT_COLOR,
    val playerColorMode: String = "rgb"
)

data class MusicSession(
    val voiceChannelId: String,
    val textChannelId: String?,
    val current: MusicTrack?,
    val queue: List<MusicTrack>,
    val positionSeconds: Long,
    val paused: Boolean,
    val volume: Int,
    val loop: Boolean,
    val autoplay: Boolean
)

data class MusicUserStats(
    val requests: Int = 0,
    val played: Int = 0,
    val seconds: Long = 0L,
    val topTrack: String? = null,
    val topArtist: String? = null
)

data class MusicServerStats(
    val topRequesterId: String? = null,
    val topRequesterRequests: Int = 0,
    val topTrack: String? = null,
    val topTrackPlays: Int = 0,
    val topArtist: String? = null,
    val topArtistPlays: Int = 0
)

/** Atomic persistent store for local music settings, queue sessions, playlists and listening stats. */
class MusicDataStore(context: Context) {
    private val file = AtomicFile(File(context.applicationContext.filesDir, "music-data.json"))

    fun settings(guildId: String): MusicSettings = synchronized(LOCK) {
        val json = guild(readRoot(), guildId).optJSONObject("settings") ?: JSONObject()
        val skin = MusicPlayerSkin.fromStored(
            json.optString("playerColor", MusicPlayerSkin.DEFAULT_COLOR),
            json.optString("playerColorMode", "rgb")
        )
        MusicSettings(
            djMode = json.optBoolean("djMode", false),
            djRoleId = json.optString("djRoleId").takeIf { it.isNotBlank() },
            idleMinutes = json.optInt("idleMinutes", 5).coerceIn(0, 30),
            requestChannelId = json.optString("requestChannelId").takeIf { it.isNotBlank() },
            twentyFourSeven = json.optBoolean("twentyFourSeven", false),
            voteSkip = json.optBoolean("voteSkip", false),
            filter = json.optString("filter", "off").takeIf { it in FILTERS } ?: "off",
            karaokeMode = json.optBoolean("karaokeMode", false),
            bass = json.optInt("bass", 0).coerceIn(-12, 12),
            mid = json.optInt("mid", 0).coerceIn(-12, 12),
            treble = json.optInt("treble", 0).coerceIn(-12, 12),
            volume = json.optInt("volume", 70).coerceIn(10, 150),
            prefix = json.optString("prefix", "~").takeIf(::isValidPrefix) ?: "~",
            playerColor = skin.color,
            playerColorMode = skin.mode
        )
    }

    fun updateSettings(guildId: String, settings: MusicSettings) = synchronized(LOCK) {
        val root = readRoot()
        val guild = guild(root, guildId)
        guild.put(
            "settings",
            JSONObject()
                .put("djMode", settings.djMode)
                .put("djRoleId", settings.djRoleId)
                .put("idleMinutes", settings.idleMinutes.coerceIn(0, 30))
                .put("requestChannelId", settings.requestChannelId)
                .put("twentyFourSeven", settings.twentyFourSeven)
                .put("voteSkip", settings.voteSkip)
                .put("filter", settings.filter.takeIf { it in FILTERS } ?: "off")
                .put("karaokeMode", settings.karaokeMode)
                .put("bass", settings.bass.coerceIn(-12, 12))
                .put("mid", settings.mid.coerceIn(-12, 12))
                .put("treble", settings.treble.coerceIn(-12, 12))
                .put("volume", settings.volume.coerceIn(10, 150))
                .put("prefix", settings.prefix.takeIf(::isValidPrefix) ?: "~")
                .put(
                    "playerColor",
                    MusicPlayerSkin.fromStored(settings.playerColor, settings.playerColorMode).color
                )
                .put(
                    "playerColorMode",
                    MusicPlayerSkin.fromStored(settings.playerColor, settings.playerColorMode).mode
                )
        )
        writeRoot(root)
    }

    fun saveSession(guildId: String, session: MusicSession) = synchronized(LOCK) {
        val root = readRoot()
        val guild = guild(root, guildId)
        val json = session.toJson()
        guild.put("session", json)
        guild.put("lastSession", JSONObject(json.toString()))
        writeRoot(root)
    }

    fun session(guildId: String): MusicSession? = synchronized(LOCK) {
        guild(readRoot(), guildId).optJSONObject("session")?.toSession()
    }

    fun lastSession(guildId: String): MusicSession? = synchronized(LOCK) {
        guild(readRoot(), guildId).optJSONObject("lastSession")?.toSession()
            ?: guild(readRoot(), guildId).optJSONObject("session")?.toSession()
    }

    fun activeSessions(): List<Pair<String, MusicSession>> = synchronized(LOCK) {
        val guilds = readRoot().optJSONObject("guilds") ?: return@synchronized emptyList()
        buildList {
            val iterator = guilds.keys()
            while (iterator.hasNext()) {
                val id = iterator.next()
                val session = guilds.optJSONObject(id)?.optJSONObject("session")?.toSession() ?: continue
                if (session.current != null || session.queue.isNotEmpty()) add(id to session)
            }
        }
    }

    fun clearSession(guildId: String) = synchronized(LOCK) {
        val root = readRoot()
        guild(root, guildId).put("session", JSONObject.NULL)
        writeRoot(root)
    }

    fun history(guildId: String, limit: Int = 30): List<MusicTrack> = synchronized(LOCK) {
        val list = guild(readRoot(), guildId).optJSONArray("history") ?: JSONArray()
        buildList {
            for (index in list.length() - 1 downTo 0) {
                list.optJSONObject(index)?.toTrack()?.let(::add)
                if (size >= limit.coerceIn(1, 50)) break
            }
        }
    }

    fun addHistory(guildId: String, track: MusicTrack) = synchronized(LOCK) {
        val root = readRoot()
        val guild = guild(root, guildId)
        val list = guild.optJSONArray("history") ?: JSONArray().also { guild.put("history", it) }
        list.put(track.toJson().put("playedAt", System.currentTimeMillis()))
        val next = JSONArray()
        val from = (list.length() - MAX_HISTORY).coerceAtLeast(0)
        for (index in from until list.length()) next.put(list.getJSONObject(index))
        guild.put("history", next)
        writeRoot(root)
    }

    fun favorites(userId: String, limit: Int = 25): List<MusicTrack> = synchronized(LOCK) {
        val user = user(readRoot(), userId)
        val list = user.optJSONArray("favorites") ?: JSONArray()
        buildList {
            for (index in 0 until minOf(list.length(), limit.coerceIn(1, 100))) {
                list.optJSONObject(index)?.toTrack()?.let(::add)
            }
        }
    }

    fun toggleFavorite(userId: String, track: MusicTrack): Boolean = synchronized(LOCK) {
        val root = readRoot()
        val user = user(root, userId)
        val list = user.optJSONArray("favorites") ?: JSONArray().also { user.put("favorites", it) }
        val next = JSONArray()
        var removed = false
        for (index in 0 until list.length()) {
            val raw = list.optJSONObject(index) ?: continue
            if (!removed && raw.optString("url") == track.url) {
                removed = true
            } else {
                next.put(raw)
            }
        }
        if (!removed) next.put(track.toJson())
        while (next.length() > MAX_FAVORITES) {
            val trimmed = JSONArray()
            for (index in 0 until next.length() - 1) trimmed.put(next.getJSONObject(index))
            user.put("favorites", trimmed)
            writeRoot(root)
            return@synchronized true
        }
        user.put("favorites", next)
        writeRoot(root)
        !removed
    }

    fun savePlaylist(guildId: String, userId: String, name: String, tracks: List<MusicTrack>) = synchronized(LOCK) {
        val root = readRoot()
        val playlists = userPlaylists(guild(root, guildId), userId)
        persistPlaylist(root, playlists, name, tracks)
    }

    /** Creates a new playlist without silently replacing an existing one. */
    fun createPlaylist(guildId: String, userId: String, name: String, tracks: List<MusicTrack>): String =
        synchronized(LOCK) {
            val root = readRoot()
            val playlists = userPlaylists(guild(root, guildId), userId)
            val existingNames = buildList {
                val keys = playlists.keys()
                while (keys.hasNext()) add(keys.next())
            }
            val displayName = MusicPlaylistPanelPolicy.validateCreateName(name, existingNames)
            persistPlaylist(root, playlists, displayName, tracks)
            displayName
        }

    private fun persistPlaylist(
        root: JSONObject,
        playlists: JSONObject,
        name: String,
        tracks: List<MusicTrack>
    ) {
        val safeName = normalizePlaylistName(name)
        require(tracks.isNotEmpty()) { "Tiada lagu untuk disimpan." }
        val saved = JSONArray()
        tracks.take(MAX_PLAYLIST_TRACKS).forEach { saved.put(it.toJson()) }
        playlists.put(
            safeName,
            JSONObject()
                .put("name", name.trim().take(50))
                .put("savedAt", System.currentTimeMillis())
                .put("tracks", saved)
        )
        writeRoot(root)
    }

    fun playlist(guildId: String, userId: String, name: String): List<MusicTrack>? = synchronized(LOCK) {
        val raw = userPlaylists(guild(readRoot(), guildId), userId)
            .optJSONObject(normalizePlaylistName(name)) ?: return@synchronized null
        val tracks = raw.optJSONArray("tracks") ?: JSONArray()
        buildList {
            for (index in 0 until tracks.length()) {
                tracks.optJSONObject(index)?.toTrack()?.let(::add)
            }
        }
    }

    fun renamePlaylist(
        guildId: String,
        userId: String,
        oldName: String,
        newName: String
    ): String = synchronized(LOCK) {
        val oldKey = normalizePlaylistName(oldName)
        val root = readRoot()
        val playlists = userPlaylists(guild(root, guildId), userId)
        val existing = playlists.optJSONObject(oldKey)
            ?: throw IllegalArgumentException("Playlist itu tidak dijumpai.")
        val existingNames = buildList {
            val keys = playlists.keys()
            while (keys.hasNext()) {
                val key = keys.next()
                playlists.optJSONObject(key)?.optString("name")?.let(::add)
            }
        }
        val displayName = MusicPlaylistPanelPolicy.validateRenameName(
            newName,
            oldName,
            existingNames
        )
        val newKey = normalizePlaylistName(displayName)

        // Copy the existing JSON object so tracks, savedAt and future extension
        // fields remain intact when the display name is changed.
        val renamed = JSONObject(existing.toString()).put("name", displayName)
        if (oldKey != newKey) playlists.remove(oldKey)
        playlists.put(newKey, renamed)
        writeRoot(root)
        displayName
    }

    fun playlistLibrary(guildId: String, userId: String): List<MusicPlaylist> = synchronized(LOCK) {
        val playlists = userPlaylists(guild(readRoot(), guildId), userId)
        val result = mutableListOf<MusicPlaylist>()
        val iterator = playlists.keys()
        while (iterator.hasNext()) {
            val key = iterator.next()
            val raw = playlists.optJSONObject(key) ?: continue
            val tracks = raw.optJSONArray("tracks") ?: JSONArray()
            val parsedTracks = buildList {
                for (index in 0 until tracks.length()) {
                    tracks.optJSONObject(index)?.toTrack()?.let(::add)
                }
            }
            result += MusicPlaylist(
                name = raw.optString("name").ifBlank { key },
                savedAt = raw.optLong("savedAt"),
                tracks = parsedTracks
            )
        }
        result.sortedByDescending { it.savedAt }
    }

    fun deletePlaylist(guildId: String, userId: String, name: String): Boolean = synchronized(LOCK) {
        val root = readRoot()
        val playlists = userPlaylists(guild(root, guildId), userId)
        val key = normalizePlaylistName(name)
        if (!playlists.has(key)) return@synchronized false
        playlists.remove(key)
        writeRoot(root)
        true
    }

    fun listPlaylists(guildId: String, userId: String): List<Pair<String, Int>> = synchronized(LOCK) {
        val playlists = userPlaylists(guild(readRoot(), guildId), userId)
        val result = mutableListOf<Pair<String, Int>>()
        val iterator = playlists.keys()
        while (iterator.hasNext()) {
            val key = iterator.next()
            val list = playlists.optJSONObject(key)
            result += (list?.optString("name")?.ifBlank { key } ?: key) to (list?.optJSONArray("tracks")?.length() ?: 0)
        }
        result.sortedBy { it.first.lowercase() }
    }

    fun recordRequest(guildId: String, userId: String, track: MusicTrack) = synchronized(LOCK) {
        val root = readRoot()
        val guild = guild(root, guildId)
        val stats = guild.optJSONObject("stats") ?: JSONObject().also { guild.put("stats", it) }
        val users = stats.optJSONObject("users") ?: JSONObject().also { stats.put("users", it) }
        val userStats = users.optJSONObject(userId) ?: JSONObject().also { users.put(userId, it) }
        userStats.put("requests", userStats.optInt("requests") + 1)
        increment(userStats, "tracks", track.title)
        increment(userStats, "artists", track.author)
        writeRoot(root)
    }

    fun recordRequests(guildId: String, tracks: List<MusicTrack>) = synchronized(LOCK) {
        val requests = tracks.filter { !it.requesterId.isNullOrBlank() }
        if (requests.isEmpty()) return@synchronized

        val root = readRoot()
        val guild = guild(root, guildId)
        val stats = guild.optJSONObject("stats") ?: JSONObject().also { guild.put("stats", it) }
        val users = stats.optJSONObject("users") ?: JSONObject().also { stats.put("users", it) }

        requests.forEach { track ->
            val userId = track.requesterId ?: return@forEach
            val userStats = users.optJSONObject(userId) ?: JSONObject().also { users.put(userId, it) }
            userStats.put("requests", userStats.optInt("requests") + 1)
            increment(userStats, "tracks", track.title)
            increment(userStats, "artists", track.author)
        }
        writeRoot(root)
    }

    fun recordPlayed(guildId: String, userId: String, track: MusicTrack, seconds: Long) = synchronized(LOCK) {
        val root = readRoot()
        val guild = guild(root, guildId)
        val stats = guild.optJSONObject("stats") ?: JSONObject().also { guild.put("stats", it) }
        val users = stats.optJSONObject("users") ?: JSONObject().also { stats.put("users", it) }
        val userStats = users.optJSONObject(userId) ?: JSONObject().also { users.put(userId, it) }
        userStats.put("played", userStats.optInt("played") + 1)
        userStats.put("seconds", userStats.optLong("seconds") + seconds.coerceAtLeast(0L))
        increment(userStats, "tracks", track.title)
        increment(userStats, "artists", track.author)
        increment(stats, "tracks", track.title)
        increment(stats, "artists", track.author)
        writeRoot(root)
    }

    fun userStats(guildId: String, userId: String): MusicUserStats = synchronized(LOCK) {
        val raw = guild(readRoot(), guildId).optJSONObject("stats")
            ?.optJSONObject("users")?.optJSONObject(userId) ?: JSONObject()
        MusicUserStats(
            requests = raw.optInt("requests"),
            played = raw.optInt("played"),
            seconds = raw.optLong("seconds"),
            topTrack = topKey(raw.optJSONObject("tracks")),
            topArtist = topKey(raw.optJSONObject("artists"))
        )
    }

    fun serverStats(guildId: String): MusicServerStats = synchronized(LOCK) {
        val stats = guild(readRoot(), guildId).optJSONObject("stats") ?: JSONObject()
        val users = stats.optJSONObject("users") ?: JSONObject()
        var bestUser: String? = null
        var bestRequests = 0
        val keys = users.keys()
        while (keys.hasNext()) {
            val id = keys.next()
            val requests = users.optJSONObject(id)?.optInt("requests") ?: 0
            if (requests > bestRequests) {
                bestUser = id
                bestRequests = requests
            }
        }
        val topTrack = topEntry(stats.optJSONObject("tracks"))
        val topArtist = topEntry(stats.optJSONObject("artists"))
        MusicServerStats(
            topRequesterId = bestUser,
            topRequesterRequests = bestRequests,
            topTrack = topTrack?.first,
            topTrackPlays = topTrack?.second ?: 0,
            topArtist = topArtist?.first,
            topArtistPlays = topArtist?.second ?: 0
        )
    }

    private fun increment(parent: JSONObject, bucketName: String, key: String) {
        if (key.isBlank()) return
        val bucket = parent.optJSONObject(bucketName) ?: JSONObject().also { parent.put(bucketName, it) }
        bucket.put(key.take(160), bucket.optInt(key) + 1)
    }

    private fun topKey(bucket: JSONObject?): String? = topEntry(bucket)?.first

    private fun topEntry(bucket: JSONObject?): Pair<String, Int>? {
        bucket ?: return null
        val iterator = bucket.keys()
        var best: Pair<String, Int>? = null
        while (iterator.hasNext()) {
            val key = iterator.next()
            val value = bucket.optInt(key)
            if (best == null || value > best.second) best = key to value
        }
        return best
    }

    private fun userPlaylists(guild: JSONObject, userId: String): JSONObject {
        val root = guild.optJSONObject("playlists") ?: JSONObject().also { guild.put("playlists", it) }
        return root.optJSONObject(userId) ?: JSONObject().also { root.put(userId, it) }
    }

    private fun user(root: JSONObject, userId: String): JSONObject {
        val users = root.optJSONObject("users") ?: JSONObject().also { root.put("users", it) }
        return users.optJSONObject(userId) ?: JSONObject().also { users.put(userId, it) }
    }

    private fun guild(root: JSONObject, guildId: String): JSONObject {
        val guilds = root.optJSONObject("guilds") ?: JSONObject().also { root.put("guilds", it) }
        return guilds.optJSONObject(guildId) ?: JSONObject().also { guilds.put(guildId, it) }
    }

    private fun readRoot(): JSONObject = runCatching {
        file.openRead().bufferedReader(Charsets.UTF_8).use { JSONObject(it.readText()) }
    }.getOrElse {
        JSONObject().put("guilds", JSONObject()).put("users", JSONObject())
    }

    private fun writeRoot(root: JSONObject) {
        val stream: FileOutputStream = file.startWrite()
        try {
            stream.write(root.toString().toByteArray(Charsets.UTF_8))
            stream.fd.sync()
            file.finishWrite(stream)
        } catch (error: Exception) {
            file.failWrite(stream)
            throw error
        }
    }

    private fun isValidPrefix(value: String): Boolean =
        value.length in 1..3 && value.none { it.isLetterOrDigit() || it.isWhitespace() || it in "/@#<>`" }

    private fun normalizePlaylistName(name: String): String {
        val key = name.trim().lowercase()
        require(key.isNotBlank() && key.length <= 50) { "Nama playlist mesti 1 hingga 50 aksara." }
        return key
    }

    private fun MusicTrack.toJson(): JSONObject = JSONObject()
        .put("id", id)
        .put("url", url)
        .put("title", title)
        .put("duration", durationSeconds)
        .put("thumbnail", thumbnail)
        .put("author", author)
        .put("source", source)
        .put("album", album)
        .put("year", year)
        .put("bitrate", bitrate)
        .put("requesterId", requesterId)
        .put("requestId", requestId)

    private fun JSONObject.toTrack(): MusicTrack? {
        val url = optString("url")
        val title = optString("title")
        if (url.isBlank() || title.isBlank()) return null
        return MusicTrack(
            id = optString("id"),
            url = url,
            title = title,
            durationSeconds = optDouble("duration", 0.0).coerceAtLeast(0.0),
            thumbnail = optString("thumbnail").takeIf { it.isNotBlank() },
            author = optString("author", "Unknown"),
            source = optString("source", "YouTube Audio"),
            album = optString("album").takeIf { it.isNotBlank() },
            year = optString("year").takeIf { it.isNotBlank() },
            bitrate = optInt("bitrate").takeIf { it > 0 },
            requesterId = optString("requesterId").takeIf { it.isNotBlank() },
            requestId = optString("requestId").takeIf { it.isNotBlank() }
        )
    }

    private fun MusicSession.toJson(): JSONObject {
        val items = JSONArray()
        queue.take(MAX_SESSION_QUEUE).forEach { items.put(it.toJson()) }
        val json = JSONObject()
            .put("voiceChannelId", voiceChannelId)
            .put("textChannelId", textChannelId)
            .put("queue", items)
            .put("positionSeconds", positionSeconds.coerceAtLeast(0L))
            .put("paused", paused)
            .put("volume", volume.coerceIn(10, 150))
            .put("loop", loop)
            .put("autoplay", autoplay)
            .put("savedAt", System.currentTimeMillis())
        current?.let { json.put("current", it.toJson()) }
        return json
    }

    private fun JSONObject.toSession(): MusicSession? {
        val voiceChannelId = optString("voiceChannelId")
        if (voiceChannelId.isBlank()) return null
        val array = optJSONArray("queue") ?: JSONArray()
        val queue = buildList {
            for (index in 0 until array.length()) {
                array.optJSONObject(index)?.toTrack()?.let(::add)
            }
        }
        return MusicSession(
            voiceChannelId = voiceChannelId,
            textChannelId = optString("textChannelId").takeIf { it.isNotBlank() },
            current = optJSONObject("current")?.toTrack(),
            queue = queue,
            positionSeconds = optLong("positionSeconds").coerceAtLeast(0L),
            paused = optBoolean("paused", false),
            volume = optInt("volume", 70).coerceIn(10, 150),
            loop = optBoolean("loop", false),
            autoplay = optBoolean("autoplay", false)
        )
    }

    private companion object {
        val LOCK = Any()
        const val MAX_HISTORY = 50
        const val MAX_FAVORITES = 100
        const val MAX_PLAYLIST_TRACKS = 100
        const val MAX_SESSION_QUEUE = 100
        val FILTERS = setOf("off", "bass", "nightcore", "vaporwave", "karaoke")
    }
}
