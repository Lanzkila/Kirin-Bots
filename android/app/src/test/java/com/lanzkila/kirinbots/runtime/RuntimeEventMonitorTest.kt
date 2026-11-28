package com.lanzkila.kirinbots.runtime

import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class RuntimeEventMonitorTest {
    @Test
    fun sanitizeRedactsIntegrationSecrets() {
        val sensitive = "token=secret-token-value client_secret=secret-client-value " +
            "Authorization: Bearer access-token-value 123456:telegram-api-token-value"
        val sanitized = RuntimeEventMonitor.sanitize(sensitive)

        assertFalse(sanitized.contains("secret-token-value"))
        assertFalse(sanitized.contains("secret-client-value"))
        assertFalse(sanitized.contains("access-token-value"))
        assertFalse(sanitized.contains("telegram-api-token-value"))
        assertTrue(sanitized.contains("[REDACTED]"))
    }

    @Test
    fun sanitizeRemovesCredentialsEmbeddedInUrls() {
        val sanitized = RuntimeEventMonitor.sanitize("Request failed at https://user:password@example.test/api")
        assertFalse(sanitized.contains("user:password"))
        assertTrue(sanitized.contains("[REDACTED]"))
    }
}
