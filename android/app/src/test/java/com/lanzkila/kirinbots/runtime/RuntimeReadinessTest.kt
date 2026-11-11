package com.lanzkila.kirinbots.runtime

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Test

class RuntimeReadinessTest {
    @Test
    fun minimumAndroidVersionIsAndroidTen() {
        assertEquals(29, RuntimeReadiness.MIN_ANDROID_API)
    }

    @Test
    fun botRuntimeIsNotReportedAsBundledBeforeIntegration() {
        assertFalse(RuntimeReadiness.NODE_RUNTIME_BUNDLED)
    }

    @Test
    fun nodeRequirementMatchesTheWindowsBotPackage() {
        assertEquals("22.12.0", RuntimeReadiness.REQUIRED_NODE_VERSION)
    }
}
