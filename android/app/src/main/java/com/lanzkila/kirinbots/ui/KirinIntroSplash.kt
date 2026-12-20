package com.lanzkila.kirinbots.ui

import androidx.compose.animation.core.Animatable
import androidx.compose.animation.core.FastOutSlowInEasing
import androidx.compose.animation.core.tween
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.StrokeJoin
import androidx.compose.ui.graphics.drawscope.DrawScope
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.drawscope.withTransform
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.unit.dp
import androidx.compose.material3.MaterialTheme
import com.lanzkila.kirinbots.R
import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch

/**
 * One-shot cold-start intro. The canonical repository mascot PNG remains the base artwork;
 * the forearms/paws are drawn as separate vector layers so their hug motion can be animated
 * without replacing or resampling the brand asset.
 */
@Composable
fun KirinIntroSplash(onFinished: () -> Unit) {
    val background = MaterialTheme.colorScheme.background
    val mascotAlpha = remember { Animatable(0f) }
    val mascotScale = remember { Animatable(0.92f) }
    val hugProgress = remember { Animatable(0f) }
    val interactionSource = remember { MutableInteractionSource() }

    LaunchedEffect(Unit) {
        coroutineScope {
            launch { mascotAlpha.animateTo(1f, animationSpec = tween(340)) }
            launch {
                mascotScale.animateTo(
                    1f,
                    animationSpec = tween(440, easing = FastOutSlowInEasing)
                )
            }
        }
        delay(180)
        hugProgress.animateTo(
            targetValue = 1f,
            animationSpec = tween(680, easing = FastOutSlowInEasing)
        )
        delay(320)
        onFinished()
    }

    Box(
        modifier = Modifier
            .fillMaxSize()
            .background(background)
            .clickable(
                interactionSource = interactionSource,
                indication = null,
                onClick = {}
            ),
        contentAlignment = Alignment.Center
    ) {
        Box(
            modifier = Modifier
                .size(296.dp)
                .background(
                    brush = Brush.radialGradient(
                        colors = listOf(
                            Color(0x335F78FF),
                            Color(0x185A4AC8),
                            Color.Transparent
                        )
                    ),
                    shape = CircleShape
                ),
            contentAlignment = Alignment.Center
        ) {
            Box(
                modifier = Modifier
                    .size(256.dp)
                    .graphicsLayer {
                        alpha = mascotAlpha.value
                        scaleX = mascotScale.value
                        scaleY = mascotScale.value
                    }
            ) {
                Image(
                    painter = painterResource(R.drawable.kirinbots_brand),
                    contentDescription = "Kirin Bots mascot hugging the Discord logo",
                    modifier = Modifier.fillMaxSize(),
                    contentScale = ContentScale.Fit
                )
                Canvas(modifier = Modifier.fillMaxSize()) {
                    val scaleFactor = size.width / 256f
                    val left = (size.width - 256f * scaleFactor) / 2f
                    val top = (size.height - 256f * scaleFactor) / 2f
                    withTransform({
                        translate(left, top)
                        scale(scaleFactor, scaleFactor, pivot = Offset.Zero)
                    }) {
                        drawAnimatedArms(
                            progress = hugProgress.value.coerceIn(0f, 1f),
                            background = background
                        )
                    }
                }
            }
        }
    }
}

private fun DrawScope.drawAnimatedArms(
    progress: Float,
    background: Color
) {
    // Cover the original fixed paw pixels while preserving the Discord badge and wordmark.
    drawOval(
        color = background,
        topLeft = Offset(60f, 158f),
        size = Size(42f, 34f)
    )
    drawOval(
        color = background,
        topLeft = Offset(154f, 158f),
        size = Size(42f, 34f)
    )

    val leftPaw = Offset(lerp(49f, 88f, progress), lerp(181f, 177f, progress))
    val rightPaw = Offset(lerp(207f, 168f, progress), lerp(181f, 177f, progress))

    val leftArm = Path().apply {
        moveTo(77f, 139f)
        cubicTo(62f, 148f, leftPaw.x - 14f, leftPaw.y - 13f, leftPaw.x, leftPaw.y)
    }
    val rightArm = Path().apply {
        moveTo(179f, 139f)
        cubicTo(194f, 148f, rightPaw.x + 14f, rightPaw.y - 13f, rightPaw.x, rightPaw.y)
    }

    drawArm(leftArm)
    drawArm(rightArm)
    drawPaw(leftPaw)
    drawPaw(rightPaw)
}

private fun DrawScope.drawArm(path: Path) {
    drawPath(
        path = path,
        color = Color(0xFF5141A5),
        style = Stroke(width = 21f, cap = StrokeCap.Round, join = StrokeJoin.Round)
    )
    drawPath(
        path = path,
        color = Color(0xFF9D91F4),
        style = Stroke(width = 15f, cap = StrokeCap.Round, join = StrokeJoin.Round)
    )
    drawPath(
        path = path,
        color = Color(0xFFE0DCFF),
        style = Stroke(width = 6f, cap = StrokeCap.Round, join = StrokeJoin.Round)
    )
}

private fun DrawScope.drawPaw(center: Offset) {
    val pawWidth = 34f
    val pawHeight = 27f
    val topLeft = Offset(center.x - pawWidth / 2f, center.y - pawHeight / 2f)

    drawOval(
        color = Color(0xFF5141A5),
        topLeft = topLeft - Offset(1.5f, 1.5f),
        size = Size(pawWidth + 3f, pawHeight + 3f)
    )
    drawOval(
        color = Color(0xFFFFFCFF),
        topLeft = topLeft,
        size = Size(pawWidth, pawHeight)
    )
    drawCircle(
        color = Color(0xFFD8D0FF),
        radius = 3f,
        center = Offset(center.x - 5f, center.y - 1f)
    )
    drawCircle(
        color = Color(0xFFD8D0FF),
        radius = 3f,
        center = Offset(center.x + 5f, center.y - 1f)
    )
}

private fun lerp(start: Float, end: Float, fraction: Float): Float =
    start + (end - start) * fraction
