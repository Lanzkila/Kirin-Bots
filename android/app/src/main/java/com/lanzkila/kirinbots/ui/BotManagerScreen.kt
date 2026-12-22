package com.lanzkila.kirinbots.ui

import android.Manifest
import android.content.ClipData
import android.content.ClipboardManager
import android.content.Context
import android.widget.Toast
import android.content.pm.PackageManager
import android.os.Build
import androidx.activity.compose.BackHandler
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.animation.AnimatedContent
import androidx.compose.animation.AnimatedVisibility
import androidx.compose.animation.expandVertically
import androidx.compose.animation.shrinkVertically
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.animation.slideInHorizontally
import androidx.compose.animation.slideInVertically
import androidx.compose.animation.slideOutHorizontally
import androidx.compose.animation.togetherWith
import androidx.compose.foundation.Image
import androidx.compose.foundation.ScrollState
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.ExpandLess
import androidx.compose.material.icons.filled.ExpandMore
import androidx.compose.material.icons.filled.History
import androidx.compose.material.icons.filled.Movie
import com.arthenica.ffmpegkit.FFmpegKit
import com.arthenica.ffmpegkit.FFmpegKitConfig
import com.arthenica.ffmpegkit.ReturnCode
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import okhttp3.OkHttpClient
import okhttp3.Request
import org.json.JSONArray
import org.json.JSONObject
import java.util.concurrent.TimeUnit
import androidx.compose.material.icons.filled.ArrowBack
import androidx.compose.material.icons.filled.ChevronRight
import androidx.compose.material.icons.filled.Info
import androidx.compose.material.icons.filled.Key
import androidx.compose.material.icons.filled.Home
import androidx.compose.material.icons.filled.Code
import androidx.compose.material.icons.filled.ContentCopy
import androidx.compose.material.icons.filled.Article
import androidx.compose.material.icons.filled.Notifications
import androidx.compose.material.icons.filled.PowerSettingsNew
import androidx.compose.material.icons.filled.KeyboardArrowDown
// import androidx.compose.material.icons.filled.Menu // Hamburger navigation disabled; Settings is directly accessible.
import androidx.compose.material.icons.filled.Palette
import androidx.compose.material.icons.filled.Refresh
import androidx.compose.material.icons.filled.GraphicEq
import androidx.compose.material.icons.filled.Settings
import androidx.compose.material.icons.filled.Update
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FloatingActionButton
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.NavigationBar
import androidx.compose.material3.NavigationBarItem
import androidx.compose.material3.FilledTonalButton
import androidx.compose.material3.TextField
import androidx.compose.material3.TextFieldDefaults
import androidx.compose.material3.RadioButton
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.Switch
import androidx.compose.material3.TopAppBar
import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.luminance
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.unit.dp
import com.lanzkila.kirinbots.BuildConfig
import com.lanzkila.kirinbots.R
import com.lanzkila.kirinbots.runtime.BotConnectionState
import com.lanzkila.kirinbots.runtime.AndroidAppUpdate
import com.lanzkila.kirinbots.runtime.AppUpdateManager
import com.lanzkila.kirinbots.runtime.AppUpdateChannel
import com.lanzkila.kirinbots.runtime.RuntimeLogEntry
import com.lanzkila.kirinbots.runtime.RuntimeLogSeverity
import com.lanzkila.kirinbots.media.FfmpegLiveConsoleMonitor
import com.lanzkila.kirinbots.media.FfmpegLiveConsoleSnapshot
import com.lanzkila.kirinbots.media.FfmpegLiveTask
import com.lanzkila.kirinbots.media.FfmpegLiveLogLine
import com.lanzkila.kirinbots.media.parseFfmpegVersionOutput
import com.lanzkila.kirinbots.media.ServerMusicPlaybackSupport
import com.lanzkila.kirinbots.media.inspectServerMusicPlaybackSupport
import com.lanzkila.kirinbots.media.hasFfmpegEncoder
import com.lanzkila.kirinbots.ui.theme.AppThemeMode
import com.lanzkila.kirinbots.ui.AppUpdateDialog
import androidx.compose.animation.core.FastOutSlowInEasing
import androidx.compose.animation.core.RepeatMode
import androidx.compose.animation.core.animateFloat
import androidx.compose.animation.core.infiniteRepeatable
import androidx.compose.animation.core.rememberInfiniteTransition
import androidx.compose.animation.core.tween
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.layout.onGloballyPositioned
import androidx.compose.ui.layout.positionInParent
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.snapshotFlow
import androidx.compose.runtime.withFrameNanos
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import java.time.Year
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

private enum class Page(val label: String, val icon: androidx.compose.ui.graphics.vector.ImageVector) {
    HOME("Home", Icons.Default.Home),
    COMMANDS("Commands", Icons.Default.Code),
    CONSOLE("Console", Icons.Default.Article),
    NOTIFICATIONS("Notifications", Icons.Default.Notifications),
    SETTINGS("Settings", Icons.Default.Settings),
    PRESENCE("Presence", Icons.Default.GraphicEq);

    companion object {
        fun fromStoredValue(value: String?): Page =
            entries.firstOrNull { it.name == value } ?: HOME
    }
}

private enum class SettingsDestination(
    val title: String,
    val icon: androidx.compose.ui.graphics.vector.ImageVector
) {
    ROOT("Settings", Icons.Default.Settings),
    GENERAL("General Settings", Icons.Default.Settings),
    LANGUAGE("Language", Icons.Default.Info),
    NOTIFICATIONS("Notifications", Icons.Default.Article),
    // MEDIA_PREFERENCES("Media Preferences", Icons.Default.Movie), // Disabled: not connected to server music playback.
    ENGINE_UPDATES("Engine Updates", Icons.Default.Update),
    MEDIA_ENGINES("Media engines", Icons.Default.Movie),
    STORAGE("Storage & Cache", Icons.Default.History),
    NETWORK("Network Settings", Icons.Default.Refresh),
    PERFORMANCE("Performance Settings", Icons.Default.Update),
    TOKENS("Tokens", Icons.Default.Key),
    PRIVACY("Privacy & Security", Icons.Default.Key),
    BACKUP("Backup & Restore", Icons.Default.ContentCopy),
    ADVANCED("Advanced Settings", Icons.Default.Code),
    THEME("Theme", Icons.Default.Palette),
    ABOUT("About", Icons.Default.Info);

    companion object {
        fun fromStoredValue(value: String?): SettingsDestination =
            entries.firstOrNull { it.name == value } ?: ROOT
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun BotManagerScreen(manager: BotManagerViewModel) {
    val context = LocalContext.current
    val lastPageStore = remember(context) { RememberLastPage(context.applicationContext) }
    val pageKeys = remember { Page.entries.mapTo(linkedSetOf()) { it.name } }
    val settingsDestinationKeys = remember {
        SettingsDestination.entries.mapTo(linkedSetOf()) { it.name }
    }

    var page by rememberSaveable {
        mutableStateOf(
            Page.fromStoredValue(
                lastPageStore.restore(
                    RememberLastPage.KEY_CURRENT_PAGE,
                    pageKeys,
                    Page.HOME.name
                )
            )
        )
    }
    var notificationRefreshSignal by remember { mutableStateOf(0) }
    var pageBeforeSettings by rememberSaveable {
        mutableStateOf(
            Page.fromStoredValue(
                lastPageStore.restore(
                    RememberLastPage.KEY_PAGE_BEFORE_SETTINGS,
                    pageKeys,
                    Page.HOME.name
                )
            ).takeUnless { it == Page.SETTINGS || it == Page.PRESENCE } ?: Page.HOME
        )
    }
    var pageBeforePresence by rememberSaveable {
        mutableStateOf(
            Page.fromStoredValue(
                lastPageStore.restore(
                    RememberLastPage.KEY_PAGE_BEFORE_PRESENCE,
                    pageKeys,
                    Page.HOME.name
                )
            ).takeUnless { it == Page.SETTINGS || it == Page.PRESENCE } ?: Page.HOME
        )
    }
    var presenceDirection by remember { mutableStateOf(1) }
    var settingsDestination by rememberSaveable {
        mutableStateOf(
            SettingsDestination.fromStoredValue(
                lastPageStore.restore(
                    RememberLastPage.KEY_SETTINGS_DESTINATION,
                    settingsDestinationKeys,
                    SettingsDestination.ROOT.name
                )
            )
        )
    }
    var settingsParentDestination by rememberSaveable {
        mutableStateOf(
            lastPageStore.restoreOptional(
                RememberLastPage.KEY_SETTINGS_PARENT,
                settingsDestinationKeys
            )?.let { SettingsDestination.fromStoredValue(it) }
        )
    }
    var settingsDirection by remember { mutableStateOf(1) }

    LaunchedEffect(page) {
        lastPageStore.save(RememberLastPage.KEY_CURRENT_PAGE, page.name)
    }
    LaunchedEffect(pageBeforeSettings) {
        lastPageStore.save(RememberLastPage.KEY_PAGE_BEFORE_SETTINGS, pageBeforeSettings.name)
    }
    LaunchedEffect(pageBeforePresence) {
        lastPageStore.save(RememberLastPage.KEY_PAGE_BEFORE_PRESENCE, pageBeforePresence.name)
    }
    LaunchedEffect(settingsDestination) {
        lastPageStore.save(
            RememberLastPage.KEY_SETTINGS_DESTINATION,
            settingsDestination.name
        )
    }
    LaunchedEffect(settingsParentDestination) {
        lastPageStore.saveOptional(
            RememberLastPage.KEY_SETTINGS_PARENT,
            settingsParentDestination?.name
        )
    }
    // var showNavigationMenu by remember { mutableStateOf(false) } // Hamburger navigation disabled.
    var showTokenDialog by remember { mutableStateOf(!manager.hasToken) }
    var showTelegramTokenDialog by remember { mutableStateOf(false) }
    var showTwitchCredentialsDialog by remember { mutableStateOf(false) }
    var showGeminiApiKeyDialog by remember { mutableStateOf(false) }

    val appUpdatePreferences = remember(context) {
        context.getSharedPreferences("kirinbots_app_updates", Context.MODE_PRIVATE)
    }

    var autoAppUpdateChecks by remember {
        mutableStateOf(appUpdatePreferences.getBoolean("auto_check_stable_updates", true))
    }
    var appUpdateChannel by remember(context) {
        mutableStateOf(AppUpdateManager.getSelectedChannel(context))
    }
    var appUpdateInfo by remember { mutableStateOf<AndroidAppUpdate?>(null) }
    var showAppUpdateDialog by remember { mutableStateOf(false) }
    var appUpdateChecking by remember { mutableStateOf(false) }
    var appUpdateDownloading by remember { mutableStateOf(false) }
    var appUpdateProgress by remember { mutableStateOf(0) }
    var appUpdateStatus by remember { mutableStateOf<String?>(null) }
    var appUpdateCheckGeneration by remember { mutableStateOf(0) }
    val appUpdateScope = rememberCoroutineScope()

    // LEGACY APP UPDATE FLOW — retained as // comments, intentionally disabled.
    //         context.getSharedPreferences("kirinbots_app_updates", Context.MODE_PRIVATE)
    //     }
    //     val appUpdateScope = rememberCoroutineScope()
    //     var autoAppUpdateChecks by remember {
    //         mutableStateOf(appUpdatePreferences.getBoolean("auto_check_stable_updates", true))
    //     }
    //     var appUpdateInfo by remember { mutableStateOf<AndroidAppUpdate?>(null) }
    //     var showAppUpdateDialog by remember { mutableStateOf(false) }
    //     var appUpdateChecking by remember { mutableStateOf(false) }
    //     var appUpdateDownloading by remember { mutableStateOf(false) }
    //     var appUpdateProgress by remember { mutableStateOf(0) }
    //     var appUpdateStatus by remember { mutableStateOf<String?>(null) }
    //
    //     fun checkForAppUpdates() {
    //         if (appUpdateChecking || appUpdateDownloading) return
    //         appUpdateScope.launch {
    //             appUpdateChecking = true
    //             appUpdateStatus = "Checking the latest stable Android release…"
    //             var checkCompleted = false
    //             try {
    //                 val latest = AppUpdateManager.checkForStableUpdate(context)
    //                 checkCompleted = true
    //                 appUpdateInfo = latest
    //                 if (latest != null) {
    //                     appUpdateStatus = "Stable version ${latest.version} is available."
    //                     showAppUpdateDialog = true
    //                 } else {
    //                     appUpdateStatus = "Kirin Bots is already using the latest stable version."
    //                 }
    //             } catch (error: Exception) {
    //                 appUpdateStatus = "Update check failed: " + (error.message ?: "Unknown error")
    //             } finally {
    //                 if (checkCompleted) {
    //                     appUpdatePreferences.edit()
    //                         .putLong("last_stable_check_at", System.currentTimeMillis())
    //                         .apply()
    //                 }
    //                 appUpdateChecking = false
    //             }
    //         }
    //     }
    //
    //     LaunchedEffect(autoAppUpdateChecks) {
    //         if (autoAppUpdateChecks) {
    //             val oneDayMillis = 24L * 60L * 60L * 1000L
    //             val lastCheck = appUpdatePreferences.getLong("last_stable_check_at", 0L)
    //             val elapsed = System.currentTimeMillis() - lastCheck
    //             val initialDelay = if (lastCheck == 0L) 2_500L else (oneDayMillis - elapsed).coerceAtLeast(0L)
    //             delay(initialDelay)
    //             checkForAppUpdates()
    //             while (true) {
    //                 delay(oneDayMillis)
    //                 checkForAppUpdates()
    //             }
    //         }
    //     }
    //
    //
    // End of preserved legacy app update flow.

    fun checkForAppUpdates(automatic: Boolean = false) {
        if (appUpdateChecking || appUpdateDownloading) return
        val channel = appUpdateChannel
        appUpdateCheckGeneration += 1
        val requestGeneration = appUpdateCheckGeneration
        appUpdateScope.launch {
            appUpdateChecking = true
            appUpdateStatus = if (automatic) {
                "Checking ${channel.displayName.lowercase(Locale.ROOT)} updates automatically…"
            } else {
                "Checking ${channel.displayName.lowercase(Locale.ROOT)} updates…"
            }
            try {
                val latest = AppUpdateManager.checkForUpdate(context, channel)
                if (requestGeneration != appUpdateCheckGeneration) return@launch
                appUpdateInfo = latest
                if (latest != null) {
                    appUpdateStatus = "${channel.displayName} version ${latest.version} is available."
                    showAppUpdateDialog = true
                } else {
                    appUpdateInfo = null
                    showAppUpdateDialog = false
                    appUpdateStatus = "Kirin Bots is up to date on the ${channel.displayName} channel."
                }
            } catch (cancelled: kotlinx.coroutines.CancellationException) {
                throw cancelled
            } catch (error: Exception) {
                if (requestGeneration == appUpdateCheckGeneration) {
                    appUpdateStatus = "Update check failed: " + (error.message ?: "Unknown error")
                }
            } finally {
                if (requestGeneration == appUpdateCheckGeneration) appUpdateChecking = false
            }
        }
    }

    LaunchedEffect(autoAppUpdateChecks, appUpdateChannel) {
        AppUpdateManager.syncInstalledVersionState(context)
        val installedChannel = AppUpdateManager.getSelectedChannel(context)
        if (installedChannel != appUpdateChannel) {
            appUpdateChannel = installedChannel
            return@LaunchedEffect
        }
        if (autoAppUpdateChecks) {
            AppUpdateManager.restoreCachedAvailableUpdate(context)?.let { cached ->
                appUpdateInfo = cached
                showAppUpdateDialog = true
                appUpdateStatus = "${cached.channel.displayName} version ${cached.version} is available."
            }
            if (AppUpdateManager.shouldRunAutomaticUpdateCheck(context)) {
                checkForAppUpdates(automatic = true)
            }
        }
    }

    val notificationPermission = rememberLauncherForActivityResult(
        ActivityResultContracts.RequestPermission()
    ) { granted ->
        if (granted) {
            manager.startBot()
        } else {
            manager.showError("Benarkan notifikasi supaya status bot boleh dipaparkan semasa berjalan.")
        }
    }

    fun startBotWithPermission() {
        if (!manager.hasToken) {
            showTokenDialog = true
            return
        }
        if (Build.VERSION.SDK_INT >= 33 &&
            context.checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED
        ) {
            notificationPermission.launch(Manifest.permission.POST_NOTIFICATIONS)
        } else {
            manager.startBot()
        }
    }

    fun openSettings() {
        pageBeforeSettings = page
        settingsDirection = 1
        settingsDestination = SettingsDestination.ROOT
        settingsParentDestination = null
        // showNavigationMenu = false // No hamburger dropdown remains.
        page = Page.SETTINGS
    }

    fun openSettingsDestination(destination: SettingsDestination) {
        settingsParentDestination = settingsDestination.takeIf { it != SettingsDestination.ROOT }
        settingsDirection = 1
        settingsDestination = destination
    }

    fun leaveSettings() {
        val parentDestination = settingsParentDestination
        if (parentDestination != null) {
            settingsDirection = -1
            settingsDestination = parentDestination
            settingsParentDestination = null
        } else if (settingsDestination != SettingsDestination.ROOT) {
            settingsDirection = -1
            settingsDestination = SettingsDestination.ROOT
        } else {
            page = pageBeforeSettings
        }
    }

    fun openPresence() {
        if (page == Page.SETTINGS || page == Page.PRESENCE) return
        pageBeforePresence = page
        presenceDirection = 1
        page = Page.PRESENCE
    }

    fun leavePresence() {
        presenceDirection = -1
        page = pageBeforePresence
    }

    fun refreshCurrentTab() {
        manager.refresh()
        if (page == Page.NOTIFICATIONS) {
            notificationRefreshSignal += 1
        }
    }

    BackHandler(enabled = page == Page.SETTINGS || page == Page.PRESENCE) {
        if (page == Page.PRESENCE) leavePresence() else leaveSettings()
    }

    val settingsTitle = settingsDestination.title
    val topBarTitle = when (page) {
        Page.SETTINGS -> settingsTitle
        Page.PRESENCE -> "Presence"
        else -> "KirinBots"
    }
    Scaffold(
        topBar = {
            TopAppBar(
                navigationIcon = {
                    when (page) {
                        Page.SETTINGS -> IconButton(onClick = ::leaveSettings) {
                            Icon(Icons.Default.ArrowBack, contentDescription = "Back")
                        }
                        Page.PRESENCE -> IconButton(onClick = ::leavePresence) {
                            Icon(Icons.Default.ArrowBack, contentDescription = "Back")
                        }
                        // Settings is placed with the refresh action on the right side of the app bar.
                        else -> Unit
                    }
                },
                title = {
                    if (page == Page.SETTINGS || page == Page.PRESENCE) {
                        Text(topBarTitle, fontWeight = FontWeight.SemiBold)
                    } else {
                        Row(verticalAlignment = Alignment.CenterVertically) {
                            Image(
                                painter = painterResource(id = R.drawable.kirinbots_brand),
                                contentDescription = "Kirin Bots mascot",
                                modifier = Modifier.size(48.dp)
                            )
                            Spacer(Modifier.width(8.dp))
                            Column {
                                Text("Kirin Bots", fontWeight = FontWeight.Bold)
                                Text(
                                    "ONE LOCAL DISCORD BOT",
                                    style = MaterialTheme.typography.labelSmall,
                                    color = MaterialTheme.colorScheme.onSurfaceVariant
                                )
                            }
                        }
                    }
                },
                actions = {
                    if (page != Page.SETTINGS && page != Page.PRESENCE) {
                        IconButton(modifier = Modifier, onClick = ::openPresence) {
                            Icon(Icons.Default.GraphicEq, contentDescription = "Open Presence")
                        }
                        if (page == Page.HOME || page == Page.CONSOLE || page == Page.NOTIFICATIONS) {
                            IconButton(modifier = Modifier, onClick = ::refreshCurrentTab) {
                                Icon(Icons.Default.Refresh, contentDescription = "Refresh current tab")
                            }
                        }
                        IconButton(modifier = Modifier, onClick = ::openSettings) {
                            Icon(Icons.Default.Settings, contentDescription = "Open settings")
                        }
                    }
                }
            )
        },
        bottomBar = {
            if (page != Page.SETTINGS && page != Page.PRESENCE) {
                NavigationBar {
                    listOf(Page.HOME, Page.COMMANDS, Page.CONSOLE, Page.NOTIFICATIONS).forEach { item ->
                        NavigationBarItem(
                            selected = page == item,
                            onClick = { page = item },
                            icon = { Icon(item.icon, contentDescription = null) },
                            label = { Text(item.label) }
                        )
                    }
                }
            }
        }
    ) { padding ->
        val contentPage = if (page == Page.PRESENCE) pageBeforePresence else page
        Box(Modifier.fillMaxSize()) {
        if (contentPage == Page.SETTINGS) {
            AnimatedContent(
                targetState = settingsDestination,
                modifier = Modifier.fillMaxSize().padding(padding),
                transitionSpec = {
                    if (settingsDirection > 0) {
                        (slideInHorizontally { width -> width } + fadeIn()) togetherWith
                            (slideOutHorizontally { width -> -width } + fadeOut())
                    } else {
                        (slideInHorizontally { width -> -width } + fadeIn()) togetherWith
                            (slideOutHorizontally { width -> width } + fadeOut())
                    }
                },
                label = "settings-page-slide"
            ) { destination ->
                when (destination) {
                    SettingsDestination.ROOT -> SettingsLandingPage(
                        onNavigate = ::openSettingsDestination,
                        modifier = Modifier.fillMaxSize()
                    )
                    SettingsDestination.ABOUT -> AboutSettingsPage(
                        autoCheckEnabled = autoAppUpdateChecks,
                        onAutoCheckChange = { enabled ->
                            autoAppUpdateChecks = enabled
                            appUpdatePreferences.edit().putBoolean("auto_check_stable_updates", enabled).apply()
                        },
                        updateChannel = appUpdateChannel,
                        onUpdateChannelChange = { channel ->
                            appUpdateCheckGeneration += 1
                            appUpdateChecking = false
                            AppUpdateManager.setSelectedChannel(context, channel)
                            appUpdateChannel = channel
                            appUpdateInfo = null
                            showAppUpdateDialog = false
                            appUpdateStatus = "Update channel changed to ${channel.displayName}."
                        },
                        checkingUpdates = appUpdateChecking,
                        updateStatus = appUpdateStatus,
                        onCheckUpdates = { checkForAppUpdates(automatic = false) },
                        onOpenMediaEngines = { openSettingsDestination(SettingsDestination.MEDIA_ENGINES) },
                        modifier = Modifier.fillMaxSize()
                    )
                    SettingsDestination.MEDIA_ENGINES -> MediaEnginesPage(Modifier.fillMaxSize())
                    SettingsDestination.TOKENS -> TokensSettingsPage(
                        hasToken = manager.hasToken,
                        discordTokenInvalid = manager.snapshot.state == BotConnectionState.ERROR &&
                            manager.snapshot.message?.contains("authentication failed", ignoreCase = true) == true,
                        hasTelegramToken = manager.hasTelegramToken,
                        hasTwitchCredentials = manager.hasTwitchCredentials,
                        hasGeminiApiKey = manager.hasGeminiApiKey,
                        isOnline = manager.isOnline,
                        isBusy = manager.isBusy,
                        onSaveToken = { showTokenDialog = true },
                        onRemoveToken = manager::removeToken,
                        onSaveTelegramToken = { showTelegramTokenDialog = true },
                        onRemoveTelegramToken = manager::removeTelegramToken,
                        onSaveTwitchCredentials = { showTwitchCredentialsDialog = true },
                        onRemoveTwitchCredentials = manager::removeTwitchCredentials,
                        onSaveGeminiApiKey = { showGeminiApiKeyDialog = true },
                        onRemoveGeminiApiKey = manager::removeGeminiApiKey,
                        modifier = Modifier.fillMaxSize()
                    )
                    SettingsDestination.THEME -> ThemeSettingsPage(
                        selected = manager.themeMode,
                        onSelect = manager::updateThemeMode,
                        modifier = Modifier.fillMaxSize()
                    )
                    SettingsDestination.ENGINE_UPDATES -> EngineUpdatesPage(
                        lastPageStore = lastPageStore,
                        modifier = Modifier.fillMaxSize()
                    )
                    SettingsDestination.GENERAL,
                    SettingsDestination.LANGUAGE,
                    SettingsDestination.NOTIFICATIONS,
                    // SettingsDestination.MEDIA_PREFERENCES, // Disabled: not connected to server music playback.
                    SettingsDestination.STORAGE,
                    SettingsDestination.NETWORK,
                    SettingsDestination.PERFORMANCE,
                    SettingsDestination.PRIVACY,
                    SettingsDestination.BACKUP,
                    SettingsDestination.ADVANCED -> AdditionalSettingsPage(
                        pageKey = destination.name,
                        modifier = Modifier.fillMaxSize()
                    )
                }
            }
        } else if (contentPage == Page.NOTIFICATIONS) {
            NotificationFeedPage(
                refreshSignal = notificationRefreshSignal,
                modifier = Modifier.fillMaxSize().padding(padding)
            )
        } else if (contentPage == Page.HOME) {
            DashboardPage(
                manager = manager,
                onStart = ::startBotWithPermission,
                onOpenSettings = ::openSettings,
                modifier = Modifier
                    .fillMaxSize()
                    .padding(padding)
                    .padding(horizontal = 18.dp)
            )
        } else {
            val pageScrollState = rememberScrollState()
            val scrollModifier = if (contentPage == Page.CONSOLE) Modifier else Modifier.verticalScroll(pageScrollState)
            Column(
                modifier = Modifier
                    .fillMaxSize()
                    .padding(padding)
                    .padding(horizontal = 18.dp)
                    .then(scrollModifier),
                verticalArrangement = Arrangement.spacedBy(14.dp)
            ) {
                Spacer(Modifier.height(2.dp))
                when (contentPage) {
                    Page.HOME -> Unit
                    Page.COMMANDS -> CommandsPage(pageScrollState)
                    Page.CONSOLE -> ConsolePage(manager.events, Modifier.weight(1f))
                    Page.NOTIFICATIONS -> Unit
                    Page.SETTINGS -> Unit
                    Page.PRESENCE -> Unit
                }
            }
        }
        AnimatedVisibility(
            visible = page == Page.PRESENCE,
            modifier = Modifier
                .fillMaxSize()
                .padding(padding)
                .background(MaterialTheme.colorScheme.background),
            enter = slideInHorizontally(
                initialOffsetX = { width -> if (presenceDirection > 0) width else -width }
            ) + fadeIn(),
            exit = slideOutHorizontally(
                targetOffsetX = { width -> if (presenceDirection > 0) -width else width }
            ) + fadeOut(),
            label = "presence-page-slide"
        ) {
            PresencePage(Modifier.fillMaxSize())
        }
        }
    }

    if (showTokenDialog) {
        TokenDialog(
            onDismiss = { showTokenDialog = false },
            onSave = { value ->
                val saved = manager.saveToken(value)
                if (saved) showTokenDialog = false
            }
        )
    }

    if (showTelegramTokenDialog) {
        TelegramTokenDialog(
            onDismiss = { showTelegramTokenDialog = false },
            onSave = { value ->
                val saved = manager.saveTelegramToken(value)
                if (saved) showTelegramTokenDialog = false
            }
        )
    }

    if (showTwitchCredentialsDialog) {
        TwitchCredentialsDialog(
            onDismiss = { showTwitchCredentialsDialog = false },
            onSave = { clientId, clientSecret ->
                val saved = manager.saveTwitchCredentials(clientId, clientSecret)
                if (saved) showTwitchCredentialsDialog = false
            }
        )
    }
    if (showGeminiApiKeyDialog) {
        GeminiApiKeyDialog(
            onDismiss = { showGeminiApiKeyDialog = false },
            onSave = { value ->
                val saved = manager.saveGeminiApiKey(value)
                if (saved) showGeminiApiKeyDialog = false
            }
        )
    }

    val pendingAppUpdate = appUpdateInfo
    if (showAppUpdateDialog && pendingAppUpdate != null) {
        AppUpdateDialog(
            update = pendingAppUpdate,
            downloading = appUpdateDownloading,
            progress = appUpdateProgress,
            status = appUpdateStatus,
            onDismiss = { showAppUpdateDialog = false },
            onBackgroundDownload = {
                if (!AppUpdateManager.canRequestInstallPermission(context)) {
                    appUpdateStatus = "Allow Kirin Bots to install APKs from this source, then tap Download latar belakang again."
                    runCatching { AppUpdateManager.openInstallPermissionSettings(context) }
                        .onFailure {
                            appUpdateStatus = it.message
                                ?: "Unable to open Android install permission settings."
                        }
                } else if (!AppUpdateManager.canShowBackgroundAppUpdateNotification(context)) {
                    appUpdateStatus =
                        "Aktifkan notifikasi Kirin Bots dahulu. Download latar belakang memerlukan notifikasi pemasangan yang disahkan."
                    runCatching {
                        AppUpdateManager.openBackgroundUpdateNotificationSettings(context)
                    }.onFailure { error ->
                        appUpdateStatus = error.message
                            ?: "Tidak dapat membuka tetapan notifikasi Android."
                    }
                } else {
                    AppUpdateManager.enqueueBackgroundAppUpdate(context, pendingAppUpdate)
                        .onSuccess { downloadId ->
                            showAppUpdateDialog = false
                            appUpdateStatus =
                                "Download ${pendingAppUpdate.version} started in Android Download Manager (ID $downloadId)."
                        }
                        .onFailure { error ->
                            appUpdateStatus = error.message
                                ?: "Could not start the background app update."
                        }
                }
            },
            onUpdate = {
                if (!AppUpdateManager.canRequestInstallPermission(context)) {
                    appUpdateStatus = "Allow Kirin Bots to install APKs from this source, then return and tap Update again."
                    runCatching { AppUpdateManager.openInstallPermissionSettings(context) }
                        .onFailure { appUpdateStatus = it.message ?: "Unable to open Android install permission settings." }
                } else if (!appUpdateDownloading) {
                    appUpdateScope.launch {
                        appUpdateDownloading = true
                        appUpdateProgress = 0
                        appUpdateStatus = "Downloading and verifying the release APK…"
                        try {
                            val apk = AppUpdateManager.downloadAndVerify(context, pendingAppUpdate) { progress ->
                                appUpdateProgress = progress
                            }
                            appUpdateStatus = "APK verified. Opening Android package installer…"
                            showAppUpdateDialog = false
                            AppUpdateManager.launchPackageInstaller(context, apk)
                        } catch (cancelled: kotlinx.coroutines.CancellationException) {
                            throw cancelled
                        } catch (error: Exception) {
                            appUpdateStatus = error.message ?: "The update could not be installed."
                        } finally {
                            appUpdateDownloading = false
                        }
                    }
                }
            }
        )
    }
}

@Composable
private fun DashboardPage(
    manager: BotManagerViewModel,
    onStart: () -> Unit,
    onOpenSettings: () -> Unit,
    modifier: Modifier = Modifier
) {
    val snapshot = manager.snapshot
    val online = manager.isOnline
    val canStop = online || snapshot.state == BotConnectionState.ERROR
    val isDarkTheme = MaterialTheme.colorScheme.background.luminance() < 0.5f
    var currentTimeMillis by remember { mutableStateOf(System.currentTimeMillis()) }
    var consoleIndex by remember { mutableStateOf(0) }

    LaunchedEffect(online, snapshot.runtimeStartedAtMillis) {
        if (online && snapshot.runtimeStartedAtMillis != null) {
            while (true) {
                currentTimeMillis = System.currentTimeMillis()
                delay(1_000)
            }
        } else {
            currentTimeMillis = System.currentTimeMillis()
        }
    }

    LaunchedEffect(Unit) {
        while (true) {
            delay(3_500)
            val count = manager.logs.size
            if (count > 0) consoleIndex = (consoleIndex + 1) % count
        }
    }

    LaunchedEffect(manager.logs.size) {
        if (manager.logs.isEmpty()) {
            consoleIndex = 0
        } else if (consoleIndex >= manager.logs.size) {
            consoleIndex = manager.logs.lastIndex
        }
    }

    val runtimeSeconds = if (online && snapshot.runtimeStartedAtMillis != null) {
        ((currentTimeMillis - snapshot.runtimeStartedAtMillis) / 1_000L).coerceAtLeast(0L)
    } else {
        0L
    }
    val runtimeLabel = formatRuntime(runtimeSeconds)
    val statusLabel = when (snapshot.state) {
        BotConnectionState.CONNECTED -> "BOT ONLINE"
        BotConnectionState.STARTING -> "CONNECTING"
        BotConnectionState.STOPPING -> "STOPPING"
        BotConnectionState.ERROR -> "CONNECTION ERROR"
        BotConnectionState.STOPPED -> "BOT OFFLINE"
    }
    val serverLabel = snapshot.serverName
        ?: if (snapshot.serverCount > 0) "Discord server" else "No server connected"
    val consoleMessage = manager.logs.getOrNull(consoleIndex)
        ?: manager.errorMessage
        ?: when (snapshot.state) {
            BotConnectionState.CONNECTED -> "Bot connected successfully."
            BotConnectionState.STARTING -> "Connecting to Discord…"
            BotConnectionState.STOPPING -> "Stopping bot runtime…"
            BotConnectionState.ERROR -> "Runtime error. Check connection settings."
            BotConnectionState.STOPPED -> if (manager.hasToken) {
                "Bot is offline. Tap the circle to start."
            } else {
                "Setup required: add your Discord bot token in Settings."
            }
        }

    Column(
        modifier = modifier.padding(horizontal = 8.dp, vertical = 8.dp)
    ) {
        Column(
            modifier = Modifier
                .weight(1f)
                .fillMaxWidth()
                .verticalScroll(rememberScrollState()),
            horizontalAlignment = Alignment.CenterHorizontally,
            verticalArrangement = Arrangement.Center
        ) {
            Spacer(Modifier.height(14.dp))
            Text(
                "Kirin Bots",
                style = MaterialTheme.typography.headlineLarge,
                fontWeight = FontWeight.ExtraBold,
                color = MaterialTheme.colorScheme.onBackground
            )
            Spacer(Modifier.height(7.dp))
            Row(
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.Center
            ) {
                Box(
                    Modifier
                        .size(9.dp)
                        .background(
                            if (online) Color(0xFF52D69A) else MaterialTheme.colorScheme.onSurfaceVariant,
                            CircleShape
                        )
                )
                Spacer(Modifier.width(8.dp))
                Text(
                    serverLabel,
                    style = MaterialTheme.typography.titleMedium,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                    fontWeight = FontWeight.Medium
                )
            }
            if (snapshot.serverCount > 1) {
                Text(
                    snapshot.serverCount.toString() + " servers connected",
                    style = MaterialTheme.typography.labelSmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant
                )
            }

            Spacer(Modifier.height(28.dp))
            Box(
                modifier = Modifier.size(232.dp),
                contentAlignment = Alignment.Center
            ) {
                if (online) {
                    PulseRing()
                }
                Column(
                    modifier = Modifier
                        .size(182.dp)
                        .clip(CircleShape)
                        .background(
                            if (online) MaterialTheme.colorScheme.primaryContainer
                            else if (isDarkTheme) MaterialTheme.colorScheme.surfaceContainerHighest
                            else MaterialTheme.colorScheme.surfaceContainerHigh
                        )
                        
                        .border(
                            width = if (isDarkTheme) 2.5.dp else 2.dp,
                            color = when {
                                isDarkTheme -> MaterialTheme.colorScheme.secondary
                                online -> MaterialTheme.colorScheme.primary
                                else -> MaterialTheme.colorScheme.outlineVariant
                            },
                            shape = CircleShape
                        )
                        .clickable(
                            enabled = !manager.isBusy,
                            role = Role.Button,
                            onClickLabel = if (canStop) "Stop bot" else "Start bot"
                        ) {
                            if (canStop) manager.stopBot() else onStart()
                        }
                        .padding(14.dp),
                    horizontalAlignment = Alignment.CenterHorizontally,
                    verticalArrangement = Arrangement.Center
                ) {
                    Icon(
                        imageVector = Icons.Default.PowerSettingsNew,
                        contentDescription = if (canStop) "Stop bot" else "Start bot",
                        modifier = Modifier.size(54.dp),
                        tint = when {
                            isDarkTheme -> MaterialTheme.colorScheme.secondary
                            online -> MaterialTheme.colorScheme.primary
                            else -> MaterialTheme.colorScheme.onSurfaceVariant
                        }
                    )
                    Text(
                        when {
                            manager.isBusy -> statusLabel
                            online -> "ON"
                            snapshot.state == BotConnectionState.ERROR -> "STOP"
                            else -> "OFF"
                        },
                        style = MaterialTheme.typography.titleMedium,
                        fontWeight = FontWeight.Bold,
                        color = if (online) MaterialTheme.colorScheme.onPrimaryContainer
                        else MaterialTheme.colorScheme.onSurface
                    )
                    Spacer(Modifier.height(7.dp))
                    Text(
                        "RUNTIME",
                        style = MaterialTheme.typography.labelSmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant
                    )
                    Text(
                        runtimeLabel,
                        style = MaterialTheme.typography.titleLarge,
                        fontWeight = FontWeight.Bold,
                        color = MaterialTheme.colorScheme.onSurface
                    )
                }
            }

            Spacer(Modifier.height(24.dp))
            Card(
                modifier = Modifier
                    .fillMaxWidth()
                    .height(66.dp),
                shape = RoundedCornerShape(18.dp),
                colors = CardDefaults.cardColors(
                    containerColor = if (isDarkTheme) MaterialTheme.colorScheme.surfaceContainerHighest
                    else MaterialTheme.colorScheme.surfaceContainer
                )
            ) {
                Row(
                    modifier = Modifier
                        .fillMaxSize()
                        .padding(horizontal = 14.dp),
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(11.dp)
                ) {
                    Box(
                        Modifier
                            .size(9.dp)
                            .background(MaterialTheme.colorScheme.tertiary, CircleShape)
                    )
                    AnimatedContent(
                        targetState = consoleMessage,
                        modifier = Modifier.weight(1f),
                        label = "home-mini-console"
                    ) { message ->
                        Text(
                            message,
                            style = MaterialTheme.typography.bodySmall,
                            color = MaterialTheme.colorScheme.onSurface,
                            maxLines = 2
                        )
                    }
                }
            }
            Spacer(Modifier.height(16.dp))
        }

        Text(
            "© Lanzkila • " + Year.now().value,
            modifier = Modifier
                .fillMaxWidth()
                .padding(top = 8.dp, bottom = 8.dp),
            style = MaterialTheme.typography.labelMedium,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
            textAlign = TextAlign.Center
        )
    }
}

@Composable
private fun PulseRing() {
    val transition = rememberInfiniteTransition(label = "kirinbots-runtime-pulse")
    val pulseScale by transition.animateFloat(
        initialValue = 0.96f,
        targetValue = 1.12f,
        animationSpec = infiniteRepeatable(
            animation = tween(1_350, easing = FastOutSlowInEasing),
            repeatMode = RepeatMode.Reverse
        ),
        label = "pulse-scale"
    )
    val pulseAlpha by transition.animateFloat(
        initialValue = 0.42f,
        targetValue = 0.08f,
        animationSpec = infiniteRepeatable(
            animation = tween(1_350, easing = FastOutSlowInEasing),
            repeatMode = RepeatMode.Reverse
        ),
        label = "pulse-alpha"
    )
    Box(
        modifier = Modifier
            .size(190.dp)
            .graphicsLayer {
                scaleX = pulseScale
                scaleY = pulseScale
                alpha = pulseAlpha
            }
            .border(
                width = 2.dp,
                color = MaterialTheme.colorScheme.primary,
                shape = CircleShape
            )
    )
}

private fun formatRuntime(totalSeconds: Long): String {
    val hours = totalSeconds / 3_600L
    val minutes = (totalSeconds % 3_600L) / 60L
    val seconds = totalSeconds % 60L
    return hours.toString().padStart(2, '0') + ":" +
        minutes.toString().padStart(2, '0') + ":" +
        seconds.toString().padStart(2, '0')
}

@Composable
private fun MetricCard(title: String, value: String, modifier: Modifier = Modifier) {
    Card(modifier = modifier, colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surfaceContainer)) {
        Column(Modifier.padding(12.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
            Text(title, style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
            Text(value, style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.Bold)
        }
    }
}

@Composable
private fun CommandsPage(scrollState: ScrollState) {
    val sections = listOf(
        "GENERAL" to listOf(
            "/ping" to "Semak respons Gateway Discord.",
            "/help" to "Lihat senarai arahan Android.",
            "/userinfo" to "Lihat nama dan ID pengguna.",
            "/serverinfo" to "Lihat maklumat asas server."
        ),
        "SERVER SETUP" to listOf(
            "/setup" to "Simpan channel welcome, leave, moderation log, error log dan auto role."
        ),
        "MODERATION" to listOf(
            "/warn" to "Beri amaran dan cipta moderation case.",
            "/warnings" to "Lihat amaran yang direkod untuk ahli.",
            "/clearwarnings" to "Padam semua amaran ahli.",
            "/timeout" to "Timeout ahli selama 1 hingga 40320 minit.",
            "/kick" to "Keluarkan ahli daripada server.",
            "/ban" to "Ban ahli daripada server.",
            "/unban" to "Buka sekatan menggunakan Discord User ID.",
            "/case" to "Lihat satu rekod moderation.",
            "/cases" to "Lihat rekod moderation seorang ahli.",
            "/purge" to "Padam 2 hingga 100 mesej terkini dalam text channel.",
            "/lock" to "Sekat mesej @everyone sambil menyimpan permission asal.",
            "/unlock" to "Pulihkan permission asal channel yang dikunci KirinBots.",
            "/slowmode" to "Tetapkan slowmode 0 hingga 21600 saat."
        ),
        "AUTOMATION" to listOf(
            "/automod" to "ON/OFF untuk spam, duplicate, mention spam, Discord invite dan excessive caps.",
            "/temprole" to "Beri role 1 hingga 525600 minit; role ditarik balik secara automatik.",
            "/rolemenu create" to "Buat panel hingga lima button supaya ahli boleh tambah/buang role sendiri."
        ),
        "COMMUNITY" to listOf(
            "/suggestconfig setchannel" to "Tetapkan channel yang menerima cadangan.",
            "/suggestconfig removechannel" to "Kembali menghantar cadangan ke channel semasa.",
            "/suggest" to "Hantar cadangan sehingga 1500 aksara dengan undian 👍/👎.",
            "/suggeststatus" to "Moderator boleh tetapkan status pending, accepted atau rejected.",
            "/ticket panel" to "Buat panel Open Ticket; setiap ahli mendapat channel peribadi.",
            "/ticket close" to "Pemilik ticket atau moderator boleh menutup ticket."
        ),
        "MAL NEWS" to listOf(
            "/malnews setchannel" to "Tetapkan channel RSS MyAnimeList; aktivasi pertama tidak spam berita lama.",
            "/malnews removechannel" to "Matikan RSS MyAnimeList tanpa memadam cursor.",
            "/malnews status" to "Lihat channel, artikel terakhir dan catch-up 48 jam.",
            "/malnews test" to "Hantar artikel terbaru sebagai ujian melalui notification queue."
        ),
        "ANIME FEEDS" to listOf(
            "/anilist setchannel" to "Tetapkan channel untuk airing notification AniList.",
            "/anilist add" to "Langgan anime berdasarkan AniList ID.",
            "/anilist remove" to "Buang satu anime daripada subscription server.",
            "/anilist list" to "Lihat channel dan senarai subscription.",
            "/anilist clear" to "Kosongkan subscription; feed kembali kepada semua anime Jepun bukan dewasa.",
            "/anilist test" to "Uji penghantaran feed melalui notification queue."
        ),
        "ANIME" to listOf(
            "/anime" to "Cari anime dan lihat skor, status serta jadual episod.",
            "/animecompare" to "Bandingkan skor AniList dan MyAnimeList.",
            "/countdown" to "Kira masa sebelum episod seterusnya.",
            "/character" to "Cari watak dan karya popularnya.",
            "/seiyuu" to "Cari voice actor/staff dan karya popularnya."
        ),
        "NOTIFICATIONS" to listOf(
            "/quiet status" to "Lihat Quiet Hours dan jumlah notifikasi tertunda.",
            "/quiet set" to "Tetapkan masa senyap dan timezone per server.",
            "/quiet off" to "Matikan Quiet Hours dan sambung penghantaran queue.",
            "/quiet flush" to "Paksa hantar notifikasi yang sedang menunggu.",
            "/notiftest" to "Uji penghantaran; Quiet Hours boleh memasukkannya ke queue.",
            "/sources" to "Lihat pending queue dan rekod penghantaran terkini."
        ),
        "SOCIAL FEEDS" to listOf(
            "/social add" to "Langgan channel YouTube, Twitch LIVE atau GitHub release melalui link.",
            "/social list" to "Lihat subscription feed sosial server.",
            "/social remove" to "Buang sumber sosial.",
            "/social test" to "Uji penghantaran item feed terkini."
        ),
        "TELEGRAM BRIDGE" to listOf(
            "/telegram add" to "Sambungkan Telegram channel/group ke channel Discord.",
            "/telegram list" to "Lihat bridge Telegram server.",
            "/telegram remove" to "Buang bridge dan pending item berkaitan.",
            "/telegram test" to "Uji penghantaran ke Discord.",
            "/telegram discover" to "Lihat Telegram chat yang pernah dikesan.",
            "/telegram status" to "Semak token, poll dan pending delivery."
        ),
        "VIDEO" to listOf(
            "/video" to "Inspect link video dengan yt-dlp: tajuk, platform, uploader, durasi, live status dan views."
        ),
        "MUSIC" to listOf(
            "/play /join" to "Cari audio-only dan sambung bot ke Discord voice.",
            "/pause /resume /skip /stop" to "Kawal playback muzik.",
            "/queue /nowplaying /history" to "Lihat queue, track semasa dan history.",
            "/volume /loop /back /shuffle /autoplay" to "Kawalan volume dan queue.",
            "/playlist save/load/delete/list" to "Playlist muzik tersimpan per pengguna.",
            "/favorites toggle/list" to "Simpan dan lihat favourite muzik sendiri.",
            "/equalizer set/reset/status" to "Tetapkan Bass, Mid dan Treble dari -12 hingga +12 dB.",
            "/karaoke" to "Vocal reduction ON/OFF untuk lagu seterusnya.",
            "/musicconfig" to "Tetapkan request channel, 24/7, vote skip dan filter.",
            "/dj" to "Tetapkan DJ Mode, role dan idle disconnect.",
            "/mystats /musicstats" to "Statistik listening per-user dan server."
        ),
        "CONTENT PUBLISHERS" to listOf(
            "/adult cosplay" to "Post kad cosplay dengan nama, penerangan, pautan sumber dan maklumat karakter/cosplayer. Wajib channel Age-Restricted (18+).",
            "/adult manga" to "Post kad manga dengan sinopsis, pautan sumber, author, artist, genre dan chapter.",
            "/adult video" to "Post kad video dengan penerangan, pautan sumber, creator, kategori dan durasi."
        ),
        "L4D2 COMMUNITY" to listOf(
            "/l4d2 map" to "Post kad map atau campaign Left 4 Dead 2 dengan map code, jumlah map, creator dan pautan Workshop/sumber.",
            "/l4d2 addon" to "Post kad addon Left 4 Dead 2 dengan kategori, author, version, tarikh kemas kini dan pautan download."
        ),
        "LEVELING" to listOf(
            "/rank" to "Lihat XP, level, progress dan kedudukan ahli.",
            "/leaderboard" to "Senarai 10 ahli dengan XP tertinggi.",
            "/reminder" to "Simpan peringatan yang dihantar semula selepas restart.",
            "/levelrewards" to "Setup/status 20 role ganjaran level; bot perlukan Manage Roles."
        )
    )

    val isDarkTheme = MaterialTheme.colorScheme.background.luminance() < 0.5f
    var expandedSection by remember { mutableStateOf<String?>(null) }
    val sectionOffsets = remember { mutableMapOf<String, Int>() }

    // Focus the newly opened category instead of retaining the previous
    // category's scroll position. Wait for the previous section's collapse
    // animation to finish so the recorded offset is the final layout position.
    LaunchedEffect(expandedSection) {
        val targetSection = expandedSection ?: return@LaunchedEffect
        withFrameNanos { }
        delay(420L)
        val targetOffset = sectionOffsets[targetSection] ?: return@LaunchedEffect
        scrollState.animateScrollTo(targetOffset.coerceIn(0, scrollState.maxValue))
    }

    Text("COMMANDS", style = MaterialTheme.typography.labelLarge, color = MaterialTheme.colorScheme.onSurfaceVariant)
    sections.forEach { section ->
        val expanded = expandedSection == section.first
        Card(
            modifier = Modifier
                .fillMaxWidth()
                
                .onGloballyPositioned { coordinates ->
                    sectionOffsets[section.first] = coordinates.positionInParent().y.toInt()
                },
            colors = CardDefaults.cardColors(
                containerColor = if (isDarkTheme) MaterialTheme.colorScheme.surfaceContainerHigh
                else MaterialTheme.colorScheme.surfaceContainer
            )
        ) {
            Column(Modifier.fillMaxWidth()) {
                Row(
                    modifier = Modifier
                        .fillMaxWidth()
                        .clickable(role = Role.Button) {
                            expandedSection = if (expanded) null else section.first
                        }
                        .padding(horizontal = 14.dp, vertical = 15.dp),
                    verticalAlignment = Alignment.CenterVertically
                ) {
                    Text(
                        section.first,
                        modifier = Modifier.weight(1f),
                        style = MaterialTheme.typography.labelLarge,
                        fontWeight = FontWeight.SemiBold,
                        color = MaterialTheme.colorScheme.onSurface
                    )
                    Icon(
                        Icons.Default.KeyboardArrowDown,
                        contentDescription = if (expanded) "Collapse ${section.first}" else "Expand ${section.first}",
                        modifier = Modifier.graphicsLayer {
                            rotationZ = if (expanded) 180f else 0f
                        },
                        tint = MaterialTheme.colorScheme.onSurfaceVariant
                    )
                }
                AnimatedVisibility(
                    visible = expanded,
                    enter = expandVertically() + fadeIn(),
                    exit = shrinkVertically() + fadeOut()
                ) {
                    Column(
                        modifier = Modifier
                            .fillMaxWidth()
                            .padding(start = 12.dp, end = 12.dp, bottom = 12.dp),
                        verticalArrangement = Arrangement.spacedBy(8.dp)
                    ) {
                        section.second.forEachIndexed { commandIndex, command ->
                            AnimatedVisibility(
                                visible = expanded,
                                enter = fadeIn(animationSpec = tween(durationMillis = 260, delayMillis = commandIndex * 55)) +
                                    slideInVertically(
                                        animationSpec = tween(durationMillis = 260, delayMillis = commandIndex * 55),
                                        initialOffsetY = { height -> height / 5 }
                                    ),
                                exit = fadeOut(animationSpec = tween(durationMillis = 120))
                            ) {
                                Card(
                                                    colors = CardDefaults.cardColors(
                                    containerColor = if (isDarkTheme) MaterialTheme.colorScheme.surfaceContainerHighest
                                    else MaterialTheme.colorScheme.surfaceContainerHigh
                                )
                                ) {
                                    Column(
                                        Modifier.fillMaxWidth().padding(14.dp),
                                        verticalArrangement = Arrangement.spacedBy(5.dp)
                                    ) {
                                        Text(
                                            command.first,
                                            fontWeight = FontWeight.Bold,
                                            color = if (isDarkTheme) MaterialTheme.colorScheme.secondary
                                            else MaterialTheme.colorScheme.onSurface
                                        )
                                        Text(
                                            command.second,
                                            color = MaterialTheme.colorScheme.onSurfaceVariant
                                        )
                                    }
                                }
                            }
                        }
                    }
                }
            }
        }
    }
}

@Composable
private fun ConsolePage(events: List<RuntimeLogEntry>, modifier: Modifier = Modifier) {
    val context = LocalContext.current
    val ffmpegSnapshot by FfmpegLiveConsoleMonitor.snapshot.collectAsState()
    val isDarkTheme = MaterialTheme.colorScheme.background.luminance() < 0.5f
    val listState = rememberLazyListState()
    val scope = rememberCoroutineScope()
    var readingHistory by remember { mutableStateOf(false) }
    var initialScrollComplete by remember { mutableStateOf(false) }
    var showFfmpegConsole by remember { mutableStateOf(false) }

    fun copyLogs(onlyFfmpeg: Boolean = false) {
        val output = buildConsoleLogExport(events, ffmpegSnapshot, onlyFfmpeg)
        val clipboard = context.getSystemService(Context.CLIPBOARD_SERVICE) as? ClipboardManager
        if (clipboard != null) {
            clipboard.setPrimaryClip(ClipData.newPlainText("KirinBots logs", output))
            Toast.makeText(
                context,
                if (onlyFfmpeg) "FFmpeg logs copied." else "Runtime and FFmpeg logs copied.",
                Toast.LENGTH_SHORT
            ).show()
        } else {
            Toast.makeText(context, "Clipboard is unavailable.", Toast.LENGTH_SHORT).show()
        }
    }

    LaunchedEffect(listState) {
        snapshotFlow {
            val layout = listState.layoutInfo
            val lastVisible = layout.visibleItemsInfo.lastOrNull()?.index ?: -1
            layout.totalItemsCount > 0 && lastVisible < layout.totalItemsCount - 2
        }.collect { readingHistory = it }
    }

    LaunchedEffect(events.lastOrNull()?.id) {
        if (events.isNotEmpty()) {
            if (!initialScrollComplete) {
                listState.scrollToItem(events.lastIndex)
                initialScrollComplete = true
            } else if (!readingHistory) {
                listState.animateScrollToItem(events.lastIndex)
            }
        }
    }

    Box(modifier = modifier.fillMaxSize()) {
        Column(Modifier.fillMaxSize(), verticalArrangement = Arrangement.spacedBy(10.dp)) {
            Row(
                modifier = Modifier.fillMaxWidth(),
                verticalAlignment = Alignment.CenterVertically
            ) {
                Text("RUNTIME CONSOLE", style = MaterialTheme.typography.labelLarge, color = MaterialTheme.colorScheme.onSurfaceVariant)
                Spacer(Modifier.weight(1f))
                Text(events.size.toString() + " / 500 entries", style = MaterialTheme.typography.labelSmall)
            }
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.spacedBy(8.dp),
                verticalAlignment = Alignment.CenterVertically
            ) {
                FilledTonalButton(
                    onClick = { showFfmpegConsole = true },
                    modifier = Modifier.weight(1f),
                    colors = ButtonDefaults.filledTonalButtonColors(
                        containerColor = if (isDarkTheme) MaterialTheme.colorScheme.surfaceContainerHighest
                        else MaterialTheme.colorScheme.secondaryContainer,
                        contentColor = if (isDarkTheme) MaterialTheme.colorScheme.onSurface
                        else MaterialTheme.colorScheme.onSecondaryContainer
                    )
                ) {
                    Text(
                        if (ffmpegSnapshot.tasks.any { it.status == "RUNNING" }) {
                            "FFmpeg • LIVE"
                        } else {
                            "FFmpeg Console"
                        },
                        maxLines = 1
                    )
                }
                FilledTonalButton(
                    onClick = { copyLogs() },
                    modifier = Modifier.weight(1f),
                    colors = ButtonDefaults.filledTonalButtonColors(
                        containerColor = if (isDarkTheme) MaterialTheme.colorScheme.surfaceContainerHighest
                        else MaterialTheme.colorScheme.secondaryContainer,
                        contentColor = if (isDarkTheme) MaterialTheme.colorScheme.onSurface
                        else MaterialTheme.colorScheme.onSecondaryContainer
                    )
                ) {
                    Icon(Icons.Default.ContentCopy, contentDescription = null, modifier = Modifier.size(16.dp))
                    Spacer(Modifier.width(6.dp))
                    Text("Copy Logs", maxLines = 1)
                }
            }

            if (events.isEmpty()) {
                Card(
                    modifier = Modifier.fillMaxWidth(),
                    colors = CardDefaults.cardColors(
                        containerColor = if (isDarkTheme) MaterialTheme.colorScheme.surfaceContainerHigh
                        else MaterialTheme.colorScheme.surfaceContainer
                    )
                ) {
                    Column(Modifier.padding(18.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                        Text("Console is quiet", fontWeight = FontWeight.SemiBold)
                        Text(
                            "Real runtime, Gateway and integration events will appear here when they occur.",
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                            style = MaterialTheme.typography.bodySmall
                        )
                    }
                }
            } else {
                LazyColumn(
                    state = listState,
                    modifier = Modifier.weight(1f).fillMaxWidth(),
                    verticalArrangement = Arrangement.spacedBy(8.dp)
                ) {
                    items(events, key = { it.id }) { entry ->
                        ConsoleEventCard(entry)
                    }
                }
            }
        }

        if (readingHistory && events.isNotEmpty()) {
            FloatingActionButton(
                onClick = {
                    scope.launch {
                        listState.animateScrollToItem(events.lastIndex)
                    }
                },
                modifier = Modifier.align(Alignment.BottomEnd).padding(16.dp),
                containerColor = MaterialTheme.colorScheme.primaryContainer,
                contentColor = MaterialTheme.colorScheme.onPrimaryContainer
            ) {
                Icon(Icons.Default.KeyboardArrowDown, contentDescription = "Jump to newest log")
            }
        }
    }

    if (showFfmpegConsole) {
        FfmpegLiveConsoleDialog(
            snapshot = ffmpegSnapshot,
            onDismiss = { showFfmpegConsole = false },
            onCopyLogs = { copyLogs(onlyFfmpeg = true) }
        )
    }
}

@Composable
private fun FfmpegLiveConsoleDialog(
    snapshot: FfmpegLiveConsoleSnapshot,
    onDismiss: () -> Unit,
    onCopyLogs: () -> Unit
) {
    val logListState = rememberLazyListState()
    val runningTasks = snapshot.tasks.filter { it.status == "RUNNING" }

    LaunchedEffect(snapshot.lines.lastOrNull()?.id) {
        if (snapshot.lines.isNotEmpty()) {
            logListState.animateScrollToItem(snapshot.lines.lastIndex)
        }
    }

    val isDarkTheme = MaterialTheme.colorScheme.background.luminance() < 0.5f
    AlertDialog(
        onDismissRequest = onDismiss,
        containerColor = if (isDarkTheme) MaterialTheme.colorScheme.surfaceContainerHigh
        else MaterialTheme.colorScheme.surfaceContainerHigh,
        titleContentColor = MaterialTheme.colorScheme.onSurface,
        textContentColor = MaterialTheme.colorScheme.onSurface,
        iconContentColor = MaterialTheme.colorScheme.secondary,
        title = {
            Column(verticalArrangement = Arrangement.spacedBy(3.dp)) {
                Text("FFmpeg Live Download", fontWeight = FontWeight.SemiBold)
                Text(
                    if (runningTasks.isEmpty()) "Session history and diagnostics"
                    else runningTasks.size.toString() + " active FFmpeg session(s)",
                    style = MaterialTheme.typography.labelSmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant
                )
            }
        },
        text = {
            Column(
                modifier = Modifier.fillMaxWidth().heightIn(max = 520.dp),
                verticalArrangement = Arrangement.spacedBy(10.dp)
            ) {
                if (snapshot.tasks.isEmpty()) {
                    Card(
                        modifier = Modifier,
                        colors = CardDefaults.cardColors(
                            containerColor = if (MaterialTheme.colorScheme.background.luminance() < 0.5f)
                                MaterialTheme.colorScheme.surfaceContainerHigh
                            else MaterialTheme.colorScheme.surfaceContainer
                        )
                    ) {
                        Column(
                            Modifier.fillMaxWidth().padding(14.dp),
                            verticalArrangement = Arrangement.spacedBy(5.dp)
                        ) {
                            Text("FFmpeg is idle", fontWeight = FontWeight.SemiBold)
                            Text(
                                "Live output will appear here when an audio stream, conversion or video/audio merge starts.",
                                style = MaterialTheme.typography.bodySmall,
                                color = MaterialTheme.colorScheme.onSurfaceVariant
                            )
                        }
                    }
                } else {
                    snapshot.tasks.asReversed().take(4).forEach { task ->
                        FfmpegLiveTaskCard(task)
                    }
                }

                Text(
                    "LIVE OUTPUT",
                    style = MaterialTheme.typography.labelLarge,
                    color = MaterialTheme.colorScheme.onSurfaceVariant
                )
                if (snapshot.lines.isEmpty()) {
                    Text(
                        "Waiting for FFmpeg output…",
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant
                    )
                } else {
                    LazyColumn(
                        state = logListState,
                        modifier = Modifier.fillMaxWidth().heightIn(min = 120.dp, max = 280.dp),
                        verticalArrangement = Arrangement.spacedBy(4.dp)
                    ) {
                        items(snapshot.lines, key = { it.id }) { line ->
                            FfmpegLiveLogRow(line)
                        }
                    }
                }
            }
        },
        confirmButton = {
            Row(horizontalArrangement = Arrangement.spacedBy(4.dp)) {
                TextButton(
                    onClick = onCopyLogs,
                    colors = ButtonDefaults.textButtonColors(
                        contentColor = if (isDarkTheme) MaterialTheme.colorScheme.secondary
                        else MaterialTheme.colorScheme.onSurface
                    )
                ) {
                    Icon(Icons.Default.ContentCopy, contentDescription = null, modifier = Modifier.size(16.dp))
                    Spacer(Modifier.width(5.dp))
                    Text("Copy FFmpeg Logs")
                }
                TextButton(
                    onClick = onDismiss,
                    colors = ButtonDefaults.textButtonColors(
                        contentColor = if (isDarkTheme) MaterialTheme.colorScheme.secondary
                        else MaterialTheme.colorScheme.onSurface
                    )
                ) {
                    Text("Close")
                }
            }
        }
    )
}

@Composable
private fun FfmpegLiveTaskCard(task: FfmpegLiveTask) {
    val running = task.status == "RUNNING"
    val statusColor = when (task.status) {
        "COMPLETED", "RECOVERED" -> MaterialTheme.colorScheme.tertiary
        "FAILED" -> MaterialTheme.colorScheme.error
        "CANCELLED" -> MaterialTheme.colorScheme.onSurfaceVariant
        else -> MaterialTheme.colorScheme.tertiary
    }
    val elapsed = (task.updatedAtMillis - task.startedAtMillis).coerceAtLeast(0L)
    Card(
        modifier = Modifier.fillMaxWidth(),
        colors = CardDefaults.cardColors(
            containerColor = if (MaterialTheme.colorScheme.background.luminance() < 0.5f)
                MaterialTheme.colorScheme.surfaceContainerHighest
            else MaterialTheme.colorScheme.surfaceContainer
        )
    ) {
        Column(
            Modifier.fillMaxWidth().padding(11.dp),
            verticalArrangement = Arrangement.spacedBy(4.dp)
        ) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text(
                    task.title,
                    modifier = Modifier.weight(1f),
                    style = MaterialTheme.typography.bodyMedium,
                    fontWeight = FontWeight.SemiBold,
                    maxLines = 2
                )
                Text(
                    if (running) "LIVE" else task.status,
                    color = statusColor,
                    style = MaterialTheme.typography.labelSmall,
                    fontWeight = FontWeight.Bold
                )
            }
            Text(
                "TIME " + formatMediaTime(task.mediaTimeMillis) +
                    "  •  " + formatLogBytes(task.processedBytes) +
                    (if (task.speed > 0.0) "  •  " + String.format(Locale.US, "%.2fx", task.speed) else "") +
                    "  •  ELAPSED " + formatMediaTime(elapsed),
                style = MaterialTheme.typography.labelSmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant
            )
            task.result?.takeIf { it.isNotBlank() }?.let {
                Text(it, style = MaterialTheme.typography.bodySmall, color = statusColor)
            }
        }
    }
}

@Composable
private fun FfmpegLiveLogRow(line: FfmpegLiveLogLine) {
    val color = when (line.level) {
        "ERROR" -> MaterialTheme.colorScheme.error
        "WARNING" -> MaterialTheme.colorScheme.tertiary
        else -> MaterialTheme.colorScheme.onSurfaceVariant
    }
    val time = SimpleDateFormat("HH:mm:ss", Locale.getDefault())
        .format(Date(line.timestampMillis))
    Text(
        "[$time] [${line.taskTitle}] [${line.level}] ${line.message}",
        modifier = Modifier.fillMaxWidth(),
        style = MaterialTheme.typography.bodySmall,
        color = color
    )
}

private fun formatMediaTime(milliseconds: Long): String {
    val seconds = (milliseconds / 1_000L).coerceAtLeast(0L)
    val hours = seconds / 3_600L
    val minutes = (seconds % 3_600L) / 60L
    val remainder = seconds % 60L
    return if (hours > 0L) {
        hours.toString().padStart(2, '0') + ":" +
            minutes.toString().padStart(2, '0') + ":" +
            remainder.toString().padStart(2, '0')
    } else {
        minutes.toString().padStart(2, '0') + ":" +
            remainder.toString().padStart(2, '0')
    }
}

private fun formatLogBytes(bytes: Long): String {
    var value = bytes.toDouble().coerceAtLeast(0.0)
    val units = listOf("B", "KB", "MB", "GB")
    var unit = 0
    while (value >= 1024.0 && unit < units.lastIndex) {
        value /= 1024.0
        unit += 1
    }
    return String.format(Locale.US, "%.1f %s", value, units[unit])
}

private fun buildConsoleLogExport(
    events: List<RuntimeLogEntry>,
    ffmpeg: FfmpegLiveConsoleSnapshot,
    onlyFfmpeg: Boolean
): String = buildString {
    appendLine("KirinBots " + if (onlyFfmpeg) "FFmpeg Live Download Logs" else "Runtime + FFmpeg Logs")
    appendLine("Captured: " + SimpleDateFormat("yyyy-MM-dd HH:mm:ss", Locale.getDefault()).format(Date()))
    appendLine()

    if (!onlyFfmpeg) {
        appendLine("=== RUNTIME CONSOLE ===")
        if (events.isEmpty()) appendLine("No runtime events.")
        events.forEach { entry ->
            val time = SimpleDateFormat("yyyy-MM-dd HH:mm:ss", Locale.getDefault())
                .format(Date(entry.timestampMillis))
            appendLine("[$time] [${entry.severity.label}] ${entry.source}: ${entry.message}")
            entry.diagnosticDetails?.takeIf { it.isNotBlank() }?.let {
                appendLine(FfmpegLiveConsoleMonitor.sanitizeText(it))
            }
        }
        appendLine()
    }

    appendLine("=== FFMPEG LIVE CONSOLE ===")
    if (ffmpeg.tasks.isEmpty() && ffmpeg.lines.isEmpty()) {
        appendLine("No FFmpeg sessions recorded.")
    }
    ffmpeg.tasks.forEach { task ->
        appendLine(
            "[${task.status}] ${task.title} | time=${formatMediaTime(task.mediaTimeMillis)}" +
                " | size=${formatLogBytes(task.processedBytes)}" +
                (if (task.speed > 0.0) " | speed=${String.format(Locale.US, "%.2fx", task.speed)}" else "") +
                (task.result?.let { " | $it" } ?: "")
        )
    }
    ffmpeg.lines.forEach { line ->
        val time = SimpleDateFormat("yyyy-MM-dd HH:mm:ss", Locale.getDefault())
            .format(Date(line.timestampMillis))
        appendLine("[$time] [${line.taskTitle}] [${line.level}] ${FfmpegLiveConsoleMonitor.sanitizeText(line.message)}")
    }
}.trim()

@Composable
private fun ConsoleEventCard(entry: RuntimeLogEntry) {
    val context = LocalContext.current
    var expanded by remember(entry.id) { mutableStateOf(false) }
    val isDarkTheme = MaterialTheme.colorScheme.background.luminance() < 0.5f
    val cardColor = when (entry.severity) {
        RuntimeLogSeverity.INFO -> if (isDarkTheme) MaterialTheme.colorScheme.surfaceContainerHigh
            else MaterialTheme.colorScheme.surfaceContainer
        RuntimeLogSeverity.WARNING -> MaterialTheme.colorScheme.secondaryContainer
        RuntimeLogSeverity.ERROR, RuntimeLogSeverity.FATAL -> MaterialTheme.colorScheme.errorContainer
    }
    val severityColor = when (entry.severity) {
        RuntimeLogSeverity.INFO -> if (isDarkTheme) MaterialTheme.colorScheme.secondary
            else MaterialTheme.colorScheme.onSurface
        RuntimeLogSeverity.WARNING -> MaterialTheme.colorScheme.onSecondaryContainer
        RuntimeLogSeverity.ERROR, RuntimeLogSeverity.FATAL -> MaterialTheme.colorScheme.onErrorContainer
    }
    val timestamp = SimpleDateFormat("HH:mm:ss", Locale.getDefault())
        .format(Date(entry.timestampMillis))

    Card(
        modifier = Modifier.fillMaxWidth(),
        shape = RoundedCornerShape(16.dp),
        colors = CardDefaults.cardColors(containerColor = cardColor)
    ) {
        Column(
            Modifier.fillMaxWidth().padding(13.dp),
            verticalArrangement = Arrangement.spacedBy(6.dp)
        ) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text(
                    entry.severity.label,
                    color = severityColor,
                    style = MaterialTheme.typography.labelSmall,
                    fontWeight = FontWeight.Bold
                )
                Spacer(Modifier.width(9.dp))
                Text(
                    entry.source,
                    modifier = Modifier.weight(1f),
                    style = MaterialTheme.typography.labelSmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                    maxLines = 1
                )
                Text(timestamp, style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
            }
            Text(entry.message, style = MaterialTheme.typography.bodyMedium)
            if (!entry.diagnosticDetails.isNullOrBlank()) {
                TextButton(
                    onClick = { expanded = !expanded },
                    modifier = Modifier.align(Alignment.Start)
                ) {
                    Text(if (expanded) "Hide diagnostics" else "Show diagnostics")
                }
                if (expanded) {
                    Card(
                        modifier = Modifier,
                        colors = CardDefaults.cardColors(
                            containerColor = if (isDarkTheme) MaterialTheme.colorScheme.surfaceContainerHighest
                            else MaterialTheme.colorScheme.surface.copy(alpha = 0.72f)
                        )
                    ) {
                        Column(
                            modifier = Modifier.fillMaxWidth().padding(10.dp),
                            verticalArrangement = Arrangement.spacedBy(4.dp)
                        ) {
                            Row(
                                modifier = Modifier.fillMaxWidth(),
                                verticalAlignment = Alignment.CenterVertically
                            ) {
                                Text(
                                    "DIAGNOSTIC DETAILS",
                                    modifier = Modifier.weight(1f),
                                    style = MaterialTheme.typography.labelSmall,
                                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                                    fontWeight = FontWeight.SemiBold
                                )
                                TextButton(
                                    onClick = {
                                        val diagnosticLog = buildString {
                                            appendLine("KirinBots Runtime Diagnostic")
                                            appendLine(
                                                "Timestamp: " + SimpleDateFormat(
                                                    "yyyy-MM-dd HH:mm:ss",
                                                    Locale.getDefault()
                                                ).format(Date(entry.timestampMillis))
                                            )
                                            appendLine("Severity: " + entry.severity.label)
                                            appendLine("Source: " + entry.source)
                                            appendLine("Message: " + entry.message)
                                            appendLine()
                                            appendLine("=== DIAGNOSTIC DETAILS ===")
                                            append(FfmpegLiveConsoleMonitor.sanitizeText(entry.diagnosticDetails.orEmpty()))
                                        }.trim()

                                        val clipboard = context.getSystemService(Context.CLIPBOARD_SERVICE) as? ClipboardManager
                                        if (clipboard != null) {
                                            clipboard.setPrimaryClip(
                                                ClipData.newPlainText("KirinBots diagnostic log", diagnosticLog)
                                            )
                                            Toast.makeText(
                                                context,
                                                "Diagnostic logs copied.",
                                                Toast.LENGTH_SHORT
                                            ).show()
                                        } else {
                                            Toast.makeText(
                                                context,
                                                "Clipboard is unavailable.",
                                                Toast.LENGTH_SHORT
                                            ).show()
                                        }
                                    }
                                ) {
                                    Icon(
                                        Icons.Default.ContentCopy,
                                        contentDescription = null,
                                        modifier = Modifier.size(16.dp)
                                    )
                                    Spacer(Modifier.width(5.dp))
                                    Text("Copy Logs")
                                }
                            }
                            Text(
                                entry.diagnosticDetails,
                                modifier = Modifier.fillMaxWidth().padding(horizontal = 2.dp, vertical = 4.dp),
                                style = MaterialTheme.typography.bodySmall,
                                color = MaterialTheme.colorScheme.onSurface
                            )
                        }
                    }
                }
            }
        }
    }
}

@Composable
private fun SettingsLandingPage(
    onNavigate: (SettingsDestination) -> Unit,
    modifier: Modifier = Modifier
) {
    val groups = listOf(
        "General" to listOf(
            SettingsDestination.GENERAL,
            SettingsDestination.LANGUAGE,
            SettingsDestination.THEME
        ),
        "Bot & Notifications" to listOf(SettingsDestination.NOTIFICATIONS),
        "Media & Engines" to listOf(
            // SettingsDestination.MEDIA_PREFERENCES, // Disabled: not connected to server music playback.
            SettingsDestination.ENGINE_UPDATES
        ),
        "Device & Network" to listOf(
            SettingsDestination.STORAGE,
            SettingsDestination.NETWORK,
            SettingsDestination.PERFORMANCE
        ),
        "Security & Credentials" to listOf(
            SettingsDestination.TOKENS,
            SettingsDestination.PRIVACY
        ),
        "Data Management" to listOf(SettingsDestination.BACKUP),
        "Advanced & About" to listOf(
            SettingsDestination.ADVANCED,
            SettingsDestination.ABOUT
        )
    )

    Column(
        modifier = modifier
            .fillMaxSize()
            .verticalScroll(rememberScrollState())
            .padding(horizontal = 18.dp, vertical = 18.dp),
        verticalArrangement = Arrangement.spacedBy(16.dp)
    ) {
        groups.forEach { (groupTitle, destinations) ->
            Column(verticalArrangement = Arrangement.spacedBy(9.dp)) {
                Text(
                    groupTitle.uppercase(),
                    style = MaterialTheme.typography.labelLarge,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                    fontWeight = FontWeight.SemiBold
                )
                destinations.forEach { destination ->
                    SettingsOptionCard(destination, onClick = { onNavigate(destination) })
                }
            }
        }
    }
}

@Composable
private fun SettingsOptionCard(
    destination: SettingsDestination,
    onClick: () -> Unit
) {
    Card(
        modifier = Modifier.fillMaxWidth().clickable(onClick = onClick),
        shape = RoundedCornerShape(20.dp),
        colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surfaceContainer)
    ) {
        Row(
            modifier = Modifier.fillMaxWidth().padding(16.dp),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(14.dp)
        ) {
            Box(
                modifier = Modifier
                    .size(44.dp)
                    .background(MaterialTheme.colorScheme.surfaceContainerHigh, RoundedCornerShape(14.dp)),
                contentAlignment = Alignment.Center
            ) {
                Icon(
                    imageVector = destination.icon,
                    contentDescription = null,
                    modifier = Modifier.size(24.dp),
                    tint = MaterialTheme.colorScheme.onSurfaceVariant
                )
            }
            Column(modifier = Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                Text(destination.title, style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.SemiBold)
            }
            Icon(Icons.Default.ChevronRight, contentDescription = null, tint = MaterialTheme.colorScheme.onSurfaceVariant)
        }
    }
}

@Composable
private fun AboutSettingsPage(
    autoCheckEnabled: Boolean,
    onAutoCheckChange: (Boolean) -> Unit,
    updateChannel: AppUpdateChannel,
    onUpdateChannelChange: (AppUpdateChannel) -> Unit,
    checkingUpdates: Boolean,
    updateStatus: String?,
    onCheckUpdates: () -> Unit,
    onOpenMediaEngines: () -> Unit,
    modifier: Modifier = Modifier
) {
    val version = "Version ${BuildConfig.VERSION_NAME}"
    SettingsPageContent(modifier) {
        Card(modifier = Modifier, colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surfaceContainerHigh)) {
            Column(
                Modifier.fillMaxWidth().padding(20.dp),
                verticalArrangement = Arrangement.spacedBy(12.dp)
            ) {
                Row(
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(16.dp)
                ) {
                    Image(
                        painter = painterResource(R.drawable.kirinbots_brand),
                        contentDescription = "Kirin Bots logo",
                        modifier = Modifier.size(76.dp)
                    )
                    Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
                        Text("Kirin Bots", style = MaterialTheme.typography.headlineMedium, fontWeight = FontWeight.Bold)
                        Text("ONE LOCAL DISCORD BOT", style = MaterialTheme.typography.labelMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
                        Text(version, color = MaterialTheme.colorScheme.secondary, fontWeight = FontWeight.SemiBold)
                    }
                }
                Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
                    Text("PROJECT", style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                    Text("Run and manage one Discord bot locally from your Android device.")
                    Text("Created by Lanzkila", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                }
            }
        }
        SettingsInfoCard("Runtime", "Android foreground service with encrypted local credentials.")
        SettingsOptionCard(SettingsDestination.MEDIA_ENGINES, onClick = onOpenMediaEngines)
        Card(modifier = Modifier, colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surfaceContainer)) {
            Column(Modifier.fillMaxWidth().padding(16.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
                Text("APP UPDATES", style = MaterialTheme.typography.labelLarge, color = MaterialTheme.colorScheme.onSurfaceVariant)
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(3.dp)) {
                        Text("Automatically check updates", fontWeight = FontWeight.SemiBold)
                        Text(
                            "Check once every 24 hours when the selected channel is due. Updates are offered in a popup and are never installed without your approval.",
                            style = MaterialTheme.typography.bodySmall,
                            color = MaterialTheme.colorScheme.onSurfaceVariant
                        )
                    }
                    Switch(checked = autoCheckEnabled, onCheckedChange = onAutoCheckChange)
                }
                Text("UPDATE CHANNEL", style = MaterialTheme.typography.labelMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
                Row(verticalAlignment = Alignment.CenterVertically) {
                    RadioButton(
                        selected = updateChannel == AppUpdateChannel.STABLE,
                        onClick = { onUpdateChannelChange(AppUpdateChannel.STABLE) }
                    )
                    Text("Stable", modifier = Modifier.weight(1f), style = MaterialTheme.typography.bodyMedium)
                    RadioButton(
                        selected = updateChannel == AppUpdateChannel.PRE_RELEASE,
                        onClick = { onUpdateChannelChange(AppUpdateChannel.PRE_RELEASE) }
                    )
                    Text("Pre-release", style = MaterialTheme.typography.bodyMedium)
                }
                Button(onClick = onCheckUpdates, enabled = !checkingUpdates, modifier = Modifier.fillMaxWidth()) {
                    if (checkingUpdates) CircularProgressIndicator(modifier = Modifier.size(18.dp), strokeWidth = 2.dp)
                    else Icon(Icons.Default.Update, contentDescription = null)
                    Text(if (checkingUpdates) "Checking ${updateChannel.displayName}…" else "Check for updates")
                }
                updateStatus?.let {
                    Text(it, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                }
                Text(
                    "Stable checks ignore prereleases. Pre-release checks include published prereleases and ignore drafts. APK checksum, package ID, version code and signing certificate are verified before installation.",
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant
                )
            }
        }
    }
}

@Composable
private fun MediaEnginesPage(modifier: Modifier = Modifier) {
    SettingsPageContent(modifier) {
        Text(
            "MEDIA ENGINES",
            style = MaterialTheme.typography.labelLarge,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
            fontWeight = FontWeight.SemiBold
        )
        MediaEngineDescription(
            "yt-dlp",
            "Resolves supported online media sources, reads media metadata and selects available audio or video streams."
        )
        MediaEngineDescription(
            "yt-dlp Android runtime pack",
            "Hosts the Android yt-dlp integration and provides a separate FFmpeg helper for that runtime."
        )
        MediaEngineDescription(
            "FFmpeg",
            "Processes and converts media streams. The Discord music pipeline uses it to prepare audio as Opus frames."
        )
        MediaEngineDescription(
            "FFmpegKit",
            "Provides the FFmpeg execution API used by Android for media processing and Discord Voice audio preparation."
        )
        Text(
            "For Discord music, yt-dlp resolves the source stream and FFmpegKit processes the audio before Opus frames are sent through Discord Voice.",
            style = MaterialTheme.typography.bodySmall,
            color = MaterialTheme.colorScheme.onSurfaceVariant
        )
        Text(
            "Installed versions, engine status, diagnostics and update controls are available under Settings > Engine Updates.",
            style = MaterialTheme.typography.bodySmall,
            color = MaterialTheme.colorScheme.onSurfaceVariant
        )
    }
}

@Composable
private fun MediaEngineDescription(
    name: String,
    description: String
) {
    Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
        Text(
            name,
            style = MaterialTheme.typography.titleMedium,
            fontWeight = FontWeight.SemiBold
        )
        Text(
            description,
            style = MaterialTheme.typography.bodySmall,
            color = MaterialTheme.colorScheme.onSurfaceVariant
        )
    }
}

@Composable
private fun ThemeSettingsPage(
    selected: AppThemeMode,
    onSelect: (AppThemeMode) -> Unit,
    modifier: Modifier = Modifier
) {
    SettingsPageContent(modifier) {
        AppThemeMode.entries.forEach { mode ->
            Card(
                modifier = Modifier.fillMaxWidth().clickable { onSelect(mode) },
                colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surfaceContainer)
            ) {
                Row(
                    modifier = Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 12.dp),
                    verticalAlignment = Alignment.CenterVertically
                ) {
                    Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(3.dp)) {
                        Text(mode.title, fontWeight = FontWeight.SemiBold)
                        Text(mode.description, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                    }
                    RadioButton(selected = selected == mode, onClick = { onSelect(mode) })
                }
            }
        }
    }
}

private enum class EngineManagerSection(
    val title: String,
    val icon: androidx.compose.ui.graphics.vector.ImageVector
) {
    MUSIC_SUPPORT("Server Music Playback", Icons.Default.GraphicEq),
    STATUS("Engine Status", Icons.Default.Info),
    UPDATES("Engine Update Check", Icons.Default.Update),
    DIAGNOSTICS("Engine Diagnostics", Icons.Default.Refresh),
    FORMATS("Supported Formats", Icons.Default.Movie),
    HISTORY("Update History", Icons.Default.History),
    INFORMATION("Engine Information", Icons.Default.Code)
}

private data class EngineRuntimeSnapshot(
    val ytDlpVersion: String,
    val ffmpegVersion: String,
    val ffmpegKitVersion: String,
    val ffmpegPackageVersion: String,
    val youtubedlRuntimeVersion: String,
    val appVersion: String,
    val supportedAbis: String
)

private data class EngineVersionCheck(
    val current: String,
    val latest: String?,
    val error: String? = null
) {
    val updateAvailable: Boolean
        get() = latest != null && current.startsWith("Unavailable").not() && isNewerEngineVersion(latest, current)
}

private data class EngineUpdateSnapshot(
    val checkedAt: String,
    val ytDlp: EngineVersionCheck,
    val runtimePack: EngineVersionCheck,
    val ffmpeg: EngineVersionCheck
)

private data class EngineHistoryItem(
    val checkedAt: String,
    val summary: String
)

private data class EngineFormatSnapshot(
    val formats: List<String>,
    val codecs: List<String>
)

private val engineManagerHttpClient by lazy {
    OkHttpClient.Builder()
        .connectTimeout(10, TimeUnit.SECONDS)
        .readTimeout(12, TimeUnit.SECONDS)
        .callTimeout(15, TimeUnit.SECONDS)
        .build()
}

@Composable
private fun EngineUpdatesPage(
    lastPageStore: RememberLastPage,
    modifier: Modifier = Modifier
) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    val validEngineSectionKeys = remember {
        (EngineManagerSection.entries.map { it.name } + RememberLastPage.COLLAPSED_VALUE).toSet()
    }
    var expandedSection by remember(lastPageStore) {
        val storedSection = lastPageStore.restore(
            RememberLastPage.KEY_ENGINE_UPDATES_SECTION,
            validEngineSectionKeys,
            EngineManagerSection.MUSIC_SUPPORT.name
        )
        mutableStateOf(EngineManagerSection.entries.firstOrNull { it.name == storedSection })
    }
    val engineScrollState = rememberScrollState()

    var musicSupport by remember { mutableStateOf<ServerMusicPlaybackSupport?>(null) }
    var musicSupportLoading by remember { mutableStateOf(false) }
    var musicSupportError by remember { mutableStateOf<String?>(null) }
    var runtime by remember { mutableStateOf<EngineRuntimeSnapshot?>(null) }
    var statusLoading by remember { mutableStateOf(false) }
    var updates by remember { mutableStateOf<EngineUpdateSnapshot?>(null) }
    var updateLoading by remember { mutableStateOf(false) }
    var engineUpdateMessage by remember { mutableStateOf<String?>(null) }
    var diagnostics by remember { mutableStateOf<String?>(null) }
    var diagnosticsLoading by remember { mutableStateOf(false) }
    var formats by remember { mutableStateOf<EngineFormatSnapshot?>(null) }
    var formatsLoading by remember { mutableStateOf(false) }
    var formatsError by remember { mutableStateOf<String?>(null) }
    var history by remember(context) { mutableStateOf(loadEngineUpdateHistory(context)) }
    val updateManager = remember(context) { com.lanzkila.kirinbots.media.YtDlpUpdateManager(context) }
    var autoUpdateEnabled by remember(context) { mutableStateOf(updateManager.isAutoUpdateEnabled()) }
    var updateChannel by remember(context) { mutableStateOf(updateManager.updateChannel()) }
    var updateInterval by remember(context) { mutableStateOf(updateManager.updateIntervalMillis()) }
    var intervalMenuExpanded by remember { mutableStateOf(false) }
    var intervalRowOffset by remember { mutableStateOf(0) }

    LaunchedEffect(intervalMenuExpanded) {
        if (intervalMenuExpanded) {
            withFrameNanos { }
            engineScrollState.animateScrollTo(
                intervalRowOffset.coerceIn(0, engineScrollState.maxValue)
            )
        }
    }

    LaunchedEffect(Unit) {
        statusLoading = true
        runtime = readEngineRuntimeSnapshot(context)
        statusLoading = false
    }

    SettingsPageContent(modifier, scrollState = engineScrollState) {
        EngineManagerSection.entries.forEach { section ->
            val isExpanded = expandedSection == section
            Card(
                modifier = Modifier.fillMaxWidth(),
                shape = RoundedCornerShape(18.dp),
                colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surfaceContainer)
            ) {
                Column {
                    Row(
                        modifier = Modifier
                            .fillMaxWidth()
                            .clickable {
                                val nextSection = if (isExpanded) null else section
                                expandedSection = nextSection
                                lastPageStore.save(
                                    RememberLastPage.KEY_ENGINE_UPDATES_SECTION,
                                    nextSection?.name ?: RememberLastPage.COLLAPSED_VALUE
                                )
                            }
                            .padding(horizontal = 14.dp, vertical = 13.dp),
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.spacedBy(12.dp)
                    ) {
                        Box(
                            modifier = Modifier
                                .size(38.dp)
                                .background(MaterialTheme.colorScheme.surfaceContainerHigh, RoundedCornerShape(12.dp)),
                            contentAlignment = Alignment.Center
                        ) {
                            Icon(section.icon, contentDescription = null, tint = MaterialTheme.colorScheme.onSurfaceVariant)
                        }
                        Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(2.dp)) {
                            Text(section.title, style = MaterialTheme.typography.titleSmall, fontWeight = FontWeight.SemiBold)
                        }
                        Icon(
                            if (isExpanded) Icons.Default.ExpandLess else Icons.Default.ExpandMore,
                            contentDescription = if (isExpanded) "Collapse section" else "Expand section",
                            tint = MaterialTheme.colorScheme.onSurfaceVariant
                        )
                    }

                    AnimatedVisibility(visible = isExpanded) {
                        Column(
                            modifier = Modifier
                                .fillMaxWidth()
                                .padding(start = 14.dp, end = 14.dp, bottom = 14.dp),
                            verticalArrangement = Arrangement.spacedBy(10.dp)
                        ) {
                            when (section) {
                                EngineManagerSection.MUSIC_SUPPORT -> {
                                    Text(
                                        "Checks the local components used to play music in Discord servers. This is a playback-capability check, not an update or installation action.",
                                        style = MaterialTheme.typography.bodySmall,
                                        color = MaterialTheme.colorScheme.onSurfaceVariant
                                    )
                                    musicSupport?.let { support ->
                                        Card(
                                            colors = CardDefaults.cardColors(
                                                containerColor = MaterialTheme.colorScheme.surfaceContainerHigh
                                            )
                                        ) {
                                            Column(
                                                modifier = Modifier.fillMaxWidth().padding(12.dp),
                                                verticalArrangement = Arrangement.spacedBy(8.dp)
                                            ) {
                                                Text(
                                                    if (support.isReady) "READY FOR SERVER MUSIC" else "PLAYBACK REQUIREMENTS INCOMPLETE",
                                                    fontWeight = FontWeight.SemiBold,
                                                    color = if (support.isReady) {
                                                        MaterialTheme.colorScheme.tertiary
                                                    } else {
                                                        MaterialTheme.colorScheme.error
                                                    }
                                                )
                                                EnginePlaybackCheckRow("yt-dlp audio resolver", support.ytDlpVersion, support.ytDlpAvailable)
                                                EnginePlaybackCheckRow(
                                                    "yt-dlp Android runtime pack",
                                                    BuildConfig.YOUTUBEDL_ANDROID_RUNTIME_VERSION,
                                                    support.ytDlpAvailable
                                                )
                                                EnginePlaybackCheckRow("FFmpegKit engine", support.ffmpegVersion, support.ffmpegExecutionAvailable)
                                                EnginePlaybackCheckRow(
                                                    "FFmpegKit package",
                                                    BuildConfig.FFMPEG_PACKAGE_VERSION,
                                                    support.ffmpegExecutionAvailable
                                                )
                                                EnginePlaybackCheckRow("Opus encoder", "libopus", support.opusEncoderAvailable)
                                                EnginePlaybackCheckRow(
                                                    "HTTP stream protocol",
                                                    if (support.httpProtocolAvailable) "Available" else "Missing",
                                                    support.httpProtocolAvailable
                                                )
                                                EnginePlaybackCheckRow(
                                                    "HTTPS stream protocol",
                                                    if (support.httpsProtocolAvailable) "Available" else "Missing",
                                                    support.httpsProtocolAvailable
                                                )
                                                Text(
                                                    "TLS backend: " + support.tlsBackendSummary,
                                                    style = MaterialTheme.typography.labelSmall,
                                                    color = MaterialTheme.colorScheme.onSurfaceVariant
                                                )
                                                Text(
                                                    "FFmpegKit API: " + support.ffmpegKitApiVersion,
                                                    style = MaterialTheme.typography.labelSmall,
                                                    color = MaterialTheme.colorScheme.onSurfaceVariant
                                                )
                                                Text(
                                                    if (support.isReady) {
                                                        "The local yt-dlp resolver and FFmpegKit Opus streaming requirements are available. Actual Discord voice playback still needs a live server test."
                                                    } else {
                                                        "One or more required playback components are unavailable. Check the failed rows before testing music in Discord."
                                                    },
                                                    style = MaterialTheme.typography.bodySmall,
                                                    color = MaterialTheme.colorScheme.onSurfaceVariant
                                                )
                                            }
                                        }
                                    }
                                    musicSupportError?.let {
                                        Text(it, color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodySmall)
                                    }
                                    Button(
                                        onClick = {
                                            scope.launch {
                                                musicSupportLoading = true
                                                musicSupportError = null
                                                try {
                                                    musicSupport = inspectServerMusicPlaybackSupport(context)
                                                } catch (cancelled: kotlinx.coroutines.CancellationException) {
                                                    throw cancelled
                                                } catch (error: Exception) {
                                                    musicSupportError = error.message ?: "Could not inspect server music playback support."
                                                } finally {
                                                    musicSupportLoading = false
                                                }
                                            }
                                        },
                                        enabled = !musicSupportLoading,
                                        modifier = Modifier.fillMaxWidth()
                                    ) {
                                        if (musicSupportLoading) {
                                            CircularProgressIndicator(Modifier.size(17.dp), strokeWidth = 2.dp)
                                            Spacer(Modifier.width(9.dp))
                                        }
                                        Text(if (musicSupportLoading) "Testing playback support…" else "Check music playback support")
                                    }
                                }

                                EngineManagerSection.STATUS -> {
                                    if (statusLoading && runtime == null) {
                                        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                                            CircularProgressIndicator(Modifier.size(18.dp), strokeWidth = 2.dp)
                                            Text("Reading installed engine versions…", style = MaterialTheme.typography.bodySmall)
                                        }
                                    } else {
                                        runtime?.let { snapshot ->
                                            EngineValueRow("yt-dlp", snapshot.ytDlpVersion, "Native extractor used for video links and server music audio resolution")
                                            EngineValueRow("yt-dlp Android runtime pack", snapshot.youtubedlRuntimeVersion, "Packages the native yt-dlp runtime and its separate FFmpeg helper")
                                            EngineValueRow("FFmpegKit engine", snapshot.ffmpegVersion, "FFmpeg engine used for Discord music Opus streaming and audio processing")
                                            EngineValueRow("FFmpegKit API", snapshot.ffmpegKitVersion, "Android API wrapper loaded by the app")
                                            EngineValueRow("FFmpegKit package", snapshot.ffmpegPackageVersion, "Native FFmpegKit library bundled in this APK")
                                            EngineValueRow("App version", snapshot.appVersion, "Current KirinBots installation")
                                            EngineValueRow("Device ABI", snapshot.supportedAbis, "Supported native architectures")
                                        }
                                    }
                                    FilledTonalButton(
                                        onClick = {
                                            scope.launch {
                                                statusLoading = true
                                                runtime = readEngineRuntimeSnapshot(context)
                                                statusLoading = false
                                            }
                                        },
                                        enabled = !statusLoading,
                                        modifier = Modifier.fillMaxWidth()) {
                                        Text(if (statusLoading) "Checking…" else "Refresh engine status")
                                    }
                                }

                                EngineManagerSection.UPDATES -> {
                                    Text(
                                        "This checks versions only; it does not test or change music playback. The yt-dlp binary can update in-app. The youtubedl-android runtime pack and FFmpegKit are bundled dependencies, so their updates require a newer KirinBots APK. These are the same package versions used by the playback-support checks and engine status.",
                                        style = MaterialTheme.typography.bodySmall,
                                        color = MaterialTheme.colorScheme.onSurfaceVariant
                                    )
                                    Row(
                                        modifier = Modifier.fillMaxWidth(),
                                        verticalAlignment = Alignment.CenterVertically
                                    ) {
                                        Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(2.dp)) {
                                            Text("Automatic yt-dlp updates", fontWeight = FontWeight.SemiBold)
                                            Text(
                                                if (autoUpdateEnabled) "Enabled • checks at app startup"
                                                else "Disabled",
                                                style = MaterialTheme.typography.bodySmall,
                                                color = MaterialTheme.colorScheme.onSurfaceVariant
                                            )
                                        }
                                        Switch(
                                            checked = autoUpdateEnabled,
                                            onCheckedChange = {
                                                autoUpdateEnabled = it
                                                updateManager.setAutoUpdateEnabled(it)
                                            }
                                        )
                                    }
                                    Text("Update channel", style = MaterialTheme.typography.labelLarge)
                                    Row(verticalAlignment = Alignment.CenterVertically) {
                                        RadioButton(
                                            selected = updateChannel == com.lanzkila.kirinbots.media.YtDlpUpdateManager.CHANNEL_STABLE,
                                            onClick = {
                                                updateChannel = com.lanzkila.kirinbots.media.YtDlpUpdateManager.CHANNEL_STABLE
                                                updateManager.setUpdateChannel(updateChannel)
                                            }
                                        )
                                        Text("Stable", modifier = Modifier.clickable {
                                            updateChannel = com.lanzkila.kirinbots.media.YtDlpUpdateManager.CHANNEL_STABLE
                                            updateManager.setUpdateChannel(updateChannel)
                                        })
                                        Spacer(Modifier.width(18.dp))
                                        RadioButton(
                                            selected = updateChannel == com.lanzkila.kirinbots.media.YtDlpUpdateManager.CHANNEL_NIGHTLY,
                                            onClick = {
                                                updateChannel = com.lanzkila.kirinbots.media.YtDlpUpdateManager.CHANNEL_NIGHTLY
                                                updateManager.setUpdateChannel(updateChannel)
                                            }
                                        )
                                        Text("Nightly", modifier = Modifier.clickable {
                                            updateChannel = com.lanzkila.kirinbots.media.YtDlpUpdateManager.CHANNEL_NIGHTLY
                                            updateManager.setUpdateChannel(updateChannel)
                                        })
                                    }
                                    Row(
                                        modifier = Modifier
                                            .fillMaxWidth()
                                            .onGloballyPositioned { coordinates ->
                                                intervalRowOffset = coordinates.positionInParent().y.toInt()
                                            },
                                        verticalAlignment = Alignment.CenterVertically
                                    ) {
                                        Text("Auto-update interval", modifier = Modifier.weight(1f))
                                        Box {
                                            TextButton(onClick = { intervalMenuExpanded = true }) {
                                                Text(
                                                    when (updateInterval) {
                                                        com.lanzkila.kirinbots.media.YtDlpUpdateManager.INTERVAL_WEEK -> "Every week"
                                                        com.lanzkila.kirinbots.media.YtDlpUpdateManager.INTERVAL_MONTH -> "Every month"
                                                        else -> "Every day"
                                                    }
                                                )
                                            }
                                            DropdownMenu(
                                                expanded = intervalMenuExpanded,
                                                onDismissRequest = { intervalMenuExpanded = false }
                                            ) {
                                                DropdownMenuItem(
                                                    text = { Text("Every day") },
                                                    onClick = {
                                                        updateInterval = com.lanzkila.kirinbots.media.YtDlpUpdateManager.INTERVAL_DAY
                                                        updateManager.setUpdateIntervalMillis(updateInterval)
                                                        intervalMenuExpanded = false
                                                    }
                                                )
                                                DropdownMenuItem(
                                                    text = { Text("Every week") },
                                                    onClick = {
                                                        updateInterval = com.lanzkila.kirinbots.media.YtDlpUpdateManager.INTERVAL_WEEK
                                                        updateManager.setUpdateIntervalMillis(updateInterval)
                                                        intervalMenuExpanded = false
                                                    }
                                                )
                                                DropdownMenuItem(
                                                    text = { Text("Every month") },
                                                    onClick = {
                                                        updateInterval = com.lanzkila.kirinbots.media.YtDlpUpdateManager.INTERVAL_MONTH
                                                        updateManager.setUpdateIntervalMillis(updateInterval)
                                                        intervalMenuExpanded = false
                                                    }
                                                )
                                            }
                                        }
                                    }
                                    updates?.let { result ->
                                        EngineVersionCheckRow("yt-dlp binary", result.ytDlp, automaticInstall = true)
                                        EngineVersionCheckRow(
                                            "yt-dlp Android runtime pack",
                                            result.runtimePack,
                                            updateNote = "This package provides the native yt-dlp integration and its separate FFmpeg helper. Update through a newer KirinBots APK."
                                        )
                                        EngineVersionCheckRow(
                                            "FFmpegKit package",
                                            result.ffmpeg,
                                            updateNote = "This package supplies FFmpegKit's Opus encoder for Discord music. Update through a newer KirinBots APK; an update notice alone does not mean current playback is broken."
                                        )
                                        Text("Last checked: " + result.checkedAt, style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                                    }
                                    engineUpdateMessage?.let {
                                        Text(it, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                                    }
                                    Row(
                                        modifier = Modifier.fillMaxWidth(),
                                        horizontalArrangement = Arrangement.spacedBy(8.dp)
                                    ) {
                                        Button(
                                            onClick = {
                                                scope.launch {
                                                    updateLoading = true
                                                    try {
                                                        val result = checkEngineUpdates(context)
                                                        updates = result
                                                        saveEngineUpdateHistory(context, result)
                                                        history = loadEngineUpdateHistory(context)
                                                        engineUpdateMessage = "Engine release check completed."
                                                    } catch (error: Exception) {
                                                        engineUpdateMessage = error.message ?: "Engine release check failed."
                                                    } finally {
                                                        updateLoading = false
                                                    }
                                                }
                                            },
                                            enabled = !updateLoading,
                                            modifier = Modifier.weight(1f)
                                        ) {
                                            Text("Check")
                                        }
                                        Button(
                                            onClick = {
                                                scope.launch {
                                                    updateLoading = true
                                                    try {
                                                        val result = updateManager.updateNow()
                                                        engineUpdateMessage = result.message +
                                                            (result.error?.let { " Details: " + it } ?: "")
                                                        runtime = readEngineRuntimeSnapshot(context)
                                                        val latest = checkEngineUpdates(context)
                                                        updates = latest
                                                        saveEngineUpdateHistory(context, latest)
                                                        history = loadEngineUpdateHistory(context)
                                                    } catch (error: Exception) {
                                                        engineUpdateMessage = error.message ?: "yt-dlp update failed."
                                                    } finally {
                                                        updateLoading = false
                                                    }
                                                }
                                            },
                                            enabled = !updateLoading,
                                            modifier = Modifier.weight(1f)
                                        ) {
                                            if (updateLoading) {
                                                CircularProgressIndicator(Modifier.size(17.dp), strokeWidth = 2.dp)
                                                Spacer(Modifier.width(9.dp))
                                            }
                                            Text(if (updateLoading) "Updating…" else "Update yt-dlp")
                                        }
                                    }
                                }

                                EngineManagerSection.DIAGNOSTICS -> {
                                    Text(
                                        "Runs local checks only. It verifies the native yt-dlp runtime, FFmpegKit execution, the libopus encoder and HTTP/HTTPS stream protocols used by server music playback.",
                                        style = MaterialTheme.typography.bodySmall,
                                        color = MaterialTheme.colorScheme.onSurfaceVariant
                                    )
                                    diagnostics?.let {
                                        Card(modifier = Modifier, colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surfaceContainerHigh)) {
                                            Text(
                                                it,
                                                modifier = Modifier.fillMaxWidth().padding(12.dp),
                                                style = MaterialTheme.typography.bodySmall,
                                                color = MaterialTheme.colorScheme.onSurface
                                            )
                                        }
                                    }
                                    Button(
                                        onClick = {
                                            scope.launch {
                                                diagnosticsLoading = true
                                                diagnostics = runEngineDiagnostics(context)
                                                diagnosticsLoading = false
                                            }
                                        },
                                        enabled = !diagnosticsLoading,
                                        modifier = Modifier.fillMaxWidth()) {
                                        if (diagnosticsLoading) {
                                            CircularProgressIndicator(Modifier.size(17.dp), strokeWidth = 2.dp)
                                            Spacer(Modifier.width(9.dp))
                                        }
                                        Text(if (diagnosticsLoading) "Running tests…" else "Run engine diagnostics")
                                    }
                                }

                                EngineManagerSection.FORMATS -> {
                                    Text(
                                        "Reads FFmpeg's compiled-in muxer, demuxer and codec tables. The list reflects this installed build, not every format supported by desktop FFmpeg.",
                                        style = MaterialTheme.typography.bodySmall,
                                        color = MaterialTheme.colorScheme.onSurfaceVariant
                                    )
                                    formatsError?.let {
                                        Text(it, color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodySmall)
                                    }
                                    formats?.let { result ->
                                        Text("Containers and audio formats", fontWeight = FontWeight.SemiBold, style = MaterialTheme.typography.labelLarge)
                                        Text(result.formats.ifEmpty { listOf("No common formats detected") }.joinToString(" · "), style = MaterialTheme.typography.bodySmall)
                                        Text("Available codecs", fontWeight = FontWeight.SemiBold, style = MaterialTheme.typography.labelLarge)
                                        Text(result.codecs.ifEmpty { listOf("No common codecs detected") }.joinToString(" · "), style = MaterialTheme.typography.bodySmall)
                                    }
                                    FilledTonalButton(
                                        onClick = {
                                            scope.launch {
                                                formatsLoading = true
                                                formatsError = null
                                                try {
                                                    formats = inspectEngineFormats()
                                                } catch (error: Exception) {
                                                    formatsError = error.message ?: "Could not read FFmpeg format support."
                                                }
                                                formatsLoading = false
                                            }
                                        },
                                        enabled = !formatsLoading,
                                        modifier = Modifier.fillMaxWidth()) {
                                        if (formatsLoading) {
                                            CircularProgressIndicator(Modifier.size(17.dp), strokeWidth = 2.dp)
                                            Spacer(Modifier.width(9.dp))
                                        }
                                        Text(if (formatsLoading) "Reading capabilities…" else "Inspect supported formats")
                                    }
                                }

                                EngineManagerSection.HISTORY -> {
                                    Text(
                                        "Only the latest 8 update checks are stored locally on this device. This is a check history, not a record of APK installations.",
                                        style = MaterialTheme.typography.bodySmall,
                                        color = MaterialTheme.colorScheme.onSurfaceVariant
                                    )
                                    if (history.isEmpty()) {
                                        Text("No update checks yet.", style = MaterialTheme.typography.bodySmall)
                                    } else {
                                        history.forEach { item ->
                                            Column(verticalArrangement = Arrangement.spacedBy(3.dp)) {
                                                Text(item.checkedAt, style = MaterialTheme.typography.labelMedium, fontWeight = FontWeight.SemiBold)
                                                Text(item.summary, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                                            }
                                        }
                                    }
                                }

                                EngineManagerSection.INFORMATION -> {
                                    EngineValueRow("yt-dlp binary source", "yt-dlp GitHub releases", "Installed binary updated through YoutubeDL.updateYoutubeDL()")
                                    EngineValueRow("youtubedl-android pack", BuildConfig.YOUTUBEDL_ANDROID_RUNTIME_VERSION, "Contains the native yt-dlp wrapper and its own FFmpeg helper for yt-dlp processing")
                                    EngineValueRow("FFmpegKit source", "Maven Central", "Separate FFmpeg engine used by Discord music Opus streaming")
                                    EngineValueRow("FFmpegKit package", BuildConfig.FFMPEG_PACKAGE_VERSION, "Native Android library packaged in this APK")
                                    Text(
                                        "Server music resolves audio through yt-dlp, then FFmpegKit converts the stream to Opus frames for Discord Voice. The youtubedl-android FFmpeg helper is a separate runtime used by yt-dlp processing. Update checks track all bundled package versions independently.",
                                        style = MaterialTheme.typography.bodySmall,
                                        color = MaterialTheme.colorScheme.onSurfaceVariant
                                    )
                                }
                            }
                        }
                    }
                }
            }
        }
    }
}

@Composable
private fun EngineValueRow(title: String, value: String, detail: String) {
    Row(
        modifier = Modifier.fillMaxWidth(),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(10.dp)
    ) {
        Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(2.dp)) {
            Text(title, style = MaterialTheme.typography.bodyMedium, fontWeight = FontWeight.SemiBold)
            Text(detail, style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
        }
        Text(
            value,
            style = MaterialTheme.typography.bodySmall,
            color = MaterialTheme.colorScheme.secondary,
            textAlign = TextAlign.End
        )
    }
}

@Composable
private fun EnginePlaybackCheckRow(title: String, value: String, ready: Boolean) {
    Row(
        modifier = Modifier.fillMaxWidth(),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(10.dp)
    ) {
        Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(2.dp)) {
            Text(title, style = MaterialTheme.typography.bodyMedium, fontWeight = FontWeight.SemiBold)
            Text(value, style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
        }
        Text(
            if (ready) "PASS" else "MISSING",
            style = MaterialTheme.typography.labelSmall,
            fontWeight = FontWeight.SemiBold,
            color = if (ready) MaterialTheme.colorScheme.tertiary else MaterialTheme.colorScheme.error
        )
    }
}

@Composable
private fun EngineVersionCheckRow(
    title: String,
    result: EngineVersionCheck,
    automaticInstall: Boolean = false,
    updateNote: String? = null
) {
    Column(verticalArrangement = Arrangement.spacedBy(3.dp)) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Text(title, modifier = Modifier.weight(1f), fontWeight = FontWeight.SemiBold)
            Text(
                when {
                    result.latest == null -> "UNAVAILABLE"
                    result.updateAvailable -> "UPDATE AVAILABLE"
                    else -> "UP TO DATE"
                },
                style = MaterialTheme.typography.labelSmall,
                color = when {
                    result.latest == null -> MaterialTheme.colorScheme.error
                    result.updateAvailable -> MaterialTheme.colorScheme.primary
                    else -> MaterialTheme.colorScheme.onSurfaceVariant
                }
            )
        }
        Text("Installed: " + result.current, style = MaterialTheme.typography.bodySmall)
        Text(
            result.latest?.let { "Latest: " + it } ?: (result.error ?: "Latest version could not be checked."),
            style = MaterialTheme.typography.bodySmall,
            color = MaterialTheme.colorScheme.onSurfaceVariant
        )
        if (result.updateAvailable) {
            Text(
                when {
                    automaticInstall -> "The installed yt-dlp binary can be updated through the in-app updater."
                    !updateNote.isNullOrBlank() -> updateNote
                    else -> "This is a bundled Android dependency; update it through a newer KirinBots APK."
                },
                style = MaterialTheme.typography.labelSmall,
                color = MaterialTheme.colorScheme.secondary
            )
        }
    }
}

private fun detectFfmpegVersion(): String {
    val command = runCatching {
        FFmpegKit.executeWithArguments(arrayOf("-hide_banner", "-version"))
    }
    val commandSession = command.getOrNull()
    val parsed = commandSession
        ?.takeIf { ReturnCode.isSuccess(it.returnCode) }
        ?.output
        ?.let(::parseFfmpegVersionOutput)
    if (!parsed.isNullOrBlank()) return parsed

    val configVersion = runCatching { FFmpegKitConfig.getFFmpegVersion() }
        .getOrNull()
        ?.takeIf { it.isNotBlank() }
    if (configVersion != null) return configVersion

    val reason = command.exceptionOrNull()?.message
        ?: commandSession?.let { "FFmpeg -version exited with " + it.returnCode }
        ?: "FFmpeg runtime did not return a version."
    return "Unavailable: " + reason
}

private suspend fun readEngineRuntimeSnapshot(context: Context): EngineRuntimeSnapshot = withContext(Dispatchers.IO) {
    val ytDlpEngine = com.lanzkila.kirinbots.media.YtDlpEngine(context)
    val ytDlpVersion = runCatching { ytDlpEngine.installedVersion() }
        .getOrElse { "Unavailable: " + (it.message ?: "Native yt-dlp runtime could not load") }
    val ffmpegVersion = detectFfmpegVersion()
    val ffmpegKitVersion = runCatching { FFmpegKitConfig.getVersion() }
        .getOrElse { "Unavailable: " + (it.message ?: "FFmpegKit version not loaded") }
    val appVersion = runCatching {
        context.packageManager.getPackageInfo(context.packageName, 0).versionName ?: "Unknown"
    }.getOrDefault("Unknown")
    EngineRuntimeSnapshot(
        ytDlpVersion = ytDlpVersion,
        ffmpegVersion = ffmpegVersion,
        ffmpegKitVersion = ffmpegKitVersion,
        ffmpegPackageVersion = BuildConfig.FFMPEG_PACKAGE_VERSION,
        youtubedlRuntimeVersion = BuildConfig.YOUTUBEDL_ANDROID_RUNTIME_VERSION,
        appVersion = appVersion,
        supportedAbis = Build.SUPPORTED_ABIS.joinToString(", ").ifBlank { "Unknown" }
    )
}

private suspend fun runEngineDiagnostics(context: Context): String = withContext(Dispatchers.IO) {
    val ytDlpResult = runCatching {
        com.lanzkila.kirinbots.media.YtDlpEngine(context).installedVersion()
    }
    val ffmpegVersionSession = runCatching {
        FFmpegKit.executeWithArguments(arrayOf("-hide_banner", "-version"))
    }
    val protocolSession = runCatching {
        FFmpegKit.executeWithArguments(arrayOf("-hide_banner", "-protocols"))
    }
    val encoderSession = runCatching {
        FFmpegKit.executeWithArguments(arrayOf("-hide_banner", "-encoders"))
    }

    buildString {
        append("yt-dlp runtime: ")
        append(ytDlpResult.getOrNull()?.let { "PASS · " + it } ?: ("FAIL · " + (ytDlpResult.exceptionOrNull()?.message ?: "runtime unavailable")))
        append("\nFFmpeg execution: ")
        append(
            ffmpegVersionSession.getOrNull()?.let {
                if (ReturnCode.isSuccess(it.returnCode)) "PASS" else "FAIL · exit " + it.returnCode
            } ?: ("FAIL · " + (ffmpegVersionSession.exceptionOrNull()?.message ?: "could not start"))
        )
        val protocolOutput = protocolSession.getOrNull()?.output.orEmpty()
        val protocolCode = protocolSession.getOrNull()?.returnCode
        val protocolOk = protocolCode != null && ReturnCode.isSuccess(protocolCode)
        val hasHttp = protocolOutput.lineSequence().any { it.trim() == "http" }
        val hasHttps = protocolOutput.lineSequence().any { it.trim() == "https" }
        append("\nHTTP protocol: ")
        append(if (protocolOk && hasHttp) "PASS" else "NOT AVAILABLE")
        append("\nHTTPS protocol: ")
        append(if (protocolOk && hasHttps) "PASS" else "NOT AVAILABLE")
        val encoderOutput = encoderSession.getOrNull()?.output.orEmpty()
        val opusReady = encoderSession.getOrNull()?.let {
            ReturnCode.isSuccess(it.returnCode) && hasFfmpegEncoder(encoderOutput, "libopus")
        } == true
        append("\nOpus encoder (libopus): ")
        append(if (opusReady) "PASS" else "NOT AVAILABLE")
        append("\nLoaded FFmpeg: ")
        append(
            ffmpegVersionSession.getOrNull()?.output?.let(::parseFfmpegVersionOutput)
                ?: runCatching { FFmpegKitConfig.getFFmpegVersion() }.getOrDefault("Unavailable")
        )
        append("\nDevice ABI: ")
        append(Build.SUPPORTED_ABIS.joinToString(", "))
    }
}

private suspend fun inspectEngineFormats(): EngineFormatSnapshot = withContext(Dispatchers.IO) {
    val formatsSession = FFmpegKit.executeWithArguments(arrayOf("-hide_banner", "-formats"))
    check(ReturnCode.isSuccess(formatsSession.returnCode)) { "FFmpeg could not list supported formats." }
    val codecsSession = FFmpegKit.executeWithArguments(arrayOf("-hide_banner", "-codecs"))
    check(ReturnCode.isSuccess(codecsSession.returnCode)) { "FFmpeg could not list available codecs." }

    val formatOutput = formatsSession.output.orEmpty()
    val codecOutput = codecsSession.output.orEmpty()
    val commonFormats = listOf(
        "MP4" to listOf("mp4", "mov"),
        "MKV" to listOf("matroska"),
        "WebM" to listOf("webm"),
        "MP3" to listOf("mp3"),
        "AAC" to listOf("adts", "aac"),
        "Ogg" to listOf("ogg"),
        "WAV" to listOf("wav"),
        "FLAC" to listOf("flac")
    )
    val foundFormats = commonFormats.filter { entry ->
        formatOutput.lineSequence().any { line ->
            val parts = line.trim().split(Regex("\\s+"))
            parts.size >= 2 &&
                (parts[0].contains("D") || parts[0].contains("E")) &&
                entry.second.any { token -> parts[1].split(",").any { it.equals(token, ignoreCase = true) } }
        }
    }.map { it.first }

    val commonCodecs = listOf(
        "H.264" to "h264",
        "HEVC" to "hevc",
        "VP9" to "vp9",
        "AV1" to "av1",
        "AAC" to "aac",
        "MP3" to "mp3",
        "Opus" to "libopus",
        "FLAC" to "flac"
    )
    val foundCodecs = commonCodecs.filter { entry ->
        codecOutput.lineSequence().any { line ->
            val parts = line.trim().split(Regex("\\s+"))
            parts.size >= 2 && parts[1].equals(entry.second, ignoreCase = true)
        }
    }.map { it.first }
    EngineFormatSnapshot(foundFormats, foundCodecs)
}

private suspend fun checkEngineUpdates(context: Context): EngineUpdateSnapshot = withContext(Dispatchers.IO) {
    val runtime = readEngineRuntimeSnapshot(context)
    val ytDlp = try {
        val latest = com.lanzkila.kirinbots.media.YtDlpUpdateManager(context)
            .checkLatestVersion()
            .getOrThrow()
        EngineVersionCheck(runtime.ytDlpVersion, latest)
    } catch (cancelled: kotlinx.coroutines.CancellationException) {
        throw cancelled
    } catch (error: Exception) {
        EngineVersionCheck(runtime.ytDlpVersion, null, error.message ?: "GitHub release request failed")
    }
    val runtimePack = try {
        val libraryLatest = latestMavenArtifactVersion("io.github.junkfood02.youtubedl-android", "library")
        val ffmpegLatest = latestMavenArtifactVersion("io.github.junkfood02.youtubedl-android", "ffmpeg")
        check(libraryLatest == ffmpegLatest) {
            "The youtubedl-android library and FFmpeg artifacts have different latest versions (" +
                libraryLatest + " / " + ffmpegLatest + ")."
        }
        EngineVersionCheck(runtime.youtubedlRuntimeVersion, libraryLatest)
    } catch (cancelled: kotlinx.coroutines.CancellationException) {
        throw cancelled
    } catch (error: Exception) {
        EngineVersionCheck(
            runtime.youtubedlRuntimeVersion,
            null,
            error.message ?: "youtubedl-android runtime package check failed"
        )
    }
    val ffmpeg = try {
        val latest = latestMavenArtifactVersion("dev.ffmpegkit-maintained", "ffmpeg-kit-full")
        EngineVersionCheck(runtime.ffmpegPackageVersion, latest)
    } catch (cancelled: kotlinx.coroutines.CancellationException) {
        throw cancelled
    } catch (error: Exception) {
        EngineVersionCheck(
            runtime.ffmpegPackageVersion,
            null,
            error.message ?: "FFmpegKit Maven Central request failed"
        )
    }
    EngineUpdateSnapshot(
        checkedAt = SimpleDateFormat("yyyy-MM-dd HH:mm", Locale.getDefault()).format(Date()),
        ytDlp = ytDlp,
        runtimePack = runtimePack,
        ffmpeg = ffmpeg
    )
}

private fun latestMavenArtifactVersion(groupId: String, artifactId: String): String {
    val encodedGroup = java.net.URLEncoder.encode(groupId, "UTF-8")
    val encodedArtifact = java.net.URLEncoder.encode(artifactId, "UTF-8")
    val url = "https://search.maven.org/solrsearch/select?q=g%3A" +
        encodedGroup + "%20AND%20a%3A" + encodedArtifact + "&rows=1&wt=json"
    val json = requestEngineJson(url)
    val docs = json.getJSONObject("response").getJSONArray("docs")
    return docs.optJSONObject(0)?.optString("latestVersion")?.takeIf { it.isNotBlank() }
        ?: error("Maven Central did not return " + groupId + ":" + artifactId + ".")
}

private fun requestEngineJson(url: String): JSONObject {
    val request = Request.Builder()
        .url(url)
        .header("User-Agent", "KirinBots-EngineManager")
        .get()
        .build()
    engineManagerHttpClient.newCall(request).execute().use { response ->
        check(response.isSuccessful) { "Request failed with HTTP " + response.code }
        return JSONObject(response.body?.string() ?: error("Empty response from update source."))
    }
}

private fun isNewerEngineVersion(latest: String, current: String): Boolean {
    val latestParts = Regex("\\d+").findAll(latest).mapNotNull { it.value.toLongOrNull() }.toList()
    val currentParts = Regex("\\d+").findAll(current).mapNotNull { it.value.toLongOrNull() }.toList()
    if (latestParts.isEmpty() || currentParts.isEmpty()) return latest != current
    for (index in 0 until maxOf(latestParts.size, currentParts.size)) {
        val latestPart = latestParts.getOrElse(index) { 0L }
        val currentPart = currentParts.getOrElse(index) { 0L }
        if (latestPart != currentPart) return latestPart > currentPart
    }
    return false
}

private fun saveEngineUpdateHistory(context: Context, result: EngineUpdateSnapshot) {
    fun summary(name: String, check: EngineVersionCheck): String {
        return name + ": " + check.current + " → " + (check.latest ?: "check failed")
    }
    val entry = EngineHistoryItem(
        checkedAt = result.checkedAt,
        summary = summary("yt-dlp", result.ytDlp) +
            " · " + summary("runtime pack", result.runtimePack) +
            " · " + summary("FFmpegKit", result.ffmpeg)
    )
    val history = (listOf(entry) + loadEngineUpdateHistory(context)).take(8)
    val json = JSONArray()
    history.forEach { item ->
        json.put(JSONObject().put("checkedAt", item.checkedAt).put("summary", item.summary))
    }
    context.getSharedPreferences("engine_manager", Context.MODE_PRIVATE)
        .edit()
        .putString("update_history", json.toString())
        .apply()
}

private fun loadEngineUpdateHistory(context: Context): List<EngineHistoryItem> {
    val raw = context.getSharedPreferences("engine_manager", Context.MODE_PRIVATE)
        .getString("update_history", "[]")
    val json = runCatching { JSONArray(raw) }.getOrElse { JSONArray() }
    return (0 until json.length()).mapNotNull { index ->
        val item = json.optJSONObject(index) ?: return@mapNotNull null
        val date = item.optString("checkedAt")
        val summary = item.optString("summary")
        if (date.isBlank() || summary.isBlank()) null else EngineHistoryItem(date, summary)
    }
}


@Composable
private fun TokensSettingsPage(
    hasToken: Boolean,
    discordTokenInvalid: Boolean,
    hasTelegramToken: Boolean,
    hasTwitchCredentials: Boolean,
    hasGeminiApiKey: Boolean,
    isOnline: Boolean,
    isBusy: Boolean,
    onSaveToken: () -> Unit,
    onRemoveToken: () -> Unit,
    onSaveTelegramToken: () -> Unit,
    onRemoveTelegramToken: () -> Unit,
    onSaveTwitchCredentials: () -> Unit,
    onRemoveTwitchCredentials: () -> Unit,
    onSaveGeminiApiKey: () -> Unit,
    onRemoveGeminiApiKey: () -> Unit,
    modifier: Modifier = Modifier
) {
    SettingsPageContent(modifier) {
        Text(
            "Credentials are encrypted locally with Android Keystore. Saved values are never displayed here.",
            color = MaterialTheme.colorScheme.onSurfaceVariant
        )
        CredentialSettingsCard(
            title = "Discord bot token",
            saved = hasToken,
            description = "Required to connect the local Discord bot runtime.",
            updateLabel = if (hasToken) "Update token" else "Add token",
            onUpdate = onSaveToken,
            onRemove = onRemoveToken,
            removeEnabled = hasToken && !isOnline && !isBusy,
            invalid = discordTokenInvalid
        )
        CredentialSettingsCard(
            title = "Telegram Bot API token",
            saved = hasTelegramToken,
            description = "Optional credential for Telegram channel and group bridges.",
            updateLabel = if (hasTelegramToken) "Update token" else "Add token",
            onUpdate = onSaveTelegramToken,
            onRemove = onRemoveTelegramToken,
            removeEnabled = hasTelegramToken
        )
        CredentialSettingsCard(
            title = "Twitch API credentials",
            saved = hasTwitchCredentials,
            description = "Optional Client ID and Client Secret for Twitch LIVE notifications.",
            updateLabel = if (hasTwitchCredentials) "Update credentials" else "Add credentials",
            onUpdate = onSaveTwitchCredentials,
            onRemove = onRemoveTwitchCredentials,
            removeEnabled = hasTwitchCredentials
        )
        CredentialSettingsCard(
            title = "Google Gemini API key",
            saved = hasGeminiApiKey,
            description = "Optional key for /ai and automatic replies. Saved encrypted on this device only.",
            updateLabel = if (hasGeminiApiKey) "Update API key" else "Add API key",
            onUpdate = onSaveGeminiApiKey,
            onRemove = onRemoveGeminiApiKey,
            removeEnabled = hasGeminiApiKey
        )
        Text(
            "Never share tokens or place them in screenshots, console logs or source control.",
            style = MaterialTheme.typography.bodySmall,
            color = MaterialTheme.colorScheme.onSurfaceVariant
        )
    }
}

@Composable
private fun CredentialSettingsCard(
    title: String,
    saved: Boolean,
    description: String,
    updateLabel: String,
    onUpdate: () -> Unit,
    onRemove: () -> Unit,
    removeEnabled: Boolean,
    invalid: Boolean = false
) {
    Card(modifier = Modifier, colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surfaceContainer)) {
        Column(Modifier.fillMaxWidth().padding(16.dp), verticalArrangement = Arrangement.spacedBy(9.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text(title, modifier = Modifier.weight(1f), fontWeight = FontWeight.SemiBold)
                Text(
                    when {
                        invalid -> "INVALID"
                        saved -> "SAVED"
                        else -> "NOT SET"
                    },
                    style = MaterialTheme.typography.labelSmall,
                    color = when {
                        invalid -> MaterialTheme.colorScheme.error
                        saved -> MaterialTheme.colorScheme.primary
                        else -> MaterialTheme.colorScheme.onSurfaceVariant
                    }
                )
            }
            Text(description, color = MaterialTheme.colorScheme.onSurfaceVariant, style = MaterialTheme.typography.bodySmall)
            Button(onClick = onUpdate, modifier = Modifier.fillMaxWidth()) { Text(updateLabel) }
            FilledTonalButton(onClick = onRemove, enabled = removeEnabled, modifier = Modifier.fillMaxWidth()) {
                Text("Remove")
            }
        }
    }
}

@Composable
private fun SettingsInfoCard(title: String, detail: String) {
    Card(modifier = Modifier, colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surfaceContainer)) {
        Column(Modifier.fillMaxWidth().padding(16.dp), verticalArrangement = Arrangement.spacedBy(5.dp)) {
            Text(title, fontWeight = FontWeight.SemiBold)
            Text(detail, color = MaterialTheme.colorScheme.onSurfaceVariant)
        }
    }
}

@Composable
private fun SettingsPageContent(
    modifier: Modifier = Modifier,
    scrollState: ScrollState? = null,
    content: @Composable androidx.compose.foundation.layout.ColumnScope.() -> Unit
) {
    val pageScrollState = scrollState ?: rememberScrollState()
    Column(
        modifier = modifier
            .fillMaxSize()
            .verticalScroll(pageScrollState)
            .padding(horizontal = 18.dp, vertical = 18.dp),
        verticalArrangement = Arrangement.spacedBy(14.dp),
        content = content
    )
}

@Composable
private fun tokenTextFieldColors() = TextFieldDefaults.colors(
    focusedContainerColor = MaterialTheme.colorScheme.surfaceContainerHigh,
    unfocusedContainerColor = MaterialTheme.colorScheme.surfaceContainerHigh,
    disabledContainerColor = MaterialTheme.colorScheme.surfaceContainer,
    errorContainerColor = MaterialTheme.colorScheme.surfaceContainerHigh,
    focusedIndicatorColor = Color.Transparent,
    unfocusedIndicatorColor = Color.Transparent,
    disabledIndicatorColor = Color.Transparent,
    errorIndicatorColor = Color.Transparent
)

@Composable
private fun TokenDialog(
    onDismiss: () -> Unit,
    onSave: (String) -> Unit
) {
    var token by remember { mutableStateOf("") }
    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text("Discord bot token") },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                Text("Token disimpan secara encrypted pada telefon dan tidak dihantar ke server luar.")
                TextField(
                    colors = tokenTextFieldColors(),
                    shape = MaterialTheme.shapes.medium,
        modifier = Modifier,
        value = token,
                    onValueChange = { token = it },
                    label = { Text("Bot token") },
                    visualTransformation = PasswordVisualTransformation(),
                    singleLine = true
                )
            }
        },
        confirmButton = {
            Button( modifier = Modifier, onClick = { onSave(token) }, enabled = token.isNotBlank()) {
                Text("Save securely")
            }
        },
        dismissButton = {
            FilledTonalButton( modifier = Modifier, onClick = onDismiss) { Text("Cancel") }
        }
    )
}

@Composable
private fun TelegramTokenDialog(
    onDismiss: () -> Unit,
    onSave: (String) -> Unit
) {
    var token by remember { mutableStateOf("") }
    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text("Telegram bot token") },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                Text("Cipta bot melalui @BotFather. Token disimpan berasingan menggunakan Android Keystore.")
                TextField(
                    colors = tokenTextFieldColors(),
                    shape = MaterialTheme.shapes.medium,
        modifier = Modifier,
        value = token,
                    onValueChange = { token = it.trim() },
                    label = { Text("Telegram bot token") },
                    visualTransformation = PasswordVisualTransformation(),
                    singleLine = true
                )
            }
        },
        confirmButton = {
            Button( modifier = Modifier, onClick = { onSave(token) }, enabled = token.isNotBlank()) {
                Text("Save securely")
            }
        },
        dismissButton = {
            FilledTonalButton( modifier = Modifier, onClick = onDismiss) { Text("Cancel") }
        }
    )
}

 
@Composable
private fun GeminiApiKeyDialog(
    onDismiss: () -> Unit,
    onSave: (String) -> Unit
) {
    var key by remember { mutableStateOf("") }
    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text("Google Gemini API key") },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                Text("Create a key in Google AI Studio. It is encrypted locally with Android Keystore and is never written into source files or backups.")
                TextField(
                    colors = tokenTextFieldColors(),
                    shape = MaterialTheme.shapes.medium,
        modifier = Modifier,
        value = key,
                    onValueChange = { key = it.trim() },
                    label = { Text("Gemini API key") },
                    visualTransformation = PasswordVisualTransformation(),
                    singleLine = true
                )
            }
        },
        confirmButton = {
            Button( modifier = Modifier, onClick = { onSave(key) }, enabled = key.length >= 20) { Text("Save securely") }
        },
        dismissButton = { FilledTonalButton( modifier = Modifier, onClick = onDismiss) { Text("Cancel") } }
    )
}

@Composable
private fun TwitchCredentialsDialog(
    onDismiss: () -> Unit,
    onSave: (String, String) -> Unit
) {
    var clientId by remember { mutableStateOf("") }
    var clientSecret by remember { mutableStateOf("") }
    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text("Twitch API credentials") },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                Text("Create an application in Twitch Developer Console. The Client Secret is encrypted locally and never included in backups.")
                TextField(
                    colors = tokenTextFieldColors(),
                    shape = MaterialTheme.shapes.medium,
        modifier = Modifier,
        value = clientId,
                    onValueChange = { clientId = it.trim() },
                    label = { Text("Client ID") },
                    singleLine = true
                )
                TextField(
                    colors = tokenTextFieldColors(),
                    shape = MaterialTheme.shapes.medium,
        modifier = Modifier,
        value = clientSecret,
                    onValueChange = { clientSecret = it.trim() },
                    label = { Text("Client Secret") },
                    visualTransformation = PasswordVisualTransformation(),
                    singleLine = true
                )
            }
        },
        confirmButton = {
            Button( modifier = Modifier, onClick = { onSave(clientId, clientSecret) }, enabled = clientId.isNotBlank() && clientSecret.isNotBlank()) {
                Text("Save securely")
            }
        },
        dismissButton = {
            FilledTonalButton( modifier = Modifier, onClick = onDismiss) { Text("Cancel") }
        }
    )
}
