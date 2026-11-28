package com.lanzkila.kirinbots.runtime

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class AutoLinkPublisherPortTest {
    @Test
    fun mapsAdultDomainsToTheSeparateEmbedCategories() {
        assertEquals(
            AutoLinkKind.COSPLAY,
            AutoLinkPublisherPort.classifyUrl("https://cosplaytele.com/post/123")?.kind
        )
        assertEquals(
            AutoLinkKind.MANGA,
            AutoLinkPublisherPort.classifyUrl("https://hentainexus.com/reader/123")?.kind
        )
        assertEquals(
            AutoLinkKind.MANGA,
            AutoLinkPublisherPort.classifyUrl("https://www.hentaifox.com/manga/123")?.kind
        )
        assertEquals(
            AutoLinkKind.HENTAI_ANIME,
            AutoLinkPublisherPort.classifyUrl("https://hentaimama.io/watch/123")?.kind
        )
        assertEquals(
            AutoLinkKind.HENTAI_ANIME,
            AutoLinkPublisherPort.classifyUrl("https://hentaimama.com/episode/123")?.kind
        )
        assertEquals(
            AutoLinkKind.HENTAI_ANIME,
            AutoLinkPublisherPort.classifyUrl("https://oppai.stream/title/123")?.kind
        )
    }

    @Test
    fun doesNotChangeOrReuseTheExistingVideoCategory() {
        val target = AutoLinkPublisherPort.classifyUrl("https://hentaimama.com/watch/123")
        assertEquals(AutoLinkKind.HENTAI_ANIME, target?.kind)
        assertFalse(target?.kind == AutoLinkKind.MANGA)
        assertFalse(target?.kind == AutoLinkKind.COSPLAY)
    }

    @Test
    fun mapsOnlySupportedLeft4DeadTwoSources() {
        assertEquals(
            AutoLinkKind.STEAM_WORKSHOP,
            AutoLinkPublisherPort.classifyUrl(
                "https://steamcommunity.com/sharedfiles/filedetails/?id=123456789"
            )?.kind
        )
        assertEquals(
            AutoLinkKind.GAMEMAPS,
            AutoLinkPublisherPort.classifyUrl("https://www.gamemaps.com/mods/123")?.kind
        )
        assertNull(
            AutoLinkPublisherPort.classifyUrl("https://steamcommunity.com/sharedfiles/filedetails/")
        )
    }

    @Test
    fun rejectsLookalikeAndUnsupportedAnimeDomains() {
        assertNull(AutoLinkPublisherPort.classifyUrl("https://hentaimama.com.example.org/watch/1"))
        assertNull(AutoLinkPublisherPort.classifyUrl("https://notcosplaytele.com/post/1"))
        assertNull(AutoLinkPublisherPort.classifyUrl("https://myanimelist.net/anime/1"))
        assertNull(AutoLinkPublisherPort.classifyUrl("https://example.com/hentai-manga"))
    }

    @Test
    fun restrictsLeft4DeadLinksToDedicatedChannelNames() {
        assertTrue(AutoLinkPublisherPort.isL4d2ChannelName("l4d2-workshop"))
        assertTrue(AutoLinkPublisherPort.isL4d2ChannelName("left4dead-addons"))
        assertTrue(AutoLinkPublisherPort.isL4d2ChannelName("left-4-dead-maps"))
        assertTrue(AutoLinkPublisherPort.isL4d2ChannelName("LEFT_4_DEAD"))
        assertFalse(AutoLinkPublisherPort.isL4d2ChannelName("workshop"))
        assertFalse(AutoLinkPublisherPort.isL4d2ChannelName("anime-links"))
    }

    @Test
    fun extractsDistinctLinksAndRemovesTrailingPunctuation() {
        val urls = AutoLinkPublisherPort.extractUrls(
            "See https://hentainexus.com/manga/1, then https://hentainexus.com/manga/1. " +
                "Also https://oppai.stream/watch/2)."
        )
        assertEquals(
            listOf("https://hentainexus.com/manga/1", "https://oppai.stream/watch/2"),
            urls
        )
    }
}
