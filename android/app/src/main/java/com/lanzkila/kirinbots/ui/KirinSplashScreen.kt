package com.lanzkila.kirinbots.ui

import androidx.compose.animation.core.FastOutSlowInEasing
import androidx.compose.animation.core.LinearEasing
import androidx.compose.animation.core.RepeatMode
import androidx.compose.animation.core.Spring
import androidx.compose.animation.core.animateFloat
import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.animation.core.infiniteRepeatable
import androidx.compose.animation.core.rememberInfiniteTransition
import androidx.compose.animation.core.spring
import androidx.compose.animation.core.tween
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.size
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.alpha
import androidx.compose.ui.draw.scale
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.lanzkila.kirinbots.R
import kotlinx.coroutines.delay
import kotlin.random.Random
import java.time.Year

/**
 * Branded startup screen following the Compose splash layout used by KirinDL.
 *
 * The existing Kirin Bots artwork already contains the wordmark, so the text
 * below it identifies the app's purpose instead of repeating the app name.
 */
@Composable
fun KirinSplashScreen(onFinished: () -> Unit) {
    var logoVisible by remember { mutableStateOf(false) }
    var titleVisible by remember { mutableStateOf(false) }
    var subtitleVisible by remember { mutableStateOf(false) }

    val logoScale by
        animateFloatAsState(
            targetValue = if (logoVisible) 1f else 0.80f,
            animationSpec =
                spring(
                    dampingRatio = Spring.DampingRatioMediumBouncy,
                    stiffness = Spring.StiffnessLow,
                ),
            label = "kirinBotsLogoScale",
        )

    val logoAlpha by
        animateFloatAsState(
            targetValue = if (logoVisible) 1f else 0f,
            animationSpec = tween(650, easing = FastOutSlowInEasing),
            label = "kirinBotsLogoAlpha",
        )

    val titleAlpha by
        animateFloatAsState(
            targetValue = if (titleVisible) 1f else 0f,
            animationSpec = tween(450, easing = FastOutSlowInEasing),
            label = "kirinBotsTitleAlpha",
        )

    val subtitleAlpha by
        animateFloatAsState(
            targetValue = if (subtitleVisible) 1f else 0f,
            animationSpec = tween(450, easing = FastOutSlowInEasing),
            label = "kirinBotsSubtitleAlpha",
        )

    val pulse = rememberInfiniteTransition(label = "kirinBotsLogoGlow")
    val glowAlpha by
        pulse.animateFloat(
            initialValue = 0.16f,
            targetValue = 0.34f,
            animationSpec =
                infiniteRepeatable(
                    animation = tween(1400, easing = LinearEasing),
                    repeatMode = RepeatMode.Reverse,
                ),
            label = "kirinBotsGlowAlpha",
        )

    LaunchedEffect(Unit) {
        delay(120)
        logoVisible = true
        delay(320)
        titleVisible = true
        delay(220)
        subtitleVisible = true
        // Keep the complete branding visible briefly without delaying startup too long.
        delay(1150)
        onFinished()
    }

    val backgroundBrush =
        Brush.verticalGradient(
            listOf(
                MaterialTheme.colorScheme.background,
                MaterialTheme.colorScheme.surface,
                MaterialTheme.colorScheme.surfaceVariant,
            )
        )
    val accent = MaterialTheme.colorScheme.primary
    val glowColor = remember { randomSplashGlowColor() }

    Box(
        modifier = Modifier.fillMaxSize().background(backgroundBrush),
        contentAlignment = Alignment.Center,
    ) {
        Column(
            horizontalAlignment = Alignment.CenterHorizontally,
            verticalArrangement = Arrangement.Center,
            modifier = Modifier.padding(horizontal = 28.dp),
        ) {
            Box(
                contentAlignment = Alignment.Center,
                modifier = Modifier.size(232.dp),
            ) {
                Box(
                    modifier =
                        Modifier.size(218.dp)
                            .scale(logoScale * 1.04f)
                            .alpha(glowAlpha * logoAlpha)
                            .background(
                                Brush.radialGradient(
                                    listOf(
                                        glowColor.copy(alpha = 0.52f),
                                        Color.Transparent,
                                    )
                                )
                            )
                )

                Image(
                    painter = painterResource(R.drawable.kirinbots_brand),
                    contentDescription = "Kirin Bots mascot and logo",
                    modifier =
                        Modifier.size(204.dp)
                            .scale(logoScale)
                            .alpha(logoAlpha),
                )
            }

            Spacer(Modifier.height(20.dp))

            Text(
                text = "DISCORD BOT MANAGER",
                style =
                    MaterialTheme.typography.titleMedium.copy(
                        fontWeight = FontWeight.Bold,
                        letterSpacing = 1.4.sp,
                    ),
                color = accent,
                textAlign = TextAlign.Center,
                modifier = Modifier.alpha(titleAlpha),
            )

            Spacer(Modifier.height(8.dp))

            Column(
                horizontalAlignment = Alignment.CenterHorizontally,
                verticalArrangement = Arrangement.spacedBy(8.dp),
                modifier = Modifier.alpha(subtitleAlpha),
            ) {
                Row(
                    horizontalArrangement = Arrangement.spacedBy(28.dp),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    PlatformLabel(R.drawable.platform_android, "Android")
                    PlatformLabel(R.drawable.platform_desktop, "Desktop")
                }

                Row(
                    horizontalArrangement = Arrangement.spacedBy(28.dp),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    PlatformLabel(R.drawable.platform_nodejs, "Node.js")
                    PlatformLabel(R.drawable.platform_python, "Python")
                }
            }

            Spacer(Modifier.height(10.dp))

            Text(
                text = "Manage your bots in one place",
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
                textAlign = TextAlign.Center,
                modifier = Modifier.alpha(subtitleAlpha),
            )

        }

        Text(
            text = "Kirin Bots • ${Year.now().value}",
            style = MaterialTheme.typography.labelSmall,
            color = MaterialTheme.colorScheme.onSurfaceVariant.copy(alpha = 0.55f),
            modifier =
                Modifier.align(Alignment.BottomCenter)
                    .padding(bottom = 38.dp)
                    .alpha(subtitleAlpha),
        )
    }
}

@Composable
private fun PlatformLabel(iconRes: Int, name: String) {
    Row(
        horizontalArrangement = Arrangement.spacedBy(6.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Image(
            painter = painterResource(iconRes),
            contentDescription = null,
            modifier = Modifier.size(20.dp),
        )
        Text(
            text = name,
            style = MaterialTheme.typography.labelSmall.copy(fontWeight = FontWeight.Medium),
            color = MaterialTheme.colorScheme.onSurfaceVariant.copy(alpha = 0.88f),
        )
    }
}


/**
 * Picks one vivid RGB color for this splash composition.
 * The selected color stays stable during recomposition and the glow pulse.
 */
private fun randomSplashGlowColor(): Color {
    val channels = FloatArray(3) {
        Random.nextFloat() * 0.45f + 0.12f
    }
    val dominantChannel = Random.nextInt(channels.size)
    channels[dominantChannel] = Random.nextFloat() * 0.20f + 0.80f

    return Color(
        red = channels[0],
        green = channels[1],
        blue = channels[2],
    )
}
