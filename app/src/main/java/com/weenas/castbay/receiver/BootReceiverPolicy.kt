package com.weenas.castbay.receiver

/** Explicit broadcast allowlist and Direct Boot deferral rules for [BootReceiver]. */
internal object BootReceiverPolicy {
    const val ACTION_LOCKED_BOOT_COMPLETED = "android.intent.action.LOCKED_BOOT_COMPLETED"
    const val ACTION_QUICKBOOT_POWERON = "android.intent.action.QUICKBOOT_POWERON"
    const val ACTION_HTC_QUICKBOOT_POWERON = "com.htc.intent.action.QUICKBOOT_POWERON"
    const val ACTION_TIME_CHANGED = "android.intent.action.TIME_SET"
    const val ACTION_TIMEZONE_CHANGED = "android.intent.action.TIMEZONE_CHANGED"

    private val acceptedActions = setOf(
        "android.intent.action.BOOT_COMPLETED",
        ACTION_LOCKED_BOOT_COMPLETED,
        ACTION_QUICKBOOT_POWERON,
        ACTION_HTC_QUICKBOOT_POWERON,
        ACTION_TIME_CHANGED,
        ACTION_TIMEZONE_CHANGED
    )

    fun accepts(action: String): Boolean = action in acceptedActions

    fun mustDeferUntilUnlocked(action: String, userUnlocked: Boolean): Boolean =
        accepts(action) && !userUnlocked
}
