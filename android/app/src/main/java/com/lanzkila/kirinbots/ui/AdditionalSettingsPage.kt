package com.lanzkila.kirinbots.ui

import android.content.Context
import android.content.Intent
import android.net.Uri
import android.provider.Settings
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.FilledTonalButton
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import com.lanzkila.kirinbots.runtime.BotConnectionState
import com.lanzkila.kirinbots.runtime.BotRuntimeState
import com.lanzkila.kirinbots.runtime.DataBackupManager
import com.lanzkila.kirinbots.runtime.KirinBackupManager
import com.lanzkila.kirinbots.runtime.KirinBackupPreview
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.io.ByteArrayOutputStream
import java.io.File

private const val SETTINGS_PREFERENCES_FILE = "kirinbots_additional_settings"

private data class AppSettingSpec(
    val key: String,
    val title: String,
    val summary: String,
    val defaultValue: String,
    val options: List<String> = emptyList()
) {
    val isToggle: Boolean get() = options.isEmpty()
}

@Composable
fun AdditionalSettingsPage(
    pageKey: String,
    modifier: Modifier = Modifier
) {
    val context = LocalContext.current
    val preferences = remember(context) {
        context.getSharedPreferences(SETTINGS_PREFERENCES_FILE, Context.MODE_PRIVATE)
    }
    val scope = rememberCoroutineScope()
    val runtimeSnapshot by BotRuntimeState.snapshot.collectAsState()
    val botStopped = runtimeSnapshot.state == BotConnectionState.STOPPED
    var pendingExportBytes by remember { mutableStateOf<ByteArray?>(null) }
    var pendingRestoreBytes by remember { mutableStateOf<ByteArray?>(null) }
    var restorePreview by remember { mutableStateOf<KirinBackupPreview?>(null) }
    var resetGeneration by remember { mutableIntStateOf(0) }
    var showResetDialog by remember { mutableStateOf(false) }
    var showClearCacheDialog by remember { mutableStateOf(false) }
    var clearingCache by remember { mutableStateOf(false) }
    var cacheBytes by remember(context) { mutableStateOf(appCacheSize(context)) }
    var backupLoading by remember { mutableStateOf(false) }
    var backupMessage by remember { mutableStateOf<String?>(null) }

    val createBackupDocument = rememberLauncherForActivityResult(
        contract = ActivityResultContracts.CreateDocument("application/zip")
    ) { uri ->
        val bytes = pendingExportBytes
        pendingExportBytes = null
        if (uri == null || bytes == null) {
            backupLoading = false
            backupMessage = "Universal backup export cancelled."
        } else {
            scope.launch {
                try {
                    withContext(Dispatchers.IO) {
                        val output = context.contentResolver.openOutputStream(uri, "wt")
                            ?: error("Android could not open the selected backup destination.")
                        output.use { it.write(bytes) }
                    }
                    backupMessage = "Universal .kbu backup saved successfully (" + bytes.size + " bytes)."
                } catch (cancelled: CancellationException) {
                    throw cancelled
                } catch (error: Exception) {
                    backupMessage = "Universal backup save failed: " +
                        (error.message?.takeIf { it.isNotBlank() } ?: "Storage error.")
                } finally {
                    backupLoading = false
                }
            }
        }
    }

    val openBackupDocument = rememberLauncherForActivityResult(
        contract = ActivityResultContracts.OpenDocument()
    ) { uri ->
        if (uri == null) {
            backupMessage = "Universal backup selection cancelled."
        } else {
            scope.launch {
                backupLoading = true
                backupMessage = null
                try {
                    val bytes = withContext(Dispatchers.IO) { readKirinBackupDocument(context, uri) }
                    val preview = withContext(Dispatchers.IO) { KirinBackupManager(context).inspect(bytes) }
                    pendingRestoreBytes = bytes
                    restorePreview = preview
                    backupMessage = "Backup validated. Review the preview before restoring."
                } catch (cancelled: CancellationException) {
                    throw cancelled
                } catch (error: Exception) {
                    pendingRestoreBytes = null
                    restorePreview = null
                    backupMessage = "Backup validation failed: " +
                        (error.message?.takeIf { it.isNotBlank() } ?: "Invalid archive.")
                } finally {
                    backupLoading = false
                }
            }
        }
    }

    val title = additionalSettingsTitle(pageKey)
    val specs = additionalSettingsFor(pageKey)

    Column(
        modifier = modifier
            .fillMaxSize()
            .verticalScroll(rememberScrollState())
            .padding(horizontal = 18.dp, vertical = 18.dp),
        verticalArrangement = Arrangement.spacedBy(12.dp)
    ) {
        Text(title.uppercase(), style = MaterialTheme.typography.labelLarge, color = MaterialTheme.colorScheme.onSurfaceVariant)
        Text(
            additionalSettingsDescription(pageKey),
            style = MaterialTheme.typography.bodyMedium,
            color = MaterialTheme.colorScheme.onSurfaceVariant
        )

        when (pageKey) {
            "STORAGE" -> {
                SettingsInfoPanel(
                    title = "App cache",
                    value = formatSettingsBytes(cacheBytes),
                    detail = "Only temporary cache files are counted. Bot settings, tokens and persistent data are kept separately."
                )
                Button(
                    onClick = { showClearCacheDialog = true },
                    enabled = cacheBytes > 0L && !clearingCache,
                    modifier = Modifier.fillMaxWidth()) {
                    Text(if (clearingCache) "Clearing cache…" else "Clear temporary cache")
                }
                if (clearingCache) {
                    CircularProgressIndicator()
                }
            }

            "BACKUP" -> {
                SettingsInfoPanel(
                    title = "Device-local snapshot",
                    value = "Legacy ZIP archive",
                    detail = "Creates a private snapshot of supported persistent bot data on this device. This existing ZIP format is separate from the cross-platform .kbu format."
                )
                Button(
                    onClick = {
                        scope.launch {
                            backupLoading = true
                            backupMessage = null
                            try {
                                val result = withContext(Dispatchers.IO) {
                                    DataBackupManager(context).createNow()
                                }
                                backupMessage = when {
                                    result.created -> "Backup created: " + result.fileName +
                                        ". It is stored in the app's private data/backups folder."
                                    else -> "No persistent data files were available to back up."
                                }
                            } catch (cancelled: CancellationException) {
                                throw cancelled
                            } catch (error: Exception) {
                                backupMessage = "Backup failed: " +
                                    (error.message?.takeIf { it.isNotBlank() } ?: "Unexpected storage error.")
                            } finally {
                                backupLoading = false
                            }
                        }
                    },
                    enabled = !backupLoading,
                    modifier = Modifier.fillMaxWidth()) {
                    Text(if (backupLoading) "Creating backup…" else "Create local snapshot")
                }
                backupMessage?.let {
                    SettingsInfoPanel(
                        "Local snapshot result",
                        it,
                        "This is the existing device-local ZIP backup. Import/restore is not available in this screen."
                    )
                }
                SettingsInfoPanel(
                    title = "Local ZIP restore",
                    value = "Not available yet",
                    detail = "The legacy ZIP restore flow needs archive validation, a safety snapshot and conflict handling before it can replace app data."
                )

                SettingsInfoPanel(
                    title = "Universal backup",
                    value = "KirinBots.KirinBackup (.kbu)",
                    detail = "One portable archive for Android, Windows CMD and Windows Desktop. Only reviewed persistent stores are included; credentials, caches and active Music/Voice sessions are excluded."
                )
                SettingsInfoPanel(
                    title = "Runtime safety",
                    value = if (botStopped) "Bot stopped — operations available" else "Stop the bot first",
                    detail = "Create and Restore are enabled only while the Android bot is stopped so the backup cannot capture partially changing data."
                )
                Button(
                    onClick = {
                        if (!botStopped || backupLoading) return@Button
                        scope.launch {
                            backupLoading = true
                            backupMessage = null
                            try {
                                val (bytes, receipt) = withContext(Dispatchers.IO) {
                                    KirinBackupManager(context).createBackup()
                                }
                                pendingExportBytes = bytes
                                createBackupDocument.launch(receipt.fileName)
                            } catch (cancelled: CancellationException) {
                                backupLoading = false
                                throw cancelled
                            } catch (error: Exception) {
                                backupLoading = false
                                backupMessage = "Universal backup failed: " +
                                    (error.message?.takeIf { it.isNotBlank() } ?: "Unexpected storage error.")
                            }
                        }
                    },
                    enabled = botStopped && !backupLoading,
                    modifier = Modifier.fillMaxWidth()
                ) {
                    Text(if (backupLoading && pendingExportBytes == null) "Preparing .kbu…" else "Create universal backup (.kbu)")
                }
                FilledTonalButton(
                    onClick = {
                        if (!botStopped || backupLoading) return@FilledTonalButton
                        openBackupDocument.launch(arrayOf("application/zip", "application/octet-stream"))
                    },
                    enabled = botStopped && !backupLoading,
                    modifier = Modifier.fillMaxWidth()
                ) {
                    Text(if (backupLoading) "Validating backup…" else "Choose .kbu and preview")
                }
                backupMessage?.let { message ->
                    SettingsInfoPanel(
                        title = "Universal backup status",
                        value = message,
                        detail = "The selected document remains unchanged unless you confirm a validated restore."
                    )
                }
                restorePreview?.let { preview ->
                    AlertDialog(
                        onDismissRequest = {
                            restorePreview = null
                            pendingRestoreBytes = null
                        },
                        title = { Text("Restore KirinBackup?") },
                        text = {
                            Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
                                Text("Source: " + preview.sourcePlatform.uppercase())
                                Text("App version: " + preview.appVersion)
                                Text("Created: " + preview.createdAtUtc)
                                Text("Guilds: " + preview.guildCount + " · Users: " + preview.userCount)
                                Text("Stores: " + preview.stores.joinToString(", "))
                                if (preview.skippedStores.isNotEmpty()) {
                                    Text("Optional stores skipped: " + preview.skippedStores.joinToString(", "))
                                }
                                Text("The current persistent data will be snapshotted before restore. The bot must remain stopped.")
                            }
                        },
                        confirmButton = {
                            TextButton(
                                enabled = botStopped && !backupLoading && pendingRestoreBytes != null,
                                onClick = {
                                    val bytes = pendingRestoreBytes ?: return@TextButton
                                    if (!botStopped) {
                                        backupMessage = "Stop the bot before restoring."
                                        return@TextButton
                                    }
                                    restorePreview = null
                                    backupLoading = true
                                    scope.launch {
                                        try {
                                            val receipt = withContext(Dispatchers.IO) {
                                                KirinBackupManager(context).restore(bytes)
                                            }
                                            backupMessage = "Restore completed. " + receipt.stores +
                                                " stores restored. Safety snapshot: " +
                                                (receipt.safetySnapshotPath ?: "saved in app data/backups")
                                        } catch (cancelled: CancellationException) {
                                            throw cancelled
                                        } catch (error: Exception) {
                                            backupMessage = "Restore failed: " +
                                                (error.message?.takeIf { it.isNotBlank() } ?: "Unexpected storage error.")
                                        } finally {
                                            pendingRestoreBytes = null
                                            backupLoading = false
                                        }
                                    }
                                }
                            ) { Text("Restore and keep snapshot") }
                        },
                        dismissButton = {
                            TextButton(
                                onClick = {
                                    restorePreview = null
                                    pendingRestoreBytes = null
                                }
                            ) { Text("Cancel") }
                        }
                    )
                }
            }

            "NOTIFICATIONS" -> {
                Button(
                    onClick = {
                        val intent = Intent(Settings.ACTION_APP_NOTIFICATION_SETTINGS)
                            .putExtra(Settings.EXTRA_APP_PACKAGE, context.packageName)
                        runCatching { context.startActivity(intent) }.onFailure {
                            context.startActivity(
                                Intent(
                                    Settings.ACTION_APPLICATION_DETAILS_SETTINGS,
                                    Uri.parse("package:" + context.packageName)
                                )
                            )
                        }
                    },
                    modifier = Modifier.fillMaxWidth()) {
                    Text("Open Android notification settings")
                }
            }

            "PRIVACY" -> {
                SettingsInfoPanel(
                    title = "Credential storage",
                    value = "Protected storage",
                    detail = "Bot credentials use the app's existing secure credential stores. These preference switches do not change token encryption."
                )
                FilledTonalButton(
                    onClick = {
                        context.startActivity(
                            Intent(
                                Settings.ACTION_APPLICATION_DETAILS_SETTINGS,
                                Uri.parse("package:" + context.packageName)
                            )
                        )
                    },
                    modifier = Modifier.fillMaxWidth()) {
                    Text("Open Android app settings")
                }
            }

            "ADVANCED" -> {
                FilledTonalButton(
                    onClick = { showResetDialog = true },
                    modifier = Modifier.fillMaxWidth()) {
                    Text("Reset added settings")
                }
            }
        }

        if (specs.isNotEmpty()) {
            Text(
                "PREFERENCES",
                style = MaterialTheme.typography.labelLarge,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
                fontWeight = FontWeight.SemiBold
            )
            specs.forEach { spec ->
                PreferenceSettingRow(
                    spec = spec,
                    preferences = preferences,
                    resetGeneration = resetGeneration
                )
            }
        }

        if (pageKey !in setOf("STORAGE", "BACKUP", "NOTIFICATIONS", "PRIVACY")) {
            SettingsInfoPanel(
                title = "Preference status",
                value = "Saved on this device",
                detail = "These selections are stored locally. Runtime integration is still pending for options that are not already supported by the current bot and media commands; changing them does not claim to alter those runtime behaviors yet."
            )
        }
    }

    if (showClearCacheDialog) {
        AlertDialog(
            onDismissRequest = { showClearCacheDialog = false },
            title = { Text("Clear temporary cache?") },
            text = { Text("This removes files from the app cache folders only. It does not delete bot settings, credentials or persistent bot data. Avoid clearing while a media task is active.") },
            confirmButton = {
                TextButton(
                    onClick = {
                        showClearCacheDialog = false
                        clearingCache = true
                        scope.launch {
                            withContext(Dispatchers.IO) { clearAppCache(context) }
                            cacheBytes = withContext(Dispatchers.IO) { appCacheSize(context) }
                            clearingCache = false
                        }
                    }
                ) { Text("Clear cache") }
            },
            dismissButton = {
                TextButton(onClick = { showClearCacheDialog = false }) { Text("Cancel") }
            }
        )
    }

    if (showResetDialog) {
        AlertDialog(
            onDismissRequest = { showResetDialog = false },
            title = { Text("Reset added settings?") },
            text = { Text("This resets only the new local preference values. It does not remove tokens, bot data, themes or engine files.") },
            confirmButton = {
                TextButton(
                    onClick = {
                        preferences.edit().clear().apply()
                        resetGeneration += 1
                        showResetDialog = false
                    }
                ) { Text("Reset preferences") }
            },
            dismissButton = {
                TextButton(onClick = { showResetDialog = false }) { Text("Cancel") }
            }
        )
    }
}

@Composable
private fun PreferenceSettingRow(
    spec: AppSettingSpec,
    preferences: android.content.SharedPreferences,
    resetGeneration: Int
) {
    val initialValue = remember(spec.key, resetGeneration) {
        if (spec.isToggle) {
            preferences.getBoolean(spec.key, spec.defaultValue.toBoolean()).toString()
        } else {
            preferences.getString(spec.key, null)
                ?.takeIf { it in spec.options }
                ?: spec.defaultValue
        }
    }
    var currentValue by remember(spec.key, resetGeneration) { mutableStateOf(initialValue) }
    var menuExpanded by remember(spec.key) { mutableStateOf(false) }

    Card(
        modifier = Modifier,
        colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surfaceContainer)
    ) {
        Row(
            modifier = Modifier.fillMaxWidth().padding(horizontal = 14.dp, vertical = 13.dp),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(12.dp)
        ) {
            Column(modifier = Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(3.dp)) {
                Text(spec.title, style = MaterialTheme.typography.titleSmall, fontWeight = FontWeight.SemiBold)
                Text(spec.summary, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
            }
            if (spec.isToggle) {
                Switch(
                    checked = currentValue.toBoolean(),
                    onCheckedChange = { checked ->
                        currentValue = checked.toString()
                        preferences.edit().putBoolean(spec.key, checked).apply()
                    }
                )
            } else {
                Box {
                    FilledTonalButton( modifier = Modifier, onClick = { menuExpanded = true }) {
                        Text(currentValue)
                    }
                    DropdownMenu(
                        expanded = menuExpanded,
                        onDismissRequest = { menuExpanded = false }
                    ) {
                        spec.options.forEach { option ->
                            DropdownMenuItem(
                                text = { Text(option) },
                                onClick = {
                                    currentValue = option
                                    preferences.edit().putString(spec.key, option).apply()
                                    menuExpanded = false
                                }
                            )
                        }
                    }
                }
            }
        }
    }
}

@Composable
private fun SettingsInfoPanel(
    title: String,
    value: String,
    detail: String
) {
    Card(
        modifier = Modifier,
        colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surfaceContainerHigh)
    ) {
        Column(
            modifier = Modifier.fillMaxWidth().padding(14.dp),
            verticalArrangement = Arrangement.spacedBy(4.dp)
        ) {
            Text(title.uppercase(), style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
            Text(value, style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.SemiBold)
            Text(detail, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
        }
    }
}

private fun readKirinBackupDocument(context: Context, uri: Uri): ByteArray {
    val maximumBytes = 64L * 1024L * 1024L
    val input = context.contentResolver.openInputStream(uri)
        ?: throw IllegalArgumentException("Android could not open the selected backup.")
    input.use { stream ->
        val output = ByteArrayOutputStream()
        val buffer = ByteArray(DEFAULT_BUFFER_SIZE)
        var total = 0L
        while (true) {
            val count = stream.read(buffer)
            if (count < 0) break
            total += count
            require(total <= maximumBytes) { "Backup exceeds the 64 MiB safety limit." }
            output.write(buffer, 0, count)
        }
        require(total > 0L) { "The selected backup is empty." }
        return output.toByteArray()
    }
}

private fun additionalSettingsTitle(pageKey: String): String = when (pageKey) {
    "GENERAL" -> "General Settings"
    "LANGUAGE" -> "Language"
    "NOTIFICATIONS" -> "Notifications"
    // "MEDIA_PREFERENCES" -> "Media Preferences" // Disabled: no active route.
    "STORAGE" -> "Storage & Cache"
    "NETWORK" -> "Network Settings"
    "PERFORMANCE" -> "Performance Settings"
    "PRIVACY" -> "Privacy & Security"
    "BACKUP" -> "Backup & Restore"
    "ADVANCED" -> "Advanced Settings"
    else -> "Settings"
}

private fun additionalSettingsDescription(pageKey: String): String = when (pageKey) {
    "GENERAL" -> "Set your preferred startup and runtime behavior."
    "LANGUAGE" -> "Choose the language preference to use when the app's translations are connected."
    "NOTIFICATIONS" -> "Manage Android notification permission and choose the event types you want to receive when those event notifications are supported."
    // "MEDIA_PREFERENCES" -> "Choose default media quality, formats and download behavior for compatible commands." // Disabled: not wired to server playback.
    "STORAGE" -> "Review temporary app cache and clear it without touching persistent bot data."
    "NETWORK" -> "Set preferred connection limits and data usage behavior for compatible network tasks."
    "PERFORMANCE" -> "Save device performance preferences for compatible background and media tasks."
    "PRIVACY" -> "Review credential protection and local privacy preferences."
    "BACKUP" -> "Manage device-local snapshots and review the planned universal .kbu backup format."
    "ADVANCED" -> "Configure diagnostics preferences and reset the added settings without touching credentials."
    else -> "Configure KirinBots preferences."
}

private fun additionalSettingsFor(pageKey: String): List<AppSettingSpec> = when (pageKey) {
    "GENERAL" -> listOf(
        AppSettingSpec("auto_start_bot", "Start bot automatically", "Preference only; automatic launch is not connected yet.", "false"),
        AppSettingSpec("auto_reconnect", "Auto reconnect", "Preference only; reconnect behavior is currently controlled by the bot runtime.", "true"),
        AppSettingSpec("keep_screen_awake", "Keep screen awake", "Preference only; display wake-lock integration is not connected yet.", "false"),
        AppSettingSpec("confirm_before_stop", "Confirm before stopping bot", "Preference only; stop confirmation is not connected yet.", "true"),
        AppSettingSpec("refresh_interval", "Refresh interval", "Preferred dashboard refresh interval.", "30 seconds", listOf("10 seconds", "30 seconds", "60 seconds"))
    )
    "LANGUAGE" -> listOf(
        AppSettingSpec("app_language", "App language", "Saved preference; complete UI translations are not connected yet.", "System Default", listOf("System Default", "English", "Bahasa Melayu"))
    )
    "NOTIFICATIONS" -> listOf(
        AppSettingSpec("notify_bot_status", "Bot online / offline", "Saved preference for future event notifications.", "true"),
        AppSettingSpec("notify_connection_errors", "Connection errors", "Saved preference for future event notifications.", "true"),
        AppSettingSpec("notify_download_complete", "Download completed", "Saved preference for future event notifications.", "true"),
        AppSettingSpec("notify_live_stream", "Live stream events", "Saved preference for future event notifications.", "false"),
        AppSettingSpec("notification_sound", "Notification sound", "Saved preference for future event notifications.", "true"),
        AppSettingSpec("notification_vibration", "Vibration", "Saved preference for future event notifications.", "true")
    )
//     "MEDIA_PREFERENCES" -> listOf(
//         AppSettingSpec("default_video_quality", "Default video quality", "Preferred quality for compatible media commands.", "Best available", listOf("Best available", "1080p", "720p", "480p", "360p")),
//         AppSettingSpec("default_audio_quality", "Default audio bitrate", "Preferred audio bitrate for compatible media commands.", "Best", listOf("Best", "320 kbps", "192 kbps", "128 kbps")),
//         AppSettingSpec("preferred_video_format", "Preferred video format", "Container preference for compatible media commands.", "Auto", listOf("Auto", "MP4", "MKV", "WebM")),
//         AppSettingSpec("preferred_audio_format", "Preferred audio format", "Container preference for compatible media commands.", "Auto", listOf("Auto", "MP3", "Opus", "AAC", "FLAC")),
//         AppSettingSpec("default_download_mode", "Default download mode", "Preferred mode for compatible media commands.", "Ask every time", listOf("Ask every time", "Video", "Audio")),
//         AppSettingSpec("auto_merge_media", "Auto merge audio and video", "Saved preference; only commands that read this value will apply it.", "true")
//     )
    "NETWORK" -> listOf(
        AppSettingSpec("connection_timeout", "Connection timeout", "Preferred timeout for compatible network tasks.", "30 seconds", listOf("15 seconds", "30 seconds", "60 seconds", "120 seconds")),
        AppSettingSpec("retry_attempts", "Retry attempts", "Preferred retry count for compatible network tasks.", "3", listOf("0", "1", "2", "3", "5")),
        AppSettingSpec("retry_delay", "Retry delay", "Preferred delay for compatible network tasks.", "3 seconds", listOf("1 second", "3 seconds", "5 seconds", "10 seconds")),
        AppSettingSpec("wifi_only", "Wi-Fi only", "Saved preference; data-transfer enforcement is not connected yet.", "false"),
        AppSettingSpec("data_saver", "Data saver", "Saved preference; bandwidth policy is not connected yet.", "false")
    )
    "PERFORMANCE" -> listOf(
        AppSettingSpec("background_processing", "Background processing", "Saved preference; foreground-service lifecycle remains Android-managed.", "true"),
        AppSettingSpec("max_concurrent_downloads", "Maximum concurrent downloads", "Preferred limit for compatible media tasks.", "2", listOf("1", "2", "3", "4", "5")),
        AppSettingSpec("battery_mode", "Battery preference", "Saved preference for future media/runtime tuning.", "Balanced", listOf("Battery Saver", "Balanced", "Performance")),
        AppSettingSpec("memory_monitor", "Memory monitor", "Saved preference; live resource monitoring is not connected yet.", "false"),
        AppSettingSpec("cpu_monitor", "CPU monitor", "Saved preference; live resource monitoring is not connected yet.", "false")
    )
    "PRIVACY" -> listOf(
        AppSettingSpec("hide_sensitive_information", "Hide sensitive information", "Saved preference; current credential stores remain protected independently.", "true"),
        AppSettingSpec("mask_tokens_in_logs", "Mask tokens in logs", "Saved preference; runtime log masking policy is not configurable yet.", "true"),
        AppSettingSpec("auto_lock_settings", "Auto-lock settings", "Saved preference; app lock integration is not connected yet.", "false"),
        AppSettingSpec("confirm_data_deletion", "Confirm before deleting data", "Saved preference for future destructive actions.", "true")
    )
    "ADVANCED" -> listOf(
        AppSettingSpec("debug_mode", "Debug mode", "Saved preference; runtime debug verbosity is not changed yet.", "false"),
        AppSettingSpec("log_level", "Log level", "Preferred diagnostic level for a future configurable logger.", "Info", listOf("Error", "Warning", "Info", "Debug")),
        AppSettingSpec("log_retention", "Log retention", "Preferred history retention for a future configurable logger.", "7 days", listOf("1 day", "3 days", "7 days", "14 days")),
        AppSettingSpec("experimental_features", "Experimental features", "Saved preference; experimental features remain disabled unless implemented.", "false")
    )
    else -> emptyList()
}

private fun appCacheSize(context: Context): Long =
    listOfNotNull(context.cacheDir, context.externalCacheDir)
        .distinct()
        .sumOf { directory ->
            directory.walkTopDown().filter { it.isFile }.sumOf { it.length() }
        }

private fun clearAppCache(context: Context) {
    listOfNotNull(context.cacheDir, context.externalCacheDir)
        .distinct()
        .forEach { directory ->
            directory.listFiles()?.forEach { item -> item.deleteRecursively() }
        }
}

private fun formatSettingsBytes(bytes: Long): String {
    if (bytes < 1024L) return bytes.toString() + " B"
    val units = listOf("KB", "MB", "GB")
    var value = bytes.toDouble()
    var index = -1
    while (value >= 1024.0 && index < units.lastIndex) {
        value /= 1024.0
        index += 1
    }
    return String.format(java.util.Locale.US, "%.1f %s", value, units[index])
}
