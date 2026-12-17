package com.lanzkila.kirinbots.ui

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import com.lanzkila.kirinbots.runtime.AndroidAppUpdate

@Composable
fun AppUpdateDialog(
    update: AndroidAppUpdate,
    downloading: Boolean,
    progress: Int,
    status: String?,
    onUpdate: () -> Unit,
    onBackgroundDownload: (() -> Unit)? = null,
    onDismiss: () -> Unit
) {
    AlertDialog(
        onDismissRequest = { if (!downloading) onDismiss() },
        title = { Text("Kemas kini Kirin Bots") },
        text = {
            Column(
                modifier = Modifier.fillMaxWidth().verticalScroll(rememberScrollState()),
                verticalArrangement = Arrangement.spacedBy(10.dp)
            ) {
                Text("${update.channel.displayName} update available", color = MaterialTheme.colorScheme.onSurfaceVariant)
                Text(update.version, style = MaterialTheme.typography.headlineMedium, fontWeight = FontWeight.Bold)
                Text(
                    "Pakej: ${update.apkName}",
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant
                )
                if (update.releaseNotes.isNotBlank()) {
                    Text("Release notes", fontWeight = FontWeight.SemiBold)
                    Text(update.releaseNotes, style = MaterialTheme.typography.bodySmall)
                }
                if (downloading) {
                    LinearProgressIndicator(
                        progress = { progress.coerceIn(0, 100) / 100f },
                        modifier = Modifier.fillMaxWidth()
                    )
                    Text("Memuat turun dan mengesahkan APK: $progress%")
                }
                status?.takeIf { it.isNotBlank() }?.let {
                    Text(it, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                }
            }
        },
        confirmButton = {
            Column(
                horizontalAlignment = androidx.compose.ui.Alignment.End,
                verticalArrangement = Arrangement.spacedBy(4.dp)
            ) {
                if (onBackgroundDownload != null) {
                    TextButton(onClick = onBackgroundDownload, enabled = !downloading) {
                        Text("Download latar belakang")
                    }
                }
                Button(onClick = onUpdate, enabled = !downloading) {
                    if (downloading) {
                        CircularProgressIndicator(
                            modifier = Modifier.height(18.dp),
                            strokeWidth = 2.dp
                        )
                    } else {
                        Text("Update sekarang")
                    }
                }
            }
        },
        dismissButton = {
            TextButton(onClick = onDismiss, enabled = !downloading) {
                Text("Nanti")
            }
        }
    )
}
