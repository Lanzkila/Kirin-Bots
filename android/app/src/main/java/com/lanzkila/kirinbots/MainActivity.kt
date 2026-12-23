package com.lanzkila.kirinbots

import android.content.res.Configuration
import android.graphics.drawable.ColorDrawable
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.enableEdgeToEdge
import androidx.activity.compose.setContent
// import androidx.compose.runtime.getValue // Disabled with the custom Compose splash; retained for later reactivation.
// import androidx.compose.runtime.mutableStateOf // Disabled with the custom Compose splash; retained for later reactivation.
// import androidx.compose.runtime.saveable.rememberSaveable // Disabled with the custom Compose splash; retained for later reactivation.
// import androidx.compose.runtime.setValue // Disabled with the custom Compose splash; retained for later reactivation.
// import androidx.compose.runtime.LaunchedEffect // Paused while the v0.3.16 Python music resolver is active.
import kotlinx.coroutines.Dispatchers
// import kotlinx.coroutines.withContext // Paused while the v0.3.16 Python music resolver is active.
// import com.lanzkila.kirinbots.media.YtDlpRuntime // Paused while the v0.3.16 Python music resolver is active.
// import com.lanzkila.kirinbots.media.YtDlpUpdateManager // Paused while the v0.3.16 Python music resolver is active.
import com.lanzkila.kirinbots.runtime.AppUpdateManager
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Job
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.launch
import com.lanzkila.kirinbots.ui.BotManagerScreen
import com.lanzkila.kirinbots.ui.BotManagerViewModel
// import com.lanzkila.kirinbots.ui.KirinSplashScreen // Custom splash paused; source file is retained.
import com.lanzkila.kirinbots.ui.theme.AppThemeMode
import com.lanzkila.kirinbots.ui.theme.KirinBotsTheme

class MainActivity : ComponentActivity() {
    private val activityScope = CoroutineScope(SupervisorJob() + Dispatchers.Main.immediate)
    private var pendingUpdateResumeJob: Job? = null

    override fun onCreate(savedInstanceState: Bundle?) {
        enableEdgeToEdge()
        super.onCreate(savedInstanceState)
        val manager = BotManagerViewModel(applicationContext)
        applyStartupWindowBackground(manager.themeMode)
        setContent {
            // Disabled: native yt-dlp auto-update could occupy its exclusive runtime lock during startup.
//             LaunchedEffect(Unit) {
//                 withContext(Dispatchers.IO) {
//                     runCatching {
//                         YtDlpRuntime.initialize(applicationContext)
//                         YtDlpUpdateManager(applicationContext).checkAndUpdateIfDue()
//                     }
//                 }
//             }
            // Custom Compose splash is paused. The original launch branch is retained below.
            // var showSplash by rememberSaveable { mutableStateOf(true) }
            // // The operating-system splash uses the device appearance. Keep the first
            // // Compose frame on that same palette, then apply the saved app theme to the dashboard.
            // KirinBotsTheme(themeMode = manager.themeMode) {
            //     if (showSplash) {
            //         KirinSplashScreen(onFinished = { showSplash = false })
            //     } else {
            //         BotManagerScreen(manager)
            //     }
            // }
            KirinBotsTheme(themeMode = manager.themeMode) {
                BotManagerScreen(manager)
            }
        }
    }

    private fun applyStartupWindowBackground(themeMode: AppThemeMode) {
        val systemNightMode = resources.configuration.uiMode and Configuration.UI_MODE_NIGHT_MASK
        val systemIsDark = systemNightMode == Configuration.UI_MODE_NIGHT_YES
        val useDarkTheme = when (themeMode) {
            AppThemeMode.SYSTEM -> systemIsDark
            AppThemeMode.LIGHT -> false
            AppThemeMode.DARK -> true
        }
        val backgroundColor = if (useDarkTheme) {
            android.graphics.Color.rgb(16, 17, 22)
        } else {
            android.graphics.Color.rgb(248, 247, 252)
        }
        window.setBackgroundDrawable(ColorDrawable(backgroundColor))
    }

    override fun onResume() {
        super.onResume()
        if (pendingUpdateResumeJob?.isActive != true) {
            pendingUpdateResumeJob = activityScope.launch(Dispatchers.IO) {
                AppUpdateManager.resumePendingBackgroundAppUpdate(applicationContext)
            }
        }
    }

    override fun onDestroy() {
        pendingUpdateResumeJob = null
        activityScope.cancel()
        super.onDestroy()
    }
}
