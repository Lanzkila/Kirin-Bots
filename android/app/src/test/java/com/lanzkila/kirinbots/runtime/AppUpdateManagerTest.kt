package com.lanzkila.kirinbots.runtime

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class AppUpdateManagerTest {
    @Test
    fun comparesSemanticVersionComponentsNumerically() {
        assertEquals(1, compareAppVersions("0.3.14", "0.3.13"))
        assertEquals(-1, compareAppVersions("0.9.9", "0.10.0"))
        assertEquals(0, compareAppVersions("0.3.13", "0.3.13.0"))
    }

    @Test
    fun stableReleaseIsNewerThanItsPrerelease() {
        assertTrue(compareAppVersions("0.3.19", "0.3.19-dev-2") > 0)
        assertTrue(compareAppVersions("0.3.19-dev-2", "0.3.19-dev-1") > 0)
        assertTrue(compareAppVersions("0.3.19-dev-10", "0.3.19-dev-2") > 0)
        assertTrue(compareAppVersions("0.3.20-dev-1", "0.3.19") > 0)
    }

    @Test
    fun prereleaseChannelAllowsFirstDevBuildForSameBaseVersion() {
        assertTrue(isUpdateAvailableForChannel("0.3.18-dev-1", "0.3.18", AppUpdateChannel.PRE_RELEASE))
        assertTrue(isUpdateAvailableForChannel("0.3.18-dev-2", "0.3.18-dev-1", AppUpdateChannel.PRE_RELEASE))
        assertFalse(isUpdateAvailableForChannel("0.3.18-dev-1", "0.3.18-dev-1", AppUpdateChannel.PRE_RELEASE))
        assertFalse(isUpdateAvailableForChannel("0.3.18-dev-1", "0.3.18", AppUpdateChannel.STABLE))
        assertFalse(isUpdateAvailableForChannel("0.3.19-dev-1", "0.3.18", AppUpdateChannel.STABLE))
        assertFalse(isUpdateAvailableForChannel("0.3.19", "0.3.18", AppUpdateChannel.PRE_RELEASE))
    }

    @Test
    fun acceptsOnlySupportedReleaseVersionTags() {
        assertEquals("0.3.18", normalizeAppReleaseVersion("v0.3.18"))
        assertEquals("0.3.19-dev-1", normalizeAppReleaseVersion("v0.3.19-dev-1"))
        assertNull(normalizeAppReleaseVersion("latest"))
        assertNull(normalizeAppReleaseVersion("v0.3"))
        assertNull(normalizeAppReleaseVersion("v0.3.18/unsafe"))
    }

    @Test
    fun stableAndPreReleaseChannelsFilterDraftsAndReleaseTypes() {
        assertTrue(isReleaseEligibleForChannel(false, false, AppUpdateChannel.STABLE))
        assertFalse(isReleaseEligibleForChannel(false, true, AppUpdateChannel.STABLE))
        assertFalse(isReleaseEligibleForChannel(true, false, AppUpdateChannel.STABLE))
        assertTrue(isReleaseEligibleForChannel(false, true, AppUpdateChannel.PRE_RELEASE))
        assertFalse(isReleaseEligibleForChannel(false, false, AppUpdateChannel.PRE_RELEASE))
        assertFalse(isReleaseEligibleForChannel(true, true, AppUpdateChannel.PRE_RELEASE))
    }

    @Test
    fun automaticCheckRunsWhenNoSuccessfulCheckExists() {
        assertTrue(isAutomaticUpdateCheckDue("0.3.18", null, AppUpdateChannel.STABLE, null, 0L, 100_000L, 86_400_000L))
    }

    @Test
    fun automaticCheckHonoursCooldownAndRunsAtItsBoundary() {
        val last = 10_000L
        val interval = 86_400_000L
        fun due(now: Long) = isAutomaticUpdateCheckDue(
            currentVersion = "0.3.18",
            lastCheckedVersion = "0.3.18",
            currentChannel = AppUpdateChannel.STABLE,
            lastCheckedChannel = AppUpdateChannel.STABLE.name,
            lastCheckedAtMillis = last,
            nowMillis = now,
            intervalMillis = interval
        )
        assertFalse(due(last + interval - 1L))
        assertTrue(due(last + interval))
    }

    @Test
    fun automaticCheckRunsAfterVersionOrChannelChangeAndClockRollback() {
        assertTrue(isAutomaticUpdateCheckDue("0.3.19", "0.3.18", AppUpdateChannel.STABLE, AppUpdateChannel.STABLE.name, 20_000L, 30_000L, 86_400_000L))
        assertTrue(isAutomaticUpdateCheckDue("0.3.18", "0.3.18", AppUpdateChannel.PRE_RELEASE, AppUpdateChannel.STABLE.name, 20_000L, 30_000L, 86_400_000L))
        assertTrue(isAutomaticUpdateCheckDue("0.3.18", "0.3.18", AppUpdateChannel.STABLE, AppUpdateChannel.STABLE.name, 30_000L, 20_000L, 86_400_000L))
    }

    @Test
    fun readsOnlyTheRequestedApkChecksum() {
        val expectedName = "KirinBots-0.3.14-arm64-v8a.apk"
        val expectedHash = "a".repeat(64)
        val otherHash = "b".repeat(64)
        val checksumFile = buildString {
            appendLine("not a valid checksum entry")
            appendLine("$otherHash  Another.apk")
            appendLine("$expectedHash *$expectedName")
        }
        assertEquals(expectedHash, parseReleaseChecksum(checksumFile, expectedName))
    }

    @Test
    fun rejectsMissingFilesAndMalformedHashes() {
        val malformedHash = "z".repeat(64)
        val checksumFile = "$malformedHash  KirinBots.apk\n"
        assertNull(parseReleaseChecksum(checksumFile, "KirinBots.apk.zip"))
        assertNull(parseReleaseChecksum(checksumFile, "KirinBots.apk"))
        assertNull(parseReleaseChecksum("", "KirinBots.apk"))
    }
}
