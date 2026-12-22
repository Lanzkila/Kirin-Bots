package com.lanzkila.kirinbots.ui

import org.junit.Assert.assertEquals
import org.junit.Test

class NotificationTimeAgoTest {
    private val now = 2_000_000_000_000L

    @Test
    fun formatsSecondsInLowercaseCompactStyle() {
        assertEquals("1s ago", formatTimeAgo(now - 1_000L, now))
        assertEquals("59s ago", formatTimeAgo(now - 59_000L, now))
        assertEquals("1s ago", formatTimeAgo(now + 5_000L, now))
    }

    @Test
    fun formatsMinutesAndHoursWithCapitalizedUnits() {
        assertEquals("1 Minute Ago", formatTimeAgo(now - 60_000L, now))
        assertEquals("2 Minutes Ago", formatTimeAgo(now - 120_000L, now))
        assertEquals("1 Hour Ago", formatTimeAgo(now - 3_600_000L, now))
        assertEquals("2 Hours Ago", formatTimeAgo(now - 7_200_000L, now))
    }

    @Test
    fun formatsDaysAndWeeksWithCapitalizedUnits() {
        assertEquals("1 Day Ago", formatTimeAgo(now - 86_400_000L, now))
        assertEquals("2 Days Ago", formatTimeAgo(now - 2 * 86_400_000L, now))
        assertEquals("1 Week Ago", formatTimeAgo(now - 7 * 86_400_000L, now))
        assertEquals("3 Weeks Ago", formatTimeAgo(now - 21 * 86_400_000L, now))
    }

    @Test
    fun formatsMonthsAndYearsWithCapitalizedUnits() {
        assertEquals("1 Month Ago", formatTimeAgo(now - 30 * 86_400_000L, now))
        assertEquals("2 Months Ago", formatTimeAgo(now - 60 * 86_400_000L, now))
        assertEquals("1 Year Ago", formatTimeAgo(now - 365 * 86_400_000L, now))
        assertEquals("2 Years Ago", formatTimeAgo(now - 730 * 86_400_000L, now))
    }

    @Test
    fun switchesUnitsAtExpectedBoundaries() {
        assertEquals("59s ago", formatTimeAgo(now - 59_999L, now))
        assertEquals("1 Minute Ago", formatTimeAgo(now - 60_000L, now))
        assertEquals("59 Minutes Ago", formatTimeAgo(now - 59 * 60_000L, now))
        assertEquals("1 Hour Ago", formatTimeAgo(now - 60 * 60_000L, now))
        assertEquals("23 Hours Ago", formatTimeAgo(now - 23 * 3_600_000L, now))
        assertEquals("1 Day Ago", formatTimeAgo(now - 24 * 3_600_000L, now))
        assertEquals("4 Weeks Ago", formatTimeAgo(now - 28 * 86_400_000L, now))
        assertEquals("1 Month Ago", formatTimeAgo(now - 30 * 86_400_000L, now))
        assertEquals("1 Year Ago", formatTimeAgo(now - 360 * 86_400_000L, now))
    }
}
