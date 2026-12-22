package com.lanzkila.kirinbots.ui

import android.content.Context
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import com.lanzkila.kirinbots.runtime.BotConnectionState
import com.lanzkila.kirinbots.runtime.BotForegroundService
import com.lanzkila.kirinbots.runtime.BotRuntimeSnapshot
import com.lanzkila.kirinbots.runtime.BotRuntimeState
import com.lanzkila.kirinbots.runtime.RuntimeEventMonitor
import com.lanzkila.kirinbots.runtime.RuntimeLogEntry
import com.lanzkila.kirinbots.runtime.BotTokenStore
import com.lanzkila.kirinbots.runtime.GeminiApiKeyStore
import com.lanzkila.kirinbots.runtime.TelegramBotTokenStore
import com.lanzkila.kirinbots.runtime.TwitchCredentialsStore
import com.lanzkila.kirinbots.ui.theme.AppThemeMode
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.launch
import java.security.KeyStore
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

class BotManagerViewModel(context: Context) {
    private val appContext = context.applicationContext
    private val tokenStore = BotTokenStore(appContext)
    private val telegramTokenStore = TelegramBotTokenStore(appContext)
    private val twitchCredentialsStore = TwitchCredentialsStore(appContext)
    private val geminiApiKeyStore = GeminiApiKeyStore(appContext)
    private val uiPreferences = appContext.getSharedPreferences("kirinbots_ui", Context.MODE_PRIVATE)
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.Main.immediate)

    var snapshot by mutableStateOf(BotRuntimeState.snapshot.value)
        private set
    var hasToken by mutableStateOf(tokenStore.hasToken())
        private set
    var hasTelegramToken by mutableStateOf(telegramTokenStore.hasToken())
        private set
    var hasTwitchCredentials by mutableStateOf(twitchCredentialsStore.hasCredentials())
        private set
    var hasGeminiApiKey by mutableStateOf(geminiApiKeyStore.hasKey())
        private set
    var themeMode by mutableStateOf(AppThemeMode.fromStoredValue(uiPreferences.getString("theme_mode", null)))
        private set
    var errorMessage by mutableStateOf<String?>(null)
        private set
    var events by mutableStateOf<List<RuntimeLogEntry>>(RuntimeEventMonitor.entries.value)
        private set

    val logs: List<String>
        get() = events.map { entry ->
            val time = SimpleDateFormat("HH:mm:ss", Locale.getDefault())
                .format(Date(entry.timestampMillis))
            "[" + time + "] [" + entry.severity.label + "] " +
                entry.source + ": " + entry.message
        }

    val isBusy: Boolean
        get() = snapshot.state == BotConnectionState.STARTING ||
            snapshot.state == BotConnectionState.STOPPING

    val isOnline: Boolean
        get() = snapshot.state == BotConnectionState.CONNECTED

    init {
        clearLegacyCrossPlatformSyncConfig()
        scope.launch {
            RuntimeEventMonitor.entries.collect { nextEntries ->
                events = nextEntries
            }
        }
        scope.launch {
            BotRuntimeState.snapshot.collect { next ->
                if (snapshot != next) {
                    snapshot = next
                    if (next.state == BotConnectionState.ERROR) {
                        errorMessage = next.message ?: "Discord bot connection failed."
                    } else if (next.state == BotConnectionState.CONNECTED) {
                        errorMessage = null
                    }
                }
            }
        }
    }

    private fun clearLegacyCrossPlatformSyncConfig() {
        appContext.getSharedPreferences("kirinbots_mal_news_sync", Context.MODE_PRIVATE)
            .edit()
            .clear()
            .apply()

        runCatching {
            KeyStore.getInstance("AndroidKeyStore").apply {
                load(null)
                deleteEntry("KirinBots.MalNewsSync.v1")
            }
        }
    }

    fun saveToken(value: String): Boolean {
        return runCatching {
            tokenStore.saveToken(value)
            hasToken = true
            errorMessage = null
        }.onFailure {
            errorMessage = it.message ?: "Could not save the bot token."
        }.isSuccess
    }

    fun removeToken() {
        if (isOnline || isBusy) {
            errorMessage = "Matikan bot dahulu sebelum membuang token."
            return
        }
        tokenStore.clear()
        hasToken = false
        errorMessage = null
    }

    fun saveTelegramToken(value: String): Boolean {
        return runCatching {
            telegramTokenStore.saveToken(value)
            hasTelegramToken = true
            errorMessage = null
        }.onFailure {
            errorMessage = it.message ?: "Could not save the Telegram token."
        }.isSuccess
    }

    fun removeTelegramToken() {
        telegramTokenStore.clear()
        hasTelegramToken = false
        errorMessage = null
    }

    fun saveTwitchCredentials(clientId: String, clientSecret: String): Boolean {
        return runCatching {
            twitchCredentialsStore.saveCredentials(clientId, clientSecret)
            hasTwitchCredentials = true
            errorMessage = null
        }.onFailure {
            errorMessage = it.message ?: "Could not save the Twitch credentials."
        }.isSuccess
    }

    fun removeTwitchCredentials() {
        twitchCredentialsStore.clear()
        hasTwitchCredentials = false
        errorMessage = null
    }

    fun saveGeminiApiKey(value: String): Boolean {
        return runCatching {
            geminiApiKeyStore.saveKey(value)
            hasGeminiApiKey = true
            errorMessage = null
        }.onFailure {
            errorMessage = it.message ?: "Could not save the Gemini API key."
        }.isSuccess
    }

    fun removeGeminiApiKey() {
        geminiApiKeyStore.clear()
        hasGeminiApiKey = false
        errorMessage = null
    }

    fun startBot() {
        if (!tokenStore.hasToken()) {
            hasToken = false
            errorMessage = "Simpan Discord bot token dahulu."
            return
        }
        runCatching { BotForegroundService.start(appContext) }
            .onFailure {
                errorMessage = it.message ?: "Could not start the local bot service."
            }
    }

    fun stopBot() {
        runCatching { BotForegroundService.stop(appContext) }
            .onFailure {
                errorMessage = it.message ?: "Could not stop the local bot service."
            }
    }

    fun updateThemeMode(mode: AppThemeMode) {
        uiPreferences.edit().putString("theme_mode", mode.name).apply()
        themeMode = mode
    }

    fun refresh() {
        hasToken = tokenStore.hasToken()
        hasTelegramToken = telegramTokenStore.hasToken()
        hasTwitchCredentials = twitchCredentialsStore.hasCredentials()
        hasGeminiApiKey = geminiApiKeyStore.hasKey()
        snapshot = BotRuntimeState.snapshot.value
        events = RuntimeEventMonitor.entries.value
    }

    fun showError(message: String) {
        errorMessage = message
    }

    companion object {
    }
}
