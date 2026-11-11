package com.lanzkila.kirinbots

import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.darkColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.lanzkila.kirinbots.runtime.RuntimeReadiness

class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContent {
            KirinBotsTheme {
                DashboardScreen()
            }
        }
    }
}

@Composable
private fun KirinBotsTheme(content: @Composable () -> Unit) {
    MaterialTheme(
        colorScheme = darkColorScheme(
            primary = Color(0xFFB9A2FF),
            secondary = Color(0xFF8DD6C6),
            background = Color(0xFF101116),
            surface = Color(0xFF1A1C24)
        ),
        content = content
    )
}

@Composable
private fun DashboardScreen() {
    Surface(
        modifier = Modifier.fillMaxSize(),
        color = MaterialTheme.colorScheme.background
    ) {
        Column(
            modifier = Modifier
                .fillMaxSize()
                .verticalScroll(rememberScrollState())
                .padding(horizontal = 22.dp, vertical = 28.dp),
            verticalArrangement = Arrangement.spacedBy(18.dp)
        ) {
            Column(verticalArrangement = Arrangement.spacedBy(5.dp)) {
                Text(
                    text = "KIRIN BOTS",
                    color = MaterialTheme.colorScheme.primary,
                    fontSize = 13.sp,
                    fontWeight = FontWeight.Bold,
                    letterSpacing = 2.sp
                )
                Text(
                    text = "Bot control center",
                    color = Color.White,
                    fontSize = 29.sp,
                    fontWeight = FontWeight.Bold
                )
                Text(
                    text = "Android app workspace · v0.1.0",
                    color = Color(0xFFAAACB8),
                    fontSize = 13.sp
                )
            }

            Card(
                modifier = Modifier.fillMaxWidth(),
                colors = CardDefaults.cardColors(
                    containerColor = Color(0xFF30291D)
                )
            ) {
                Column(
                    modifier = Modifier.padding(18.dp),
                    verticalArrangement = Arrangement.spacedBy(9.dp)
                ) {
                    Text(
                        text = "RUNTIME BELUM DISEDIAKAN",
                        color = Color(0xFFFFD18A),
                        fontSize = 12.sp,
                        fontWeight = FontWeight.Bold,
                        letterSpacing = 1.sp
                    )
                    Text(
                        text = "Bot belum boleh dimulakan daripada APK ini.",
                        color = Color.White,
                        fontSize = 18.sp,
                        fontWeight = FontWeight.SemiBold
                    )
                    Text(
                        text = "Enjin Node.js Android mesti melepasi ujian keserasian dahulu. Aplikasi ini sengaja tidak memaparkan status bot palsu.",
                        color = Color(0xFFD4CCBD),
                        fontSize = 14.sp,
                        lineHeight = 21.sp
                    )
                }
            }

            Text(
                text = "STATUS PROJEK",
                color = Color(0xFFAAACB8),
                fontSize = 12.sp,
                fontWeight = FontWeight.Bold,
                letterSpacing = 1.2.sp
            )

            StatusCard(
                title = "Android interface",
                detail = "Kotlin + Jetpack Compose",
                state = "SCAFFOLD READY",
                stateColor = Color(0xFF8DD6C6)
            )
            StatusCard(
                title = "Minimum Android",
                detail = "Android 10 · API ${RuntimeReadiness.MIN_ANDROID_API}",
                state = "CONFIGURED",
                stateColor = Color(0xFF8DD6C6)
            )
            StatusCard(
                title = "Node.js engine",
                detail = "Required: Node.js ${RuntimeReadiness.REQUIRED_NODE_VERSION}+",
                state = "NOT BUNDLED",
                stateColor = Color(0xFFFFD18A)
            )
            StatusCard(
                title = "Voice / video tools",
                detail = "FFmpeg, yt-dlp and Android process integration",
                state = "NEEDS PORTING",
                stateColor = Color(0xFFFFD18A)
            )

            Spacer(modifier = Modifier.height(4.dp))
            Text(
                text = "Kod bot Windows kekal berasingan dan tidak diubah oleh projek Android ini.",
                color = Color(0xFFAAACB8),
                fontSize = 12.sp,
                lineHeight = 18.sp
            )
        }
    }
}

@Composable
private fun StatusCard(
    title: String,
    detail: String,
    state: String,
    stateColor: Color
) {
    Card(
        modifier = Modifier.fillMaxWidth(),
        colors = CardDefaults.cardColors(
            containerColor = MaterialTheme.colorScheme.surface
        )
    ) {
        Row(
            modifier = Modifier
                .fillMaxWidth()
                .padding(16.dp),
            horizontalArrangement = Arrangement.SpaceBetween,
            verticalAlignment = Alignment.CenterVertically
        ) {
            Column(
                modifier = Modifier.weight(1f),
                verticalArrangement = Arrangement.spacedBy(5.dp)
            ) {
                Text(
                    text = title,
                    color = Color.White,
                    fontWeight = FontWeight.SemiBold,
                    fontSize = 15.sp
                )
                Text(
                    text = detail,
                    color = Color(0xFFAAACB8),
                    fontSize = 12.sp,
                    lineHeight = 17.sp
                )
            }
            Spacer(modifier = Modifier.padding(horizontal = 6.dp))
            Text(
                text = state,
                color = stateColor,
                fontSize = 10.sp,
                fontWeight = FontWeight.Bold
            )
        }
    }
}
