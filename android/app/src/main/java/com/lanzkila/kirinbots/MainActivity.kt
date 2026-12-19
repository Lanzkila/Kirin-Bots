package com.lanzkila.kirinbots

import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
// import androidx.compose.runtime.LaunchedEffect // Paused while the v0.3.16 Python music resolver is active.
// import kotlinx.coroutines.Dispatchers // Paused while the v0.3.16 Python music resolver is active.
// import kotlinx.coroutines.withContext // Paused while the v0.3.16 Python music resolver is active.
// import com.lanzkila.kirinbots.media.YtDlpRuntime // Paused while the v0.3.16 Python music resolver is active.
// import com.lanzkila.kirinbots.media.YtDlpUpdateManager // Paused while the v0.3.16 Python music resolver is active.
import com.lanzkila.kirinbots.runtime.AppUpdateManager
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.launch
import com.lanzkila.kirinbots.ui.BotManagerScreen
import com.lanzkila.kirinbots.ui.BotManagerViewModel
import com.lanzkila.kirinbots.ui.theme.KirinBotsTheme

class MainActivity : ComponentActivity() {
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
            KirinBotsTheme(themeMode = manager.themeMode) {
                BotManagerScreen(manager)
            }
        }
    }

    override fun onResume() {
        super.onResume()
        CoroutineScope(SupervisorJob() + Dispatchers.IO).launch {
            AppUpdateManager.resumePendingBackgroundAppUpdate(applicationContext)
        }
    }
}
