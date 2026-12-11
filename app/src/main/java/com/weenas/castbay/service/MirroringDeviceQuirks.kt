package com.weenas.castbay.service

/** Workaround for rotation-related mirroring output issues on Panasonic 4KTV-JUP running Android 11. */
object MirroringDeviceQuirks {
    fun needsPanasonicRotationTextureView(manufacturer: String, model: String, sdk: Int): Boolean =
        manufacturer.equals("Panasonic", ignoreCase = true) &&
            model.equals("4KTV-JUP", ignoreCase = true) && sdk == 30
}
