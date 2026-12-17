package com.lanzkila.kirinbots

import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.compose.runtime.LaunchedEffect
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import com.lanzkila.kirinbots.media.YtDlpAutoUpdater
import com.lanzkila.kirinbots.media.YtDlpUpdateWorker
import com.lanzkila.kirinbots.ui.BotManagerScreen
import com.lanzkila.kirinbots.ui.BotManagerViewModel
import com.lanzkila.kirinbots.ui.theme.KirinBotsTheme

class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val manager = BotManagerViewModel(applicationContext)
        setContent {
            LaunchedEffect(Unit) {
                YtDlpUpdateWorker.schedule(applicationContext)
                withContext(Dispatchers.IO) {
                    runCatching {
                        YtDlpAutoUpdater(applicationContext).checkAndInstallIfDue()
                    }
                }
            }
            KirinBotsTheme(themeMode = manager.themeMode) {
                BotManagerScreen(manager)
            }
        }
    }
}
