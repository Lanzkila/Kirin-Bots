package com.lanzkila.kirinbots.ui.theme

import android.content.Context
import android.content.ContextWrapper
import androidx.activity.ComponentActivity
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.remember
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalView
import androidx.core.view.WindowCompat
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Typography
import androidx.compose.material3.darkColorScheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.ui.graphics.Color

enum class AppThemeMode(
    val title: String,
    val description: String
) {
    SYSTEM("System default", "Follow the Android device appearance."),
    LIGHT("Light", "Use a bright interface."),
    DARK("Dark", "Use a dark interface.");

    companion object {
        fun fromStoredValue(value: String?): AppThemeMode =
            entries.firstOrNull { it.name == value } ?: SYSTEM
    }
}

private val BotsDarkColors = darkColorScheme(
    primary = Color(0xFFB7A5FF),
    onPrimary = Color(0xFF24105A),
    secondary = Color(0xFF8ED6C0),
    background = Color(0xFF101116),
    surface = Color(0xFF171920),
    surfaceContainer = Color(0xFF20232C),
    surfaceContainerHigh = Color(0xFF272B36),
    onSurface = Color(0xFFE8E8F0),
    onSurfaceVariant = Color(0xFFB3B6C4),
    error = Color(0xFFFFB4AB),
    errorContainer = Color(0xFF5C2528)
)

private val BotsLightColors = lightColorScheme(
    primary = Color(0xFF5941A8),
    onPrimary = Color.White,
    secondary = Color(0xFF276A55),
    background = Color(0xFFF8F7FC),
    surface = Color(0xFFFFFFFF),
    surfaceContainer = Color(0xFFF0EEF6),
    surfaceContainerHigh = Color(0xFFE8E4F1),
    onSurface = Color(0xFF1C1B22),
    onSurfaceVariant = Color(0xFF625F6B),
    error = Color(0xFFBA1A1A),
    errorContainer = Color(0xFFFFDAD6)
)

@Composable
fun KirinBotsTheme(
    themeMode: AppThemeMode = AppThemeMode.SYSTEM,
    content: @Composable () -> Unit
) {
    val useDarkTheme = when (themeMode) {
        AppThemeMode.SYSTEM -> isSystemInDarkTheme()
        AppThemeMode.LIGHT -> false
        AppThemeMode.DARK -> true
    }
    val context = LocalContext.current
    val view = LocalView.current
    val activity = remember(context) { context.findComponentActivity() }

    DisposableEffect(activity, view, useDarkTheme) {
        activity?.window?.let { window ->
            window.statusBarColor = android.graphics.Color.TRANSPARENT
            window.navigationBarColor = android.graphics.Color.TRANSPARENT
            WindowCompat.getInsetsController(window, view).apply {
                isAppearanceLightStatusBars = !useDarkTheme
                isAppearanceLightNavigationBars = !useDarkTheme
            }
        }
        onDispose {}
    }

    MaterialTheme(
        colorScheme = if (useDarkTheme) BotsDarkColors else BotsLightColors,
        typography = Typography(),
        content = content
    )
}

private tailrec fun Context.findComponentActivity(): ComponentActivity? =
    when (this) {
        is ComponentActivity -> this
        is ContextWrapper -> baseContext.findComponentActivity()
        else -> null
    }
