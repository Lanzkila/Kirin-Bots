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
    fun unifiedFeedProvidersAcceptOnlyTheirPublicHttpsHosts() {
        assertEquals(
            "https://www.tiktok.com/@creator",
            UnifiedNotificationPolicy.safeSourceUrl("tiktok", "https://www.tiktok.com/@creator")
        )
        assertEquals(
            "https://www.instagram.com/creator/",
            UnifiedNotificationPolicy.safeSourceUrl("instagram", "https://www.instagram.com/creator/")
        )
        assertEquals(
            "https://bsky.app/profile/example.bsky.social",
            UnifiedNotificationPolicy.safeSourceUrl("bluesky", "https://bsky.app/profile/example.bsky.social")
        )
        assertEquals(
            "https://mastodon.example/@creator",
            UnifiedNotificationPolicy.safeSourceUrl("mastodon", "https://mastodon.example/@creator")
        )
        assertEquals(
            "https://creator.medium.com",
            UnifiedNotificationPolicy.safeSourceUrl("medium", "https://creator.medium.com")
        )
        assertEquals(
            "https://creator.substack.com",
            UnifiedNotificationPolicy.safeSourceUrl("substack", "https://creator.substack.com")
        )
        assertEquals(
            "https://creator.tumblr.com",
            UnifiedNotificationPolicy.safeSourceUrl("tumblr", "https://creator.tumblr.com")
        )
        assertEquals(
            "https://feeds.example.org/rss.xml",
            UnifiedNotificationPolicy.safeSourceUrl("rss", "https://feeds.example.org/rss.xml")
        )
        assertNull(UnifiedNotificationPolicy.safeSourceUrl("rss", "https://127.0.0.1/feed.xml"))
        assertNull(UnifiedNotificationPolicy.safeSourceUrl("mastodon", "https://printer.local/@user"))
        assertNull(UnifiedNotificationPolicy.safeSourceUrl("instagram", "https://rsshub.app/picnob/user/name"))
        assertEquals(
            "https://www.picnob.com/post/123",
            UnifiedNotificationPolicy.safeItemUrl("https://www.picnob.com/post/123")
        )
        assertNull(UnifiedNotificationPolicy.safeItemUrl("https://printer.local/post/123"))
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
