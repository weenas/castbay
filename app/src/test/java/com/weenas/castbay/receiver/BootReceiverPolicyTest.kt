package com.weenas.castbay.receiver

import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class BootReceiverPolicyTest {
    @Test
    fun acceptsOnlyBootQuickBootAndClockActions() {
        assertTrue(BootReceiverPolicy.accepts("android.intent.action.BOOT_COMPLETED"))
        assertTrue(BootReceiverPolicy.accepts(BootReceiverPolicy.ACTION_LOCKED_BOOT_COMPLETED))
        assertTrue(BootReceiverPolicy.accepts(BootReceiverPolicy.ACTION_QUICKBOOT_POWERON))
        assertTrue(BootReceiverPolicy.accepts(BootReceiverPolicy.ACTION_HTC_QUICKBOOT_POWERON))
        assertTrue(BootReceiverPolicy.accepts(BootReceiverPolicy.ACTION_TIME_CHANGED))
        assertTrue(BootReceiverPolicy.accepts(BootReceiverPolicy.ACTION_TIMEZONE_CHANGED))
        assertFalse(BootReceiverPolicy.accepts("com.example.UNEXPECTED"))
        assertFalse(BootReceiverPolicy.accepts(""))
    }

    @Test
    fun defersLockedBootUntilCredentialEncryptedSettingsAreAvailable() {
        assertTrue(
            BootReceiverPolicy.mustDeferUntilUnlocked(BootReceiverPolicy.ACTION_LOCKED_BOOT_COMPLETED, false)
        )
        assertTrue(BootReceiverPolicy.mustDeferUntilUnlocked("android.intent.action.BOOT_COMPLETED", false))
        assertFalse(BootReceiverPolicy.mustDeferUntilUnlocked("android.intent.action.BOOT_COMPLETED", true))
        assertFalse(BootReceiverPolicy.mustDeferUntilUnlocked("com.example.UNEXPECTED", false))
    }
}
