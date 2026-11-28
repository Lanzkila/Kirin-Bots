package com.lanzkila.kirinbots.data

import org.json.JSONObject

data class BotStatus(
    val state: String = "offline",
    val configured: Boolean = false,
    val username: String? = null,
    val guilds: Int = 0,
    val ping: Int = -1,
    val uptimeSeconds: Long = 0,
    val lastError: String? = null
) {
    val isOnline: Boolean get() = state == "online"

    companion object {
        fun fromJson(json: JSONObject): BotStatus = BotStatus(
            state = json.optString("state", "offline"),
            configured = json.optBoolean("configured", false),
            username = json.optString("username").takeIf { it.isNotBlank() && it != "null" },
            guilds = json.optInt("guilds", 0),
            ping = json.optInt("ping", -1),
            uptimeSeconds = json.optLong("uptimeSeconds", 0),
            lastError = json.optString("lastError").takeIf { it.isNotBlank() && it != "null" }
        )
    }
}
