package com.weenas.castbay.ui

import android.view.KeyEvent
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class PressableTest {
    @Test
    fun selectKeysAreExplicitlyRecognized() {
        listOf(
            KeyEvent.KEYCODE_DPAD_CENTER,
            KeyEvent.KEYCODE_ENTER,
            KeyEvent.KEYCODE_NUMPAD_ENTER,
            KeyEvent.KEYCODE_BUTTON_A,
            KeyEvent.KEYCODE_BUTTON_SELECT
        ).forEach { assertTrue(PressableInputPolicy.isSelectKey(it)) }

        assertFalse(PressableInputPolicy.isSelectKey(KeyEvent.KEYCODE_DPAD_DOWN))
        assertFalse(PressableInputPolicy.isSelectKey(KeyEvent.KEYCODE_BACK))
    }

    @Test
    fun activationWaitsForMatchingKeyUpAndHappensOnce() {
        val state = PressableKeyState()
        val key = KeyEvent.KEYCODE_DPAD_CENTER

        assertTrue(state.keyDown(key, repeatCount = 0))
        assertTrue(state.armed)
        assertFalse(state.keyUp(KeyEvent.KEYCODE_ENTER))
        assertTrue(state.armed)
        assertTrue(state.keyUp(key))
        assertFalse(state.armed)
        assertFalse(state.keyUp(key))
    }

    @Test
    fun repeatedKeyDownDoesNotRearmAfterCancellation() {
        val state = PressableKeyState()
        val key = KeyEvent.KEYCODE_DPAD_CENTER
        state.keyDown(key, repeatCount = 0)
        state.cancel()

        assertTrue(state.keyDown(key, repeatCount = 1))
        assertFalse(state.keyUp(key))
    }

    @Test
    fun reducedMotionDisablesFocusAndPressScaling() {
        assertEquals(1f, PressableMotionPolicy.targetScale(true, true, true, 1.04f))
        assertEquals(1f, PressableMotionPolicy.targetScale(false, false, true, 1.04f))
    }

    @Test
    fun focusAndPressStatesHaveConsistentScaleTargets() {
        assertEquals(1.04f, PressableMotionPolicy.targetScale(true, false, false, 1.04f))
        assertEquals(1f, PressableMotionPolicy.targetScale(false, false, false, 1.04f))
        assertEquals(1.04f - 0.04f, PressableMotionPolicy.targetScale(true, true, false, 1.04f), 0.0001f)
    }
}
