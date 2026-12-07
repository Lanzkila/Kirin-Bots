package com.lanzkila.kirinbots.ui

import android.graphics.Bitmap
import android.graphics.BitmapFactory
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Notifications
import androidx.compose.material.icons.filled.OpenInNew
import androidx.compose.material.icons.filled.Refresh
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.FilterChip
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.produceState
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalUriHandler
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import com.lanzkila.kirinbots.runtime.UnifiedNotificationDataStore
import com.lanzkila.kirinbots.runtime.UnifiedNotificationEntry
import com.lanzkila.kirinbots.runtime.UnifiedNotificationPolicy
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import okhttp3.OkHttpClient
import okhttp3.Request
import java.io.ByteArrayOutputStream
import java.text.DateFormat
import java.util.Date
import java.util.Locale
import java.util.concurrent.TimeUnit

private data class NotificationPlatformFilter(val id: String, val label: String)

private val notificationFilters = listOf(
    NotificationPlatformFilter("all", "All"),
    NotificationPlatformFilter("youtube", "YouTube"),
    NotificationPlatformFilter("twitch", "Twitch"),
    NotificationPlatformFilter("github", "GitHub"),
    NotificationPlatformFilter("telegram", "Telegram")
)

@Composable
fun NotificationFeedPage(modifier: Modifier = Modifier) {
    val context = LocalContext.current
    val uriHandler = LocalUriHandler.current
    val store = remember(context) { UnifiedNotificationDataStore(context.applicationContext) }
    val scope = rememberCoroutineScope()
    var notifications by remember { mutableStateOf(emptyList<UnifiedNotificationEntry>()) }
    var selectedFilter by remember { mutableStateOf("all") }
    var isRefreshing by remember { mutableStateOf(false) }
    var lastUpdatedAt by remember { mutableStateOf<Long?>(null) }
    var loadError by remember { mutableStateOf<String?>(null) }

    fun refresh() {
        if (isRefreshing) return
        scope.launch {
            isRefreshing = true
            try {
                notifications = withContext(Dispatchers.IO) { store.list() }
                lastUpdatedAt = System.currentTimeMillis()
                loadError = null
            } catch (error: Exception) {
                loadError = error.message ?: "Notification history could not be loaded."
            } finally {
                isRefreshing = false
            }
        }
    }

    LaunchedEffect(store) {
        while (isActive) {
            try {
                notifications = withContext(Dispatchers.IO) { store.list() }
                lastUpdatedAt = System.currentTimeMillis()
                loadError = null
            } catch (error: Exception) {
                loadError = error.message ?: "Notification history could not be loaded."
            }
            delay(15_000L)
        }
    }

    val visible = remember(notifications, selectedFilter) {
        if (selectedFilter == "all") notifications
        else notifications.filter { it.platform == selectedFilter }
    }
    val dateFormatter = remember {
        DateFormat.getDateTimeInstance(DateFormat.MEDIUM, DateFormat.SHORT, Locale.getDefault())
    }

    LazyColumn(
        modifier = modifier,
        contentPadding = PaddingValues(horizontal = 18.dp, vertical = 14.dp),
        verticalArrangement = Arrangement.spacedBy(12.dp)
    ) {
        item(key = "header") {
            Row(
                modifier = Modifier.fillMaxWidth(),
                verticalAlignment = Alignment.CenterVertically
            ) {
                Column(modifier = Modifier.weight(1f)) {
                    Text("SOCIAL INBOX", style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.primary, fontWeight = FontWeight.Bold)
                    Text("Notifications", style = MaterialTheme.typography.headlineSmall, fontWeight = FontWeight.Bold)
                    Text("YouTube, Twitch, GitHub dan Telegram dalam satu senarai.", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                }
                IconButton(onClick = ::refresh, enabled = !isRefreshing) {
                    if (isRefreshing) CircularProgressIndicator(modifier = Modifier.size(21.dp), strokeWidth = 2.dp)
                    else Icon(Icons.Default.Refresh, contentDescription = "Refresh notifications")
                }
            }
        }

        item(key = "summary") {
            Card(
                modifier = Modifier.fillMaxWidth(),
                shape = RoundedCornerShape(18.dp),
                colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surfaceVariant)
            ) {
                Column(modifier = Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
                    Row(verticalAlignment = Alignment.Bottom) {
                        Text(notifications.size.toString(), style = MaterialTheme.typography.headlineMedium, fontWeight = FontWeight.Bold)
                        Spacer(Modifier.width(8.dp))
                        Text("recent events", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant, modifier = Modifier.padding(bottom = 4.dp))
                    }
                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        PlatformCount("YT", "YouTube", notifications.count { it.platform == "youtube" }, Modifier.weight(1f))
                        PlatformCount("TW", "Twitch", notifications.count { it.platform == "twitch" }, Modifier.weight(1f))
                    }
                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        PlatformCount("GH", "GitHub", notifications.count { it.platform == "github" }, Modifier.weight(1f))
                        PlatformCount("TG", "Telegram", notifications.count { it.platform == "telegram" }, Modifier.weight(1f))
                    }
                }
            }
        }

        item(key = "filters") {
            LazyRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                items(notificationFilters, key = { it.id }) { filter ->
                    FilterChip(selected = selectedFilter == filter.id, onClick = { selectedFilter = filter.id }, label = { Text(filter.label) })
                }
            }
        }

        if (loadError != null) {
            item(key = "load-error") {
                Text(loadError.orEmpty(), color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodySmall)
            }
        }

        if (visible.isEmpty()) {
            item(key = "empty") {
                Card(
                    modifier = Modifier.fillMaxWidth(),
                    shape = RoundedCornerShape(18.dp),
                    colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surfaceVariant)
                ) {
                    Column(
                        modifier = Modifier.fillMaxWidth().padding(vertical = 34.dp, horizontal = 22.dp),
                        horizontalAlignment = Alignment.CenterHorizontally,
                        verticalArrangement = Arrangement.spacedBy(9.dp)
                    ) {
                        Surface(modifier = Modifier.size(48.dp), shape = CircleShape, color = MaterialTheme.colorScheme.secondaryContainer) {
                            Box(contentAlignment = Alignment.Center) {
                                Icon(Icons.Default.Notifications, contentDescription = null, tint = MaterialTheme.colorScheme.onSecondaryContainer)
                            }
                        }
                        Text(
                            if (selectedFilter == "all") "Belum ada notifikasi"
                            else "Belum ada notifikasi " + notificationFilters.first { it.id == selectedFilter }.label,
                            fontWeight = FontWeight.SemiBold
                        )
                        Text("Kad akan muncul selepas bot menerima dan menghantar kemas kini sebenar.", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                    }
                }
            }
        } else {
            items(visible, key = { it.id }) { entry ->
                UnifiedNotificationCard(
                    entry = entry,
                    formattedTime = dateFormatter.format(Date(entry.publishedAt)),
                    onOpen = { url -> runCatching { uriHandler.openUri(url) } }
                )
            }
        }

        item(key = "footer") {
            Text(
                lastUpdatedAt?.let { "Dikemas kini " + DateFormat.getTimeInstance(DateFormat.SHORT).format(Date(it)) } ?: "Memuatkan notifikasi…",
                modifier = Modifier.fillMaxWidth().padding(vertical = 4.dp),
                style = MaterialTheme.typography.labelSmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant
            )
        }
    }
}

@Composable
private fun PlatformCount(abbreviation: String, label: String, count: Int, modifier: Modifier = Modifier) {
    Surface(modifier = modifier, color = MaterialTheme.colorScheme.surface, shape = RoundedCornerShape(10.dp)) {
        Column(modifier = Modifier.padding(horizontal = 11.dp, vertical = 9.dp), verticalArrangement = Arrangement.spacedBy(3.dp)) {
            Text(abbreviation + " · " + label, style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant, maxLines = 1, overflow = TextOverflow.Ellipsis)
            Text(count.toString(), style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.Bold)
        }
    }
}

@Composable
private fun UnifiedNotificationCard(entry: UnifiedNotificationEntry, formattedTime: String, onOpen: (String) -> Unit) {
    val accent = platformColor(entry.platform)
    Card(modifier = Modifier.fillMaxWidth(), shape = RoundedCornerShape(17.dp), colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surfaceVariant)) {
        Column(modifier = Modifier.padding(13.dp), verticalArrangement = Arrangement.spacedBy(9.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                Surface(color = accent.copy(alpha = 0.14f), shape = RoundedCornerShape(7.dp)) {
                    Text(entry.platform.replaceFirstChar { it.uppercase() }, modifier = Modifier.padding(horizontal = 8.dp, vertical = 5.dp), color = accent, style = MaterialTheme.typography.labelSmall, fontWeight = FontWeight.Bold)
                }
                Surface(
                    color = if (entry.status == "queued") MaterialTheme.colorScheme.tertiaryContainer else MaterialTheme.colorScheme.secondaryContainer,
                    shape = RoundedCornerShape(7.dp)
                ) {
                    Text(
                        if (entry.status == "queued") "Quiet Hours queue" else "Delivered",
                        modifier = Modifier.padding(horizontal = 8.dp, vertical = 5.dp),
                        style = MaterialTheme.typography.labelSmall,
                        color = if (entry.status == "queued") MaterialTheme.colorScheme.onTertiaryContainer else MaterialTheme.colorScheme.onSecondaryContainer
                    )
                }
            }
            Row(horizontalArrangement = Arrangement.spacedBy(12.dp), verticalAlignment = Alignment.Top) {
                entry.imageUrl?.let { imageUrl ->
                    NotificationThumbnail(url = imageUrl, modifier = Modifier.size(width = 104.dp, height = 88.dp).clip(RoundedCornerShape(10.dp)))
                }
                Column(modifier = Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                    Text(entry.title, style = MaterialTheme.typography.titleSmall, fontWeight = FontWeight.SemiBold, maxLines = 3, overflow = TextOverflow.Ellipsis)
                    if (entry.source.isNotBlank()) Text(entry.source, style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant, maxLines = 1, overflow = TextOverflow.Ellipsis)
                    if (entry.body.isNotBlank()) Text(entry.body, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant, maxLines = 4, overflow = TextOverflow.Ellipsis)
                }
            }
            Row(modifier = Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                Text(formattedTime, style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant, modifier = Modifier.weight(1f))
                entry.url?.let { url ->
                    TextButton(onClick = { onOpen(url) }, contentPadding = PaddingValues(horizontal = 0.dp, vertical = 0.dp)) {
                        Text("Open source")
                        Spacer(Modifier.width(5.dp))
                        Icon(Icons.Default.OpenInNew, contentDescription = null, modifier = Modifier.size(15.dp))
                    }
                }
            }
        }
    }
}

@Composable
private fun NotificationThumbnail(url: String, modifier: Modifier = Modifier) {
    val bitmap by produceState<Bitmap?>(initialValue = null, key1 = url) {
        value = withContext(Dispatchers.IO) { NotificationImageLoader.load(url) }
    }
    if (bitmap != null) {
        Image(bitmap = bitmap!!.asImageBitmap(), contentDescription = "Notification thumbnail", modifier = modifier, contentScale = ContentScale.Crop)
    } else {
        Box(modifier = modifier.background(MaterialTheme.colorScheme.surface), contentAlignment = Alignment.Center) {
            Icon(Icons.Default.Notifications, contentDescription = null, tint = MaterialTheme.colorScheme.onSurfaceVariant)
        }
    }
}

private object NotificationImageLoader {
    private const val MAX_IMAGE_BYTES = 2 * 1024 * 1024
    private val client = OkHttpClient.Builder().callTimeout(8, TimeUnit.SECONDS).connectTimeout(4, TimeUnit.SECONDS).readTimeout(5, TimeUnit.SECONDS).build()

    fun load(url: String): Bitmap? {
        val safeUrl = UnifiedNotificationPolicy.safeImageUrl(url) ?: return null
        val request = Request.Builder().url(safeUrl).header("Accept", "image/avif,image/webp,image/png,image/jpeg").header("User-Agent", "KirinBots-Android/NotificationFeed").get().build()
        return runCatching {
            client.newCall(request).execute().use { response ->
                if (!response.isSuccessful) return null
                val body = response.body ?: return null
                if (!body.contentType()?.type.equals("image", ignoreCase = true) || body.contentLength() > MAX_IMAGE_BYTES) return null
                val output = ByteArrayOutputStream()
                body.byteStream().use { input ->
                    val buffer = ByteArray(8 * 1024)
                    var total = 0
                    while (true) {
                        val count = input.read(buffer)
                        if (count < 0) break
                        total += count
                        if (total > MAX_IMAGE_BYTES) return null
                        output.write(buffer, 0, count)
                    }
                }
                val bytes = output.toByteArray()
                val bounds = BitmapFactory.Options().apply { inJustDecodeBounds = true }
                BitmapFactory.decodeByteArray(bytes, 0, bytes.size, bounds)
                if (bounds.outWidth <= 0 || bounds.outHeight <= 0) return null
                var sample = 1
                while (bounds.outWidth / sample > 640 || bounds.outHeight / sample > 480) sample *= 2
                val options = BitmapFactory.Options().apply { inSampleSize = sample; inPreferredConfig = Bitmap.Config.RGB_565 }
                BitmapFactory.decodeByteArray(bytes, 0, bytes.size, options)
            }
        }.getOrNull()
    }
}

private fun platformColor(platform: String): Color = when (platform) {
    "youtube" -> Color(0xFFFF6B72)
    "twitch" -> Color(0xFFA78BFA)
    "github" -> Color(0xFFB7C3D7)
    "telegram" -> Color(0xFF59B9EF)
    else -> Color.Gray
}
