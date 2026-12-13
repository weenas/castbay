package com.weenas.castbay.receiver

import android.service.notification.NotificationListenerService
import android.util.Log
import android.os.Handler
import android.os.Looper
import com.weenas.castbay.service.AirPlayService

/**
 * Lets Android revive the receiver when it rebinds this listener after standby.
 * Notification callbacks and content are deliberately unused.
 */
class NotificationRevivalListener : NotificationListenerService() {
    private val handler = Handler(Looper.getMainLooper())
    private var recoveryGeneration = 0
    private var retryIndex = 0
    private var recoveryActive = false
    private var destroyed = false
    private val retry = Runnable { retryReceiver(recoveryGeneration) }

    override fun onListenerConnected() {
        super.onListenerConnected()
        if (destroyed) return
        if (recoveryActive) return
        recoveryGeneration++
        retryIndex = 0
        recoveryActive = true
        handler.removeCallbacks(retry)
        Log.i(TAG, "Notification listener rebound; requesting receiver recovery")
        requestReceiverStart("notification listener rebound")
        scheduleRetry(recoveryGeneration)
    }

    private fun retryReceiver(generation: Int) {
        if (destroyed || generation != recoveryGeneration) return
        if (AirPlayService.isReceiving) {
            Log.i(TAG, "Receiver recovered after notification listener rebind")
            recoveryActive = false
            return
        }
        val delay = ReceiverRevivalPolicy.delayBeforeRetry(retryIndex)
        if (delay == null) {
            Log.w(TAG, "Receiver recovery retry window exhausted")
            recoveryActive = false
            return
        }
        retryIndex++
        requestReceiverStart("notification listener recovery retry $retryIndex")
        scheduleRetry(generation)
    }

    private fun scheduleRetry(generation: Int) {
        if (destroyed || generation != recoveryGeneration) return
        val delay = ReceiverRevivalPolicy.delayBeforeRetry(retryIndex) ?: FINAL_CHECK_DELAY_MS
        handler.postDelayed(retry, delay)
    }

    private fun requestReceiverStart(reason: String) {
        // ReceiverStarter enforces the existing start-on-boot preference and records the result.
        ReceiverStarter.start(applicationContext, reason)
    }

    override fun onDestroy() {
        destroyed = true
        recoveryActive = false
        recoveryGeneration++
        handler.removeCallbacks(retry)
        super.onDestroy()
    }

    private companion object {
        const val TAG = "CastBayRevival"
        const val FINAL_CHECK_DELAY_MS = 5_000L
    }
}
