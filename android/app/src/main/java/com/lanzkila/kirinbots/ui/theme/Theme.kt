package com.lanzkila.kirinbots.ui.theme

import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Shapes
import androidx.compose.material3.Typography
import androidx.compose.material3.darkColorScheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.staticCompositionLocalOf
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.shadow
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Shape
import androidx.compose.ui.graphics.luminance
import androidx.compose.ui.unit.dp

/**
 * Every appearance choice uses the same Neumorphic design language.
 * SYSTEM follows the device's light/dark appearance; LIGHT and DARK pin a palette.
 */
enum class AppThemeMode(
    val title: String,
    val description: String
) {
    SYSTEM("Neumorphism · System", "Follow the device's light or dark appearance."),
    LIGHT("Neumorphism Light", "Soft raised surfaces with bright edge highlights."),
    DARK("Neumorphism Dark", "Deep raised surfaces with subtle cool highlights.");

    companion object {
        fun fromStoredValue(value: String?): AppThemeMode = when (value) {
            // Migrate the previous experimental choice to the system-aware Neumorphic mode.
            "NEUMORPHISM" -> SYSTEM
            else -> entries.firstOrNull { it.name == value } ?: SYSTEM
        }
    }
}

private val NeumorphicShapes = Shapes(
    extraSmall = RoundedCornerShape(10.dp),
    small = RoundedCornerShape(14.dp),
    medium = RoundedCornerShape(18.dp),
    large = RoundedCornerShape(22.dp),
    extraLarge = RoundedCornerShape(28.dp)
)

private val NeumorphicLightColors = lightColorScheme(
    primary = Color(0xFFE7ECF3),
    onPrimary = Color(0xFF2D3A4E),
    primaryContainer = Color(0xFFDDE5F0),
    onPrimaryContainer = Color(0xFF29374B),
    secondary = Color(0xFF607A9E),
    onSecondary = Color.White,
    secondaryContainer = Color(0xFFDCE5F0),
    onSecondaryContainer = Color(0xFF34445C),
    tertiary = Color(0xFF527D73),
    onTertiary = Color.White,
    background = Color(0xFFE7ECF3),
    surface = Color(0xFFE7ECF3),
    surfaceDim = Color(0xFFD6DDE8),
    surfaceBright = Color(0xFFF4F7FC),
    surfaceContainerLowest = Color(0xFFF2F5FA),
    surfaceContainerLow = Color(0xFFEBF0F6),
    surfaceContainer = Color(0xFFE7ECF3),
    surfaceContainerHigh = Color(0xFFE3E9F2),
    surfaceContainerHighest = Color(0xFFDDE5EF),
    surfaceVariant = Color(0xFFDDE5EF),
    onSurface = Color(0xFF273448),
    onSurfaceVariant = Color(0xFF56657A),
    outline = Color(0xFFB8C4D4),
    outlineVariant = Color(0xFFD0D9E5),
    error = Color(0xFFBA1A1A),
    errorContainer = Color(0xFFFFDAD6),
    surfaceTint = Color.Transparent
)

private val NeumorphicDarkColors = darkColorScheme(
    primary = Color(0xFF303B4B),
    onPrimary = Color(0xFFE7EDF7),
    primaryContainer = Color(0xFF39475A),
    onPrimaryContainer = Color(0xFFE3EAF5),
    secondary = Color(0xFFB1C5E4),
    onSecondary = Color(0xFF233247),
    secondaryContainer = Color(0xFF35465D),
    onSecondaryContainer = Color(0xFFDCE7F6),
    tertiary = Color(0xFFA4D0C3),
    onTertiary = Color(0xFF1E3B34),
    background = Color(0xFF252E3B),
    surface = Color(0xFF252E3B),
    surfaceDim = Color(0xFF1D2531),
    surfaceBright = Color(0xFF3B485B),
    surfaceContainerLowest = Color(0xFF202936),
    surfaceContainerLow = Color(0xFF262F3D),
    surfaceContainer = Color(0xFF2A3442),
    surfaceContainerHigh = Color(0xFF303B4B),
    surfaceContainerHighest = Color(0xFF354155),
    surfaceVariant = Color(0xFF303B4B),
    onSurface = Color(0xFFE8EDF5),
    onSurfaceVariant = Color(0xFFB8C4D4),
    outline = Color(0xFF566477),
    outlineVariant = Color(0xFF3C485A),
    error = Color(0xFFFFB4AB),
    errorContainer = Color(0xFF5C2528),
    surfaceTint = Color.Transparent
)

val LocalNeumorphicStyleEnabled = staticCompositionLocalOf { true }

/**
 * Raised soft-UI surface. The stronger lower/right shadow and bright upper/left
 * edge are intentionally more visible in Light mode, where low-contrast shadows
 * can otherwise make cards look flat.
 */
@Composable
fun Modifier.neumorphicSurface(
    shape: Shape = MaterialTheme.shapes.medium
): Modifier {
    val isDark = MaterialTheme.colorScheme.background.luminance() < 0.5f
    val shadowColor = if (isDark) Color(0xFF151C27) else Color(0xFF9EABBE)

    // Dark surfaces need a little more lift because the background is already low-key.
    // Keep the raised effect in the shadow itself instead of drawing the old 1dp outline.
    return this.shadow(
        elevation = if (isDark) 18.dp else 15.dp,
        shape = shape,
        clip = false,
        ambientColor = shadowColor.copy(alpha = if (isDark) 0.86f else 0.52f),
        spotColor = shadowColor.copy(alpha = if (isDark) 0.96f else 0.78f)
    )
}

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
    MaterialTheme(
        colorScheme = if (useDarkTheme) NeumorphicDarkColors else NeumorphicLightColors,
        typography = Typography(),
        shapes = NeumorphicShapes
    ) {
        // The Neumorphic surface treatment is now the app-wide default in all modes.
        CompositionLocalProvider(LocalNeumorphicStyleEnabled provides true) {
            content()
        }
    }
}
