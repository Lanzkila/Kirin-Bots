package com.lanzkila.kirinbots

import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import com.lanzkila.kirinbots.ui.BotManagerScreen
import com.lanzkila.kirinbots.ui.BotManagerViewModel
import com.lanzkila.kirinbots.ui.theme.KirinBotsTheme

class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val manager = BotManagerViewModel(applicationContext)
        setContent {
            KirinBotsTheme(themeMode = manager.themeMode) {
                BotManagerScreen(manager)
            }
        }
    }
}
