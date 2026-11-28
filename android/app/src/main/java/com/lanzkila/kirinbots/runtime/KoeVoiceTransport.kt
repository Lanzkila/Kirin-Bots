package com.lanzkila.kirinbots.runtime

import android.content.Context
import android.os.Build
import java.io.File

import dev.kord.common.entity.Snowflake
import dev.kord.core.Kord
import dev.kord.core.event.guild.VoiceServerUpdateEvent
import dev.kord.core.event.user.VoiceStateUpdateEvent
import dev.kord.gateway.UpdateVoiceStatus
import kotlinx.coroutines.CoroutineStart
import kotlinx.coroutines.async
import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.flow.filterIsInstance
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.suspendCancellableCoroutine
import kotlinx.coroutines.withTimeout
import moe.kyokobot.koe.KoeClient
import moe.kyokobot.koe.KoeEventListener
import moe.kyokobot.koe.MediaConnection
import moe.kyokobot.koe.VoiceServerInfo
import moe.kyokobot.koe.experimental.KoeExperimental
import moe.kyokobot.koe.experimental.KoeOptionsExperimental
import moe.kyokobot.koe.media.AudioFrameProvider
import moe.kyokobot.libdave.netty.NativeNettyDaveFactory
import java.util.concurrent.CompletionStage
import kotlin.coroutines.resume
import kotlin.coroutines.resumeWithException

/**
 * Discord voice transport for Android.
 *
 * Kord remains responsible for the bot's main Gateway and slash commands.
 * Koe owns the media voice Gateway, DAVE encryption and UDP/RTP transport.
 */
internal class KoeVoiceTransport(context: Context) {
    private val app = context.applicationContext
    private val lock = Any()
    @Volatile private var client: KoeClient? = null
    @Volatile private var clientUserId: ULong? = null

    private val koe by lazy(LazyThreadSafetyMode.SYNCHRONIZED) {
        val builder = KoeOptionsExperimental.builder()
        builder.setDeafened(true)
        builder.setEnableDAVELogSink(false)
        builder.setDaveFactoryProvider { _ ->
            // Lava's NativeLibraryLoader normally searches /natives/<platform>/...
            // Android packages this library as an APK native library instead, so use
            // the extracted ABI-matched file from ApplicationInfo.nativeLibraryDir.
            val daveLibrary = File(
                app.applicationInfo.nativeLibraryDir,
                System.mapLibraryName("dave-jvm")
            )
            check(daveLibrary.isFile) {
                "Bundled Android DAVE library is missing for " +
                    "${Build.SUPPORTED_ABIS.firstOrNull() ?: "unknown ABI"}: " +
                    daveLibrary.absolutePath
            }
            System.setProperty("lava.native.dave-jvm.path", daveLibrary.absolutePath)
            NativeNettyDaveFactory.ensureAvailable()
            NativeNettyDaveFactory()
        }
        KoeExperimental.koe(builder.create())
    }

    private fun clientFor(kord: Kord): KoeClient = synchronized(lock) {
        val userId = kord.selfId.value
        val existing = client
        if (existing != null && clientUserId == userId) return@synchronized existing

        existing?.close()
        val created = koe.newClient(userId.toLong())
        client = created
        clientUserId = userId
        created
    }

    suspend fun connect(
        kord: Kord,
        guildId: Snowflake,
        channelId: Snowflake,
        audioSender: AudioFrameProvider,
        listener: KoeEventListener
    ): MediaConnection = coroutineScope {
        val shardCount = kord.resources.shards.totalShards.coerceAtLeast(1).toULong()
        val shardId = ((guildId.value shr 22) % shardCount).toInt()
        val gateway = kord.gateway.gateways[shardId]
            ?: throw IllegalStateException("Discord Gateway shard $shardId is not connected.")

        val stateEvent = async(start = CoroutineStart.UNDISPATCHED) {
            withTimeout(VOICE_EVENT_TIMEOUT_MS) {
                kord.events
                    .filterIsInstance<VoiceStateUpdateEvent>()
                    .first {
                        it.state.guildId == guildId &&
                            it.state.userId == kord.selfId &&
                            it.state.channelId == channelId &&
                            !it.state.sessionId.isNullOrBlank()
                    }
            }
        }
        val serverEvent = async(start = CoroutineStart.UNDISPATCHED) {
            withTimeout(VOICE_EVENT_TIMEOUT_MS) {
                kord.events
                    .filterIsInstance<VoiceServerUpdateEvent>()
                    .first {
                        it.guildId == guildId && !it.endpoint.isNullOrBlank() && it.token.isNotBlank()
                    }
            }
        }

        val koeClient = clientFor(kord)
        var mediaConnection: MediaConnection? = null
        try {
            gateway.send(
                UpdateVoiceStatus(
                    guildId = guildId,
                    channelId = channelId,
                    selfMute = false,
                    selfDeaf = true
                )
            )

            val (voiceState, voiceServer) = withTimeout(VOICE_EVENT_TIMEOUT_MS) {
                stateEvent.await() to serverEvent.await()
            }
            val endpoint = voiceServer.endpoint
                ?: throw IllegalStateException("Discord did not provide a voice server endpoint.")

            val serverInfo = VoiceServerInfo.builder()
                .setSessionId(voiceState.state.sessionId)
                .setEndpoint(endpoint)
                .setToken(voiceServer.token)
                .setChannelId(channelId.value.toLong())
                .build()

            mediaConnection = koeClient.createConnection(guildId.value.toLong())
            mediaConnection.setAudioSender(audioSender)
            mediaConnection.registerListener(listener)

            withTimeout(VOICE_CONNECT_TIMEOUT_MS) {
                mediaConnection.connect(serverInfo).awaitCompletion()
            }
            mediaConnection
        } catch (error: Exception) {
            mediaConnection?.close()
            koeClient.destroyConnection(guildId.value.toLong())
            throw error
        } finally {
            stateEvent.cancel()
            serverEvent.cancel()
        }
    }

    fun destroyConnection(guildId: Snowflake) {
        runCatching { client?.destroyConnection(guildId.value.toLong()) }
    }

    suspend fun leave(kord: Kord?, guildId: Snowflake) {
        val shardCount = (kord?.resources?.shards?.totalShards?.coerceAtLeast(1) ?: 1).toULong()
        val shardId = ((guildId.value shr 22) % shardCount).toInt()
        val gateway = kord?.gateway?.gateways?.get(shardId)
        if (gateway != null) {
            runCatching {
                gateway.send(
                    UpdateVoiceStatus(
                        guildId = guildId,
                        channelId = null,
                        selfMute = false,
                        selfDeaf = false
                    )
                )
            }
        }
        destroyConnection(guildId)
    }

    fun close() {
        synchronized(lock) {
            runCatching { client?.close() }
            client = null
            clientUserId = null
        }
    }

    private suspend fun CompletionStage<*>.awaitCompletion() {
        suspendCancellableCoroutine<Unit> { continuation ->
            val future = toCompletableFuture()
            continuation.invokeOnCancellation { future.cancel(true) }
            future.whenComplete { _, error ->
                if (!continuation.isActive) return@whenComplete
                if (error == null) {
                    continuation.resume(Unit)
                } else {
                    val cause = error.cause ?: error
                    continuation.resumeWithException(cause)
                }
            }
        }
    }

    private companion object {
        const val VOICE_EVENT_TIMEOUT_MS = 20_000L
        const val VOICE_CONNECT_TIMEOUT_MS = 30_000L
    }
}
