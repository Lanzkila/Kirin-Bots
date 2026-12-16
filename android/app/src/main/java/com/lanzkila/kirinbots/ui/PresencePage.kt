package com.lanzkila.kirinbots.ui

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Check
import androidx.compose.material.icons.filled.Refresh
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.FilledTonalButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.ui.unit.dp
import com.lanzkila.kirinbots.runtime.BotPresenceUiState
import com.lanzkila.kirinbots.runtime.PresenceActivityType
import com.lanzkila.kirinbots.runtime.PresenceMode
import com.lanzkila.kirinbots.runtime.PresencePolicy
import com.lanzkila.kirinbots.runtime.PresenceSettingsStore

@Composable
fun PresencePage(modifier: Modifier = Modifier) {
    val context = LocalContext.current
    val store = remember(context) { PresenceSettingsStore(context.applicationContext) }
    val initialConfig = remember(store) { store.load() }
    val runtime by BotPresenceUiState.snapshot.collectAsState()

    var selectedType by remember(store) { mutableStateOf(initialConfig.manual.type) }
    var manualText by remember(store) { mutableStateOf(initialConfig.manual.text) }
    var autoEnabled by remember(store) { mutableStateOf(initialConfig.mode == PresenceMode.AUTO) }
    var intervalText by remember(store) { mutableStateOf(initialConfig.intervalSeconds.toString()) }
    var activityMenuExpanded by remember { mutableStateOf(false) }
    var message by remember { mutableStateOf<String?>(null) }

    fun saveManual() {
        try {
            store.saveManual(selectedType, manualText)
            autoEnabled = false
            message = "Manual Presence saved."
        } catch (error: IllegalArgumentException) {
            message = error.message ?: "Invalid activity text."
        } catch (error: Exception) {
            message = error.message ?: "Could not save Presence."
        }
    }

    fun changeAuto(enabled: Boolean) {
        try {
            val interval = if (enabled) {
                intervalText.toIntOrNull()
                    ?: throw IllegalArgumentException("Enter a valid Auto interval.")
            } else {
                store.load().intervalSeconds
            }
            store.setAuto(enabled, interval)
            autoEnabled = enabled
            if (enabled) intervalText = interval.toString()
            message = if (enabled) {
                "Auto Presence enabled. Idle activity rotates every $interval seconds."
            } else {
                "Auto Presence disabled. Your saved Manual activity is active."
            }
        } catch (error: IllegalArgumentException) {
            message = error.message ?: "Invalid Auto interval."
        } catch (error: Exception) {
            message = error.message ?: "Could not update Auto Presence."
        }
    }

    fun resetPresence() {
        try {
            store.reset()
            val defaults = store.load()
            selectedType = defaults.manual.type
            manualText = defaults.manual.text
            intervalText = defaults.intervalSeconds.toString()
            autoEnabled = false
            message = "Presence reset to Playing /help."
        } catch (error: Exception) {
            message = error.message ?: "Could not reset Presence."
        }
    }

    Column(
        modifier = modifier
            .fillMaxSize()
            .verticalScroll(rememberScrollState())
            .padding(horizontal = 18.dp, vertical = 16.dp),
        verticalArrangement = Arrangement.spacedBy(14.dp)
    ) {
        Row(
            modifier = Modifier.fillMaxWidth(),
            horizontalArrangement = Arrangement.SpaceBetween,
            verticalAlignment = Alignment.CenterVertically
        ) {
            Column(verticalArrangement = Arrangement.spacedBy(3.dp)) {
                Text("DISCORD PRESENCE", style = MaterialTheme.typography.labelLarge, color = MaterialTheme.colorScheme.primary)
                Text(
                    if (runtime.running) "Connected to the running bot" else "Start the bot to control Presence",
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant
                )
            }
            Text(
                if (runtime.running) "ONLINE" else "OFFLINE",
                style = MaterialTheme.typography.labelMedium,
                color = if (runtime.running) MaterialTheme.colorScheme.primary else MaterialTheme.colorScheme.onSurfaceVariant,
                fontWeight = FontWeight.Bold
            )
        }

        Card(
            modifier = Modifier.fillMaxWidth(),
            colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surfaceContainer)
        ) {
            Column(
                modifier = Modifier.fillMaxWidth().padding(16.dp),
                verticalArrangement = Arrangement.spacedBy(8.dp)
            ) {
                Text("Current activity", style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.SemiBold)
                Text(
                    runtime.effective.type.label,
                    style = MaterialTheme.typography.labelMedium,
                    color = MaterialTheme.colorScheme.primary
                )
                Text(runtime.effective.text, style = MaterialTheme.typography.headlineSmall, fontWeight = FontWeight.SemiBold)
                Text(
                    when {
                        !runtime.running -> "Waiting for the Android bot runtime."
                        runtime.source == "runtime" -> "Automatic runtime override · " + runtimeStateLabel(runtime.runtimeState)
                        runtime.source == "auto" -> "Automatic idle rotation"
                        else -> "Manual activity"
                    },
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant
                )
            }
        }

        Card(
            modifier = Modifier.fillMaxWidth(),
            colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surfaceContainer)
        ) {
            Column(
                modifier = Modifier.fillMaxWidth().padding(16.dp),
                verticalArrangement = Arrangement.spacedBy(12.dp)
            ) {
                Text("Manual activity", style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.SemiBold)
                Text(
                    "Choose an activity type and text. Saving Manual turns Auto rotation off.",
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant
                )
                Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
                    Text("Activity type", style = MaterialTheme.typography.labelMedium)
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        FilledTonalButton(onClick = { activityMenuExpanded = true }) {
                            Text(selectedType.label)
                        }
                        DropdownMenu(
                            expanded = activityMenuExpanded,
                            onDismissRequest = { activityMenuExpanded = false }
                        ) {
                            PresenceActivityType.entries.forEach { type ->
                                DropdownMenuItem(
                                    text = { Text(type.label) },
                                    onClick = {
                                        selectedType = type
                                        activityMenuExpanded = false
                                    }
                                )
                            }
                        }
                    }
                }
                OutlinedTextField(
                    value = manualText,
                    onValueChange = { value ->
                        if (value.codePointCount(0, value.length) <= PresencePolicy.MAX_ACTIVITY_LENGTH) {
                            manualText = value
                        }
                    },
                    modifier = Modifier.fillMaxWidth(),
                    label = { Text("Activity text") },
                    supportingText = { Text("${manualText.codePointCount(0, manualText.length)}/${PresencePolicy.MAX_ACTIVITY_LENGTH}") },
                    singleLine = true,
                    enabled = runtime.running
                )
                Button(
                    onClick = ::saveManual,
                    modifier = Modifier.fillMaxWidth(),
                    enabled = runtime.running
                ) {
                    androidx.compose.material3.Icon(Icons.Default.Check, contentDescription = null)
                    Spacer(Modifier.padding(start = 4.dp))
                    Text("Apply Manual")
                }
            }
        }

        Card(
            modifier = Modifier.fillMaxWidth(),
            colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surfaceContainer)
        ) {
            Column(
                modifier = Modifier.fillMaxWidth().padding(16.dp),
                verticalArrangement = Arrangement.spacedBy(12.dp)
            ) {
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.SpaceBetween,
                    verticalAlignment = Alignment.CenterVertically
                ) {
                    Column(modifier = Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(3.dp)) {
                        Text("Auto rotation", style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.SemiBold)
                        Text(
                            if (autoEnabled) "Enabled" else "Disabled",
                            style = MaterialTheme.typography.bodySmall,
                            color = MaterialTheme.colorScheme.onSurfaceVariant
                        )
                    }
                    Switch(
                        checked = autoEnabled,
                        onCheckedChange = ::changeAuto,
                        enabled = runtime.running
                    )
                }
                OutlinedTextField(
                    value = intervalText,
                    onValueChange = { intervalText = it.filter(Char::isDigit).take(4) },
                    modifier = Modifier.fillMaxWidth(),
                    label = { Text("Idle interval (seconds)") },
                    supportingText = { Text("30–3600 seconds · Default 45 seconds") },
                    keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number),
                    singleLine = true,
                    enabled = runtime.running && !autoEnabled
                )
                Text("Idle rotation", style = MaterialTheme.typography.labelLarge)
                PresencePolicy.AUTO_ACTIVITIES.forEachIndexed { index, activity ->
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        horizontalArrangement = Arrangement.spacedBy(10.dp),
                        verticalAlignment = Alignment.CenterVertically
                    ) {
                        Text("${index + 1}.", color = MaterialTheme.colorScheme.onSurfaceVariant)
                        Text(activity.type.label, style = MaterialTheme.typography.labelMedium, color = MaterialTheme.colorScheme.primary)
                        Text(activity.text, style = MaterialTheme.typography.bodyMedium)
                    }
                }
                OutlinedButton(
                    onClick = { changeAuto(!autoEnabled) },
                    modifier = Modifier.fillMaxWidth(),
                    enabled = runtime.running
                ) {
                    Text(if (autoEnabled) "Disable Auto" else "Enable Auto")
                }
            }
        }

        OutlinedButton(
            onClick = ::resetPresence,
            modifier = Modifier.fillMaxWidth(),
            enabled = runtime.running
        ) {
            androidx.compose.material3.Icon(Icons.Default.Refresh, contentDescription = null)
            Spacer(Modifier.padding(start = 4.dp))
            Text("Reset to Playing /help")
        }

        if (!message.isNullOrBlank()) {
            Text(
                message.orEmpty(),
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant
            )
        }
        Spacer(Modifier.height(8.dp))
    }
}

private fun runtimeStateLabel(state: com.lanzkila.kirinbots.runtime.MusicPresenceState): String =
    when (state) {
        com.lanzkila.kirinbots.runtime.MusicPresenceState.IDLE -> "Idle"
        com.lanzkila.kirinbots.runtime.MusicPresenceState.PLAYING -> "Music playing"
        com.lanzkila.kirinbots.runtime.MusicPresenceState.PAUSED -> "Music paused"
        com.lanzkila.kirinbots.runtime.MusicPresenceState.BUFFERING -> "Music loading"
        com.lanzkila.kirinbots.runtime.MusicPresenceState.RECONNECTING -> "Voice reconnecting"
    }
