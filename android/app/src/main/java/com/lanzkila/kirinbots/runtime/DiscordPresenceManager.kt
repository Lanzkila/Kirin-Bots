package com.lanzkila.kirinbots.runtime

import android.content.Context
import android.os.SystemClock
import dev.kord.common.entity.PresenceStatus
import dev.kord.core.Kord
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow

enum class PresenceActivityType(val label: String) {
    PLAYING("Playing"),
    LISTENING("Listening"),
    WATCHING("Watching"),
    COMPETING("Competing");

    companion object {
        fun fromStored(value: String?): PresenceActivityType =
            entries.firstOrNull { it.name.equals(value, ignoreCase = true) } ?: PLAYING
    }
}

enum class PresenceMode {
    MANUAL,
    AUTO;

    companion object {
        fun fromStored(value: String?): PresenceMode =
            if (value.equals("AUTO", ignoreCase = true)) AUTO else MANUAL
    }
}

enum class MusicPresenceState {
    IDLE,
    PLAYING,
    PAUSED,
    BUFFERING,
    RECONNECTING
}

enum class PresenceChatKind(val defaultDurationMillis: Long) {
    TYPING(8_000L),
    MESSAGE(6_000L),
    MUSIC_REQUEST(15_000L)
}

data class PresenceChatActivity(
    val kind: PresenceChatKind,
    val activity: PresenceActivity
)

data class PresenceActivity(
    val type: PresenceActivityType,
    val text: String
)

data class PresenceConfig(
    val mode: PresenceMode = PresenceMode.MANUAL,
    val manual: PresenceActivity = PresencePolicy.DEFAULT_MANUAL,
    val intervalSeconds: Int = PresencePolicy.DEFAULT_INTERVAL_SECONDS
)

data class MusicPresenceSnapshot(
    val state: MusicPresenceState = MusicPresenceState.IDLE,
    val title: String = ""
)

data class PresencePresentation(
    val activity: PresenceActivity,
    val source: String,
    val runtimeState: MusicPresenceState
)

data class BotPresenceSnapshot(
    val running: Boolean = false,
    val mode: PresenceMode = PresenceMode.MANUAL,
    val manual: PresenceActivity = PresencePolicy.DEFAULT_MANUAL,
    val intervalSeconds: Int = PresencePolicy.DEFAULT_INTERVAL_SECONDS,
    val effective: PresenceActivity = PresencePolicy.DEFAULT_MANUAL,
    val source: String = "manual",
    val runtimeState: MusicPresenceState = MusicPresenceState.IDLE
)

object PresencePolicy {
    const val DEFAULT_INTERVAL_SECONDS = 45
    const val MIN_INTERVAL_SECONDS = 30
    const val MAX_INTERVAL_SECONDS = 3_600
    const val MAX_ACTIVITY_LENGTH = 128

    val DEFAULT_MANUAL = PresenceActivity(PresenceActivityType.PLAYING, "/help")

    val AUTO_ACTIVITIES = listOf(
        PresenceActivity(PresenceActivityType.PLAYING, "/play • /help"),
        PresenceActivity(PresenceActivityType.WATCHING, "Kirin Bots"),
        PresenceActivity(PresenceActivityType.LISTENING, "Music Commands")
    )

    fun normalizeText(value: String): String {
        val text = value
            .replace(Regex("[\\r\\n\\t]+"), " ")
            .replace(Regex("\\s{2,}"), " ")
            .trim()

        require(text.isNotEmpty()) { "Teks Activity tidak boleh kosong." }
        require(text.none { Character.isISOControl(it) }) {
            "Teks Activity mengandungi aksara kawalan yang tidak dibenarkan."
        }
        require(text.codePointCount(0, text.length) <= MAX_ACTIVITY_LENGTH) {
            "Teks Activity maksimum $MAX_ACTIVITY_LENGTH aksara."
        }
        return text
    }

    fun normalizeActivity(type: PresenceActivityType, value: String): PresenceActivity =
        PresenceActivity(type, normalizeText(value))

    fun normalizeInterval(seconds: Int): Int {
        require(seconds in MIN_INTERVAL_SECONDS..MAX_INTERVAL_SECONDS) {
            "Interval Auto mesti antara $MIN_INTERVAL_SECONDS hingga $MAX_INTERVAL_SECONDS saat."
        }
        return seconds
    }

    fun chatActivity(kind: PresenceChatKind, value: String = ""): PresenceChatActivity? {
        val activity = when (kind) {
            PresenceChatKind.TYPING -> PresenceActivity(PresenceActivityType.WATCHING, "Discord Chat")
            PresenceChatKind.MESSAGE -> PresenceActivity(PresenceActivityType.PLAYING, "Discord Chat")
            PresenceChatKind.MUSIC_REQUEST -> {
                val query = value.trim()
                if (query.isEmpty()) return null
                val display = if (query.startsWith("http://", true) || query.startsWith("https://", true)) {
                    if (YouTubeMusicPlaylistParser.isPlaylistUrl(query)) "YouTube Playlist" else "YouTube Music"
                } else {
                    query
                        .replace(Regex("[\\r\\n\\t]+"), " ")
                        .replace(Regex("\\s{2,}"), " ")
                        .filterNot { Character.isISOControl(it) }
                        .trim()
                        .ifBlank { "Music" }
                }
                PresenceActivity(PresenceActivityType.LISTENING, truncateActivityText(display))
            }
        }
        return PresenceChatActivity(kind, activity)
    }

    fun resolve(
        config: PresenceConfig,
        music: MusicPresenceSnapshot,
        rotationIndex: Int,
        chatActivity: PresenceChatActivity? = null
    ): PresencePresentation {
        if (config.mode == PresenceMode.MANUAL) {
            return PresencePresentation(
                activity = config.manual,
                source = "manual",
                runtimeState = MusicPresenceState.IDLE
            )
        }

        return when {
            music.state == MusicPresenceState.RECONNECTING -> PresencePresentation(
                PresenceActivity(PresenceActivityType.WATCHING, "Voice Connection"),
                "runtime",
                music.state
            )
            chatActivity?.kind == PresenceChatKind.MUSIC_REQUEST ->
                PresencePresentation(chatActivity.activity, "chat", music.state)
            music.state == MusicPresenceState.PLAYING -> {
                val title = runCatching { normalizeText(music.title) }
                    .getOrDefault("Music")
                    .let(::truncateActivityText)
                PresencePresentation(
                    PresenceActivity(PresenceActivityType.LISTENING, title),
                    "runtime",
                    music.state
                )
            }
            music.state == MusicPresenceState.PAUSED -> PresencePresentation(
                PresenceActivity(PresenceActivityType.PLAYING, "Music • Paused"),
                "runtime",
                music.state
            )
            music.state == MusicPresenceState.BUFFERING -> PresencePresentation(
                PresenceActivity(PresenceActivityType.PLAYING, "Music • Loading"),
                "runtime",
                music.state
            )
            chatActivity != null -> PresencePresentation(chatActivity.activity, "chat", music.state)
            else -> {
                val index = Math.floorMod(rotationIndex, AUTO_ACTIVITIES.size)
                PresencePresentation(AUTO_ACTIVITIES[index], "auto", music.state)
            }
        }
    }

    private fun truncateActivityText(value: String): String {
        if (value.codePointCount(0, value.length) <= MAX_ACTIVITY_LENGTH) return value
        val end = value.offsetByCodePoints(0, MAX_ACTIVITY_LENGTH - 1)
        return value.substring(0, end) + "…"
    }
}

class PresenceSettingsStore(context: Context) {
    private val preferences = context.applicationContext.getSharedPreferences(
        PREFERENCES_NAME,
        Context.MODE_PRIVATE
    )

    fun load(): PresenceConfig {
        val manualType = PresenceActivityType.fromStored(preferences.getString(KEY_MANUAL_TYPE, null))
        val manualText = runCatching {
            PresencePolicy.normalizeText(preferences.getString(KEY_MANUAL_TEXT, null).orEmpty())
        }.getOrDefault(PresencePolicy.DEFAULT_MANUAL.text)
        val interval = runCatching {
            PresencePolicy.normalizeInterval(
                preferences.getInt(KEY_INTERVAL, PresencePolicy.DEFAULT_INTERVAL_SECONDS)
            )
        }.getOrDefault(PresencePolicy.DEFAULT_INTERVAL_SECONDS)

        return PresenceConfig(
            mode = PresenceMode.fromStored(preferences.getString(KEY_MODE, null)),
            manual = PresenceActivity(manualType, manualText),
            intervalSeconds = interval
        )
    }

    fun saveManual(type: PresenceActivityType, text: String) {
        val activity = PresencePolicy.normalizeActivity(type, text)
        preferences.edit()
            .putString(KEY_MODE, PresenceMode.MANUAL.name)
            .putString(KEY_MANUAL_TYPE, activity.type.name)
            .putString(KEY_MANUAL_TEXT, activity.text)
            .apply()
    }

    fun setAuto(enabled: Boolean, intervalSeconds: Int) {
        val interval = PresencePolicy.normalizeInterval(intervalSeconds)
        preferences.edit()
            .putString(KEY_MODE, if (enabled) PresenceMode.AUTO.name else PresenceMode.MANUAL.name)
            .putInt(KEY_INTERVAL, interval)
            .apply()
    }

    fun reset() {
        preferences.edit().clear().apply()
    }

    companion object {
        private const val PREFERENCES_NAME = "kirinbots_presence"
        private const val KEY_MODE = "mode"
        private const val KEY_MANUAL_TYPE = "manual_type"
        private const val KEY_MANUAL_TEXT = "manual_text"
        private const val KEY_INTERVAL = "auto_interval_seconds"
    }
}

object BotPresenceUiState {
    private val mutableSnapshot = MutableStateFlow(BotPresenceSnapshot())
    val snapshot: StateFlow<BotPresenceSnapshot> = mutableSnapshot.asStateFlow()

    internal fun update(value: BotPresenceSnapshot) {
        if (mutableSnapshot.value != value) mutableSnapshot.value = value
    }
}

/**
 * Owns the Android Presence loop for the one Kord client created by DiscordBotRuntime.
 * Configuration is stored separately from the encrypted Discord token.
 */
class DiscordPresenceManager(context: Context) {
    private data class TimedChatActivity(
        val value: PresenceChatActivity,
        val expiresAtElapsedMillis: Long
    )

    private val store = PresenceSettingsStore(context.applicationContext)

    @Volatile
    private var pendingChatActivity: TimedChatActivity? = null

    @Volatile
    private var monitorJob: Job? = null

    @Volatile
    private var forceRefresh = true

    @Volatile
    private var lastAppliedKey: String? = null

    @Volatile
    private var lastFailureLogAtMillis = 0L

    @Synchronized
    fun notifyChatActivity(
        kind: PresenceChatKind,
        value: String = "",
        durationMillis: Long? = null
    ): Boolean {
        if (store.load().mode != PresenceMode.AUTO) {
            pendingChatActivity = null
            forceRefresh = true
            return false
        }

        val activity = PresencePolicy.chatActivity(kind, value) ?: return false
        val duration = durationMillis?.coerceIn(MIN_CHAT_DURATION_MILLIS, MAX_CHAT_DURATION_MILLIS)
            ?: kind.defaultDurationMillis
        pendingChatActivity = TimedChatActivity(
            value = activity,
            expiresAtElapsedMillis = SystemClock.elapsedRealtime() + duration
        )
        forceRefresh = true
        return true
    }

    @Synchronized
    fun clearChatActivity() {
        if (pendingChatActivity != null) {
            pendingChatActivity = null
            forceRefresh = true
        }
    }

    @Synchronized
    private fun activeChatActivity(nowElapsedMillis: Long): PresenceChatActivity? {
        val pending = pendingChatActivity ?: return null
        if (nowElapsedMillis >= pending.expiresAtElapsedMillis) {
            pendingChatActivity = null
            return null
        }
        return pending.value
    }

    fun start(
        kord: Kord,
        musicSnapshot: () -> MusicPresenceSnapshot
    ) {
        if (monitorJob?.isActive == true) {
            forceRefresh = true
            return
        }

        forceRefresh = true
        lastAppliedKey = null
        clearChatActivity()
        monitorJob = kord.launch {
            var rotationIndex = 0
            var lastMusicState: MusicPresenceState? = null
            var wasChatActive = false
            var idleSinceMillis = System.currentTimeMillis()

            try {
                while (isActive) {
                    val config = store.load()
                    val music = runCatching { musicSnapshot() }
                        .getOrDefault(MusicPresenceSnapshot())
                    val now = System.currentTimeMillis()
                    val chat = if (config.mode == PresenceMode.AUTO) {
                        activeChatActivity(SystemClock.elapsedRealtime())
                    } else {
                        clearChatActivity()
                        null
                    }
                    val chatActive = chat != null

                    if (config.mode == PresenceMode.AUTO) {
                        if (music.state == MusicPresenceState.IDLE) {
                            if (lastMusicState != MusicPresenceState.IDLE || (wasChatActive && !chatActive)) {
                                idleSinceMillis = now
                            }
                            if (chatActive) {
                                idleSinceMillis = now
                            } else if (now - idleSinceMillis >= config.intervalSeconds * 1_000L) {
                                rotationIndex = (rotationIndex + 1) % PresencePolicy.AUTO_ACTIVITIES.size
                                idleSinceMillis = now
                            }
                        } else {
                            idleSinceMillis = now
                        }
                    } else {
                        idleSinceMillis = now
                    }
                    wasChatActive = chatActive

                    val presentation = PresencePolicy.resolve(config, music, rotationIndex, chat)
                    val snapshot = BotPresenceSnapshot(
                        running = true,
                        mode = config.mode,
                        manual = config.manual,
                        intervalSeconds = config.intervalSeconds,
                        effective = presentation.activity,
                        source = presentation.source,
                        runtimeState = presentation.runtimeState
                    )
                    BotPresenceUiState.update(snapshot)

                    val activityKey = presentation.activity.type.name + "\u0000" + presentation.activity.text
                    if (forceRefresh || activityKey != lastAppliedKey) {
                        try {
                            kord.editPresence {
                                status = PresenceStatus.Online
                                when (presentation.activity.type) {
                                    PresenceActivityType.PLAYING -> playing(presentation.activity.text)
                                    PresenceActivityType.LISTENING -> listening(presentation.activity.text)
                                    PresenceActivityType.WATCHING -> watching(presentation.activity.text)
                                    PresenceActivityType.COMPETING -> competing(presentation.activity.text)
                                }
                            }
                            lastAppliedKey = activityKey
                            forceRefresh = false
                        } catch (cancelled: CancellationException) {
                            throw cancelled
                        } catch (error: Exception) {
                            val logNow = System.currentTimeMillis()
                            if (logNow - lastFailureLogAtMillis >= FAILURE_LOG_INTERVAL_MILLIS) {
                                lastFailureLogAtMillis = logNow
                                RuntimeEventMonitor.warning(
                                    "Discord Presence",
                                    "Activity update failed; it will be retried while the Gateway is ready.",
                                    error
                                )
                            }
                        }
                    }

                    lastMusicState = music.state
                    delay(POLL_INTERVAL_MILLIS)
                }
            } finally {
                BotPresenceUiState.update(snapshotFor(store.load(), running = false))
                if (monitorJob?.isActive == false) monitorJob = null
            }
        }
    }

    fun refresh() {
        forceRefresh = true
    }

    fun stop() {
        monitorJob?.cancel()
        monitorJob = null
        pendingChatActivity = null
        forceRefresh = true
        lastAppliedKey = null
        BotPresenceUiState.update(snapshotFor(store.load(), running = false))
    }

    private fun snapshotFor(config: PresenceConfig, running: Boolean): BotPresenceSnapshot {
        val presentation = PresencePolicy.resolve(config, MusicPresenceSnapshot(), 0)
        return BotPresenceSnapshot(
            running = running,
            mode = config.mode,
            manual = config.manual,
            intervalSeconds = config.intervalSeconds,
            effective = presentation.activity,
            source = presentation.source,
            runtimeState = presentation.runtimeState
        )
    }

    companion object {
        private const val POLL_INTERVAL_MILLIS = 1_000L
        private const val FAILURE_LOG_INTERVAL_MILLIS = 30_000L
        private const val MIN_CHAT_DURATION_MILLIS = 50L
        private const val MAX_CHAT_DURATION_MILLIS = 60_000L
    }
}
