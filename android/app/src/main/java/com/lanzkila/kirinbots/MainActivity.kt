package com.lanzkila.kirinbots

import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.compose.animation.AnimatedVisibility
import androidx.compose.animation.EnterTransition
import androidx.compose.animation.fadeOut
import androidx.compose.animation.core.tween
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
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
import com.lanzkila.kirinbots.ui.KirinIntroSplash
import com.lanzkila.kirinbots.ui.theme.KirinBotsTheme

class MainActivity : ComponentActivity() {
    private val activityScope = CoroutineScope(SupervisorJob() + Dispatchers.Main.immediate)
    private var pendingUpdateResumeJob: Job? = null

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val manager = BotManagerViewModel(applicationContext)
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
            var introFinished by rememberSaveable { mutableStateOf(false) }
            KirinBotsTheme(themeMode = manager.themeMode) {
                Box(modifier = Modifier.fillMaxSize()) {
                    BotManagerScreen(manager)
                    AnimatedVisibility(
                        visible = !introFinished,
                        modifier = Modifier.fillMaxSize(),
                        enter = EnterTransition.None,
                        exit = fadeOut(animationSpec = tween(durationMillis = 260)),
                        label = "kirinbots-intro-splash"
                    ) {
                        KirinIntroSplash(onFinished = { introFinished = true })
                    }
                }
            }
        }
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
