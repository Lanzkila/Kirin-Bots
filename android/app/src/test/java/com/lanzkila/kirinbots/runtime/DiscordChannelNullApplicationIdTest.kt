package com.lanzkila.kirinbots.runtime

import dev.kord.common.entity.ChannelType
import dev.kord.common.entity.DiscordChannel
import kotlinx.serialization.decodeFromString
import kotlinx.serialization.json.Json
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Test

class DiscordChannelNullApplicationIdTest {
    private val json = Json { ignoreUnknownKeys = true }

    @Test
    fun voiceChannelAcceptsExplicitNullApplicationId() {
        val channel = json.decodeFromString<DiscordChannel>(
            """{"id":"123456789012345678","type":2,"application_id":null}"""
        )

        assertEquals(ChannelType.GuildVoice, channel.type)
        assertNull(channel.applicationId)
    }

    @Test
    fun voiceChannelAcceptsMissingApplicationId() {
        val channel = json.decodeFromString<DiscordChannel>(
            """{"id":"123456789012345678","type":2}"""
        )

        assertEquals(ChannelType.GuildVoice, channel.type)
        assertNotNull(channel.applicationId)
    }

    @Test
    fun voiceChannelAcceptsPresentApplicationId() {
        val channel = json.decodeFromString<DiscordChannel>(
            """{"id":"123456789012345678","type":2,"application_id":"223456789012345678"}"""
        )

        assertEquals(ChannelType.GuildVoice, channel.type)
        assertNotNull(channel.applicationId)
    }
}
