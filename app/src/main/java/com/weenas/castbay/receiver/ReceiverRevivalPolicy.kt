package com.weenas.castbay.receiver

/** Bounded delay schedule for recovery after Android rebinds the notification listener. */
internal object ReceiverRevivalPolicy {
    private val delaysMs = longArrayOf(5_000, 5_000, 10_000, 15_000, 30_000, 60_000)

    val retryCount: Int get() = delaysMs.size

    fun delayBeforeRetry(index: Int): Long? = delaysMs.getOrNull(index)
}
