package com.lanzkila.kirinbots.runtime

import android.content.Context
import android.util.AtomicFile
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.io.FileOutputStream

/** Server-scoped config transfer compatible with both Kirin-Bots Windows and KirinBots Android. */
class ServerConfigTransferStore(context: Context) {
    private val filesDir = context.applicationContext.filesDir
    private val exportDir = File(context.applicationContext.cacheDir, "server-config-export")

    fun export(guildId: String): File {
        require(ID_PATTERN.matches(guildId)) { "Invalid Discord server ID." }
        if (!exportDir.exists() && !exportDir.mkdirs()) {
            throw IllegalStateException("Unable to create config export folder.")
        }

        val sections = JSONObject()
        val extras = JSONObject()
        for (name in ALLOWED_FILES) {
            val file = File(filesDir, name)
            if (!file.isFile) continue
            val root = runCatching { JSONObject(file.readText(Charsets.UTF_8)) }.getOrNull() ?: continue
            val section = root.optJSONObject("guilds")?.optJSONObject(guildId)
            if (section != null) sections.put(name, JSONObject(section.toString()))

            val filtered = JSONObject()
            val keys = root.keys()
            while (keys.hasNext()) {
                val key = keys.next()
                if (key == "guilds") continue
                val array = root.optJSONArray(key) ?: continue
                val scoped = JSONArray()
                for (index in 0 until array.length()) {
                    val item = array.optJSONObject(index) ?: continue
                    if (item.optString("guildId") == guildId) scoped.put(JSONObject(item.toString()))
                }
                if (scoped.length() > 0) filtered.put(key, scoped)
            }
            if (filtered.length() > 0) extras.put(name, filtered)
        }

        // Keep the Android-native sections and include the Windows v1 field names as well.
        val bot = sections.optJSONObject("bot-data.json") ?: JSONObject()
        val music = sections.optJSONObject("music-data.json") ?: JSONObject()
        val community = sections.optJSONObject("community-data.json") ?: JSONObject()
        val advanced = sections.optJSONObject("advanced-data.json") ?: JSONObject()
        val rss = sections.optJSONObject("rss-feed-data.json") ?: JSONObject()
        val coreSettings = bot.optJSONObject("settings") ?: JSONObject()
        val musicSettings = music.optJSONObject("settings") ?: JSONObject()

        val featureSettings = JSONObject()
        listOf("suggestionChannelId", "ticketCategoryId").forEach { key ->
            if (community.has(key)) featureSettings.put(key, community.opt(key))
        }
        featureSettings.put("automod", community.optJSONObject("automod") ?: JSONObject())
        val windowsRoleMenus = JSONObject()
        val androidRoleMenus = community.optJSONObject("roleMenus") ?: JSONObject()
        val roleKeys = androidRoleMenus.keys()
        while (roleKeys.hasNext()) {
            val messageId = roleKeys.next()
            val roles = androidRoleMenus.optJSONArray(messageId) ?: continue
            windowsRoleMenus.put(messageId, JSONObject()
                .put("roles", JSONArray(roles.toString()))
                .put("createdAt", 0L))
        }
        val features = JSONObject()
            .put("settings", featureSettings)
            .put("roleMenus", windowsRoleMenus)

        val legacyFeeds = JSONArray()
        val rssSources = rss.optJSONArray("sources") ?: JSONArray()
        for (index in 0 until rssSources.length()) {
            val item = rssSources.optJSONObject(index) ?: continue
            legacyFeeds.put(JSONObject()
                .put("url", item.optString("url"))
                .put("channelId", item.optString("channelId"))
                .put("roleId", item.optString("roleId")))
        }
        val windowsAdvanced = JSONObject()
            .put("aiChannelId", advanced.optString("aiChannelId").takeIf { it.isNotBlank() } ?: JSONObject.NULL)
            .put("tempCreatorId", advanced.optString("tempCreatorId").takeIf { it.isNotBlank() } ?: JSONObject.NULL)
            .put("feeds", legacyFeeds)
            .put("anime", JSONObject.NULL)
            .put("malNews", JSONObject.NULL)
            .put("social", JSONArray())

        val payload = JSONObject()
            .put("format", "kirin-bot-config")
            .put("version", 2)
            .put("sourcePlatform", "KirinBots Android")
            .put("guildId", guildId)
            .put("createdAt", System.currentTimeMillis())
            .put("exportedAt", java.time.Instant.now().toString())
            .put("core", JSONObject(coreSettings.toString()))
            .put("music", JSONObject(musicSettings.toString()))
            .put("features", features)
            .put("advanced", windowsAdvanced)
            .put("sections", sections)
            .put("extras", extras)
            .put("excluded", "Discord token, Gemini/Twitch/Telegram credentials, Android Keystore, personal watchlists, cache and media")
        val target = File(exportDir, "kirin-config-" + guildId + "-" + System.currentTimeMillis() + ".json")
        target.writeText(payload.toString(2), Charsets.UTF_8)
        return target
    }

    /** Stable cloud snapshot. MAL News remains on its dedicated lease/snapshot endpoint. */
    fun snapshot(guildId: String): JSONObject {
        val file = export(guildId)
        return try {
            JSONObject(file.readText(Charsets.UTF_8)).also { payload ->
                payload.optJSONObject("sections")?.remove("mal-news-data.json")
                payload.optJSONObject("extras")?.remove("mal-news-data.json")
                payload.optJSONObject("extras")?.remove("telegram-bridge-data.json")
                listOf("core", "music", "features", "advanced", "createdAt", "exportedAt").forEach(payload::remove)
            }
        } finally {
            file.delete()
        }
    }

    /** Guild IDs with saved app data, including modules not currently enabled in Discord. */
    fun guildIds(): Set<String> {
        val result = linkedSetOf<String>()
        for (name in ALLOWED_FILES) {
            if (name == "mal-news-data.json") continue
            val file = File(filesDir, name)
            if (!file.isFile) continue
            val root = runCatching { JSONObject(file.readText(Charsets.UTF_8)) }.getOrNull() ?: continue
            val guilds = root.optJSONObject("guilds") ?: continue
            val keys = guilds.keys()
            while (keys.hasNext()) keys.next().takeIf(ID_PATTERN::matches)?.let(result::add)
        }
        return result
    }

    fun importSnapshot(guildId: String, payload: JSONObject): Int = import(guildId, payload)

    /** User-wide data and Telegram polling cursor shared independently of guild snapshots. */
    fun globalSnapshot(): JSONObject {
        fun read(name: String): JSONObject {
            val file = File(filesDir, name)
            return runCatching {
                if (file.isFile) JSONObject(file.readText(Charsets.UTF_8)) else JSONObject()
            }.getOrElse { JSONObject() }
        }
        val music = read("music-data.json")
        val watchlists = read("anime-watchlist-data.json")
        val telegram = read("telegram-bridge-data.json")
        val leveling = read("leveling-data.json")
        val telegramState = JSONObject()
            .put("lastUpdateId", if (telegram.has("lastUpdateId")) telegram.opt("lastUpdateId") else JSONObject.NULL)
            .put("seenChats", telegram.optJSONArray("seenChats") ?: JSONArray())
            .put("pending", telegram.optJSONArray("pending") ?: JSONArray())
        return JSONObject()
            .put("format", "kirin-bot-global-state")
            .put("version", 1)
            .put("musicUsers", music.optJSONObject("users") ?: JSONObject())
            .put("watchlists", watchlists.optJSONObject("users") ?: JSONObject())
            .put("nextReminderId", leveling.optLong("nextReminderId", 0L))
            .put("telegram", telegramState)
    }

    /** Imports the already-merged global snapshot; no bot/API credentials are part of it. */
    fun importGlobal(payload: JSONObject): Int {
        require(payload.optString("format") == "kirin-bot-global-state") { "Unsupported global sync format." }
        var imported = 0
        val musicFile = File(filesDir, "music-data.json")
        val musicAtomic = AtomicFile(musicFile)
        val musicRoot = readRoot(musicAtomic, musicFile)
        val incomingMusicUsers = payload.optJSONObject("musicUsers")
        if (incomingMusicUsers != null) {
            val existingUsers = musicRoot.optJSONObject("users") ?: JSONObject()
            val users = JSONObject()
            val keys = incomingMusicUsers.keys()
            while (keys.hasNext()) {
                val userId = keys.next()
                val incoming = incomingMusicUsers.optJSONObject(userId) ?: continue
                val user = existingUsers.optJSONObject(userId)?.let { JSONObject(it.toString()) } ?: JSONObject()
                if (incoming.has("favorites")) user.put("favorites", JSONArray(incoming.optJSONArray("favorites")?.toString() ?: "[]"))
                users.put(userId, user)
            }
            musicRoot.put("users", users)
            writeAtomic(musicAtomic, musicRoot)
            imported++
        }

        val watchlistFile = File(filesDir, "anime-watchlist-data.json")
        val watchlistAtomic = AtomicFile(watchlistFile)
        val watchlistRoot = readRoot(watchlistAtomic, watchlistFile)
        val incomingWatchlists = payload.optJSONObject("watchlists")
        if (incomingWatchlists != null) {
            val users = JSONObject()
            val keys = incomingWatchlists.keys()
            while (keys.hasNext()) {
                val userId = keys.next()
                val incoming = incomingWatchlists.optJSONArray(userId) ?: continue
                users.put(userId, JSONArray(incoming.toString()))
            }
            watchlistRoot.put("users", users)
            writeAtomic(watchlistAtomic, watchlistRoot)
            imported++
        }

        val levelingFile = File(filesDir, "leveling-data.json")
        val levelingAtomic = AtomicFile(levelingFile)
        val levelingRoot = readRoot(levelingAtomic, levelingFile)
        levelingRoot.put("nextReminderId", maxOf(
            levelingRoot.optLong("nextReminderId", 0L),
            payload.optLong("nextReminderId", 0L)
        ))
        writeAtomic(levelingAtomic, levelingRoot)
        imported++

        val telegramFile = File(filesDir, "telegram-bridge-data.json")
        val telegramAtomic = AtomicFile(telegramFile)
        val telegramRoot = readRoot(telegramAtomic, telegramFile)
        val incomingTelegram = payload.optJSONObject("telegram")
        if (incomingTelegram != null) {
            if (incomingTelegram.has("lastUpdateId")) {
                val incoming = if (incomingTelegram.isNull("lastUpdateId")) -1L else incomingTelegram.optLong("lastUpdateId", -1L)
                val existing = if (!telegramRoot.has("lastUpdateId") || telegramRoot.isNull("lastUpdateId")) -1L else telegramRoot.optLong("lastUpdateId", -1L)
                if (incoming >= 0L) telegramRoot.put("lastUpdateId", maxOf(existing, incoming))
            }
            incomingTelegram.optJSONArray("seenChats")?.let { telegramRoot.put("seenChats", JSONArray(it.toString())) }
            incomingTelegram.optJSONArray("pending")?.let { telegramRoot.put("pending", JSONArray(it.toString())) }
            writeAtomic(telegramAtomic, telegramRoot)
            imported++
        }
        return imported
    }

    fun import(guildId: String, payload: JSONObject): Int {
        require(ID_PATTERN.matches(guildId)) { "Invalid Discord server ID." }
        require(payload.optString("format") == "kirin-bot-config") { "Unsupported Kirin Bot config format." }
        val sourceGuild = payload.optString("guildId")
        require(sourceGuild.isBlank() || sourceGuild == guildId) { "Config ini berasal daripada server lain." }

        val sections = payload.optJSONObject("sections")
        if (sections == null) {
            return importWindowsV1(guildId, payload)
        }

        val extras = payload.optJSONObject("extras") ?: JSONObject()
        var imported = 0
        for (name in ALLOWED_FILES) {
            val section = sections.optJSONObject(name)
            val fileExtras = extras.optJSONObject(name)
            if (section == null && fileExtras == null) continue

            val file = File(filesDir, name)
            val atomic = AtomicFile(file)
            val root = readRoot(atomic, file)
            if (section != null) {
                val guilds = root.optJSONObject("guilds") ?: JSONObject().also { root.put("guilds", it) }
                guilds.put(guildId, JSONObject(section.toString()))
            }
            if (fileExtras != null) mergeExtras(root, fileExtras, guildId)
            writeAtomic(atomic, root)
            imported++
        }
        if (imported == 0) throw IllegalArgumentException("Tiada data server yang boleh diimport.")
        return imported
    }

    private fun importWindowsV1(guildId: String, payload: JSONObject): Int {
        require(payload.has("core") || payload.has("music") || payload.has("features") || payload.has("advanced")) {
            "Config Windows tiada bahagian yang boleh diimport."
        }
        var imported = 0

        payload.optJSONObject("core")?.let { core ->
            val path = "bot-data.json"
            val file = File(filesDir, path)
            val atomic = AtomicFile(file)
            val root = readRoot(atomic, file)
            val guild = guildSection(root, guildId)
            val settings = guild.optJSONObject("settings") ?: JSONObject().also { guild.put("settings", it) }
            CORE_KEYS.forEach { key ->
                if (core.has(key) && core.opt(key) != JSONObject.NULL) settings.put(key, core.opt(key))
            }
            writeAtomic(atomic, root)
            imported++
        }

        payload.optJSONObject("music")?.let { musicSettings ->
            val file = File(filesDir, "music-data.json")
            val atomic = AtomicFile(file)
            val root = readRoot(atomic, file)
            val guild = guildSection(root, guildId)
            val settings = guild.optJSONObject("settings") ?: JSONObject().also { guild.put("settings", it) }
            MUSIC_KEYS.forEach { key ->
                if (musicSettings.has(key) && musicSettings.opt(key) != JSONObject.NULL) {
                    settings.put(key, musicSettings.opt(key))
                }
            }
            // Windows historically called this setting idleDisconnectMinutes.
            if (!musicSettings.has("idleMinutes") && musicSettings.has("idleDisconnectMinutes")) {
                settings.put("idleMinutes", musicSettings.optInt("idleDisconnectMinutes", 5))
            }
            writeAtomic(atomic, root)
            imported++
        }

        payload.optJSONObject("features")?.let { features ->
            val file = File(filesDir, "community-data.json")
            val atomic = AtomicFile(file)
            val root = readRoot(atomic, file)
            val guild = guildSection(root, guildId)
            val settings = features.optJSONObject("settings") ?: JSONObject()
            settings.optJSONObject("automod")?.let { automod ->
                val target = guild.optJSONObject("automod") ?: JSONObject().also { guild.put("automod", it) }
                AUTOMOD_KEYS.forEach { key -> if (automod.has(key)) target.put(key, automod.optBoolean(key)) }
            }
            listOf("suggestionChannelId", "ticketCategoryId").forEach { key ->
                if (settings.has(key) && settings.opt(key) != JSONObject.NULL) guild.put(key, settings.opt(key))
            }
            val rawMenus = features.optJSONObject("roleMenus")
            if (rawMenus != null) {
                val menus = guild.optJSONObject("roleMenus") ?: JSONObject().also { guild.put("roleMenus", it) }
                val keys = rawMenus.keys()
                while (keys.hasNext()) {
                    val messageId = keys.next()
                    val entry = rawMenus.optJSONObject(messageId) ?: continue
                    val roles = entry.optJSONArray("roles") ?: continue
                    val normalized = JSONArray()
                    for (index in 0 until roles.length()) {
                        val roleId = roles.optString(index)
                        if (ID_PATTERN.matches(roleId) && normalized.length() < 5) normalized.put(roleId)
                    }
                    if (normalized.length() > 0) menus.put(messageId, normalized)
                }
            }
            writeAtomic(atomic, root)
            imported++
        }

        payload.optJSONObject("advanced")?.let { advanced ->
            val file = File(filesDir, "advanced-data.json")
            val atomic = AtomicFile(file)
            val root = readRoot(atomic, file)
            val guild = guildSection(root, guildId)
            listOf("aiChannelId", "tempCreatorId").forEach { key ->
                val value = advanced.optString(key).takeIf { it.isNotBlank() && it != "null" }
                if (value != null && ID_PATTERN.matches(value)) guild.put(key, value)
            }
            // Preserve unported legacy feed settings for future migrations instead of silently dropping them.
            val legacy = JSONObject()
            listOf("feeds", "anime", "malNews", "social").forEach { key ->
                if (advanced.has(key)) legacy.put(key, advanced.opt(key))
            }
            if (legacy.length() > 0) guild.put("legacyWindowsConfig", legacy)
            writeAtomic(atomic, root)
            imported++
        }
        if (imported == 0) throw IllegalArgumentException("Tiada data Windows yang boleh diimport.")
        return imported
    }

    private fun mergeExtras(root: JSONObject, extras: JSONObject, guildId: String) {
        val keys = extras.keys()
        while (keys.hasNext()) {
            val key = keys.next()
            val importedArray = extras.optJSONArray(key) ?: continue
            val existing = root.optJSONArray(key) ?: JSONArray()
            val merged = JSONArray()
            for (index in 0 until existing.length()) {
                val item = existing.optJSONObject(index) ?: continue
                if (item.optString("guildId") != guildId) merged.put(item)
            }
            for (index in 0 until importedArray.length()) {
                val item = importedArray.optJSONObject(index) ?: continue
                if (item.optString("guildId") == guildId) merged.put(JSONObject(item.toString()))
            }
            root.put(key, merged)
        }
    }

    private fun guildSection(root: JSONObject, guildId: String): JSONObject {
        val guilds = root.optJSONObject("guilds") ?: JSONObject().also { root.put("guilds", it) }
        return guilds.optJSONObject(guildId) ?: JSONObject().also { guilds.put(guildId, it) }
    }

    private fun readRoot(atomic: AtomicFile, file: File): JSONObject = runCatching {
        if (file.isFile) atomic.openRead().bufferedReader(Charsets.UTF_8).use { JSONObject(it.readText()) }
        else JSONObject()
    }.getOrElse { JSONObject() }

    private fun writeAtomic(file: AtomicFile, root: JSONObject) {
        var output: FileOutputStream? = null
        try {
            output = file.startWrite()
            output.write(root.toString().toByteArray(Charsets.UTF_8))
            output.fd.sync()
            file.finishWrite(output)
        } catch (error: Exception) {
            output?.let(file::failWrite)
            throw error
        }
    }

    private companion object {
        val ID_PATTERN = Regex("^[0-9]{17,20}$")
        val CORE_KEYS = setOf("welcomeChannelId", "leaveChannelId", "logChannelId", "errorLogChannelId", "autoRoleId")
        val MUSIC_KEYS = setOf(
            "djMode", "djRoleId", "idleMinutes", "idleDisconnectMinutes", "requestChannelId",
            "twentyFourSeven", "voteSkip", "filter", "karaokeMode", "bass", "mid", "treble",
            "volume", "prefix", "playerColor", "playerColorMode"
        )
        val AUTOMOD_KEYS = setOf("spam", "duplicates", "mentions", "invites", "caps")
        val ALLOWED_FILES = listOf(
            "bot-data.json",
            "community-data.json",
            "leveling-data.json",
            "notification-data.json",
            "anilist-data.json",
            "mal-news-data.json",
            "social-data.json",
            "telegram-bridge-data.json",
            "music-data.json",
            "advanced-data.json",
            "rss-feed-data.json",
            "anime-watchlist-data.json"
        )
    }
}
