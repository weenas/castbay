package com.weenas.castbay.service

import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class MirroringDeviceQuirksTest {
    @Test fun onlyPanasonic4kTvJupOnAndroid11UsesTextureView() {
        assertTrue(MirroringDeviceQuirks.needsPanasonicRotationTextureView("Panasonic", "4KTV-JUP", 30))
        assertTrue(MirroringDeviceQuirks.needsPanasonicRotationTextureView("panasonic", "4ktv-jup", 30))
        assertFalse(MirroringDeviceQuirks.needsPanasonicRotationTextureView("Panasonic", "other", 30))
        assertFalse(MirroringDeviceQuirks.needsPanasonicRotationTextureView("Other", "4KTV-JUP", 30))
        assertFalse(MirroringDeviceQuirks.needsPanasonicRotationTextureView("Panasonic", "4KTV-JUP", 31))
    }
}
