package com.lanzkila.kirinbots.ui

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.unit.dp

@Composable
fun MalNewsSyncSettingsPage(
    manager: BotManagerViewModel,
    modifier: Modifier = Modifier
) {
    var endpoint by remember(manager.malNewsSyncEndpoint) { mutableStateOf(manager.malNewsSyncEndpoint) }
    var token by remember { mutableStateOf("") }

    Column(
        modifier = modifier.verticalScroll(rememberScrollState()).padding(18.dp),
        verticalArrangement = Arrangement.spacedBy(14.dp)
    ) {
        Text("Cross-Platform Data Sync", style = MaterialTheme.typography.titleLarge)
        Text(
            "Sync server settings, music data, XP/rank, community features, AniList, RSS/social feeds, Telegram bridges and notification settings between Windows and Android. Use the same Worker URL and token; Android encrypts the token with Keystore.",
            color = MaterialTheme.colorScheme.onSurfaceVariant
        )
        OutlinedTextField(
            value = endpoint,
            onValueChange = { endpoint = it },
            modifier = Modifier.fillMaxWidth(),
            label = { Text("Cloud Sync Worker URL") },
            placeholder = { Text("https://your-worker.workers.dev") },
            singleLine = true
        )
        OutlinedTextField(
            value = token,
            onValueChange = { token = it },
            modifier = Modifier.fillMaxWidth(),
            label = { Text("Shared Sync Token") },
            placeholder = { Text("Paste the same 32+ character token used by Windows") },
            visualTransformation = PasswordVisualTransformation(),
            singleLine = true
        )
        Button(
            onClick = {
                if (manager.saveMalNewsSyncConfig(endpoint, token)) token = ""
            },
            modifier = Modifier.fillMaxWidth()
        ) {
            Text("Save Cloud Sync")
        }
        Row(
            modifier = Modifier.fillMaxWidth(),
            horizontalArrangement = Arrangement.SpaceBetween
        ) {
            Column(modifier = Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(3.dp)) {
                Text("Automatic Sync", style = MaterialTheme.typography.titleMedium)
                Text(
                    "Sync saved bot data automatically while the bot is running. MAL News uses its shared feed lease separately.",
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                    style = MaterialTheme.typography.bodySmall
                )
            }
            Switch(
                checked = manager.malNewsAutoSyncEnabled,
                onCheckedChange = manager::updateMalNewsAutoSyncEnabled
            )
        }
        Card(colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surfaceContainer)) {
            Column(
                modifier = Modifier.fillMaxWidth().padding(14.dp),
                verticalArrangement = Arrangement.spacedBy(8.dp)
            ) {
                Text(
                    if (manager.hasMalNewsSyncConfig) "Cloud Sync configured" else "Cloud Sync not configured",
                    style = MaterialTheme.typography.titleMedium
                )
                Text(manager.malNewsSyncStatus, color = MaterialTheme.colorScheme.onSurfaceVariant)
                Button(
                    onClick = manager::syncMalNewsNow,
                    enabled = manager.hasMalNewsSyncConfig && !manager.malNewsSyncBusy,
                    modifier = Modifier.fillMaxWidth()
                ) {
                    Text(if (manager.malNewsSyncBusy) "Syncing…" else "Sync Now")
                }
                TextButton(
                    onClick = manager::clearMalNewsSyncConfig,
                    enabled = manager.hasMalNewsSyncConfig,
                    modifier = Modifier.fillMaxWidth()
                ) {
                    Text("Remove credentials")
                }
            }
        }
        Spacer(Modifier.height(12.dp))
    }
}
