package com.lanzkila.kirinbots.runtime

import android.content.Context
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import org.json.JSONArray
import org.json.JSONObject
import java.util.concurrent.TimeUnit

data class CrossPlatformSyncSummary(
    val configured: Boolean,
    val syncedGuilds: Int,
    val uploadedGuilds: Int,
    val downloadedGuilds: Int,
    val errors: List<String>
)

class CrossPlatformSyncPort(context: Context) {
    private val appContext = context.applicationContext
    private val config = MalNewsSyncConfigStore(appContext)
    private val transfer = ServerConfigTransferStore(appContext)
    private val preferences = appContext.getSharedPreferences("kirinbots_cross_platform_sync", Context.MODE_PRIVATE)
    private val http = OkHttpClient.Builder()
        .callTimeout(15, TimeUnit.SECONDS)
        .connectTimeout(8, TimeUnit.SECONDS)
        .readTimeout(12, TimeUnit.SECONDS)
        .build()

    fun shouldAutoSync(): Boolean = runCatching { config.isConfigured() && config.isEnabled() }.getOrDefault(false)

    suspend fun syncAll(extraGuildIds: Collection<String> = emptyList()): CrossPlatformSyncSummary {
        if (!config.isConfigured()) return CrossPlatformSyncSummary(false, 0, 0, 0, emptyList())
        val guildIds = linkedSetOf<String>()
        guildIds += transfer.guildIds()
        extraGuildIds.filter(ID_PATTERN::matches).forEach(guildIds::add)
        var uploaded = 0
        var downloaded = 0
        var synced = 0
        val errors = mutableListOf<String>()
        for (guildId in guildIds) {
            try {
                when (syncGuild(guildId)) {
                    SyncAction.UPLOADED -> uploaded++
                    SyncAction.DOWNLOADED -> downloaded++
                    SyncAction.UNCHANGED, SyncAction.MERGED -> Unit
                }
                synced++
            } catch (error: Exception) {
                errors += guildId + ": " + (error.message ?: "Sync failed")
            }
        }
        runCatching { syncGlobal() }
            .onFailure { error -> errors += "global: " + (error.message ?: "Global sync failed") }
        return CrossPlatformSyncSummary(true, synced, uploaded, downloaded, errors)
    }

    private suspend fun syncGuild(guildId: String): SyncAction {
        val route = "/v1/sync/guild-state/" + guildId
        val base = preferences.getString(BASE_PREFIX + guildId, null)
            ?.let { runCatching { JSONObject(it) }.getOrNull() }
        var local = withContext(Dispatchers.IO) { transfer.snapshot(guildId) }

        repeat(MAX_RETRIES) {
            val remote = request(route)
            val remoteRecord = remote.optJSONObject("record")
            if (remoteRecord == null) {
                val put = request(route, "PUT", JSONObject().put("payload", local).put("expectedRevision", 0))
                if (put.optBoolean("conflict")) return@repeat
                saveBase(guildId, local)
                return SyncAction.UPLOADED
            }

            val remotePayload = remoteRecord.optJSONObject("payload") ?: JSONObject()
            val revision = remoteRecord.optInt("revision", 0)
            val knownBase = base != null
            val localChanged = knownBase && !same(local, base!!)
            val remoteChanged = knownBase && !same(remotePayload, base!!)
            val next = when {
                !knownBase -> merge(local, remotePayload, null, hasBase = false, preferLocal = false) as JSONObject
                localChanged && !remoteChanged -> local
                !localChanged && remoteChanged -> remotePayload
                !localChanged && !remoteChanged -> remotePayload
                else -> merge(local, remotePayload, base, hasBase = true, preferLocal = true) as JSONObject
            }

            if (!same(next, remotePayload)) {
                val put = request(
                    route, "PUT",
                    JSONObject().put("payload", next).put("expectedRevision", revision)
                )
                if (put.optBoolean("conflict")) return@repeat
            }

            if (!same(next, local)) {
                withContext(Dispatchers.IO) { transfer.importSnapshot(guildId, next) }
                local = withContext(Dispatchers.IO) { transfer.snapshot(guildId) }
            }
            saveBase(guildId, next)
            return when {
                localChanged && remoteChanged -> SyncAction.MERGED
                localChanged && !remoteChanged -> SyncAction.UPLOADED
                remoteChanged -> SyncAction.DOWNLOADED
                else -> SyncAction.UNCHANGED
            }
        }
        throw IllegalStateException("Cloud record changed repeatedly; retry sync for this server.")
    }

    private suspend fun syncGlobal() {
        val route = "/v1/sync/global-state/root"
        val base = preferences.getString(GLOBAL_BASE_KEY, null)
            ?.let { runCatching { JSONObject(it) }.getOrNull() }
        var local = withContext(Dispatchers.IO) { transfer.globalSnapshot() }
        repeat(MAX_RETRIES) {
            val remote = request(route)
            val record = remote.optJSONObject("record")
            if (record == null) {
                val put = request(route, "PUT", JSONObject().put("payload", local).put("expectedRevision", 0))
                if (put.optBoolean("conflict")) return@repeat
                preferences.edit().putString(GLOBAL_BASE_KEY, local.toString()).apply()
                return
            }
            val remotePayload = record.optJSONObject("payload") ?: JSONObject()
            val revision = record.optInt("revision", 0)
            val knownBase = base != null
            val localChanged = knownBase && !same(local, base!!)
            val remoteChanged = knownBase && !same(remotePayload, base!!)
            val next = when {
                !knownBase -> merge(local, remotePayload, null, hasBase = false, preferLocal = false) as JSONObject
                localChanged && !remoteChanged -> local
                !localChanged && remoteChanged -> remotePayload
                !localChanged && !remoteChanged -> remotePayload
                else -> merge(local, remotePayload, base, hasBase = true, preferLocal = true) as JSONObject
            }
            if (!same(next, remotePayload)) {
                val put = request(route, "PUT", JSONObject()
                    .put("payload", next)
                    .put("expectedRevision", revision))
                if (put.optBoolean("conflict")) return@repeat
            }
            if (!same(next, local)) {
                withContext(Dispatchers.IO) { transfer.importGlobal(next) }
                local = withContext(Dispatchers.IO) { transfer.globalSnapshot() }
            }
            preferences.edit().putString(GLOBAL_BASE_KEY, next.toString()).apply()
            return
        }
        throw IllegalStateException("Global Cloud Sync record changed repeatedly; retry sync.")
    }

    private fun saveBase(guildId: String, payload: JSONObject) {
        preferences.edit().putString(BASE_PREFIX + guildId, payload.toString()).apply()
    }

    private suspend fun request(route: String, method: String = "GET", body: JSONObject? = null): JSONObject =
        withContext(Dispatchers.IO) {
            val endpoint = config.endpoint().orEmpty().trimEnd('/')
            val token = config.token().orEmpty()
            require(endpoint.isNotBlank() && token.length >= 32) { "Cloud Sync URL atau token belum dikonfigurasi." }
            val requestBody = body?.toString()?.toRequestBody(JSON)
            val builder = Request.Builder()
                .url(endpoint + route)
                .header("Authorization", "Bearer " + token)
                .header("Accept", "application/json")
            when (method) {
                "PUT" -> builder.put(requestBody ?: "{}".toRequestBody(JSON))
                "POST" -> builder.post(requestBody ?: "{}".toRequestBody(JSON))
                else -> builder.get()
            }
            http.newCall(builder.build()).execute().use { response ->
                val text = response.body?.string().orEmpty()
                val result = runCatching { JSONObject(text) }.getOrElse { JSONObject() }
                if (response.code == 409) {
                    JSONObject().put("ok", false).put("conflict", true).put("revision", result.optInt("revision", 0))
                } else {
                    if (!response.isSuccessful || !result.optBoolean("ok", true)) {
                        throw IllegalStateException(result.optString("error").ifBlank { "Cloud Sync HTTP " + response.code })
                    }
                    result
                }
            }
        }

    private fun same(left: JSONObject, right: JSONObject): Boolean = canonical(left) == canonical(right)

    private fun canonical(value: Any?): String = when (value) {
        null, JSONObject.NULL -> "null"
        is JSONObject -> {
            val keys = value.keys().asSequence()
                .filterNot { it == "createdAt" || it == "exportedAt" || it == "sourcePlatform" }
                .toList().sorted()
            keys.joinToString(prefix = "{", postfix = "}") { key ->
                JSONObject.quote(key) + ":" + canonical(value.opt(key))
            }
        }
        is JSONArray -> (0 until value.length()).joinToString(prefix = "[", postfix = "]") {
            canonical(value.opt(it))
        }
        is String -> JSONObject.quote(value)
        is Number, is Boolean -> value.toString()
        else -> JSONObject.quote(value.toString())
    }

    private fun merge(
        local: Any?,
        remote: Any?,
        base: Any?,
        hasBase: Boolean,
        preferLocal: Boolean,
        field: String? = null
    ): Any? {
        if (sameValue(local, remote)) return local
        if (hasBase) {
            if (sameValue(local, base)) return remote
            if (sameValue(remote, base)) return local
        }

        if (local is JSONArray || remote is JSONArray || base is JSONArray) {
            if (field == "queue" || field == "tracks") return if (preferLocal) local else remote
            val left = local as? JSONArray ?: JSONArray()
            val right = remote as? JSONArray ?: JSONArray()
            val original = base as? JSONArray ?: JSONArray()
            val leftItems = linkedMapOf<String, Any?>()
            val rightItems = linkedMapOf<String, Any?>()
            val baseItems = linkedMapOf<String, Any?>()
            for (index in 0 until left.length()) {
                val item = left.opt(index)
                leftItems[arrayKey(item)] = item
            }
            for (index in 0 until right.length()) {
                val item = right.opt(index)
                rightItems[arrayKey(item)] = item
            }
            for (index in 0 until original.length()) {
                val item = original.opt(index)
                baseItems[arrayKey(item)] = item
            }
            val keys = linkedSetOf<String>()
            keys += baseItems.keys
            keys += rightItems.keys
            keys += leftItems.keys
            val result = JSONArray()
            for (key in keys) {
                val hasLeft = leftItems.containsKey(key)
                val hasRight = rightItems.containsKey(key)
                val hasOriginal = baseItems.containsKey(key)
                if (hasOriginal && (!hasLeft || !hasRight)) {
                    val keepPreferred = if (preferLocal) hasLeft else hasRight
                    if (keepPreferred) result.put(if (preferLocal) leftItems[key] else rightItems[key])
                    continue
                }
                when {
                    hasLeft && hasRight -> result.put(
                        merge(
                            leftItems[key],
                            rightItems[key],
                            baseItems[key],
                            hasOriginal,
                            preferLocal,
                            field
                        )
                    )
                    hasLeft -> result.put(leftItems[key])
                    hasRight -> result.put(rightItems[key])
                }
            }
            return result
        }

        if (local is JSONObject || remote is JSONObject || base is JSONObject) {
            val left = local as? JSONObject ?: JSONObject()
            val right = remote as? JSONObject ?: JSONObject()
            val original = base as? JSONObject ?: JSONObject()
            val keys = linkedSetOf<String>()
            right.keys().forEachRemaining { keys += it }
            left.keys().forEachRemaining { keys += it }
            original.keys().forEachRemaining { keys += it }
            val result = JSONObject()
            for (key in keys) {
                val hasLeft = left.has(key)
                val hasRight = right.has(key)
                val hasOriginal = original.has(key)
                if (hasOriginal && (!hasLeft || !hasRight)) {
                    val keepPreferred = if (preferLocal) hasLeft else hasRight
                    if (keepPreferred) result.put(key, if (preferLocal) left.opt(key) else right.opt(key))
                    continue
                }
                when {
                    hasLeft && hasRight -> result.put(
                        key,
                        merge(
                            left.opt(key),
                            right.opt(key),
                            original.opt(key),
                            hasOriginal,
                            preferLocal,
                            key
                        )
                    )
                    hasLeft -> result.put(key, left.opt(key))
                    hasRight -> result.put(key, right.opt(key))
                }
            }
            return result
        }

        if (local is Number && remote is Number) return maxOf(local.toDouble(), remote.toDouble())
        return if (preferLocal) local else remote
    }

    private fun sameValue(left: Any?, right: Any?): Boolean = canonical(left) == canonical(right)


    private fun arrayKey(item: Any?): String {
        if (item is JSONObject) {
            if (item.has("playedAt")) return "playedAt:" + item.optLong("playedAt") + ":" + item.optString("url")
            if (item.has("level")) return "level:" + item.optInt("level")
            if (item.has("playedAt")) return "playedAt:" + item.optLong("playedAt") + ":" + item.optString("url")
            val id = item.optString("id").takeIf { it.isNotBlank() && it != "null" }
            if (id != null) return "id:" + id
            for (key in listOf("url", "guid", "messageId", "chatId")) {
                val value = item.optString(key).takeIf { it.isNotBlank() && it != "null" }
                if (value != null) return key + ":" + value
            }
            val guild = item.optString("guildId")
            val user = item.optString("userId")
            val role = item.optString("roleId")
            if (guild.isNotBlank() && user.isNotBlank() && role.isNotBlank()) {
                return "role:" + guild + ":" + user + ":" + role + ":" + item.optLong("expiresAt")
            }
            return canonical(item)
        }
        return item?.toString() ?: "null"
    }

    private enum class SyncAction { UPLOADED, DOWNLOADED, MERGED, UNCHANGED }

    private companion object {
        val JSON = "application/json; charset=utf-8".toMediaType()
        val ID_PATTERN = Regex("^[0-9]{17,20}$")
        const val BASE_PREFIX = "base:"
        const val GLOBAL_BASE_KEY = "base:global"
        const val MAX_RETRIES = 4
    }
}
