package com.lanzkila.kirinbots.ui

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class RememberLastPagePolicyTest {
    private val allowedPages = setOf("HOME", "COMMANDS", "SETTINGS", "PRESENCE")

    @Test
    fun restoresValidLastPage() {
        assertEquals(
            "COMMANDS",
            RememberLastPagePolicy.restore("COMMANDS", allowedPages, "HOME")
        )
    }

    @Test
    fun fallsBackWhenLastPageIsMissingOrInvalid() {
        assertEquals(
            "HOME",
            RememberLastPagePolicy.restore(null, allowedPages, "HOME")
        )
        assertEquals(
            "HOME",
            RememberLastPagePolicy.restore("REMOVED_PAGE", allowedPages, "HOME")
        )
        assertEquals(
            "HOME",
            RememberLastPagePolicy.restore("", allowedPages, "HOME")
        )
    }

    @Test
    fun restoresOnlyKnownOptionalSettingsRoutes() {
        val allowedSettings = setOf("ROOT", "GENERAL", "ABOUT", "MEDIA_ENGINES")
        assertEquals(
            "MEDIA_ENGINES",
            RememberLastPagePolicy.restoreOptional("MEDIA_ENGINES", allowedSettings)
        )
        assertNull(RememberLastPagePolicy.restoreOptional(null, allowedSettings))
        assertNull(RememberLastPagePolicy.restoreOptional("REMOVED_PAGE", allowedSettings))
    }

    @Test
    fun collapsedSectionIsRestoredAsAnExplicitState() {
        val allowedSections = setOf("MUSIC_SUPPORT", "STATUS", "UPDATES", "NONE")
        assertEquals(
            "NONE",
            RememberLastPagePolicy.restore("NONE", allowedSections, "MUSIC_SUPPORT")
        )
        assertEquals(
            "MUSIC_SUPPORT",
            RememberLastPagePolicy.restore("UNKNOWN", allowedSections, "MUSIC_SUPPORT")
        )
    }
}
