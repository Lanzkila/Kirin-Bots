package com.lanzkila.kirinbots.runtime

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class UnifiedNotificationPolicyTest {
    @Test
    fun sourceLinksMustMatchThePlatformAndUseHttps() {
        assertEquals(
            "https://www.youtube.com/watch?v=abc",
            UnifiedNotificationPolicy.safeSourceUrl("youtube", "https://www.youtube.com/watch?v=abc")
        )
        assertNull(UnifiedNotificationPolicy.safeSourceUrl("youtube", "https://github.com/owner/repo"))
        assertNull(UnifiedNotificationPolicy.safeSourceUrl("telegram", "javascript:alert(1)"))
        assertNull(UnifiedNotificationPolicy.safeSourceUrl("twitch", "https://user:pass@twitch.tv/name"))
    }

    @Test
    fun imageLinksMustUseAnApprovedImageHost() {
        assertEquals(
            "https://i.ytimg.com/vi/abc/hqdefault.jpg",
            UnifiedNotificationPolicy.safeImageUrl("https://i.ytimg.com/vi/abc/hqdefault.jpg")
        )
        assertNull(UnifiedNotificationPolicy.safeImageUrl("https://evil.example/image.png"))
    }
}
