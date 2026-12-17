package com.lanzkila.kirinbots.media

import android.content.Context
import com.yausername.ffmpeg.FFmpeg
import com.yausername.youtubedl_android.YoutubeDL
import com.yausername.youtubedl_android.YoutubeDLRequest
import com.yausername.youtubedl_android.YoutubeDLResponse
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.currentCoroutineContext
import kotlinx.coroutines.ensureActive
import kotlinx.coroutines.withContext
import java.util.UUID
import java.util.concurrent.locks.ReentrantReadWriteLock

/**
 * Owns the same native yt-dlp/FFmpeg runtime used by KirinDL.
 *
 * Normal extractor operations share the read lock. Updating the runtime takes the write lock,
 * so the binary cannot be replaced while an existing yt-dlp process is using it.
 */
object YtDlpRuntime {
    private val operationLock = ReentrantReadWriteLock(true)
    private val initializationLock = Any()

    @Volatile
    private var initialized = false

    fun initialize(context: Context) {
        if (initialized) return
        synchronized(initializationLock) {
            if (initialized) return
            val appContext = context.applicationContext
            YoutubeDL.init(appContext)
            FFmpeg.init(appContext)
            initialized = true
        }
    }

    fun isInitialized(): Boolean = initialized

    fun isIdle(): Boolean =
        !operationLock.isWriteLocked &&
            operationLock.readLockCount == 0 &&
            !operationLock.hasQueuedThreads()

    suspend fun execute(
        context: Context,
        request: YoutubeDLRequest,
    ): YoutubeDLResponse = withContext(Dispatchers.IO) {
        initialize(context)
        val processId = "kirinbots-" + UUID.randomUUID()
        val readLock = operationLock.readLock()
        readLock.lockInterruptibly()
        var cancellationHandle: kotlinx.coroutines.DisposableHandle? = null
        try {
            val job = currentCoroutineContext()[Job]
            cancellationHandle = job?.invokeOnCompletion { cause ->
                if (cause is CancellationException) {
                    YoutubeDL.destroyProcessById(processId)
                }
            }
            val response = YoutubeDL.getInstance().execute(request, processId)
            currentCoroutineContext().ensureActive()
            response
        } finally {
            cancellationHandle?.dispose()
            readLock.unlock()
        }
    }

    suspend fun update(
        context: Context,
        channel: YoutubeDL.UpdateChannel,
    ): YoutubeDL.UpdateStatus? = withContext(Dispatchers.IO) {
        initialize(context)
        val writeLock = operationLock.writeLock()
        writeLock.lockInterruptibly()
        try {
            YoutubeDL.getInstance().updateYoutubeDL(
                appContext = context.applicationContext,
                updateChannel = channel
            )
        } finally {
            writeLock.unlock()
        }
    }

    suspend fun installedVersion(context: Context): String = withContext(Dispatchers.IO) {
        initialize(context)
        val readLock = operationLock.readLock()
        readLock.lockInterruptibly()
        try {
            YoutubeDL.getInstance().version(context.applicationContext)
                ?.takeIf { it.isNotBlank() }
                ?: "Unavailable"
        } finally {
            readLock.unlock()
        }
    }
}
