package com.lanzkila.kirinbots.runtime

import android.content.Context
import android.util.AtomicFile
import org.json.JSONArray
import org.json.JSONObject
import java.io.ByteArrayInputStream
import java.io.ByteArrayOutputStream
import java.io.File
import java.io.FileOutputStream
import java.nio.ByteBuffer
import java.nio.charset.CodingErrorAction
import java.security.MessageDigest
import java.text.Normalizer
import java.time.Instant
import java.time.temporal.ChronoUnit
import java.util.Locale
import java.util.zip.ZipEntry
import java.util.zip.ZipInputStream
import java.util.zip.ZipOutputStream

data class KirinBackupPreview(
    val sourcePlatform: String,
    val appVersion: String,
    val createdAtUtc: String,
    val stores: List<String>,
    val skippedStores: List<String>,
    val guildCount: Int,
    val userCount: Int
)

data class KirinBackupReceipt(
    val fileName: String,
    val bytes: Int,
    val stores: Int,
    val safetySnapshotPath: String? = null
)

class KirinBackupManager(context: Context) {
    private val appContext = context.applicationContext
    private val filesDir = appContext.filesDir
    private val backupDir = File(filesDir, "data/backups")
    private val supportedStores = setOf("bot", "community", "leveling", "music", "anime_watchlist")

    private data class DecodedBackup(
        val manifest: JSONObject,
        val stores: Map<String, JSONObject>,
        val skipped: List<String>
    )

    fun createBackup(): Pair<ByteArray, KirinBackupReceipt> {
        val stores = collectStores()
        val payloads = linkedMapOf<String, ByteArray>()
        val entries = JSONArray()
        stores.toSortedMap().forEach { (storeId, data) ->
            val path = "data/stores/$storeId.json"
            val bytes = data.toString().toByteArray(Charsets.UTF_8)
            require(bytes.size <= MAX_ENTRY_BYTES) { "Stor $storeId melebihi had 16 MiB." }
            payloads[path] = bytes
            entries.put(JSONObject()
                .put("path", path)
                .put("storeId", storeId)
                .put("schemaVersion", STORE_SCHEMA_VERSION)
                .put("contentType", "application/json")
                .put("size", bytes.size)
                .put("sha256", sha256(bytes))
                .put("required", storeId in REQUIRED_STORES))
        }

        val version = runCatching {
            appContext.packageManager.getPackageInfo(appContext.packageName, 0).versionName
        }.getOrNull().orEmpty().ifBlank { "0.0.0" }
        val manifest = JSONObject()
            .put("format", FORMAT_ID)
            .put("formatVersion", FORMAT_VERSION)
            .put("minimumReaderVersion", FORMAT_VERSION)
            .put("createdAtUtc", Instant.now().truncatedTo(ChronoUnit.MILLIS).toString())
            .put("app", JSONObject().put("name", "Kirin Bots").put("version", version))
            .put("sourcePlatform", "android")
            .put("scope", JSONObject().put("type", "full").put("guildId", JSONObject.NULL))
            .put("compression", "zip-deflate")
            .put("encryption", JSONObject().put("algorithm", "none"))
            .put("entries", entries)

        val archiveFiles = linkedMapOf<String, ByteArray>()
        archiveFiles["manifest.json"] = (manifest.toString(2) + "\n").toByteArray(Charsets.UTF_8)
        archiveFiles.putAll(payloads)
        archiveFiles["checksums.sha256"] = createChecksumFile(archiveFiles)

        val output = ByteArrayOutputStream()
        ZipOutputStream(output, Charsets.UTF_8).use { zip ->
            zip.setLevel(6)
            archiveFiles.forEach { (name, bytes) ->
                zip.putNextEntry(ZipEntry(name))
                zip.write(bytes)
                zip.closeEntry()
            }
        }
        val result = output.toByteArray()
        require(result.size <= MAX_ARCHIVE_BYTES) { "Backup melebihi had 64 MiB." }
        val preview = inspect(result)
        require(preview.stores.containsAll(REQUIRED_STORES)) { "Pengesahan arkib dalaman gagal." }
        val stamp = Instant.now().toString().replace(":", "-").replace(".", "-")
        return result to KirinBackupReceipt("KirinBots-$stamp.kbu", result.size, preview.stores.size)
    }

    fun inspect(bytes: ByteArray): KirinBackupPreview {
        val decoded = decode(bytes)
        val guildIds = linkedSetOf<String>()
        val userIds = linkedSetOf<String>()
        decoded.stores.values.forEach { data ->
            data.optJSONObject("guilds")?.let { guilds ->
                val keys = guilds.keys()
                while (keys.hasNext()) guildIds += keys.next()
            }
            data.optJSONObject("users")?.let { users ->
                val keys = users.keys()
                while (keys.hasNext()) userIds += keys.next()
            }
        }
        return KirinBackupPreview(
            sourcePlatform = decoded.manifest.optString("sourcePlatform"),
            appVersion = decoded.manifest.optJSONObject("app")?.optString("version").orEmpty(),
            createdAtUtc = decoded.manifest.optString("createdAtUtc"),
            stores = decoded.stores.keys.sorted(),
            skippedStores = decoded.skipped,
            guildCount = guildIds.size,
            userCount = userIds.size
        )
    }

    fun restore(bytes: ByteArray): KirinBackupReceipt {
        check(BotRuntimeState.snapshot.value.state == BotConnectionState.STOPPED) {
            "Hentikan bot Android dahulu sebelum memulihkan backup."
        }
        val decoded = decode(bytes)
        require(decoded.manifest.optJSONObject("scope")?.optString("type") == "full") {
            "Android adapter hanya menyokong backup full buat masa ini."
        }
        val plan = linkedMapOf<String, ByteArray>()
        val botName = "bot-data.json"
        if ("bot" in decoded.stores) {
            plan[botName] = applyBotStore(readNative(botName), decoded.stores.getValue("bot"))
                .toString().toByteArray(Charsets.UTF_8)
        }
        if ("community" in decoded.stores) {
            val currentBot = plan[botName]?.let { JSONObject(String(it, Charsets.UTF_8)) } ?: readNative(botName)
            val (community, bot) = applyCommunityStore(
                readNative("community-data.json"), currentBot, decoded.stores.getValue("community")
            )
            plan["community-data.json"] = community.toString().toByteArray(Charsets.UTF_8)
            plan[botName] = bot.toString().toByteArray(Charsets.UTF_8)
        }
        if ("leveling" in decoded.stores) {
            plan["leveling-data.json"] = applyLevelingStore(
                readNative("leveling-data.json"), decoded.stores.getValue("leveling")
            ).toString().toByteArray(Charsets.UTF_8)
        }
        if ("music" in decoded.stores) {
            plan["music-data.json"] = applyMusicStore(
                readNative("music-data.json"), decoded.stores.getValue("music")
            ).toString().toByteArray(Charsets.UTF_8)
        }
        if ("anime_watchlist" in decoded.stores) {
            plan["anime-watchlist-data.json"] = applyWatchlistStore(
                readNative("anime-watchlist-data.json"), decoded.stores.getValue("anime_watchlist")
            ).toString().toByteArray(Charsets.UTF_8)
        }
        require(plan.isNotEmpty()) { "Arkib tidak mempunyai stor yang boleh dipulihkan." }

        if (!backupDir.exists() && !backupDir.mkdirs()) throw IllegalStateException("Tidak dapat menyediakan folder snapshot keselamatan.")
        val snapshot = File(backupDir, "pre-restore-" + System.currentTimeMillis())
        if (!snapshot.mkdirs()) throw IllegalStateException("Tidak dapat menyediakan snapshot sebelum restore.")
        val previous = linkedMapOf<String, ByteArray?>()
        plan.keys.forEach { name ->
            val file = File(filesDir, name)
            val bytesBefore = if (file.isFile) file.readBytes() else null
            previous[name] = bytesBefore
            bytesBefore?.let { bytes ->
                File(snapshot, name).also { it.parentFile?.mkdirs() }.writeBytes(bytes)
            }
        }

        val applied = mutableListOf<String>()
        try {
            plan.forEach { (name, bytes) ->
                writeAtomic(File(filesDir, name), bytes)
                applied += name
            }
        } catch (error: Exception) {
            val rollbackErrors = mutableListOf<String>()
            applied.asReversed().forEach { name ->
                try {
                    val original = previous[name]
                    if (original == null) File(filesDir, name).delete() else writeAtomic(File(filesDir, name), original)
                } catch (rollback: Exception) {
                    rollbackErrors += name + ": " + rollback.message
                }
            }
            val detail = if (rollbackErrors.isEmpty()) {
                "Data asal dipulihkan. Snapshot: " + snapshot.absolutePath
            } else {
                "Rollback tidak lengkap: " + rollbackErrors.joinToString() + ". Snapshot: " + snapshot.absolutePath
            }
            throw IllegalStateException("Restore gagal: " + error.message + ". " + detail, error)
        }
        return KirinBackupReceipt("KirinBackup restore", bytes.size, decoded.stores.size, snapshot.absolutePath)
    }

    private fun collectStores(): Map<String, JSONObject> {
        val bot = readNative("bot-data.json")
        val community = readNative("community-data.json")
        return linkedMapOf(
            "bot" to collectBot(bot),
            "community" to collectCommunity(community, bot),
            "leveling" to collectLeveling(readNative("leveling-data.json")),
            "music" to collectMusic(readNative("music-data.json")),
            "anime_watchlist" to collectWatchlist(readNative("anime-watchlist-data.json"))
        )
    }

    private fun collectBot(root: JSONObject): JSONObject {
        val guilds = JSONObject()
        val source = root.optJSONObject("guilds") ?: JSONObject()
        val ids = source.keys()
        while (ids.hasNext()) {
            val id = ids.next()
            if (!DISCORD_ID.matches(id)) continue
            val guild = source.optJSONObject(id) ?: continue
            guilds.put(id, JSONObject()
                .put("settings", pickObject(guild.optJSONObject("settings"), BOT_SETTINGS))
                .put("warnings", cleanWarnings(guild.optJSONObject("warnings"))))
        }
        return JSONObject().put("guilds", guilds)
    }

    private fun collectCommunity(root: JSONObject, botRoot: JSONObject): JSONObject {
        val guilds = JSONObject()
        val source = root.optJSONObject("guilds") ?: JSONObject()
        val botGuilds = botRoot.optJSONObject("guilds") ?: JSONObject()
        val ids = linkedSetOf<String>()
        listOf(source.keys(), botGuilds.keys()).forEach { keys -> while (keys.hasNext()) ids += keys.next() }
        ids.filter { DISCORD_ID.matches(it) }.forEach { id ->
            val guild = source.optJSONObject(id) ?: JSONObject()
            val bot = botGuilds.optJSONObject(id) ?: JSONObject()
            val communitySettings = JSONObject()
            val rawSettings = guild.optJSONObject("communitySettings") ?: guild.optJSONObject("settings") ?: JSONObject()
            COMMUNITY_SETTINGS.forEach { key ->
                if (rawSettings.has(key) && !rawSettings.isNull(key)) communitySettings.put(key, rawSettings.get(key))
            }
            communitySettings.put("automod", pickObject(guild.optJSONObject("automod") ?: rawSettings.optJSONObject("automod"), AUTOMOD_FIELDS))
            val caseArray = bot.optJSONArray("cases") ?: JSONArray()
            val caseItems = JSONObject()
            var caseCounter = 0
            for (index in 0 until caseArray.length()) {
                val item = caseArray.optJSONObject(index) ?: continue
                val caseId = item.optInt("id", 0)
                if (caseId <= 0) continue
                caseItems.put(caseId.toString(), pickObject(item, CASE_FIELDS).put("id", caseId))
                caseCounter = maxOf(caseCounter, caseId)
            }
            val menus = JSONObject()
            val rawMenus = bot.optJSONObject("roleMenus") ?: JSONObject()
            val menuKeys = rawMenus.keys()
            while (menuKeys.hasNext()) {
                val messageId = menuKeys.next()
                val roles = rawMenus.optJSONArray(messageId) ?: continue
                menus.put(messageId, JSONObject().put("roles", filterIds(roles, 5)).put("createdAt", 0L))
            }
            guilds.put(id, JSONObject()
                .put("settings", communitySettings)
                .put("suggestions", canonicalSuggestions(guild.optJSONObject("suggestions")))
                .put("tickets", canonicalTickets(guild.optJSONObject("tickets")))
                .put("cases", JSONObject().put("counter", caseCounter).put("items", caseItems))
                .put("roleMenus", menus))
        }
        return JSONObject().put("guilds", guilds)
    }

    private fun canonicalSuggestions(source: JSONObject?): JSONObject {
        val input = source ?: JSONObject()
        val items = JSONObject()
        val rawItems = input.optJSONObject("items") ?: JSONObject()
        val keys = rawItems.keys()
        while (keys.hasNext()) {
            val id = keys.next()
            val item = rawItems.optJSONObject(id) ?: continue
            items.put(
                id,
                pickObject(item, listOf("id", "status", "createdAt", "updatedAt", "authorId", "authorTag", "text", "channelId", "messageId"))
                    .put("up", copyArray(item.optJSONArray("upVotes")))
                    .put("down", copyArray(item.optJSONArray("downVotes")))
            )
        }
        return JSONObject()
            .put("counter", input.optLong("counter").coerceAtLeast(0L))
            .put("items", items)
    }

    private fun canonicalTickets(source: JSONObject?): JSONObject {
        val input = source ?: JSONObject()
        val channels = JSONObject()
        val rawChannels = input.optJSONObject("channels") ?: JSONObject()
        val keys = rawChannels.keys()
        while (keys.hasNext()) {
            val channelId = keys.next()
            val item = rawChannels.optJSONObject(channelId) ?: continue
            channels.put(channelId, pickObject(item, listOf("id", "userId", "channelId", "openedAt", "status")))
        }
        return JSONObject()
            .put("counter", input.optLong("counter").coerceAtLeast(0L))
            .put("channels", channels)
            .put("users", copyObject(input.optJSONObject("users")))
    }

    private fun nativeSuggestions(source: JSONObject?): JSONObject {
        val input = source ?: JSONObject()
        val items = JSONObject()
        val rawItems = input.optJSONObject("items") ?: JSONObject()
        val keys = rawItems.keys()
        while (keys.hasNext()) {
            val id = keys.next()
            val item = rawItems.optJSONObject(id) ?: continue
            items.put(
                id,
                pickObject(item, listOf("id", "status", "createdAt", "updatedAt", "authorId", "authorTag", "text", "channelId", "messageId"))
                    .put("upVotes", copyArray(item.optJSONArray("up")))
                    .put("downVotes", copyArray(item.optJSONArray("down")))
            )
        }
        return JSONObject()
            .put("counter", input.optLong("counter").coerceAtLeast(0L))
            .put("items", items)
    }

    private fun collectLeveling(root: JSONObject): JSONObject {
        val guilds = JSONObject()
        val source = root.optJSONObject("guilds") ?: JSONObject()
        val ids = source.keys()
        while (ids.hasNext()) {
            val guildId = ids.next()
            if (!DISCORD_ID.matches(guildId)) continue
            val guild = source.optJSONObject(guildId) ?: continue
            val users = JSONObject()
            val rawUsers = guild.optJSONObject("users") ?: JSONObject()
            val userKeys = rawUsers.keys()
            while (userKeys.hasNext()) {
                val userId = userKeys.next()
                if (!DISCORD_ID.matches(userId)) continue
                val user = rawUsers.optJSONObject(userId) ?: continue
                users.put(userId, JSONObject()
                    .put("xp", user.optLong("xp").coerceAtLeast(0L))
                    .put("chatXp", user.optLong("chatXp").coerceAtLeast(0L))
                    .put("voiceXp", user.optLong("voiceXp").coerceAtLeast(0L))
                    .put("lastChatAt", user.optLong("lastChatAt").coerceAtLeast(0L)))
            }
            val rewards = JSONArray()
            val rawRewards = guild.optJSONArray("rewardRoles") ?: JSONArray()
            for (index in 0 until rawRewards.length()) {
                val reward = rawRewards.optJSONObject(index) ?: continue
                val level = reward.optInt("level", 0)
                val roleId = reward.optString("roleId")
                if (level > 0 && DISCORD_ID.matches(roleId)) {
                    rewards.put(JSONObject().put("level", level).put("roleId", roleId).put("roleName", reward.optString("roleName").take(100)))
                }
            }
            val reminders = JSONArray()
            val rawReminders = guild.optJSONArray("reminders") ?: JSONArray()
            for (index in 0 until minOf(rawReminders.length(), 10000)) {
                val reminder = rawReminders.optJSONObject(index) ?: continue
                val userId = reminder.optString("userId")
                val channelId = reminder.optString("channelId")
                val dueAt = reminder.optLong("dueAt", 0L)
                if (DISCORD_ID.matches(userId) && DISCORD_ID.matches(channelId) && dueAt > 0L) {
                    reminders.put(JSONObject()
                        .put("userId", userId)
                        .put("channelId", channelId)
                        .put("text", reminder.optString("text").take(1000))
                        .put("dueAt", dueAt))
                }
            }
            guilds.put(
                guildId,
                JSONObject()
                    .put("users", users)
                    .put("rewardRoles", rewards)
                    .put("stats", pickObject(guild.optJSONObject("stats"), listOf("messages", "voiceMinutes")))
                    .put("reminders", reminders)
            )
        }
        return JSONObject().put("guilds", guilds)
    }

    private fun collectMusic(root: JSONObject): JSONObject {
        val guilds = JSONObject()
        val source = root.optJSONObject("guilds") ?: JSONObject()
        val ids = source.keys()
        while (ids.hasNext()) {
            val id = ids.next()
            if (!DISCORD_ID.matches(id)) continue
            val guild = source.optJSONObject(id) ?: continue
            guilds.put(id, JSONObject()
                .put("settings", cleanMusicSettings(guild.optJSONObject("settings")))
                .put("history", cleanTracks(guild.optJSONArray("history"), 500))
                .put("playlists", cleanPlaylists(guild.optJSONObject("playlists")?.optJSONObject("users")))
                .put("stats", cleanMusicStats(guild.optJSONObject("stats"))))
        }
        val users = JSONObject()
        val rawUsers = root.optJSONObject("users") ?: JSONObject()
        val userKeys = rawUsers.keys()
        while (userKeys.hasNext()) {
            val userId = userKeys.next()
            if (!DISCORD_ID.matches(userId)) continue
            users.put(userId, JSONObject().put("favorites", cleanTracks(rawUsers.optJSONObject(userId)?.optJSONArray("favorites"), 100)))
        }
        return JSONObject().put("guilds", guilds).put("users", users)
    }

    private fun collectWatchlist(root: JSONObject): JSONObject {
        val users = JSONObject()
        val source = root.optJSONObject("users") ?: JSONObject()
        val ids = source.keys()
        while (ids.hasNext()) {
            val userId = ids.next()
            if (!DISCORD_ID.matches(userId)) continue
            val rawUser = source.opt(userId)
            val rawList = when (rawUser) {
                is JSONArray -> rawUser
                is JSONObject -> {
                    val watchlist = rawUser.optJSONObject("watchlist") ?: JSONObject()
                    JSONArray().also { array ->
                        val keys = watchlist.keys()
                        while (keys.hasNext()) watchlist.optJSONObject(keys.next())?.let(array::put)
                    }
                }
                else -> JSONArray()
            }
            users.put(userId, cleanWatchItems(rawList))
        }
        return JSONObject().put("users", users)
    }

    private fun decode(input: ByteArray): DecodedBackup {
        require(input.isNotEmpty() && input.size <= MAX_ARCHIVE_BYTES) { "Saiz arkib tidak sah atau melebihi 64 MiB." }
        val files = linkedMapOf<String, ByteArray>()
        var total = 0L
        var count = 0
        ZipInputStream(ByteArrayInputStream(input), Charsets.UTF_8).use { zip ->
            while (true) {
                val entry = zip.nextEntry ?: break
                count++
                require(count <= MAX_ARCHIVE_ENTRIES) { "Arkib mempunyai terlalu banyak fail." }
                require(!entry.isDirectory && validArchivePath(entry.name)) { "Laluan ZIP tidak selamat: " + entry.name }
                require(!files.containsKey(entry.name)) { "Arkib mempunyai laluan pendua: " + entry.name }
                val output = ByteArrayOutputStream()
                val buffer = ByteArray(DEFAULT_BUFFER_SIZE)
                var entrySize = 0
                while (true) {
                    val read = zip.read(buffer)
                    if (read < 0) break
                    entrySize += read
                    total += read
                    require(entrySize <= MAX_ENTRY_BYTES && total <= MAX_TOTAL_BYTES) { "Arkib melebihi had saiz." }
                    output.write(buffer, 0, read)
                }
                files[entry.name] = output.toByteArray()
                zip.closeEntry()
            }
        }
        val manifestBytes = files["manifest.json"] ?: error("manifest.json tiada.")
        val checksumBytes = files["checksums.sha256"] ?: error("checksums.sha256 tiada.")
        val manifest = JSONObject(decodeUtf8(manifestBytes, "manifest.json"))
        validateManifest(manifest)
        val expectedFiles = linkedSetOf("manifest.json", "checksums.sha256")
        if ("metadata/readme.txt" in files) expectedFiles += "metadata/readme.txt"
        val data = linkedMapOf<String, JSONObject>()
        val skipped = mutableListOf<String>()
        val seenIds = mutableSetOf<String>()
        val entries = manifest.getJSONArray("entries")
        for (index in 0 until entries.length()) {
            val entry = entries.getJSONObject(index)
            val storeId = entry.getString("storeId")
            require(seenIds.add(storeId)) { "Store ID pendua." }
            val archivePath = entry.getString("path")
            require(archivePath == "data/stores/$storeId.json") { "Laluan stor tidak sepadan dengan ID." }
            val payload = files[archivePath] ?: error("Payload $archivePath tiada.")
            expectedFiles += archivePath
            require(payload.size.toLong() == entry.getLong("size")) { "Saiz payload tidak sepadan: " + storeId }
            require(sha256(payload) == entry.getString("sha256")) { "SHA-256 payload tidak sepadan: " + storeId }
            val schema = entry.getInt("schemaVersion")
            if (storeId !in supportedStores || schema != STORE_SCHEMA_VERSION) {
                if (entry.getBoolean("required")) error("Stor wajib tidak disokong: " + storeId + " v" + schema)
                skipped += storeId
            } else {
                data[storeId] = JSONObject(decodeUtf8(payload, archivePath))
            }
        }
        require(files.keys == expectedFiles) { "Arkib mempunyai fail tidak diisytiharkan." }
        verifyChecksums(checksumBytes, files)
        REQUIRED_STORES.forEach { require(it in data) { "Stor wajib tiada: " + it } }
        return DecodedBackup(manifest, data, skipped)
    }

    private fun validateManifest(manifest: JSONObject) {
        require(manifest.optString("format") == FORMAT_ID) { "Format KirinBackup tidak dikenali." }
        require(manifest.optInt("formatVersion") == FORMAT_VERSION) { "Versi KirinBackup tidak disokong." }
        require(manifest.optInt("minimumReaderVersion") <= FORMAT_VERSION) { "Reader KirinBackup terlalu lama." }
        require(manifest.optString("sourcePlatform") in setOf("android", "windows")) { "Platform sumber tidak sah." }
        require(manifest.optString("compression") == "zip-deflate") { "Compression tidak disokong." }
        require(manifest.optJSONObject("encryption")?.optString("algorithm") == "none") { "Encryption tidak disokong." }
        val scope = manifest.optJSONObject("scope") ?: error("Scope manifest tiada.")
        require(scope.optString("type") == "full" && scope.isNull("guildId")) { "Hanya backup full disokong." }
        require(runCatching { Instant.parse(manifest.optString("createdAtUtc")) }.isSuccess) { "Tarikh manifest tidak sah." }
        val app = manifest.optJSONObject("app") ?: error("Metadata app tiada.")
        require(app.optString("name").isNotBlank() && app.optString("version").isNotBlank()) { "Metadata app tidak lengkap." }
        val count = manifest.optJSONArray("entries")?.length() ?: 0
        require(count in 1..MAX_MANIFEST_ENTRIES) { "Senarai entries manifest tidak sah." }
    }

    private fun verifyChecksums(bytes: ByteArray, files: Map<String, ByteArray>) {
        val text = decodeUtf8(bytes, "checksums.sha256")
        require(text.endsWith("\n") && !text.contains('\r')) { "Line ending checksum tidak sah." }
        val rows = text.dropLast(1).split('\n')
        val hashes = linkedMapOf<String, String>()
        var previous = ""
        rows.forEach { row ->
            val split = row.indexOf("  ")
            require(split == 64) { "Baris checksum tidak sah." }
            val hash = row.substring(0, split)
            val name = row.substring(split + 2)
            require(hash.matches(Regex("[a-f0-9]{64}")) && validArchivePath(name)) { "Nilai checksum tidak sah." }
            require(name > previous && name != "checksums.sha256") { "Checksum tidak unik atau tidak tersusun." }
            hashes[name] = hash
            previous = name
        }
        val names = files.keys.filter { it != "checksums.sha256" }.sorted()
        require(hashes.keys.toList() == names) { "Checksum tidak meliputi semua fail." }
        names.forEach { require(sha256(files.getValue(it)) == hashes[it]) { "Checksum gagal: " + it } }
    }

    private fun applyBotStore(current: JSONObject, data: JSONObject): JSONObject {
        val result = copyObject(current)
        val guilds = result.optJSONObject("guilds") ?: JSONObject().also { result.put("guilds", it) }
        val incomingGuilds = data.optJSONObject("guilds") ?: JSONObject()
        val oldKeys = guilds.keys().asSequence().toList()
        oldKeys.forEach { id ->
            val guild = guilds.optJSONObject(id) ?: return@forEach
            guild.optJSONObject("settings")?.let { settings -> BOT_SETTINGS.forEach(settings::remove) }
            guild.remove("warnings")
        }
        val ids = incomingGuilds.keys()
        while (ids.hasNext()) {
            val guildId = ids.next()
            if (!DISCORD_ID.matches(guildId)) continue
            val incoming = incomingGuilds.optJSONObject(guildId) ?: continue
            val guild = guilds.optJSONObject(guildId) ?: JSONObject().also { guilds.put(guildId, it) }
            val settings = guild.optJSONObject("settings") ?: JSONObject().also { guild.put("settings", it) }
            replaceAllowed(settings, incoming.optJSONObject("settings"), BOT_SETTINGS)
            guild.put("warnings", cleanWarnings(incoming.optJSONObject("warnings")))
        }
        return result
    }

    private fun applyCommunityStore(current: JSONObject, currentBot: JSONObject, data: JSONObject): Pair<JSONObject, JSONObject> {
        val communityRoot = copyObject(current)
        val botRoot = copyObject(currentBot)
        val communityGuilds = communityRoot.optJSONObject("guilds") ?: JSONObject().also { communityRoot.put("guilds", it) }
        val botGuilds = botRoot.optJSONObject("guilds") ?: JSONObject().also { botRoot.put("guilds", it) }
        communityGuilds.keys().asSequence().toList().forEach { id ->
            val guild = communityGuilds.optJSONObject(id) ?: return@forEach
            guild.optJSONObject("communitySettings")?.let { settings -> COMMUNITY_SETTINGS.forEach(settings::remove) }
            guild.remove("automod")
            guild.remove("suggestions")
            guild.remove("tickets")
        }
        botGuilds.keys().asSequence().toList().forEach { id ->
            val guild = botGuilds.optJSONObject(id) ?: return@forEach
            guild.remove("cases")
            guild.remove("caseCounter")
            guild.remove("roleMenus")
        }

        val incomingGuilds = data.optJSONObject("guilds") ?: JSONObject()
        val ids = incomingGuilds.keys()
        while (ids.hasNext()) {
            val guildId = ids.next()
            if (!DISCORD_ID.matches(guildId)) continue
            val incoming = incomingGuilds.optJSONObject(guildId) ?: continue
            val guild = communityGuilds.optJSONObject(guildId) ?: JSONObject().also { communityGuilds.put(guildId, it) }
            val settings = guild.optJSONObject("communitySettings") ?: JSONObject().also { guild.put("communitySettings", it) }
            replaceAllowed(settings, incoming.optJSONObject("settings"), COMMUNITY_SETTINGS)
            guild.put("automod", pickObject(incoming.optJSONObject("settings")?.optJSONObject("automod"), AUTOMOD_FIELDS))
            guild.put("suggestions", nativeSuggestions(incoming.optJSONObject("suggestions")))
            guild.put("tickets", copyObject(incoming.optJSONObject("tickets")))

            val botGuild = botGuilds.optJSONObject(guildId) ?: JSONObject().also { botGuilds.put(guildId, it) }
            val cases = incoming.optJSONObject("cases") ?: JSONObject()
            val caseItems = cases.optJSONObject("items") ?: JSONObject()
            val caseArray = JSONArray()
            val caseKeys = caseItems.keys()
            var maxCaseId = 0
            while (caseKeys.hasNext()) {
                val key = caseKeys.next()
                val item = caseItems.optJSONObject(key) ?: continue
                val id = item.optInt("id", key.toIntOrNull() ?: 0)
                if (id <= 0) continue
                caseArray.put(pickObject(item, CASE_FIELDS).put("id", id))
                maxCaseId = maxOf(maxCaseId, id)
            }
            botGuild.put("cases", caseArray)
            botGuild.put("caseCounter", maxOf(cases.optInt("counter", 0), maxCaseId))
            val menus = JSONObject()
            val roleMenus = incoming.optJSONObject("roleMenus") ?: JSONObject()
            val menuKeys = roleMenus.keys()
            while (menuKeys.hasNext()) {
                val messageId = menuKeys.next()
                val item = roleMenus.optJSONObject(messageId) ?: continue
                menus.put(messageId, filterIds(item.optJSONArray("roles"), 5))
            }
            botGuild.put("roleMenus", menus)
        }
        return communityRoot to botRoot
    }

    private fun applyLevelingStore(current: JSONObject, data: JSONObject): JSONObject {
        val result = copyObject(current)
        val guilds = result.optJSONObject("guilds") ?: JSONObject().also { result.put("guilds", it) }
        val incomingGuilds = data.optJSONObject("guilds") ?: JSONObject()
        val restoredGuildIds = incomingGuilds.keys().asSequence().toSet()
        guilds.keys().asSequence().toList().forEach { guildId ->
            val guild = guilds.optJSONObject(guildId) ?: return@forEach
            val users = guild.optJSONObject("users") ?: JSONObject()
            users.keys().asSequence().toList().forEach { userId ->
                val user = users.optJSONObject(userId) ?: return@forEach
                LEVEL_USER_FIELDS.forEach(user::remove)
            }
            guild.optJSONObject("stats")?.let { stats ->
                listOf("messages", "voiceMinutes").forEach(stats::remove)
            }
            guild.remove("rewardRoles")
            if (guildId in restoredGuildIds) guild.remove("reminders")
        }

        var nextReminderId = result.optLong("nextReminderId", 0L).coerceAtLeast(0L)
        val ids = incomingGuilds.keys()
        while (ids.hasNext()) {
            val guildId = ids.next()
            if (!DISCORD_ID.matches(guildId)) continue
            val incoming = incomingGuilds.optJSONObject(guildId) ?: continue
            val guild = guilds.optJSONObject(guildId) ?: JSONObject().also { guilds.put(guildId, it) }
            val users = guild.optJSONObject("users") ?: JSONObject().also { guild.put("users", it) }
            val incomingUsers = incoming.optJSONObject("users") ?: JSONObject()
            val userKeys = incomingUsers.keys()
            while (userKeys.hasNext()) {
                val userId = userKeys.next()
                if (!DISCORD_ID.matches(userId)) continue
                val user = incomingUsers.optJSONObject(userId) ?: continue
                users.put(userId, pickObject(user, LEVEL_USER_FIELDS))
            }
            guild.put("rewardRoles", copyArray(incoming.optJSONArray("rewardRoles")))

            val reminders = JSONArray()
            val rawReminders = incoming.optJSONArray("reminders") ?: JSONArray()
            for (index in 0 until minOf(rawReminders.length(), 10000)) {
                val item = rawReminders.optJSONObject(index) ?: continue
                val userId = item.optString("userId")
                val channelId = item.optString("channelId")
                val dueAt = item.optLong("dueAt", 0L)
                if (!DISCORD_ID.matches(userId) || !DISCORD_ID.matches(channelId) || dueAt <= 0L) continue
                val incomingId = item.optLong("id", 0L)
                val reminderId = if (incomingId > nextReminderId) incomingId else {
                    nextReminderId += 1L
                    nextReminderId
                }
                nextReminderId = maxOf(nextReminderId, reminderId)
                reminders.put(JSONObject()
                    .put("id", reminderId)
                    .put("channelId", channelId)
                    .put("userId", userId)
                    .put("text", item.optString("text").take(1000))
                    .put("dueAt", dueAt))
            }
            guild.put("reminders", reminders)
            val stats = guild.optJSONObject("stats") ?: JSONObject().also { guild.put("stats", it) }
            replaceAllowed(stats, incoming.optJSONObject("stats"), listOf("messages", "voiceMinutes"))
        }
        result.put("nextReminderId", nextReminderId)
        return result
    }

    private fun applyMusicStore(current: JSONObject, data: JSONObject): JSONObject {
        val result = copyObject(current)
        val guilds = result.optJSONObject("guilds") ?: JSONObject().also { result.put("guilds", it) }
        val users = result.optJSONObject("users") ?: JSONObject().also { result.put("users", it) }
        guilds.keys().asSequence().toList().forEach { id ->
            val guild = guilds.optJSONObject(id) ?: return@forEach
            guild.optJSONObject("settings")?.let { settings -> MUSIC_SETTINGS.forEach(settings::remove) }
            guild.remove("history")
            guild.remove("playlists")
            guild.remove("stats")
        }
        users.keys().asSequence().toList().forEach { id ->
            users.optJSONObject(id)?.remove("favorites")
        }
        val incomingGuilds = data.optJSONObject("guilds") ?: JSONObject()
        val ids = incomingGuilds.keys()
        while (ids.hasNext()) {
            val guildId = ids.next()
            if (!DISCORD_ID.matches(guildId)) continue
            val incoming = incomingGuilds.optJSONObject(guildId) ?: continue
            val guild = guilds.optJSONObject(guildId) ?: JSONObject().also { guilds.put(guildId, it) }
            val settings = guild.optJSONObject("settings") ?: JSONObject().also { guild.put("settings", it) }
            replaceAllowed(settings, incoming.optJSONObject("settings"), MUSIC_SETTINGS)
            guild.put("history", cleanTracks(incoming.optJSONArray("history"), 500))
            guild.put(
                "playlists",
                JSONObject().put("users", cleanPlaylists(incoming.optJSONObject("playlists")))
            )
            guild.put("stats", copyObject(incoming.optJSONObject("stats")))
        }
        val incomingUsers = data.optJSONObject("users") ?: JSONObject()
        val userKeys = incomingUsers.keys()
        while (userKeys.hasNext()) {
            val userId = userKeys.next()
            if (!DISCORD_ID.matches(userId)) continue
            val incoming = incomingUsers.optJSONObject(userId) ?: continue
            val user = users.optJSONObject(userId) ?: JSONObject().also { users.put(userId, it) }
            user.put("favorites", cleanTracks(incoming.optJSONArray("favorites"), 100))
        }
        return result
    }

    private fun applyWatchlistStore(current: JSONObject, data: JSONObject): JSONObject {
        val result = copyObject(current)
        val users = JSONObject()
        val incoming = data.optJSONObject("users") ?: JSONObject()
        val ids = incoming.keys()
        while (ids.hasNext()) {
            val userId = ids.next()
            if (DISCORD_ID.matches(userId)) users.put(userId, cleanWatchItems(incoming.optJSONArray(userId)))
        }
        result.put("users", users)
        return result
    }

    private fun cleanWarnings(source: JSONObject?): JSONObject {
        val result = JSONObject()
        val keys = source?.keys() ?: return result
        while (keys.hasNext()) {
            val userId = keys.next()
            if (!DISCORD_ID.matches(userId)) continue
            val warnings = source.optJSONArray(userId) ?: JSONArray()
            val clean = JSONArray()
            for (index in 0 until minOf(warnings.length(), 1000)) {
                val item = warnings.optJSONObject(index) ?: continue
                clean.put(pickObject(item, WARNING_FIELDS))
            }
            result.put(userId, clean)
        }
        return result
    }

    private fun cleanMusicSettings(source: JSONObject?): JSONObject {
        val result = pickObject(source, MUSIC_SETTINGS)
        source?.optJSONObject("equalizer")?.let { result.put("equalizer", pickObject(it, listOf("bass", "mid", "treble"))) }
        return result
    }

    private fun cleanMusicStats(source: JSONObject?): JSONObject {
        val result = JSONObject()
        listOf("users", "tracks", "artists").forEach { key ->
            source?.optJSONObject(key)?.let { result.put(key, copyObject(it)) }
        }
        return result
    }

    private fun cleanTracks(source: JSONArray?, max: Int): JSONArray {
        val result = JSONArray()
        if (source == null) return result
        for (index in 0 until minOf(source.length(), max)) {
            val item = source.optJSONObject(index) ?: continue
            val url = item.optString("url")
            if ((!url.startsWith("http://") && !url.startsWith("https://")) || item.optString("title").isBlank()) continue
            val clean = pickObject(item, TRACK_FIELDS)
            clean.put("duration", item.optDouble("duration", item.optDouble("durationSeconds", 0.0)).coerceAtLeast(0.0))
            clean.put("requesterId", item.optString("requesterId", item.optString("requester")).take(32))
            result.put(clean)
        }
        return result
    }

    private fun cleanPlaylists(source: JSONObject?): JSONObject {
        val result = JSONObject()
        if (source == null) return result
        val users = source.keys()
        while (users.hasNext()) {
            val userId = users.next()
            if (!DISCORD_ID.matches(userId)) continue
            val raw = source.optJSONObject(userId) ?: continue
            val bucket = JSONObject()
            val names = raw.keys()
            while (names.hasNext()) {
                val name = names.next()
                val item = raw.optJSONObject(name) ?: continue
                val tracks = cleanTracks(item.optJSONArray("tracks"), 100)
                if (tracks.length() == 0) continue
                bucket.put(name.take(80), JSONObject()
                    .put("name", item.optString("name", name).take(80))
                    .put("savedAt", item.optLong("savedAt").coerceAtLeast(0L))
                    .put("tracks", tracks))
            }
            result.put(userId, bucket)
        }
        return result
    }

    private fun cleanWatchItems(source: JSONArray?): JSONArray {
        val result = JSONArray()
        if (source == null) return result
        for (index in 0 until minOf(source.length(), 500)) {
            val item = source.optJSONObject(index) ?: continue
            val id = item.optInt("id", 0)
            if (id <= 0) continue
            result.put(JSONObject()
                .put("id", id)
                .put("title", item.optString("title").take(200))
                .put("url", item.optString("url").take(2048))
                .put("status", item.optString("status", "PLANNING").take(20))
                .put("averageScore", item.optInt("averageScore").coerceIn(0, 100))
                .put("savedAt", item.optLong("savedAt").coerceAtLeast(0L))
                .put("updatedAt", item.optLong("updatedAt").coerceAtLeast(0L)))
        }
        return result
    }

    private fun readNative(name: String): JSONObject {
        val file = File(filesDir, name)
        if (!file.isFile) return JSONObject()
        require(file.length() <= MAX_NATIVE_FILE_BYTES) { "Fail stor Android terlalu besar: " + name }
        return runCatching { JSONObject(file.readText(Charsets.UTF_8)) }
            .getOrElse { throw IllegalStateException("Fail stor Android rosak: " + name, it) }
    }

    private fun writeAtomic(file: File, bytes: ByteArray) {
        file.parentFile?.let { parent ->
            if (!parent.exists() && !parent.mkdirs()) throw IllegalStateException("Tidak dapat membuat folder " + parent.name)
        }
        val atomic = AtomicFile(file)
        var stream: FileOutputStream? = null
        try {
            stream = atomic.startWrite()
            stream.write(bytes)
            stream.fd.sync()
            atomic.finishWrite(stream)
        } catch (error: Exception) {
            stream?.let(atomic::failWrite)
            throw error
        }
    }

    private fun createChecksumFile(files: Map<String, ByteArray>): ByteArray =
        (files.keys.sorted().joinToString("\n") { name -> sha256(files.getValue(name)) + "  " + name } + "\n")
            .toByteArray(Charsets.UTF_8)

    private fun sha256(bytes: ByteArray): String = MessageDigest.getInstance("SHA-256")
        .digest(bytes)
        .joinToString("") { byte -> "%02x".format(Locale.ROOT, byte.toInt() and 0xff) }

    private fun decodeUtf8(bytes: ByteArray, label: String): String = try {
        Charsets.UTF_8.newDecoder()
            .onMalformedInput(CodingErrorAction.REPORT)
            .onUnmappableCharacter(CodingErrorAction.REPORT)
            .decode(ByteBuffer.wrap(bytes)).toString()
    } catch (error: Exception) {
        throw IllegalArgumentException(label + " bukan UTF-8 yang sah.", error)
    }

    private fun validArchivePath(value: String): Boolean {
        if (value.isBlank() || value.length > 512 || Normalizer.normalize(value, Normalizer.Form.NFC) != value) return false
        if (value.any { it.code < 0x20 || it.code == 0x7f } || '\\' in value || value.startsWith('/') ||
            Regex("^[A-Za-z]:").containsMatchIn(value)) return false
        val parts = value.split('/')
        if (parts.any { it.isEmpty() || it == "." || it == ".." }) return false
        return value in setOf("manifest.json", "checksums.sha256", "metadata/readme.txt") ||
            (value.startsWith("data/stores/") && value.endsWith(".json"))
    }

    private fun pickObject(source: JSONObject?, fields: List<String>): JSONObject {
        val result = JSONObject()
        if (source == null) return result
        fields.forEach { key ->
            if (source.has(key) && !source.isNull(key)) result.put(key, deepCopy(source.get(key)))
        }
        return result
    }

    private fun replaceAllowed(target: JSONObject, source: JSONObject?, fields: List<String>) {
        fields.forEach(target::remove)
        if (source == null) return
        fields.forEach { key -> if (source.has(key) && !source.isNull(key)) target.put(key, deepCopy(source.get(key))) }
    }

    private fun copyObject(source: JSONObject?): JSONObject = if (source == null) JSONObject() else JSONObject(source.toString())
    private fun copyArray(source: JSONArray?): JSONArray = if (source == null) JSONArray() else JSONArray(source.toString())
    private fun deepCopy(value: Any): Any = when (value) {
        is JSONObject -> copyObject(value)
        is JSONArray -> copyArray(value)
        else -> value
    }

    private fun filterIds(source: JSONArray?, max: Int): JSONArray {
        val result = JSONArray()
        if (source == null) return result
        for (index in 0 until minOf(source.length(), max)) {
            val id = source.optString(index)
            if (DISCORD_ID.matches(id)) result.put(id)
        }
        return result
    }

    private companion object {
        const val FORMAT_ID = "kirinbots.kirinbackup"
        const val FORMAT_VERSION = 1
        const val STORE_SCHEMA_VERSION = 1
        const val MAX_ARCHIVE_BYTES = 64 * 1024 * 1024
        const val MAX_TOTAL_BYTES = 64 * 1024 * 1024
        const val MAX_ENTRY_BYTES = 16 * 1024 * 1024
        const val MAX_NATIVE_FILE_BYTES = 32 * 1024 * 1024
        const val MAX_ARCHIVE_ENTRIES = 4100
        const val MAX_MANIFEST_ENTRIES = 4096
        val DISCORD_ID = Regex("^[0-9]{17,20}$")
        val REQUIRED_STORES = setOf("bot", "community", "leveling")
        val BOT_SETTINGS = listOf("welcomeChannelId", "leaveChannelId", "logChannelId", "errorLogChannelId", "autoRoleId")
        val COMMUNITY_SETTINGS = listOf("suggestionChannelId", "ticketCategoryId")
        val AUTOMOD_FIELDS = listOf("spam", "duplicates", "mentions", "invites", "caps")
        val CASE_FIELDS = listOf("type", "targetId", "moderatorId", "reason", "at", "minutes")
        val WARNING_FIELDS = listOf("reason", "moderatorId", "at")
        val LEVEL_USER_FIELDS = listOf("xp", "chatXp", "voiceXp", "lastChatAt")
        val MUSIC_SETTINGS = listOf(
            "djMode", "djRoleId", "idleMinutes", "requestChannelId", "twentyFourSeven", "voteSkip",
            "filter", "playerColor", "playerColorMode", "karaokeMode", "bass", "mid", "treble",
            "volume", "prefix", "equalizer"
        )
        val TRACK_FIELDS = listOf("id", "url", "title", "duration", "thumbnail", "author", "source", "album", "year", "bitrate", "requesterId", "requestId", "playedAt", "savedAt")
    }
}
