package com.lanzkila.kirinbots.runtime

import android.app.DownloadManager
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.util.Log
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.launch

/**
 * Continues a Kirin Bots APK update after Android DownloadManager completes.
 * Media downloads and unrelated DownloadManager jobs are ignored.
 */
class AppUpdateDownloadReceiver : BroadcastReceiver() {

    override fun onReceive(context: Context, intent: Intent) {
        if (intent.action != DownloadManager.ACTION_DOWNLOAD_COMPLETE) return

        val downloadId = intent.getLongExtra(DownloadManager.EXTRA_DOWNLOAD_ID, -1L)
        if (downloadId < 0L || !AppUpdateManager.isPendingBackgroundAppUpdate(context, downloadId)) {
            return
        }

        val pendingResult = goAsync()
        CoroutineScope(SupervisorJob() + Dispatchers.IO).launch {
            try {
                AppUpdateManager.handleCompletedBackgroundAppUpdate(context, downloadId)
                    .onFailure { error ->
                        Log.w(TAG, "Could not verify the downloaded Kirin Bots APK", error)
                    }
            } finally {
                pendingResult.finish()
            }
        }
    }

    private companion object {
        const val TAG = "KirinBotsAppUpdate"
    }
}
