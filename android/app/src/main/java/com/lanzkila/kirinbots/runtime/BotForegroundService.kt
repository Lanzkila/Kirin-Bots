package com.lanzkila.kirinbots.runtime

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.Context
import android.content.Intent
import android.content.pm.ServiceInfo
import android.os.Build
import android.os.IBinder
import com.lanzkila.kirinbots.MainActivity
import com.lanzkila.kirinbots.R
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CoroutineExceptionHandler
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.cancelAndJoin
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch

/**
 * Owns the app's single bot instance. The Discord token is read inside the service
 * and is never passed through an Intent or exposed in the notification.
 */
class BotForegroundService : Service() {
    private val serviceScope = CoroutineScope(
        SupervisorJob() + Dispatchers.IO + CoroutineExceptionHandler { _, error ->
            if (stopRequested) {
                RuntimeEventMonitor.warning(
                    "Foreground service",
                    "A background failure was suppressed because the bot is already stopping.",
                    error
                )
            } else {
                val message = "An unexpected background runtime task failed."
                RuntimeEventMonitor.fatal("Foreground service", message, error)
                BotRuntimeState.update(
                    BotRuntimeSnapshot(state = BotConnectionState.ERROR, message = message)
                )
            }
        }
    )
    private var runtimeJob: Job? = null
    private var runtime: DiscordBotRuntime? = null
    private var notificationTickerJob: Job? = null

    @Volatile
    private var stopRequested = false

    @Volatile
    private var foregroundActive = false

    @Volatile
    private var preserveErrorStateOnStop = false

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        when (intent?.action) {
            ACTION_START -> startBot(startId)
            ACTION_STOP -> {
                // stop() is an explicit service command. Android may create a
                // new Service instance just to deliver it even when the bot is
                // already OFF; do not turn that into a new notification.
                stopRequested = true
                preserveErrorStateOnStop = false
                if (foregroundActive || runtimeJob?.isActive == true || runtime != null) {
                    stopBot(startId)
                } else {
                    notificationManager().cancel(NOTIFICATION_ID)
                    BotRuntimeState.update(BotRuntimeSnapshot(state = BotConnectionState.STOPPED))
                    stopSelf(startId)
                }
            }
            else -> {
                stopRequested = true
                notificationManager().cancel(NOTIFICATION_ID)
                stopSelf(startId)
            }
        }
        return START_NOT_STICKY
    }

    private fun startBot(startId: Int) {
        if (runtimeJob?.isActive == true || foregroundActive) return
        stopRequested = false
        preserveErrorStateOnStop = false
        stopNotificationTicker()
        RuntimeEventMonitor.info("Runtime", "Local Discord bot startup requested.")

        val token = BotTokenStore(this).readToken()
        if (token.isNullOrBlank()) {
            RuntimeEventMonitor.warning("Credentials", "Bot start was blocked because the Discord token is not configured.")
            BotRuntimeState.update(
                BotRuntimeSnapshot(
                    state = BotConnectionState.ERROR,
                    message = "Simpan Discord bot token dahulu."
                )
            )
            notificationManager().cancel(NOTIFICATION_ID)
            stopSelf(startId)
            return
        }

        createNotificationChannel()
        val startingSnapshot = BotRuntimeSnapshot(
            state = BotConnectionState.STARTING,
            message = "Connecting to Discord…"
        )
        BotRuntimeState.update(startingSnapshot)
        startAsForeground(buildNotification(startingSnapshot))
        foregroundActive = true

        runtime = DiscordBotRuntime(this, token) { snapshot ->
            // Discord can emit a final close/error event while logout is in
            // progress. Once OFF was requested, ignore all late callbacks.
            if (stopRequested || !foregroundActive) return@DiscordBotRuntime
            BotRuntimeState.update(snapshot)
            if (snapshot.state == BotConnectionState.ERROR) {
                // Fatal Gateway closes/retry exhaustion must not leave an idle
                // foreground service updating a failure notification forever.
                preserveErrorStateOnStop = true
                stopRequested = true
                stopNotificationTicker()
                RuntimeEventMonitor.info(
                    "Runtime",
                    "Discord Gateway entered a fatal state; stopping the foreground runtime."
                )
                runtimeJob?.cancel()
                return@DiscordBotRuntime
            }
            if (snapshot.state == BotConnectionState.CONNECTED) {
                startNotificationTicker()
            } else {
                stopNotificationTicker()
            }
            notificationManager().notify(NOTIFICATION_ID, buildNotification(snapshot))
        }

        runtimeJob = serviceScope.launch {
            try {
                runtime?.run()
            } catch (cancelled: CancellationException) {
                throw cancelled
            } catch (error: Exception) {
                if (!stopRequested) {
                    val rawMessage = error.message.orEmpty().lowercase()
                    val message = when {
                        "401" in rawMessage || "unauthorized" in rawMessage || "invalid token" in rawMessage ->
                            "Discord authentication failed. Check the saved bot token."
                        else -> "Discord runtime stopped unexpectedly. Check the Console diagnostics."
                    }
                    RuntimeEventMonitor.fatal("Discord runtime", message, error)
                    val errorSnapshot = BotRuntimeSnapshot(
                        state = BotConnectionState.ERROR,
                        message = message
                    )
                    BotRuntimeState.update(errorSnapshot)
                    if (foregroundActive) {
                        notificationManager().notify(NOTIFICATION_ID, buildNotification(errorSnapshot))
                    }
                } else {
                    RuntimeEventMonitor.info("Runtime", "Bot stop requested; late runtime failure was ignored.")
                }
            } finally {
                stopNotificationTicker()
                runtime = null
                runtimeJob = null
                if (!preserveErrorStateOnStop &&
                    (stopRequested || BotRuntimeState.snapshot.value.state != BotConnectionState.ERROR)
                ) {
                    BotRuntimeState.update(BotRuntimeSnapshot(state = BotConnectionState.STOPPED))
                }
                if (foregroundActive) {
                    stopForeground(STOP_FOREGROUND_REMOVE)
                    foregroundActive = false
                }
                notificationManager().cancel(NOTIFICATION_ID)
                stopSelf()
            }
        }
    }

    private fun stopBot(startId: Int) {
        // Set the guard synchronously before starting suspend shutdown so no
        // late Gateway callback can recreate a failure notification.
        stopRequested = true
        preserveErrorStateOnStop = false
        stopNotificationTicker()
        serviceScope.launch {
            if (foregroundActive) {
                val stoppingSnapshot = BotRuntimeSnapshot(
                    state = BotConnectionState.STOPPING,
                    serverName = BotRuntimeState.snapshot.value.serverName,
                    runtimeStartedAtMillis = BotRuntimeState.snapshot.value.runtimeStartedAtMillis,
                    message = "Disconnecting from Discord…"
                )
                BotRuntimeState.update(stoppingSnapshot)
                notificationManager().notify(NOTIFICATION_ID, buildNotification(stoppingSnapshot))
            }
            runCatching { runtime?.stop() }
                .onFailure { RuntimeEventMonitor.warning("Runtime", "Discord logout did not finish cleanly.", it) }
            runtimeJob?.cancelAndJoin()
            runtime = null
            BotRuntimeState.update(BotRuntimeSnapshot(state = BotConnectionState.STOPPED))
            RuntimeEventMonitor.info("Runtime", "Local Discord bot stopped.")
            if (foregroundActive) {
                stopForeground(STOP_FOREGROUND_REMOVE)
                foregroundActive = false
            }
            notificationManager().cancel(NOTIFICATION_ID)
            stopSelf(startId)
        }
    }

    private fun startAsForeground(notification: Notification) {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.UPSIDE_DOWN_CAKE) {
            startForeground(
                NOTIFICATION_ID,
                notification,
                ServiceInfo.FOREGROUND_SERVICE_TYPE_SPECIAL_USE
            )
        } else {
            startForeground(NOTIFICATION_ID, notification)
        }
    }

    private fun createNotificationChannel() {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            val channel = NotificationChannel(
                CHANNEL_ID,
                "Kirin Bots runtime",
                NotificationManager.IMPORTANCE_LOW
            ).apply {
                description = getString(R.string.bot_service_description)
                setShowBadge(false)
            }
            notificationManager().createNotificationChannel(channel)
        }
    }

    private fun buildNotification(snapshot: BotRuntimeSnapshot): Notification {
        val connected = snapshot.state == BotConnectionState.CONNECTED
        val serverName = snapshot.serverName
            ?: if (snapshot.serverCount > 0) "Discord server" else "No server connected"
        val startedAt = snapshot.runtimeStartedAtMillis
        val elapsedSeconds = if (connected && startedAt != null) {
            ((System.currentTimeMillis() - startedAt) / 1_000L).coerceAtLeast(0L)
        } else {
            0L
        }
        val runtimeText = formatRuntime(elapsedSeconds)
        val notificationTitle = if (connected) serverName else "Kirin Bots"
        val notificationText = when (snapshot.state) {
            BotConnectionState.CONNECTED -> "RUNTIME: " + runtimeText
            BotConnectionState.STARTING -> "Connecting to Discord…"
            BotConnectionState.STOPPING -> "Disconnecting from Discord…"
            BotConnectionState.ERROR -> "Connection failed. Open Kirin Bots."
            BotConnectionState.STOPPED -> "Bot stopped"
        }
        val expandedText = if (connected) {
            "RUNTIME: " + runtimeText +
                "\nBot: " + (snapshot.botName ?: "Discord bot") +
                "\nConnected servers: " + snapshot.serverCount
        } else {
            "Server: " + serverName + "\n" + (snapshot.message ?: notificationText)
        }

        val openApp = PendingIntent.getActivity(
            this,
            0,
            Intent(this, MainActivity::class.java),
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE
        )
        val builder = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            Notification.Builder(this, CHANNEL_ID)
        } else {
            @Suppress("DEPRECATION")
            Notification.Builder(this)
        }
        return builder
            .setSmallIcon(R.drawable.kirinbots_notification)
            .setContentTitle(notificationTitle)
            .setContentText(notificationText)
            .setSubText("DISCORD BOT")
            .setShowWhen(false)
            .setStyle(
                Notification.BigTextStyle()
                    .setBigContentTitle(notificationTitle)
                    .bigText(expandedText)
                    .setSummaryText(if (connected) "CONNECTED" else "STATUS")
            )
            .setContentIntent(openApp)
            .setCategory(Notification.CATEGORY_SERVICE)
            .setOngoing(snapshot.state == BotConnectionState.CONNECTED ||
                snapshot.state == BotConnectionState.STARTING ||
                snapshot.state == BotConnectionState.STOPPING)
            .setOnlyAlertOnce(true)
            .build()
    }

    /**
     * Refreshes the visible runtime line itself. The system chronometer is intentionally
     * disabled so Android does not place a separate, tiny timer in the notification header.
     */
    private fun startNotificationTicker() {
        if (notificationTickerJob?.isActive == true) return
        notificationTickerJob = serviceScope.launch {
            while (true) {
                delay(1_000L)
                val snapshot = BotRuntimeState.snapshot.value
                if (snapshot.state != BotConnectionState.CONNECTED) break
                notificationManager().notify(NOTIFICATION_ID, buildNotification(snapshot))
            }
        }
    }

    private fun stopNotificationTicker() {
        notificationTickerJob?.cancel()
        notificationTickerJob = null
    }

    private fun formatRuntime(totalSeconds: Long): String {
        val hours = totalSeconds / 3_600L
        val minutes = (totalSeconds % 3_600L) / 60L
        val seconds = totalSeconds % 60L
        return hours.toString().padStart(2, '0') + ":" +
            minutes.toString().padStart(2, '0') + ":" +
            seconds.toString().padStart(2, '0')
    }

    private fun notificationManager(): NotificationManager =
        getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager

    override fun onDestroy() {
        stopRequested = true
        stopNotificationTicker()
        serviceScope.cancel()
        if (foregroundActive) {
            stopForeground(STOP_FOREGROUND_REMOVE)
            foregroundActive = false
        }
        notificationManager().cancel(NOTIFICATION_ID)
        super.onDestroy()
    }

    companion object {
        private const val CHANNEL_ID = "kirinbots_discord_bot"
        private const val NOTIFICATION_ID = 1401
        const val ACTION_START = "com.lanzkila.kirinbots.action.START_BOT"
        const val ACTION_STOP = "com.lanzkila.kirinbots.action.STOP_BOT"

        fun start(context: Context) {
            val intent = Intent(context, BotForegroundService::class.java).setAction(ACTION_START)
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
                context.startForegroundService(intent)
            } else {
                context.startService(intent)
            }
        }

        fun stop(context: Context) {
            context.startService(
                Intent(context, BotForegroundService::class.java).setAction(ACTION_STOP)
            )
        }
    }
}
