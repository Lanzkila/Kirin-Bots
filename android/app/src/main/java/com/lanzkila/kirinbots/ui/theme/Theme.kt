package com.lanzkila.kirinbots.ui.theme

import androidx.compose.foundation.border
import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Typography
import androidx.compose.material3.darkColorScheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.staticCompositionLocalOf
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.shadow
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Shape
import androidx.compose.ui.unit.dp

enum class AppThemeMode(
    val title: String,
    val description: String
) {
    SYSTEM("System default", "Follow the Android device appearance."),
    LIGHT("Light", "Use a bright interface."),
    DARK("Dark", "Use a dark interface."),
    NEUMORPHISM("Neumorphism (Experimental)", "Soft raised surfaces with gentle light and shadow.");

    companion object {
        fun fromStoredValue(value: String?): AppThemeMode =
            entries.firstOrNull { it.name == value } ?: NEUMORPHISM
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

private val NeumorphicLightColors = lightColorScheme(
    primary = Color(0xFF50658F),
    onPrimary = Color.White,
    secondary = Color(0xFF477C70),
    onSecondary = Color.White,
    background = Color(0xFFE8ECF3),
    surface = Color(0xFFE8ECF3),
    surfaceContainer = Color(0xFFE8ECF3),
    surfaceContainerHigh = Color(0xFFE5EAF1),
    surfaceVariant = Color(0xFFE0E6EF),
    onSurface = Color(0xFF263244),
    onSurfaceVariant = Color(0xFF5F6C7D),
    outline = Color(0xFFC4CCD8),
    error = Color(0xFFBA1A1A),
    errorContainer = Color(0xFFFFDAD6),
    surfaceTint = Color.Transparent
)

private val NeumorphicDarkColors = darkColorScheme(
    primary = Color(0xFFB5C4F0),
    onPrimary = Color(0xFF202B45),
    secondary = Color(0xFF9FD5C8),
    onSecondary = Color(0xFF183B33),
    background = Color(0xFF262D39),
    surface = Color(0xFF262D39),
    surfaceContainer = Color(0xFF262D39),
    surfaceContainerHigh = Color(0xFF2C3543),
    surfaceVariant = Color(0xFF303A49),
    onSurface = Color(0xFFE7ECF5),
    onSurfaceVariant = Color(0xFFB7C1D0),
    outline = Color(0xFF424D5E),
    error = Color(0xFFFFB4AB),
    errorContainer = Color(0xFF5C2528),
    surfaceTint = Color.Transparent
)

val LocalNeumorphicStyleEnabled = staticCompositionLocalOf { false }

@Composable
fun Modifier.neumorphicSurface(
    shape: Shape = MaterialTheme.shapes.medium
): Modifier {
    if (!LocalNeumorphicStyleEnabled.current) return this

    val dark = isSystemInDarkTheme()
    val shadowColor = if (dark) Color(0xFF151B25) else Color(0xFFB8C1CF)
    val highlightColor = if (dark) Color(0xFF3B4658) else Color.White

    return this
        .shadow(
            elevation = 9.dp,
            shape = shape,
            clip = false,
            ambientColor = shadowColor.copy(alpha = 0.72f),
            spotColor = shadowColor.copy(alpha = 0.62f)
        )
        .border(
            width = 1.dp,
            brush = Brush.linearGradient(
                colors = listOf(
                    highlightColor.copy(alpha = 0.88f),
                    shadowColor.copy(alpha = 0.16f)
                )
            ),
            shape = shape
        )
}

@Composable
fun KirinBotsTheme(
    themeMode: AppThemeMode = AppThemeMode.NEUMORPHISM,
    content: @Composable () -> Unit
) {
    val neumorphic = themeMode == AppThemeMode.NEUMORPHISM
    val useDarkTheme = when (themeMode) {
        AppThemeMode.SYSTEM -> isSystemInDarkTheme()
        AppThemeMode.LIGHT -> false
        AppThemeMode.DARK -> true
        AppThemeMode.NEUMORPHISM -> isSystemInDarkTheme()
    }
    val colors = when {
        neumorphic && useDarkTheme -> NeumorphicDarkColors
        neumorphic -> NeumorphicLightColors
        useDarkTheme -> BotsDarkColors
        else -> BotsLightColors
    }

    MaterialTheme(
        colorScheme = colors,
        typography = Typography()
    ) {
        CompositionLocalProvider(LocalNeumorphicStyleEnabled provides neumorphic) {
            content()
        }
    }
}
