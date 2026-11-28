package com.lanzkila.kirinbots.runtime

import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow

enum class BotConnectionState {
    STOPPED,
    STARTING,
    CONNECTED,
    STOPPING,
    ERROR
}

data class BotRuntimeSnapshot(
    val state: BotConnectionState = BotConnectionState.STOPPED,
    val botName: String? = null,
    val serverCount: Int = 0,
    val serverName: String? = null,
    val runtimeStartedAtMillis: Long? = null,
    val message: String? = null
)

object BotRuntimeState {
    private val mutableSnapshot = MutableStateFlow(BotRuntimeSnapshot())
    val snapshot: StateFlow<BotRuntimeSnapshot> = mutableSnapshot.asStateFlow()

    internal fun update(value: BotRuntimeSnapshot) {
        mutableSnapshot.value = value
    }
}
