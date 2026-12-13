package com.weenas.castbay.receiver

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class ReceiverRevivalPolicyTest {
    @Test
    fun retriesUseTheSpecifiedBoundedBackoff() {
        assertEquals(6, ReceiverRevivalPolicy.retryCount)
        assertEquals(
            listOf(5_000L, 5_000L, 10_000L, 15_000L, 30_000L, 60_000L),
            (0 until ReceiverRevivalPolicy.retryCount).mapNotNull(ReceiverRevivalPolicy::delayBeforeRetry)
        )
        assertNull(ReceiverRevivalPolicy.delayBeforeRetry(ReceiverRevivalPolicy.retryCount))
        assertNull(ReceiverRevivalPolicy.delayBeforeRetry(-1))
    }
}
