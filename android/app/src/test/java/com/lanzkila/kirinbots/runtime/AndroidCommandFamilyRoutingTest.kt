package com.lanzkila.kirinbots.runtime

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class AndroidCommandFamilyRoutingTest {
    @Test
    fun musicFamilyUsesDiscordRootLimitExactly() {
        assertEquals(25, AndroidCommandFamilies.expectedTopLevelCounts()["music"])
        assertEquals(3, AndroidCommandFamilies.expectedTopLevelCounts()["anilist"])
        assertEquals(9, AndroidCommandFamilies.expectedTopLevelCounts()["notify"])
        assertEquals(8, AndroidCommandFamilies.expectedTopLevelCounts()["bot"])
        assertTrue(AndroidCommandFamilies.layoutIsWithinDiscordLimits())
    }

    @Test
    fun musicSettingsRouteBackToTheLegacyHandlers() {
        assertEquals(
            LegacyCommandRoute("prefix", "set"),
            resolveLegacyFamilyRoute("music", "settings", "set")
        )
        assertEquals(
            LegacyCommandRoute("musicconfig", "filter"),
            resolveLegacyFamilyRoute("music", "settings", "filter")
        )
        assertEquals(LegacyCommandRoute("mystats"), resolveLegacyFamilyRoute("music", "stats", "mine"))
        assertEquals(LegacyCommandRoute("p"), resolveLegacyFamilyRoute("music", "shortcuts", "p"))
    }

    @Test
    fun animeAndFeedGroupsKeepTheirOriginalDispatchPaths() {
        assertEquals(LegacyCommandRoute("anime"), resolveLegacyFamilyRoute("anilist", "anime", "search"))
        assertEquals(LegacyCommandRoute("animecompare"), resolveLegacyFamilyRoute("anilist", "anime", "compare"))
        assertEquals(LegacyCommandRoute("animerandom"), resolveLegacyFamilyRoute("anilist", "anime", "random"))
        assertEquals(LegacyCommandRoute("watchlist", "add"), resolveLegacyFamilyRoute("anilist", "watchlist", "add"))
        assertEquals(LegacyCommandRoute("anilist", "schedule"), resolveLegacyFamilyRoute("anilist", "feed", "schedule"))
        assertEquals(LegacyCommandRoute("animeairing"), resolveLegacyFamilyRoute("anilist", "anime", "airing"))
    }

    @Test
    fun notificationVideoCommunityAndBotFamiliesKeepTheirOriginalDispatchPaths() {
        assertEquals(LegacyCommandRoute("notify", "add"), resolveLegacyFamilyRoute("notify", leafName = "add"))
        assertEquals(LegacyCommandRoute("notify", "test"), resolveLegacyFamilyRoute("notify", leafName = "test"))
        assertEquals(LegacyCommandRoute("notiftest"), resolveLegacyFamilyRoute("notify", leafName = "notiftest"))
        assertEquals(LegacyCommandRoute("telegram", "status"), resolveLegacyFamilyRoute("notify", "telegram", "status"))
        assertEquals(LegacyCommandRoute("yt"), resolveLegacyFamilyRoute("video", leafName = "youtube"))
        assertEquals(LegacyCommandRoute("ticket", "panel"), resolveLegacyFamilyRoute("community", "ticket", "panel"))
        assertEquals(LegacyCommandRoute("bot", "diagnostics"), resolveLegacyFamilyRoute("bot", "tools", "diagnostics"))
        assertEquals(LegacyCommandRoute("presence", "set"), resolveLegacyFamilyRoute("bot", "presence", "set"))
    }

    @Test
    fun directFamilyCommandsDoNotGainAnArtificialSubcommand() {
        val route = resolveLegacyFamilyRoute("moderation", leafName = "warn")
        assertEquals("warn", route.rootName)
        assertNull(route.subCommandName)
    }
}
