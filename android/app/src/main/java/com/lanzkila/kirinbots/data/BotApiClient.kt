package com.lanzkila.kirinbots.data

import java.io.IOException
import java.util.concurrent.TimeUnit
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import org.json.JSONArray
import org.json.JSONObject

class BotApiClient(baseUrl: String, private val apiKey: String) {
    private val baseUrl = baseUrl.trim().trimEnd('/')
    private val http = OkHttpClient.Builder()
        .connectTimeout(12, TimeUnit.SECONDS)
        .readTimeout(20, TimeUnit.SECONDS)
        .callTimeout(25, TimeUnit.SECONDS)
        .build()

    private fun request(path: String, method: String = "GET"): JSONObject {
        val builder = Request.Builder()
            .url(baseUrl + path)
            .header("Accept", "application/json")
            .header("Authorization", "Bearer " + apiKey)

        if (method == "POST") {
            builder.post("{}".toRequestBody("application/json; charset=utf-8".toMediaType()))
        } else {
            builder.get()
        }

        http.newCall(builder.build()).execute().use { response ->
            val payload = response.body?.string().orEmpty()
            val json = runCatching { JSONObject(payload) }.getOrElse { JSONObject() }
            if (!response.isSuccessful) {
                throw IOException(json.optString("error").ifBlank { "HTTP " + response.code })
            }
            return json
        }
    }

    fun status(): BotStatus = BotStatus.fromJson(request("/api/status"))
    fun start(): BotStatus = BotStatus.fromJson(request("/api/start", "POST"))
    fun stop(): BotStatus = BotStatus.fromJson(request("/api/stop", "POST"))

    fun logs(): List<String> {
        val items: JSONArray = request("/api/logs").optJSONArray("items") ?: JSONArray()
        return buildList {
            for (index in 0 until items.length()) {
                val item = items.optJSONObject(index) ?: continue
                add(
                    item.optString("timestamp") + "  [" +
                        item.optString("level").uppercase() + "]  " +
                        item.optString("message")
                )
            }
        }.asReversed()
    }
}
