package com.lanzkila.kirinbots.runtime

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class AppUpdateManagerTest {
    @Test
    fun comparesSemanticVersionComponentsNumerically() {
        assertEquals(1, compareAppVersions("0.3.14", "0.3.13"))
        assertEquals(-1, compareAppVersions("0.9.9", "0.10.0"))
        assertEquals(0, compareAppVersions("0.3.13", "0.3.13.0"))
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
