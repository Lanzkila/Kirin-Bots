package com.lanzkila.kirinbots.runtime

import android.content.Context
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.withContext
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import org.json.JSONArray
import org.json.JSONObject
import java.util.UUID
import java.util.concurrent.TimeUnit

data class MalNewsSyncSummary(
    val syncedGuilds: Int,
    val fetchedAt: Long?,
    val articleCount: Int,
    val crossPlatformGuilds: Int = 0,
    val crossPlatformErrors: List<String> = emptyList()
)

/** REST client for the shared MAL News snapshot, guild settings and producer lease. */
class MalNewsSyncClient(context: Context) {
    private val appContext = context.applicationContext
    private val config = MalNewsSyncConfigStore(appContext)
    private val store = MalNewsDataStore(appContext)
    private val http = OkHttpClient.Builder()
        .callTimeout(12, TimeUnit.SECONDS)
        .connectTimeout(8, TimeUnit.SECONDS)
        .readTimeout(10, TimeUnit.SECONDS)
        .build()
    private val ownerId = "android-" + UUID.randomUUID().toString()

    fun shouldAutoSync(): Boolean {
        val configured = config.isConfigured()
        return configured && config.isEnabled()
    }

    fun autoSyncEnabled(): Boolean = config.isEnabled()
    fun endpoint(): String = config.endpoint().orEmpty()
    fun hasConfiguration(): Boolean = config.isConfigured()

    suspend fun syncNow(): MalNewsSyncSummary {
        require(config.isConfigured()) { "Cloud Sync belum dikonfigurasi. Tetapkan Worker URL dan sync token dalam Settings." }
        val crossPlatform = CrossPlatformSyncPort(appContext).syncAll()
        val synced = synchronizeGuildSettings()
        request("/v1/mal-news/lease", "POST", JSONObject()
            .put("ownerId", ownerId)
            .put("leaseMs", LEASE_MS))
        val state = request("/v1/mal-news/state")
        val feed = state.optJSONObject("feed")
        return MalNewsSyncSummary(
            syncedGuilds = synced,
            fetchedAt = feed?.optLong("fetchedAt")?.takeIf { it > 0L },
            articleCount = feed?.optJSONArray("items")?.length() ?: 0,
            crossPlatformGuilds = crossPlatform.syncedGuilds,
            crossPlatformErrors = crossPlatform.errors
        )
    }

    suspend fun synchronizeGuildSettings(): Int {
        require(config.isConfigured()) { "Cloud Sync belum dikonfigurasi." }
        val state = request("/v1/mal-news/state")
        val remote = linkedMapOf<String, JSONObject>()
        val rows = state.optJSONArray("guilds") ?: JSONArray()
        for (index in 0 until rows.length()) {
            val row = rows.optJSONObject(index) ?: continue
            val guildId = row.optString("guildId")
            val settings = row.optJSONObject("settings") ?: JSONObject()
            if (guildId.isNotBlank()) remote[guildId] = settings
        }

        var synced = 0
        // Capture records that existed locally before applying cloud updates. A local
        // deletion may leave an empty record after a successful push; do not reapply
        // the older cloud snapshot for that record later in this same sync pass.
        val localIds = store.allGuildIds().toSet()
        for (guildId in localIds) {
            val local = store.settings(guildId)
            val cloud = remote[guildId]
            val hasLocal = local.channelId != null || local.roleId != null ||
                local.lastGuid != null || local.lastSeenAt != null
            if (local.syncDirty || (cloud == null && hasLocal)) {
                val patch = if (cloud == null) encodeSettings(local) else local.pendingPatch ?: encodeSettings(local)
                val result = request(
                    "/v1/mal-news/guild/$guildId",
                    "PUT",
                    JSONObject().put("settings", patch)
                )
                store.applyRemote(guildId, result.optJSONObject("settings") ?: encodeSettings(local))
                synced++
            } else if (cloud != null) {
                store.applyRemote(guildId, cloud)
                synced++
            }
        }

        for ((guildId, cloud) in remote) {
            if (guildId !in localIds) {
                store.applyRemote(guildId, cloud)
                synced++
            }
        }
        return synced
    }

    suspend fun pushGuild(guildId: String): Boolean {
        if (!shouldAutoSync()) return false
        return runCatching {
            synchronizeGuildSettings()
        }.isSuccess
    }

    suspend fun sharedFeed(loadLocal: suspend () -> JSONArray): JSONArray {
        if (!config.isConfigured()) return loadLocal()
        var state = request("/v1/mal-news/state")
        val lease = request(
            "/v1/mal-news/lease",
            "POST",
            JSONObject().put("ownerId", ownerId).put("leaseMs", LEASE_MS)
        )
        if (lease.optBoolean("acquired")) state = request("/v1/mal-news/state")

        val feed = state.optJSONObject("feed")
        val fetchedAt = feed?.optLong("fetchedAt") ?: 0L
        val fresh = fetchedAt > 0L && System.currentTimeMillis() - fetchedAt < FRESH_FEED_MS
        if (lease.optBoolean("acquired") && !fresh) {
            val items = loadLocal()
            request(
                "/v1/mal-news/feed",
                "POST",
                JSONObject()
                    .put("ownerId", ownerId)
                    .put("leaseToken", lease.optString("leaseToken"))
                    .put("items", items)
            )
            return items
        }
        val cached = feed?.optJSONArray("items")
        if (cached != null) return cached

        repeat(10) {
            delay(500)
            state = request("/v1/mal-news/state")
            val waitingFeed = state.optJSONObject("feed")?.optJSONArray("items")
            if (waitingFeed != null) return waitingFeed
        }
        throw IllegalStateException("Belum ada snapshot MAL News dalam Cloud Sync. Tunggu platform pemegang lease memuatkan berita.")
    }

    private fun encodeSettings(settings: MalNewsGuildSettings): JSONObject = JSONObject()
        .put("channelId", settings.channelId ?: JSONObject.NULL)
        .put("roleId", settings.roleId ?: JSONObject.NULL)
        .put("lastGuid", settings.lastGuid ?: JSONObject.NULL)
        .put("lastSeenAt", settings.lastSeenAt ?: JSONObject.NULL)

    private suspend fun request(path: String, method: String = "GET", body: JSONObject? = null): JSONObject =
        withContext(Dispatchers.IO) {
            val endpoint = config.endpoint().orEmpty().trimEnd('/')
            val token = config.token().orEmpty()
            require(endpoint.isNotBlank() && token.isNotBlank()) {
                "Tetapkan Worker URL dan sync token dalam Settings → Cloud Sync."
            }
            val requestBody = body?.toString()?.toRequestBody(JSON)
            val builder = Request.Builder()
                .url(endpoint + path)
                .header("Authorization", "Bearer $token")
                .header("Accept", "application/json")
            when (method) {
                "POST" -> builder.post(requestBody ?: "{}".toRequestBody(JSON))
                "PUT" -> builder.put(requestBody ?: "{}".toRequestBody(JSON))
                else -> builder.get()
            }
            http.newCall(builder.build()).execute().use { response ->
                val payload = response.body?.string().orEmpty()
                val json = runCatching { JSONObject(payload) }.getOrElse { JSONObject() }
                if (!response.isSuccessful || !json.optBoolean("ok", true)) {
                    val message = json.optString("error").ifBlank { "Cloud Sync HTTP " + response.code }
                    throw IllegalStateException(message)
                }
                json
            }
        }

    private companion object {
        val JSON = "application/json; charset=utf-8".toMediaType()
        const val LEASE_MS = 150_000
        const val FRESH_FEED_MS = 10 * 60_000L
    }
}
