package com.weenas.castbay.receiver

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.os.Build
import android.os.SystemClock
import android.os.UserManager
import android.util.Log
import com.weenas.castbay.util.Diagnostics
import kotlin.concurrent.thread

/** Starts the receiver after boot and on car displays that wake by changing the system clock. */
class BootReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        val action = intent.action ?: return
        if (!BootReceiverPolicy.accepts(action)) return

        val pending = goAsync()
        val startedAt = SystemClock.elapsedRealtime()
        thread(name = "CastBay-boot") {
            try {
                if (BootReceiverPolicy.mustDeferUntilUnlocked(action, isUserUnlocked(context))) {
                    // Receiver settings (including the user's start-on-boot choice and any PIN)
                    // live in credential-encrypted storage. Do not start with insecure defaults;
                    // Android sends BOOT_COMPLETED after unlock, where ReceiverStarter rechecks it.
                    Log.i(TAG, "Deferring $action until user unlock; receiver settings are encrypted")
                    return@thread
                }
                Diagnostics.init(context)
                Diagnostics.record("boot", "Broadcast $action")
                ReceiverStarter.start(context, action)
            } catch (error: Exception) {
                Log.w(TAG, "Could not handle boot broadcast $action", error)
            } finally {
                pending.finish()
                Log.i(TAG, "$action handled in ${SystemClock.elapsedRealtime() - startedAt} ms")
            }
        }
    }

    private fun isUserUnlocked(context: Context): Boolean {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.N) return true
        return context.getSystemService(UserManager::class.java)?.isUserUnlocked == true
    }

    private companion object {
        const val TAG = "CastBayBoot"
    }
}
